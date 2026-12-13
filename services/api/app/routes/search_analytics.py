"""Search Analytics routes for Google Search Console, GA4, and AI referral rules."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from services.api.app.auth import (
    INTERNAL_ROLES,
    AuthUser,
    MemberRole,
    get_current_user,
    has_client_access,
    require_roles,
)
from services.api.app.db import get_db
from services.api.app.google_client import GoogleIntegrationError
from services.api.app.logging import get_logger
from services.api.app.preview import preview_search_sync
from services.api.app.routes.integrations import build_sync_receipt
from services.api.app.search_analytics import (
    AIReferralRuleItem,
    AIReferrerBreakdown,
    SearchSummary,
    SearchTimeseriesPoint,
    TopSearchQuery,
    delete_ai_referral_rule,
    get_ai_referral_breakdown,
    get_search_summary,
    get_search_timeseries,
    get_top_search_queries,
    list_ai_referral_rules,
    seed_demo_client_search_data,
    sync_client_google_data,
    upsert_ai_referral_rule,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

router = APIRouter(prefix="/clients/{client_id}/analytics/search", tags=["analytics"])


class AIReferralRuleUpsert(BaseModel):
    engine: str
    pattern: str
    is_enabled: bool = True


@router.get("/summary", response_model=SearchSummary)
async def search_summary(
    client_id: UUID,
    days: int = Query(30, ge=7, le=365),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchSummary:
    """Get Google Search Console and GA4 AI referral summary metrics."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await get_search_summary(db, client_id=client_id, days=days)


@router.get("/timeseries", response_model=list[SearchTimeseriesPoint])
async def search_timeseries(
    client_id: UUID,
    days: int = Query(30, ge=7, le=365),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SearchTimeseriesPoint]:
    """Get daily performance trend combining GSC metrics, GA4 AI sessions, and publish markers."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await get_search_timeseries(db, client_id=client_id, days=days)


@router.get("/ai-referrals", response_model=list[AIReferrerBreakdown])
async def search_ai_referrals(
    client_id: UUID,
    days: int = Query(30, ge=7, le=365),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AIReferrerBreakdown]:
    """Breakdown of incoming AI traffic computed via the ``ai_referral_daily`` view."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await get_ai_referral_breakdown(db, client_id=client_id, days=days)


@router.get("/queries", response_model=list[TopSearchQuery])
async def search_queries(
    client_id: UUID,
    days: int = Query(30, ge=7, le=365),
    limit: int = Query(25, ge=1, le=100),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TopSearchQuery]:
    """Get top organic search queries correlated with active tracked prompts."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await get_top_search_queries(db, client_id=client_id, days=days, limit=limit)


@router.get("/ai-referral-rules", response_model=list[AIReferralRuleItem])
async def get_ai_referral_rules(
    client_id: UUID,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AIReferralRuleItem]:
    """List editable AI referral regex rules (client overrides + global defaults)."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await list_ai_referral_rules(db, client_id=client_id)


@router.put("/ai-referral-rules", response_model=AIReferralRuleItem)
async def save_ai_referral_rule(
    client_id: UUID,
    body: AIReferralRuleUpsert,
    user: AuthUser = Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST)),
    db: AsyncSession = Depends(get_db),
) -> AIReferralRuleItem:
    """Create or update a client-specific AI referral regex rule."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    try:
        item = await upsert_ai_referral_rule(
            db,
            client_id=client_id,
            engine=body.engine,
            pattern=body.pattern,
            is_enabled=body.is_enabled,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await db.commit()
    return item


@router.delete("/ai-referral-rules/{rule_id}")
async def remove_ai_referral_rule(
    client_id: UUID,
    rule_id: UUID,
    user: AuthUser = Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete a client-specific AI referral rule override."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    deleted = await delete_ai_referral_rule(db, client_id=client_id, rule_id=rule_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule override not found.")
    await db.commit()
    return {"status": "deleted"}


@router.post("/sync-now")
async def trigger_search_sync(
    client_id: UUID,
    days: int = Query(14, ge=1, le=90),
    dry_run: bool = False,
    user: AuthUser = Depends(require_roles(*INTERNAL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Trigger an on-demand sync of Google Search Console & GA4 telemetry (DO with preview + receipt)."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if dry_run:
        preview = await preview_search_sync(db, client_id, days=days)
        return JSONResponse(status_code=200, content=preview.model_dump())

    c_row = (
        await db.execute(
            text("SELECT is_demo FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    if c_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Website not found.")
    is_demo = bool(c_row[0])

    # Check if real Google properties exist
    real_count = (
        await db.execute(
            text("""
                SELECT COUNT(*)
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid)
                  AND provider IN ('gsc', 'ga4')
                  AND auth_mode IN ('service_account', 'oauth')
                  AND is_synthetic = false
                  AND COALESCE(account_ref, '') <> ''
                  AND account_ref NOT LIKE 'demo_%'
                  AND account_ref NOT LIKE 'mock_%'
                  AND account_ref <> 'demo-seeded'
            """),
            {"cid": str(client_id)},
        )
    ).scalar()

    if int(real_count or 0) == 0:
        if is_demo:
            res = await seed_demo_client_search_data(db, client_id=client_id, days=days)
            await db.commit()
            res["receipt"] = build_sync_receipt(client_id, res)
            return res
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google Search Console and GA4 are not connected for this website. Connect Google in Website Setup first.",
        )

    try:
        res = await sync_client_google_data(
            db, client_id=client_id, days=days, actor_user_id=user.id
        )
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await db.commit()
    res["receipt"] = build_sync_receipt(client_id, res)
    return res
