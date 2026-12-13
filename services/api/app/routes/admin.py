"""Administrative operations, RBAC user management, audit logging, spend analytics, and billing caps."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from services.api.app.audit_trail import record_audit_event
from services.api.app.auth import (
    INTERNAL_ROLES,
    PORTAL_ROLES,
    AuthUser,
    MemberRole,
    has_client_access,
    require_roles,
)
from services.api.app.config import settings
from services.api.app.cost_breaker import DEFAULT_WEBSITE_MONTHLY_CAP_USD, evaluate_cost_circuit_breaker
from services.api.app.crypto import reencrypt_all_secrets
from services.api.app.db import get_db
from services.api.app.logging import get_logger
from services.api.app.model_detector import (
    detect_model_releases,
    get_model_drift_summary,
    get_model_release_events,
    rebaseline_prompts,
)
from services.api.app.preview import (
    ActionPreviewPayload,
    preview_daemon_trigger,
    preview_maintenance_prune,
    preview_rebaseline,
    preview_reparse,
)
from services.api.app.retention import get_table_counts, prune_database_records
from services.workers.app.daemon import execute_daemon_cycle, get_daemon_status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic Schemas
# ─────────────────────────────────────────────────────────────────────────────

class AdminClientRef(BaseModel):
    id: UUID
    name: str


class AdminUserItem(BaseModel):
    user_id: UUID
    email: str
    role: str
    org_id: UUID | None = None
    client_ids: list[UUID] = []
    clients: list[AdminClientRef] = []
    created_at: str | None = None


class AdminUserCreateRequest(BaseModel):
    email: str
    role: MemberRole
    client_ids: list[UUID] = []
    org_id: UUID | None = None


class AdminUserUpdateRequest(BaseModel):
    role: MemberRole | None = None
    client_ids: list[UUID] | None = None


class AuditLogItem(BaseModel):
    id: int
    org_id: UUID | None = None
    actor: UUID | None = None
    actor_email: str | None = None
    action: str
    entity: str
    entity_id: UUID | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    at: str


class AuditLogResponse(BaseModel):
    items: list[AuditLogItem]
    total: int


class AgentRunItem(BaseModel):
    id: UUID
    client_id: UUID | None = None
    client_name: str | None = None
    agent: str
    model: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    status: str
    started_at: str | None = None
    finished_at: str | None = None
    trace_url: str | None = None


class SpendAgentBreakdown(BaseModel):
    agent: str
    runs: int
    spend_usd: float
    tokens: int


class SpendModelBreakdown(BaseModel):
    model: str
    runs: int
    spend_usd: float


class SpendClientBreakdown(BaseModel):
    client_id: UUID
    client_name: str
    runs: int
    spend_usd: float


class AdminSpendResponse(BaseModel):
    total_spend_usd: float
    spend_30d_usd: float
    total_tokens_in: int
    total_tokens_out: int
    total_runs: int
    by_agent: list[SpendAgentBreakdown]
    by_model: list[SpendModelBreakdown]
    by_client: list[SpendClientBreakdown]


class EngineStatusItem(BaseModel):
    engine: str
    configured: bool
    model: str
    key_preview: str


class BillingLimitsUpdateRequest(BaseModel):
    max_prompts: int | None = None
    max_monthly_spend_usd: float | None = None
    max_runs_per_day: int | None = None


class ReparseRequest(BaseModel):
    client_id: UUID | None = None
    engine: str | None = None


class ModelReleaseEventItem(BaseModel):
    id: UUID
    engine: str
    model_label: str
    detected_at: str | None = None
    source_url: str | None = None


class ModelReleaseCheckRequest(BaseModel):
    custom_candidates: list[dict[str, str]] | None = None


class ModelReleaseCheckResponse(BaseModel):
    newly_detected: list[ModelReleaseEventItem]
    total_events: int


class RebaselineRequest(BaseModel):
    engine: str | None = None
    client_id: UUID | None = None
    prompt_ids: list[UUID] | None = None


class RebaselineResponse(BaseModel):
    status: str
    updated_prompts: int
    engine: str | None = None
    client_id: UUID | None = None


class ModelDriftSummaryResponse(BaseModel):
    total_active_prompts: int
    never_baselined_prompts: int
    baselined_prompts: int
    recent_releases_count: int
    has_unbaselined_drift: bool
    latest_release: ModelReleaseEventItem | None = None


class DaemonStatusResponse(BaseModel):
    status: str
    uptime_seconds: int
    started_at: str
    last_run: dict[str, str] = Field(default_factory=dict)
    task_counts: dict[str, int] = Field(default_factory=dict)
    last_errors: dict[str, str] = Field(default_factory=dict)
    queue_depth: int = 0
    supported_tasks: list[str] = Field(default_factory=list)


class DaemonTriggerRequest(BaseModel):
    tasks: list[str] | None = None


class DaemonTriggerResponse(BaseModel):
    cycle_status: str
    executed_at: str
    tasks: dict[str, Any]


class MaintenancePruneRequest(BaseModel):
    failed_answers_days: int = 30
    historical_answers_days: int = 365
    agent_runs_days: int = 90
    audit_logs_days: int = 180
    client_id: UUID | None = None


class MaintenancePruneResponse(BaseModel):
    pruned_failed_answers: int
    pruned_historical_answers: int
    pruned_agent_runs: int
    pruned_audit_logs: int
    total_pruned: int
    retention_cutoffs: dict[str, str]


# ─────────────────────────────────────────────────────────────────────────────
# Helper: fetch user details
# ─────────────────────────────────────────────────────────────────────────────

async def _fetch_user_item(db: AsyncSession, user_id: UUID) -> AdminUserItem | None:
    # 1. Fetch from auth.users
    u_res = await db.execute(
        text("SELECT id, email, created_at FROM auth.users WHERE id = :uid"),
        {"uid": str(user_id)},
    )
    u_row = u_res.first()
    if not u_row:
        return None

    email = u_row.email or "unknown@user"
    created_at_str = u_row.created_at.isoformat() if u_row.created_at else None

    # Check org_members
    o_res = await db.execute(
        text("SELECT org_id, role FROM org_members WHERE user_id = :uid LIMIT 1"),
        {"uid": str(user_id)},
    )
    o_row = o_res.first()
    if o_row:
        return AdminUserItem(
            user_id=user_id,
            email=email,
            role=o_row.role,
            org_id=o_row.org_id,
            client_ids=[],
            clients=[],
            created_at=created_at_str,
        )

    # Check client_members
    c_res = await db.execute(
        text(
            """
            SELECT cm.client_id, cm.role, c.name
            FROM client_members cm
            LEFT JOIN clients c ON c.id = cm.client_id
            WHERE cm.user_id = :uid
            """
        ),
        {"uid": str(user_id)},
    )
    c_rows = c_res.all()
    if c_rows:
        role = c_rows[0].role
        client_ids = [r.client_id for r in c_rows]
        clients = [
            AdminClientRef(id=r.client_id, name=r.name or "Unnamed Client")
            for r in c_rows
        ]
        return AdminUserItem(
            user_id=user_id,
            email=email,
            role=role,
            org_id=None,
            client_ids=client_ids,
            clients=clients,
            created_at=created_at_str,
        )

    return AdminUserItem(
        user_id=user_id,
        email=email,
        role="unassigned",
        org_id=None,
        client_ids=[],
        clients=[],
        created_at=created_at_str,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 1. User Management & RBAC Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/users", response_model=list[AdminUserItem])
async def list_users(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AdminUserItem]:
    """List team members and client portal users scoped to the caller's organization."""
    items: list[AdminUserItem] = []

    # 1. Internal org members
    org_filter = "WHERE om.org_id = :oid" if user.org_id else ""
    org_params = {"oid": str(user.org_id)} if user.org_id else {}
    org_query = text(
        f"""
        SELECT om.user_id, om.org_id, om.role, u.email, u.created_at
        FROM org_members om
        LEFT JOIN auth.users u ON u.id = om.user_id
        {org_filter}
        ORDER BY om.role, u.email
        """
    )
    org_res = await db.execute(org_query, org_params)
    for r in org_res.all():
        items.append(
            AdminUserItem(
                user_id=r.user_id,
                email=r.email or "unknown@org",
                role=r.role,
                org_id=r.org_id,
                client_ids=[],
                clients=[],
                created_at=r.created_at.isoformat() if r.created_at else None,
            )
        )

    # 2. Client members (scoped to caller's org)
    cm_filter = "WHERE c.org_id = :oid" if user.org_id else ""
    cm_query = text(
        f"""
        SELECT cm.user_id, cm.client_id, cm.role, c.name as client_name, u.email, u.created_at
        FROM client_members cm
        LEFT JOIN clients c ON c.id = cm.client_id
        LEFT JOIN auth.users u ON u.id = cm.user_id
        {cm_filter}
        ORDER BY u.email, c.name
        """
    )
    cm_res = await db.execute(cm_query, org_params)
    grouped: dict[UUID, dict[str, Any]] = {}
    for r in cm_res.all():
        uid = r.user_id
        if uid not in grouped:
            grouped[uid] = {
                "user_id": uid,
                "email": r.email or "unknown@client",
                "role": r.role,
                "org_id": None,
                "client_ids": [],
                "clients": [],
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        grouped[uid]["client_ids"].append(r.client_id)
        grouped[uid]["clients"].append(
            AdminClientRef(id=r.client_id, name=r.client_name or "Unnamed Client")
        )

    for g in grouped.values():
        items.append(AdminUserItem(**g))

    return items


@router.post("/users", response_model=AdminUserItem, status_code=status.HTTP_201_CREATED)
async def create_user(
    req: AdminUserCreateRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUserItem:
    """Create or invite a new user with an internal or client portal role."""
    clean_email = req.email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Valid email address is required",
        )

    # Find or create user in auth.users
    existing = await db.execute(
        text("SELECT id FROM auth.users WHERE lower(email) = :e LIMIT 1"),
        {"e": clean_email},
    )
    row = existing.first()
    if row:
        target_uid = row.id
    else:
        target_uid = uuid4()
        await db.execute(
            text(
                "INSERT INTO auth.users (id, email, created_at) VALUES (:uid, :e, now())"
            ),
            {"uid": str(target_uid), "e": clean_email},
        )

    if req.role in INTERNAL_ROLES:
        org_id = req.org_id or user.org_id
        if not org_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="org_id required for internal role",
            )
        # Remove any client_members entries
        await db.execute(
            text("DELETE FROM client_members WHERE user_id = :uid"),
            {"uid": str(target_uid)},
        )
        await db.execute(
            text(
                """
                INSERT INTO org_members (org_id, user_id, role)
                VALUES (:oid, :uid, :role)
                ON CONFLICT (org_id, user_id) DO UPDATE SET role = EXCLUDED.role
                """
            ),
            {"oid": str(org_id), "uid": str(target_uid), "role": req.role.value},
        )
    elif req.role in PORTAL_ROLES:
        if not req.client_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one client_id must be assigned for client portal roles",
            )
        if user.org_id:
            valid_rows = (
                await db.execute(
                    text("SELECT id FROM clients WHERE org_id = :oid AND id = ANY(:cids)"),
                    {"oid": str(user.org_id), "cids": [str(c) for c in req.client_ids]},
                )
            ).all()
            if len({r.id for r in valid_rows}) != len(set(req.client_ids)):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cannot assign client_ids outside your organization",
                )
        # Remove any org_members entries
        await db.execute(
            text("DELETE FROM org_members WHERE user_id = :uid"),
            {"uid": str(target_uid)},
        )
        for cid in req.client_ids:
            await db.execute(
                text(
                    """
                    INSERT INTO client_members (client_id, user_id, role)
                    VALUES (:cid, :uid, :role)
                    ON CONFLICT (client_id, user_id) DO UPDATE SET role = EXCLUDED.role
                    """
                ),
                {"cid": str(cid), "uid": str(target_uid), "role": req.role.value},
            )

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="user.created",
        entity="user",
        entity_id=target_uid,
        meta={"email": clean_email, "role": req.role.value, "client_ids": [str(c) for c in req.client_ids]},
    )
    await db.commit()

    created_item = await _fetch_user_item(db, target_uid)
    if not created_item:
        raise HTTPException(status_code=500, detail="Failed to retrieve created user")
    return created_item


