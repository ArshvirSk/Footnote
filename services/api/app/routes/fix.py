"""Unified Fix queue, honest remediation actions, and single-issue verification routes (Milestone 2)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from services.api.app.auth import AuthUser, MemberRole, get_current_user, has_client_access, require_roles
from services.api.app.db import get_db
from services.api.app.fix_queue import (
    apply_platform_fix,
    generate_dev_fix,
    list_unified_issues,
    mark_issue_status,
    preview_issue_action,
    verify_single_issue,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/clients/{client_id}/fix", tags=["fix"])

OPS_FIX_ROLES = (MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST)


class MarkIssueRequest(BaseModel):
    status: str
    reason: str | None = None
    manual_override: bool = False


@router.get("/issues")
async def get_unified_issues(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Return impact-sorted unified issues across audits, gaps, failed runs, decay, and integrations."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await list_unified_issues(db, client_id)


@router.post("/issues/{issue_key}/apply")
async def apply_issue_fix(
    client_id: UUID,
    issue_key: str,
    background: BackgroundTasks,
    user: Annotated[AuthUser, Depends(require_roles(*OPS_FIX_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Execute a genuine platform/agency DO remediation (with dry_run preview)."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if dry_run:
        preview = await preview_issue_action(db, client_id, issue_key, "apply")
        return JSONResponse(status_code=200, content=preview.model_dump())
    return await apply_platform_fix(db, client_id, issue_key, user_id=user.user_id, background=background)


@router.post("/issues/{issue_key}/draft")
async def draft_issue_fix(
    client_id: UUID,
    issue_key: str,
    user: Annotated[AuthUser, Depends(require_roles(*OPS_FIX_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Generate a tailored DRAFT snippet & dev brief for client developer remediation."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if dry_run:
        preview = await preview_issue_action(db, client_id, issue_key, "draft")
        return JSONResponse(status_code=200, content=preview.model_dump())
    return await generate_dev_fix(db, client_id, issue_key, user_id=user.user_id)


@router.post("/issues/{issue_key}/verify")
async def verify_issue_fix(
    client_id: UUID,
    issue_key: str,
    user: Annotated[AuthUser, Depends(require_roles(*OPS_FIX_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> Any:
    """Re-check ONLY this issue (single audit rule or prompt answers) and return Verified/Still present/Regressed."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if dry_run:
        preview = await preview_issue_action(db, client_id, issue_key, "verify")
        return JSONResponse(status_code=200, content=preview.model_dump())
    return await verify_single_issue(db, client_id, issue_key, user_id=user.user_id)


@router.post("/issues/{issue_key}/mark")
async def mark_issue(
    client_id: UUID,
    issue_key: str,
    body: MarkIssueRequest,
    user: Annotated[AuthUser, Depends(require_roles(*OPS_FIX_ROLES))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Explicit MARK status transition requiring a recorded reason on ignore/dismiss/manual-won."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return await mark_issue_status(
        db,
        client_id,
        issue_key,
        new_status=body.status,
        reason=body.reason,
        manual_override=body.manual_override,
        user_id=user.user_id,
    )
