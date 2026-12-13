"""Per-website and global monthly LLM / collection cost circuit breaker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from services.api.app.config import settings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

DEFAULT_WEBSITE_MONTHLY_CAP_USD = 500.0


@dataclass(frozen=True)
class CostBreakerStatus:
    allowed: bool
    reason: str | None
    client_monthly_spend_usd: float
    client_monthly_cap_usd: float
    global_monthly_spend_usd: float
    global_monthly_cap_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "client_monthly_spend_usd": round(self.client_monthly_spend_usd, 4),
            "client_monthly_cap_usd": round(self.client_monthly_cap_usd, 4),
            "global_monthly_spend_usd": round(self.global_monthly_spend_usd, 4),
            "global_monthly_cap_usd": round(self.global_monthly_cap_usd, 4),
        }


async def _compute_monthly_collection_spend(
    conn: AsyncSession | AsyncConnection,
    *,
    client_id: UUID | str | None = None,
) -> float:
    """Estimate current UTC-month live collection spend from non-mock succeeded answers."""
    where_cid = "AND client_id = :cid" if client_id else ""
    params: dict[str, Any] = {"cid": str(client_id)} if client_id else {}
    rows = (
        await conn.execute(
            text(
                f"""
                SELECT engine::text AS engine, COUNT(*) AS cnt
                FROM answers
                WHERE status = 'succeeded'
                  AND mode = 'api'
                  AND collected_at >= date_trunc('month', now())
                  AND COALESCE(raw_json->>'mock', 'false') <> 'true'
                  {where_cid}
                GROUP BY engine
                """
            ),
            params,
        )
    ).all()
    prices = settings.engine_price_per_call_usd
    return sum(int(r.cnt or 0) * float(prices.get(str(r.engine), 0.005)) for r in rows)


async def evaluate_cost_circuit_breaker(
    conn: AsyncSession | AsyncConnection,
    client_id: UUID | str,
) -> CostBreakerStatus:
    """Check whether per-website or global monthly cost limits have been reached."""
    row = (
        await conn.execute(
            text("SELECT settings FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()
    settings_dict = row.settings if row and isinstance(row.settings, dict) else {}
    raw_billing = settings_dict.get("billing_limits")
    billing: dict[str, Any] = raw_billing if isinstance(raw_billing, dict) else {}
    client_cap = float(billing.get("max_monthly_spend_usd", DEFAULT_WEBSITE_MONTHLY_CAP_USD))
    global_cap = float(settings.global_monthly_cost_cap_usd)

    client_agent_spend = float(
        (
            await conn.execute(
                text(
                    """
                    SELECT COALESCE(SUM(cost_usd), 0)
                    FROM agent_runs
                    WHERE client_id = :cid
                      AND started_at >= date_trunc('month', now())
                    """
                ),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0.0
    )
    client_col_spend = await _compute_monthly_collection_spend(conn, client_id=client_id)
    client_total = client_agent_spend + client_col_spend

    global_agent_spend = float(
        (
            await conn.execute(
                text(
                    """
                    SELECT COALESCE(SUM(cost_usd), 0)
                    FROM agent_runs
                    WHERE started_at >= date_trunc('month', now())
                    """
                )
            )
        ).scalar()
        or 0.0
    )
    global_col_spend = await _compute_monthly_collection_spend(conn, client_id=None)
    global_total = global_agent_spend + global_col_spend

    if client_cap >= 0 and client_total >= client_cap:
        return CostBreakerStatus(
            allowed=False,
            reason=(
                f"Website monthly spend cap reached (${client_total:.2f} / ${client_cap:.2f}). "
                "Raise billing_limits.max_monthly_spend_usd in Settings to resume."
            ),
            client_monthly_spend_usd=client_total,
            client_monthly_cap_usd=client_cap,
            global_monthly_spend_usd=global_total,
            global_monthly_cap_usd=global_cap,
        )

    if global_cap >= 0 and global_total >= global_cap:
        return CostBreakerStatus(
            allowed=False,
            reason=(
                f"Global monthly platform cost circuit breaker tripped (${global_total:.2f} / ${global_cap:.2f}). "
                "Adjust GLOBAL_MONTHLY_COST_CAP_USD before running more collections."
            ),
            client_monthly_spend_usd=client_total,
            client_monthly_cap_usd=client_cap,
            global_monthly_spend_usd=global_total,
            global_monthly_cap_usd=global_cap,
        )

    return CostBreakerStatus(
        allowed=True,
        reason=None,
        client_monthly_spend_usd=client_total,
        client_monthly_cap_usd=client_cap,
        global_monthly_spend_usd=global_total,
        global_monthly_cap_usd=global_cap,
    )