@router.patch("/users/{user_id}", response_model=AdminUserItem)
async def update_user(
    user_id: UUID,
    req: AdminUserUpdateRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUserItem:
    """Update role and client associations for an existing user."""
    existing_item = await _fetch_user_item(db, user_id)
    if not existing_item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.org_id and existing_item.org_id and existing_item.org_id != user.org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User belongs to another organization")

    old_role = existing_item.role
    new_role = req.role if req.role is not None else MemberRole(existing_item.role)
    new_client_ids = req.client_ids if req.client_ids is not None else existing_item.client_ids

    if new_role in PORTAL_ROLES and user.org_id and new_client_ids:
        valid_rows = (
            await db.execute(
                text("SELECT id FROM clients WHERE org_id = :oid AND id = ANY(:cids)"),
                {"oid": str(user.org_id), "cids": [str(c) for c in new_client_ids]},
            )
        ).all()
        if len({r.id for r in valid_rows}) != len(set(new_client_ids)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot assign client_ids outside your organization",
            )

    if new_role in INTERNAL_ROLES:
        org_id = user.org_id or existing_item.org_id
        await db.execute(
            text("DELETE FROM client_members WHERE user_id = :uid"),
            {"uid": str(user_id)},
        )
        await db.execute(
            text(
                """
                INSERT INTO org_members (org_id, user_id, role)
                VALUES (:oid, :uid, :role)
                ON CONFLICT (org_id, user_id) DO UPDATE SET role = EXCLUDED.role
                """
            ),
            {"oid": str(org_id), "uid": str(user_id), "role": new_role.value},
        )
    elif new_role in PORTAL_ROLES:
        await db.execute(
            text("DELETE FROM org_members WHERE user_id = :uid"),
            {"uid": str(user_id)},
        )
        await db.execute(
            text("DELETE FROM client_members WHERE user_id = :uid"),
            {"uid": str(user_id)},
        )
        for cid in new_client_ids:
            await db.execute(
                text(
                    """
                    INSERT INTO client_members (client_id, user_id, role)
                    VALUES (:cid, :uid, :role)
                    ON CONFLICT (client_id, user_id) DO UPDATE SET role = EXCLUDED.role
                    """
                ),
                {"cid": str(cid), "uid": str(user_id), "role": new_role.value},
            )

    if new_role.value != old_role:
        await db.execute(
            text("UPDATE auth.users SET session_version = session_version + 1, updated_at = now() WHERE id = :uid"),
            {"uid": str(user_id)},
        )
        await db.execute(
            text("UPDATE auth_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = :uid"),
            {"uid": str(user_id)},
        )
        await record_audit_event(
            db,
            org_id=user.org_id,
            actor=user.user_id,
            action="user.role_changed",
            entity="user",
            entity_id=user_id,
            meta={
                "email": existing_item.email,
                "old_role": old_role,
                "new_role": new_role.value,
                "client_ids": [str(c) for c in new_client_ids],
            },
        )

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="user.updated",
        entity="user",
        entity_id=user_id,
        meta={"role": new_role.value, "client_ids": [str(c) for c in new_client_ids]},
    )
    await db.commit()

    updated = await _fetch_user_item(db, user_id)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to retrieve updated user")
    return updated


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Revoke user access and membership from all orgs and clients, invalidating active sessions."""
    await db.execute(
        text("DELETE FROM org_members WHERE user_id = :uid"),
        {"uid": str(user_id)},
    )
    await db.execute(
        text("DELETE FROM client_members WHERE user_id = :uid"),
        {"uid": str(user_id)},
    )
    await db.execute(
        text("UPDATE auth_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = :uid"),
        {"uid": str(user_id)},
    )
    await db.execute(
        text("UPDATE auth.users SET session_version = session_version + 1, updated_at = now() WHERE id = :uid"),
        {"uid": str(user_id)},
    )
    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="user.deleted",
        entity="user",
        entity_id=user_id,
    )
    await db.commit()
    return {"status": "deleted", "user_id": str(user_id)}


# ─────────────────────────────────────────────────────────────────────────────
# 2. Audit Trail Log
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/audit-logs", response_model=AuditLogResponse)
async def list_audit_logs(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    actor: UUID | None = None,
    action: str | None = None,
    entity: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditLogResponse:
    """Query the enterprise audit trail with optional actor, action, and entity filters."""
    where_clauses: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    if user.org_id:
        where_clauses.append("a.org_id = :org_id")
        params["org_id"] = str(user.org_id)
    if actor:
        where_clauses.append("a.actor = :actor")
        params["actor"] = str(actor)
    if action:
        where_clauses.append("a.action ILIKE :action")
        params["action"] = f"%{action}%"
    if entity:
        where_clauses.append("a.entity ILIKE :entity")
        params["entity"] = f"%{entity}%"

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    count_res = await db.execute(
        text(f"SELECT COUNT(*) FROM audit_log a {where_sql}"),
        params,
    )
    total = int(count_res.scalar() or 0)

    query = text(
        f"""
        SELECT a.id, a.org_id, a.actor, a.action, a.entity, a.entity_id, a.meta, a.at, u.email as actor_email
        FROM audit_log a
        LEFT JOIN auth.users u ON u.id = a.actor
        {where_sql}
        ORDER BY a.at DESC
        LIMIT :limit OFFSET :offset
        """
    )
    rows = (await db.execute(query, params)).all()

    items = [
        AuditLogItem(
            id=r.id,
            org_id=r.org_id,
            actor=r.actor,
            actor_email=r.actor_email,
            action=r.action or "",
            entity=r.entity or "",
            entity_id=r.entity_id,
            meta=r.meta or {},
            at=r.at.isoformat() if r.at else "",
        )
        for r in rows
    ]

    return AuditLogResponse(items=items, total=total)


# ─────────────────────────────────────────────────────────────────────────────
# 3. Agent Runs & Spend Analytics
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/agent-runs", response_model=list[AgentRunItem])
async def list_agent_runs(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    client_id: UUID | None = None,
    agent: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AgentRunItem]:
    """List execution history of AI agent runs with token counts, latency, and status."""
    where_clauses: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    if user.org_id:
        where_clauses.append("c.org_id = :oid")
        params["oid"] = str(user.org_id)
    if client_id:
        await has_client_access(user, client_id, db)
        where_clauses.append("ar.client_id = :cid")
        params["cid"] = str(client_id)
    if agent:
        where_clauses.append("ar.agent = :agent")
        params["agent"] = agent
    if status_filter:
        where_clauses.append("ar.status = :status")
        params["status"] = status_filter

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    query = text(
        f"""
        SELECT ar.id, ar.client_id, ar.agent, ar.model, ar.tokens_in, ar.tokens_out,
               ar.cost_usd, ar.status, ar.started_at, ar.finished_at, ar.trace_url,
               c.name as client_name
        FROM agent_runs ar
        LEFT JOIN clients c ON c.id = ar.client_id
        {where_sql}
        ORDER BY ar.started_at DESC NULLS LAST
        LIMIT :limit OFFSET :offset
        """
    )
    rows = (await db.execute(query, params)).all()
    return [
        AgentRunItem(
            id=r.id,
            client_id=r.client_id,
            client_name=r.client_name,
            agent=r.agent,
            model=r.model,
            tokens_in=r.tokens_in,
            tokens_out=r.tokens_out,
            cost_usd=float(r.cost_usd) if r.cost_usd is not None else None,
            status=str(r.status),
            started_at=r.started_at.isoformat() if r.started_at else None,
            finished_at=r.finished_at.isoformat() if r.finished_at else None,
            trace_url=r.trace_url,
        )
        for r in rows
    ]


@router.get("/spend", response_model=AdminSpendResponse)
async def get_spend_analytics(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminSpendResponse:
    """Aggregated token consumption, spend breakdown by agent, model, and client."""
    now = datetime.now(UTC)
    thirty_days_ago = now - timedelta(days=30)
    org_join = "JOIN clients c ON c.id = ar.client_id" if user.org_id else "LEFT JOIN clients c ON c.id = ar.client_id"
    org_where = "WHERE c.org_id = :oid" if user.org_id else ""
    org_where_and = "WHERE ar.client_id IS NOT NULL AND c.org_id = :oid" if user.org_id else "WHERE ar.client_id IS NOT NULL"
    base_params: dict[str, Any] = {"oid": str(user.org_id)} if user.org_id else {}

    # 1. Overall totals
    totals_query = text(
        f"""
        SELECT
            COALESCE(SUM(ar.cost_usd), 0) as total_spend,
            COALESCE(SUM(CASE WHEN ar.started_at >= :t30 THEN ar.cost_usd ELSE 0 END), 0) as spend_30d,
            COALESCE(SUM(ar.tokens_in), 0) as tokens_in,
            COALESCE(SUM(ar.tokens_out), 0) as tokens_out,
            COUNT(*) as total_runs
        FROM agent_runs ar
        {org_join}
        {org_where}
        """
    )
    tot_row = (await db.execute(totals_query, {"t30": thirty_days_ago, **base_params})).first()
    total_spend = float(tot_row.total_spend) if tot_row else 0.0
    spend_30d = float(tot_row.spend_30d) if tot_row else 0.0
    tokens_in = int(tot_row.tokens_in) if tot_row else 0
    tokens_out = int(tot_row.tokens_out) if tot_row else 0
    total_runs = int(tot_row.total_runs) if tot_row else 0

    # 2. By agent
    agent_query = text(
        f"""
        SELECT
            ar.agent,
            COUNT(*) as runs,
            COALESCE(SUM(ar.cost_usd), 0) as spend,
            COALESCE(SUM(COALESCE(ar.tokens_in, 0) + COALESCE(ar.tokens_out, 0)), 0) as tokens
        FROM agent_runs ar
        {org_join}
        {org_where}
        GROUP BY ar.agent
        ORDER BY spend DESC
        """
    )
    by_agent = [
        SpendAgentBreakdown(
            agent=r.agent,
            runs=int(r.runs),
            spend_usd=round(float(r.spend), 4),
            tokens=int(r.tokens),
        )
        for r in (await db.execute(agent_query, base_params)).all()
    ]

    # 3. By model
    model_query = text(
        f"""
        SELECT
            COALESCE(ar.model, 'unknown') as model,
            COUNT(*) as runs,
            COALESCE(SUM(ar.cost_usd), 0) as spend
        FROM agent_runs ar
        {org_join}
        {org_where}
        GROUP BY ar.model
        ORDER BY spend DESC
        """
    )
    by_model = [
        SpendModelBreakdown(
            model=r.model,
            runs=int(r.runs),
            spend_usd=round(float(r.spend), 4),
        )
        for r in (await db.execute(model_query, base_params)).all()
    ]

    # 4. By client
    client_query = text(
        f"""
        SELECT
            ar.client_id,
            COALESCE(c.name, 'Unknown Client') as client_name,
            COUNT(*) as runs,
            COALESCE(SUM(ar.cost_usd), 0) as spend
        FROM agent_runs ar
        {org_join}
        {org_where_and}
        GROUP BY ar.client_id, c.name
        ORDER BY spend DESC
        """
    )
    by_client = [
        SpendClientBreakdown(
            client_id=r.client_id,
            client_name=r.client_name,
            runs=int(r.runs),
            spend_usd=round(float(r.spend), 4),
        )
        for r in (await db.execute(client_query, base_params)).all()
    ]

    return AdminSpendResponse(
        total_spend_usd=round(total_spend, 4),
        spend_30d_usd=round(spend_30d, 4),
        total_tokens_in=tokens_in,
        total_tokens_out=tokens_out,
        total_runs=total_runs,
        by_agent=by_agent,
        by_model=by_model,
        by_client=by_client,
    )


async def _get_redis_queue_depth() -> int | None:
    client = aioredis.from_url(  # type: ignore[no-untyped-call]
        settings.redis_url,
        socket_connect_timeout=1.5,
        socket_timeout=1.5,
    )
    try:
        depth = await asyncio.wait_for(client.zcard("arq:queue"), timeout=1.5)
        return int(depth or 0)
    except Exception:
        return None
    finally:
        await client.aclose()


@router.get("/metrics")
async def get_observability_metrics(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: str = Query(default="json", pattern="^(json|prometheus)$"),
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> Any:
    """Operational metrics: queue depth, job failures, collection success rate, daily website spend, and alert status."""
    org_filter = "AND c.org_id = :oid" if user.org_id else ""
    params: dict[str, Any] = {"days": days}
    if user.org_id:
        params["oid"] = str(user.org_id)

    queue_depth_redis = await _get_redis_queue_depth()

    ans_stats = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) FILTER (WHERE a.status = 'queued') AS queued_answers,
                    COUNT(*) FILTER (WHERE a.status = 'running') AS running_answers,
                    COUNT(*) FILTER (WHERE a.status = 'succeeded' AND a.collected_at >= now() - interval '24 hours') AS succeeded_24h,
                    COUNT(*) FILTER (WHERE a.status = 'failed' AND a.collected_at >= now() - interval '24 hours') AS failed_24h,
                    COUNT(*) FILTER (WHERE a.status = 'succeeded' AND a.collected_at >= now() - interval '7 days') AS succeeded_7d,
                    COUNT(*) FILTER (WHERE a.status = 'failed' AND a.collected_at >= now() - interval '7 days') AS failed_7d
                FROM answers a
                JOIN clients c ON c.id = a.client_id
                WHERE 1=1 {org_filter}
                """
            ),
            params,
        )
    ).first()

    queued_answers = int(ans_stats.queued_answers or 0) if ans_stats else 0
    running_answers = int(ans_stats.running_answers or 0) if ans_stats else 0
    succ_24h = int(ans_stats.succeeded_24h or 0) if ans_stats else 0
    fail_24h = int(ans_stats.failed_24h or 0) if ans_stats else 0
    succ_7d = int(ans_stats.succeeded_7d or 0) if ans_stats else 0
    fail_7d = int(ans_stats.failed_7d or 0) if ans_stats else 0

    tot_24h = succ_24h + fail_24h
    tot_7d = succ_7d + fail_7d
    success_rate_24h = round(succ_24h / tot_24h, 4) if tot_24h else None
    success_rate_7d = round(succ_7d / tot_7d, 4) if tot_7d else None
    failure_rate_24h = round(fail_24h / tot_24h, 4) if tot_24h else 0.0

    failed_batches_7d = int(
        (
            await db.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM collection_batches cb
                    JOIN clients c ON c.id = cb.client_id
                    WHERE cb.status = 'failed'
                      AND cb.scheduled_for >= current_date - 6
                      {org_filter}
                    """
                ),
                params,
            )
        ).scalar()
        or 0
    )

    # Integration auth failures
    integration_failures = int(
        (
            await db.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM integrations i
                    JOIN clients c ON c.id = i.client_id
                    WHERE (i.status = 'error' OR i.auth_status IN ('error', 'reconnect_required', 'permission_denied', 'api_not_enabled'))
                      {org_filter}
                    """
                ),
                params,
            )
        ).scalar()
        or 0
    )

    # Daily LLM + live collection spend per website
    prices = settings.engine_price_per_call_usd
    agent_daily = (
        await db.execute(
            text(
                f"""
                SELECT DATE(ar.started_at AT TIME ZONE 'UTC') AS day,
                       c.id AS client_id,
                       c.name AS client_name,
                       COALESCE(SUM(ar.cost_usd), 0) AS agent_spend
                FROM agent_runs ar
                JOIN clients c ON c.id = ar.client_id
                WHERE ar.started_at >= current_date - (:days - 1)
                  {org_filter}
                GROUP BY 1, 2, 3
                """
            ),
            params,
        )
    ).all()

    col_daily = (
        await db.execute(
            text(
                f"""
                SELECT COALESCE(a.run_day, DATE(a.collected_at AT TIME ZONE 'UTC')) AS day,
                       c.id AS client_id,
                       c.name AS client_name,
                       a.engine::text AS engine,
                       COUNT(*) AS runs
                FROM answers a
                JOIN clients c ON c.id = a.client_id
                WHERE a.status = 'succeeded'
                  AND a.mode = 'api'
                  AND COALESCE(a.raw_json->>'mock', 'false') <> 'true'
                  AND COALESCE(a.run_day, DATE(a.collected_at AT TIME ZONE 'UTC')) >= current_date - (:days - 1)
                  {org_filter}
                GROUP BY 1, 2, 3, 4
                """
            ),
            params,
        )
    ).all()

    daily_map: dict[tuple[str, str], dict[str, Any]] = {}
    for r in agent_daily:
        d_str = r.day.isoformat()
        cid_str = str(r.client_id)
        entry = daily_map.setdefault(
            (d_str, cid_str),
            {"day": d_str, "client_id": cid_str, "client_name": r.client_name, "agent_spend_usd": 0.0, "collection_spend_usd": 0.0},
        )
        entry["agent_spend_usd"] = round(float(r.agent_spend or 0.0), 4)

    for r in col_daily:
        d_str = r.day.isoformat()
        cid_str = str(r.client_id)
        entry = daily_map.setdefault(
            (d_str, cid_str),
            {"day": d_str, "client_id": cid_str, "client_name": r.client_name, "agent_spend_usd": 0.0, "collection_spend_usd": 0.0},
        )
        est = int(r.runs or 0) * float(prices.get(str(r.engine), 0.005))
        entry["collection_spend_usd"] = round(entry["collection_spend_usd"] + est, 4)

    spend_per_website_per_day = []
    for entry in sorted(daily_map.values(), key=lambda x: (x["day"], x["client_name"]), reverse=True):
        entry["total_spend_usd"] = round(entry["agent_spend_usd"] + entry["collection_spend_usd"], 4)
        spend_per_website_per_day.append(entry)

    # Monthly cap status (check org clients against caps)
    client_rows = (
        await db.execute(
            text(f"SELECT c.id, c.name, c.settings FROM clients c WHERE c.is_demo = false {org_filter}"),
            params,
        )
    ).all()
    global_monthly_spend = 0.0
    near_cap_clients: list[dict[str, Any]] = []
    alert_pct = float(settings.cost_alert_threshold_pct)
    for cr in client_rows:
        st = await evaluate_cost_circuit_breaker(db, cr.id)
        global_monthly_spend = st.global_monthly_spend_usd
        ratio = (st.client_monthly_spend_usd / st.client_monthly_cap_usd) if st.client_monthly_cap_usd > 0 else 0.0
        if ratio >= alert_pct:
            near_cap_clients.append(
                {
                    "client_id": str(cr.id),
                    "client_name": cr.name,
                    "spend_usd": round(st.client_monthly_spend_usd, 4),
                    "cap_usd": round(st.client_monthly_cap_usd, 4),
                    "ratio": round(ratio, 4),
                }
            )
    if not client_rows:
        global_monthly_spend = float(
            (
                await db.execute(
                    text("SELECT COALESCE(SUM(cost_usd), 0) FROM agent_runs WHERE started_at >= date_trunc('month', now())")
                )
            ).scalar()
            or 0.0
        )

    global_cap = float(settings.global_monthly_cost_cap_usd)
    global_ratio = round(global_monthly_spend / global_cap, 4) if global_cap > 0 else 0.0

    alerts = {
        "collection_failure_rate": {
            "triggered": bool(tot_24h >= 5 and failure_rate_24h > 0.20),
            "value": failure_rate_24h,
            "threshold": 0.20,
        },
        "dead_letter_queue": {
            "triggered": bool(fail_24h > 0 or failed_batches_7d > 0),
            "failed_runs_24h": fail_24h,
            "failed_batches_7d": failed_batches_7d,
            "threshold": 0,
        },
        "spend_near_cap": {
            "triggered": bool(near_cap_clients or global_ratio >= alert_pct),
            "global_ratio": global_ratio,
            "clients_near_cap": near_cap_clients,
            "threshold": alert_pct,
        },
        "integration_auth_failures": {
            "triggered": bool(integration_failures > 0),
            "count": integration_failures,
            "threshold": 0,
        },
        "queue_depth_high": {
            "triggered": bool((queue_depth_redis or queued_answers) > 1000),
            "queue_depth": queue_depth_redis if queue_depth_redis is not None else queued_answers,
            "threshold": 1000,
        },
    }

    if format == "prometheus":
        lines = [
            "# HELP footnote_queue_depth Current Redis Arq queued job count",
            "# TYPE footnote_queue_depth gauge",
            f"footnote_queue_depth {queue_depth_redis if queue_depth_redis is not None else queued_answers}",
            "# HELP footnote_answers_queued Queued answers in DB",
            "# TYPE footnote_answers_queued gauge",
            f"footnote_answers_queued {queued_answers}",
            "# HELP footnote_answers_failed_24h Failed collection runs in last 24h",
            "# TYPE footnote_answers_failed_24h gauge",
            f"footnote_answers_failed_24h {fail_24h}",
            "# HELP footnote_collection_success_rate_24h Collection success ratio in last 24h",
            "# TYPE footnote_collection_success_rate_24h gauge",
            f"footnote_collection_success_rate_24h {success_rate_24h if success_rate_24h is not None else 1.0}",
            "# HELP footnote_global_monthly_spend_usd Global monthly estimated LLM + collection spend",
            "# TYPE footnote_global_monthly_spend_usd gauge",
            f"footnote_global_monthly_spend_usd {round(global_monthly_spend, 4)}",
            "# HELP footnote_integration_auth_failures Integrations currently reporting auth/sync errors",
            "# TYPE footnote_integration_auth_failures gauge",
            f"footnote_integration_auth_failures {integration_failures}",
        ]
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    return {
        "queue_depth": {
            "redis_arq_queue": queue_depth_redis,
            "db_queued_answers": queued_answers,
            "db_running_answers": running_answers,
        },
        "job_failures": {
            "failed_answers_24h": fail_24h,
            "failed_answers_7d": fail_7d,
            "failed_batches_7d": failed_batches_7d,
        },
        "collection_success_rate": {
            "rate_24h": success_rate_24h,
            "rate_7d": success_rate_7d,
            "succeeded_24h": succ_24h,
            "succeeded_7d": succ_7d,
        },
        "llm_spend_per_website_per_day": spend_per_website_per_day,
        "monthly_cost_status": {
            "global_monthly_spend_usd": round(global_monthly_spend, 4),
            "global_monthly_cap_usd": global_cap,
            "global_ratio": global_ratio,
            "default_website_cap_usd": DEFAULT_WEBSITE_MONTHLY_CAP_USD,
        },
        "integration_auth_failures": integration_failures,
        "alerts": alerts,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 4. Billing Limits & Safety Controls
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_BILLING_LIMITS: dict[str, Any] = {
    "max_prompts": 1000,
    "max_monthly_spend_usd": 500.0,
    "max_runs_per_day": 50,
}


def _normalize_billing_limits(settings_dict: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
    raw_limits = (settings_dict or {}).get("billing_limits")
    configured = isinstance(raw_limits, dict) and any(
        raw_limits.get(k) is not None for k in ("max_prompts", "max_monthly_spend_usd", "max_runs_per_day")
    )
    merged = {
        "max_prompts": int(raw_limits["max_prompts"])
        if isinstance(raw_limits, dict) and raw_limits.get("max_prompts") is not None
        else DEFAULT_BILLING_LIMITS["max_prompts"],
        "max_monthly_spend_usd": float(raw_limits["max_monthly_spend_usd"])
        if isinstance(raw_limits, dict) and raw_limits.get("max_monthly_spend_usd") is not None
        else DEFAULT_BILLING_LIMITS["max_monthly_spend_usd"],
        "max_runs_per_day": int(raw_limits["max_runs_per_day"])
        if isinstance(raw_limits, dict) and raw_limits.get("max_runs_per_day") is not None
        else DEFAULT_BILLING_LIMITS["max_runs_per_day"],
    }
    return merged, configured


@router.get("/billing-limits")
async def list_billing_limits(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, Any]]:
    """List saved safety & billing limits for all accessible clients in the org."""
    res = await db.execute(
        text(
            """
            SELECT c.id, c.name, c.primary_domain, c.settings,
                   (SELECT COUNT(*) FROM prompts p WHERE p.client_id = c.id AND p.is_active = true) AS active_prompts
            FROM clients c
            WHERE c.org_id = CAST(:oid AS uuid)
            ORDER BY c.created_at ASC
            """
        ),
        {"oid": str(user.org_id)},
    )
    items: list[dict[str, Any]] = []
    for row in res.mappings().all():
        limits, configured = _normalize_billing_limits(row["settings"] if isinstance(row["settings"], dict) else {})
        items.append(
            {
                "client_id": str(row["id"]),
                "client_name": row["name"],
                "primary_domain": row["primary_domain"],
                "active_prompts": int(row["active_prompts"] or 0),
                "configured": configured,
                "billing_limits": limits,
            }
        )
    return items


@router.get("/clients/{client_id}/billing-limits")
async def get_client_billing_limits(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Retrieve saved billing limits for a single client."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    res = await db.execute(
        text("SELECT id, name, settings FROM clients WHERE id = :cid"),
        {"cid": str(client_id)},
    )
    row = res.first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    limits, configured = _normalize_billing_limits(row.settings if isinstance(row.settings, dict) else {})
    return {
        "client_id": str(row.id),
        "client_name": row.name,
        "configured": configured,
        "billing_limits": limits,
    }


@router.patch("/clients/{client_id}/billing-limits")
async def update_billing_limits(
    client_id: UUID,
    req: BillingLimitsUpdateRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = Query(default=False),
) -> Any:
    """Configure safety caps: max prompt count, monthly spend limit ($USD), and runs/day."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    c_res = await db.execute(
        text("SELECT id, name, settings FROM clients WHERE id = :cid"),
        {"cid": str(client_id)},
    )
    c_row = c_res.first()
    if not c_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    settings_dict = dict(c_row.settings or {})
    before_limits, _ = _normalize_billing_limits(settings_dict)
    limits = dict(before_limits)

    if req.max_prompts is not None:
        limits["max_prompts"] = req.max_prompts
    if req.max_monthly_spend_usd is not None:
        limits["max_monthly_spend_usd"] = req.max_monthly_spend_usd
    if req.max_runs_per_day is not None:
        limits["max_runs_per_day"] = req.max_runs_per_day

    if dry_run:
        return ActionPreviewPayload(
            action_key="admin.update_billing_limits",
            title=f"Update safety caps for {c_row.name}",
            kind="DO",
            summary="Saves updated prompt, monthly LLM spend, and daily run limits to the client configuration.",
            what_will_happen=[
                f"Monthly spend cap: ${before_limits['max_monthly_spend_usd']:.2f} -> ${limits['max_monthly_spend_usd']:.2f}",
                f"Active prompt cap: {before_limits['max_prompts']} -> {limits['max_prompts']} prompts",
                f"Daily run cap: {before_limits['max_runs_per_day']} -> {limits['max_runs_per_day']} runs/day",
                "Write a billing_limits.updated event to the audit log",
            ],
            what_will_not_change=[
                "Will NOT charge any card or modify external billing",
                "Will NOT pause or delete existing prompts automatically",
            ],
            counts={
                "max_monthly_spend_usd": limits["max_monthly_spend_usd"],
                "max_prompts": limits["max_prompts"],
                "max_runs_per_day": limits["max_runs_per_day"],
            },
            estimated_api_calls=0,
            estimated_cost_usd=0.0,
            estimated_seconds=1,
            publishes_externally=False,
            reversible=True,
            reversibility_note="Can be updated or reverted to prior caps immediately.",
        )

    settings_dict["billing_limits"] = limits

    await db.execute(
        text("UPDATE clients SET settings = CAST(:settings AS jsonb) WHERE id = :cid"),
        {"cid": str(client_id), "settings": json.dumps(settings_dict)},
    )
    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="billing_limits.updated",
        entity="client",
        entity_id=client_id,
        meta={
            "client_id": str(client_id),
            "before_limits": before_limits,
            "after_limits": limits,
        },
    )
    await db.commit()

    return {
        "client_id": str(client_id),
        "before_limits": before_limits,
        "billing_limits": limits,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 5. Engine Status & System Operations
# ─────────────────────────────────────────────────────────────────────────────

def _mask_key(key: str) -> str:
    if not key:
        return "Not configured"
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}...{key[-4:]}"


@router.get("/engine-status", response_model=list[EngineStatusItem])
async def get_engine_status(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
) -> list[EngineStatusItem]:
    """Provider API key availability and active models across AI engines."""
    return [
        EngineStatusItem(
            engine="chatgpt",
            configured=bool(settings.openai_api_key),
            model="gpt-4o",
            key_preview=_mask_key(settings.openai_api_key),
        ),
        EngineStatusItem(
            engine="gemini",
            configured=bool(settings.gemini_api_key),
            model="gemini-1.5-pro",
            key_preview=_mask_key(settings.gemini_api_key),
        ),
        EngineStatusItem(
            engine="perplexity",
            configured=bool(settings.perplexity_api_key),
            model="sonar-pro",
            key_preview=_mask_key(settings.perplexity_api_key),
        ),
        EngineStatusItem(
            engine="claude",
            configured=bool(settings.anthropic_api_key),
            model="claude-3-5-sonnet",
            key_preview=_mask_key(settings.anthropic_api_key),
        ),
        EngineStatusItem(
            engine="grok",
            configured=bool(getattr(settings, "xai_api_key", "")),
            model="grok-2",
            key_preview=_mask_key(getattr(settings, "xai_api_key", "")),
        ),
    ]


@router.post("/reparse")
async def trigger_reparse(
    req: ReparseRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Trigger re-parsing of raw answer responses into citations and mentions."""
    if req.client_id:
        await has_client_access(user, req.client_id, db)
    if dry_run:
        preview = await preview_reparse(db, org_id=user.org_id, client_id=req.client_id, engine=req.engine)
        return JSONResponse(status_code=200, content=preview.model_dump())

    where_clauses: list[str] = []
    params: dict[str, Any] = {}

    if user.org_id:
        where_clauses.append("c.org_id = :oid")
        params["oid"] = str(user.org_id)
    if req.client_id:
        where_clauses.append("a.client_id = :cid")
        params["cid"] = str(req.client_id)
    if req.engine:
        where_clauses.append("a.engine = :engine")
        params["engine"] = req.engine

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    count_query = text(
        f"""
        SELECT COUNT(a.id)
        FROM answers a
        JOIN clients c ON c.id = a.client_id
        {where_sql}
        """
    )
    total_answers = int((await db.execute(count_query, params)).scalar() or 0)

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="engine.reparse_triggered",
        entity="engine",
        meta={"client_id": str(req.client_id) if req.client_id else None, "engine": req.engine, "count": total_answers},
    )
    await db.commit()

    return {
        "status": "queued",
        "count": total_answers,
        "engine": req.engine or "all",
        "client_id": str(req.client_id) if req.client_id else None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Model Release Detection & Re-baselining
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/model-releases", response_model=list[ModelReleaseEventItem])
async def list_model_releases(
    user: Annotated[AuthUser, Depends(require_roles(*INTERNAL_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
    engine: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict[str, Any]]:
    """List detected engine model release events."""
    return await get_model_release_events(db, limit=limit, engine=engine)


@router.get("/model-releases/summary", response_model=ModelDriftSummaryResponse)
async def get_model_releases_summary(
    user: Annotated[AuthUser, Depends(require_roles(*INTERNAL_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
    client_id: UUID | None = None,
) -> dict[str, Any]:
    """Retrieve model drift summary, unbaselined prompt count, and latest release info."""
    return await get_model_drift_summary(db, client_id=client_id)


@router.post("/model-releases/check", response_model=ModelReleaseCheckResponse)
async def check_model_releases(
    req: ModelReleaseCheckRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Scan provider catalogs and answer logs for newly detected models."""
    new_events = await detect_model_releases(db, custom_candidates=req.custom_candidates)
    all_events = await get_model_release_events(db, limit=100)

    if new_events:
        await record_audit_event(
            db,
            org_id=user.org_id,
            actor=user.user_id,
            action="model.releases_detected",
            entity="model_release_events",
            meta={"count": len(new_events), "new_models": [e["model_label"] for e in new_events]},
        )
    await db.commit()

    return {
        "newly_detected": new_events,
        "total_events": len(all_events),
    }


@router.post("/model-releases/rebaseline", response_model=RebaselineResponse)
async def trigger_rebaseline(
    req: RebaselineRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Trigger re-baselining of prompts for a newly drifted or upgraded model."""
    if req.client_id:
        await has_client_access(user, req.client_id, db)
    if dry_run:
        preview = await preview_rebaseline(db, engine=req.engine, client_id=req.client_id)
        return JSONResponse(status_code=200, content=preview.model_dump())
    updated = await rebaseline_prompts(
        db,
        engine=req.engine,
        client_id=req.client_id,
        prompt_ids=req.prompt_ids,
        org_id=user.org_id,
    )

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="prompts.rebaselined",
        entity="prompts",
        meta={
            "engine": req.engine,
            "client_id": str(req.client_id) if req.client_id else None,
            "updated_count": updated,
        },
    )
    await db.commit()

    return {
        "status": "success",
        "updated_prompts": updated,
        "engine": req.engine,
        "client_id": req.client_id,
    }


@router.post("/model-releases/{release_id}/rebaseline", response_model=RebaselineResponse)
async def rebaseline_for_release(
    release_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Trigger re-baselining specifically for the engine associated with a detected release event."""
    if dry_run:
        try:
            preview = await preview_rebaseline(db, release_id=release_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return JSONResponse(status_code=200, content=preview.model_dump())
    event_row = (
        await db.execute(
            text("SELECT id, CAST(engine AS text) as engine, model_label FROM model_release_events WHERE id = CAST(:id AS uuid)"),
            {"id": str(release_id)},
        )
    ).mappings().first()

    if not event_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model release event not found")

    engine = event_row["engine"]
    updated = await rebaseline_prompts(db, engine=engine, org_id=user.org_id)

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="prompts.rebaselined_for_release",
        entity="model_release_events",
        entity_id=release_id,
        meta={
            "engine": engine,
            "model_label": event_row["model_label"],
            "updated_count": updated,
        },
    )
    await db.commit()

    return {
        "status": "success",
        "updated_prompts": updated,
        "engine": engine,
        "client_id": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Background Worker Daemon & System Retention
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/daemon/status", response_model=DaemonStatusResponse)
async def get_daemon_telemetry(
    user: Annotated[AuthUser, Depends(require_roles(*INTERNAL_ROLES))],
) -> dict[str, Any]:
    """Retrieve background daemon uptime, task counts, and last execution times."""
    return get_daemon_status()


@router.post("/daemon/trigger", response_model=DaemonTriggerResponse)
async def trigger_daemon_cycle(
    req: DaemonTriggerRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Manually trigger background daemon scheduled cycle."""
    if dry_run:
        preview = await preview_daemon_trigger(db, tasks=req.tasks)
        return JSONResponse(status_code=200, content=preview.model_dump())
    res = await execute_daemon_cycle(db, tasks=req.tasks)
    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="daemon.cycle_triggered",
        entity="daemon",
        meta={"tasks": req.tasks or "all", "results": res.get("tasks")},
    )
    await db.commit()
    return res


@router.get("/maintenance/tables")
async def get_maintenance_table_counts(
    user: Annotated[AuthUser, Depends(require_roles(*INTERNAL_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, int]:
    """Retrieve row counts for database hygiene and observability."""
    return await get_table_counts(db)


@router.post("/maintenance/prune", response_model=MaintenancePruneResponse)
async def prune_maintenance_data(
    req: MaintenancePruneRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Prune expired error logs, failed runs, and stale historical answers."""
    if req.client_id:
        await has_client_access(user, req.client_id, db)
    if dry_run:
        preview = await preview_maintenance_prune(
            db,
            failed_answers_days=req.failed_answers_days,
            historical_answers_days=req.historical_answers_days,
            agent_runs_days=req.agent_runs_days,
            audit_logs_days=req.audit_logs_days,
            client_id=req.client_id,
        )
        return JSONResponse(status_code=200, content=preview.model_dump())
    result = await prune_database_records(
        db,
        failed_answers_days=req.failed_answers_days,
        historical_answers_days=req.historical_answers_days,
        agent_runs_days=req.agent_runs_days,
        audit_logs_days=req.audit_logs_days,
        client_id=req.client_id,
        org_id=user.org_id,
    )

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="maintenance.pruned",
        entity="database",
        meta={
            "total_pruned": result.get("total_pruned", 0),
            "client_id": str(req.client_id) if req.client_id else None,
        },
    )
    await db.commit()
    return result


@router.post("/maintenance/reencrypt")
async def reencrypt_secrets_endpoint(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Rotate/re-encrypt stored credential blobs onto the current active ENCRYPTION_KEY."""
    result = await reencrypt_all_secrets(db, dry_run=dry_run)
    if not dry_run:
        await record_audit_event(
            db,
            org_id=user.org_id,
            actor=user.user_id,
            action="maintenance.reencrypted",
            entity="secrets",
            meta=result,
        )
        await db.commit()
    return result
