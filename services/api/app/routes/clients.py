"""Client management routes — ops only."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from services.api.app.audit_trail import record_audit_event
from services.api.app.auth import (
    AuthUser,
    MemberRole,
    get_current_user,
    has_client_access,
    require_roles,
)
from services.api.app.data_privacy import (
    delete_client_completely,
    export_client_data,
    export_client_data_csv,
    preview_client_deletion,
)
from services.api.app.db import get_db
from services.api.app.logging import get_logger
from services.api.app.schemas import (
    ChecklistItemResponse,
    ClientCreateRequest,
    ClientLocaleUpdateRequest,
    ClientResponse,
    ClientSummaryResponse,
)
from services.api.app.website_status import (
    SETUP_TOTAL,
    checklist,
    derive_status,
    facts_from_row,
    fetch_client_rows,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

router = APIRouter(prefix="/clients", tags=["clients"])


@router.get("", response_model=list[ClientSummaryResponse])
async def list_clients(
    user: Annotated[
        AuthUser,
        Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST, MemberRole.EDITOR)),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
    include_demo: bool = False,
) -> list[ClientSummaryResponse]:
    """List the org's websites with derived status and setup facts.

    Demo/seeded websites are hidden unless ``include_demo=true`` (they are
    labelled with a "Demo data" badge client-side).
    """
    if not user.org_id:
        return []

    summaries: list[ClientSummaryResponse] = []
    for row in await fetch_client_rows(db, str(user.org_id), include_demo=include_demo):
        facts = facts_from_row(row)
        derived = derive_status(facts, row.status)
        summaries.append(
            ClientSummaryResponse(
                id=row.id,
                org_id=row.org_id,
                name=row.name,
                primary_domain=row.primary_domain,
                industry=row.industry,
                country=row.country or "US",
                language=getattr(row, "language", None) or "en",
                city=getattr(row, "city", None),
                currency=getattr(row, "currency", None) or "USD",
                status=row.status,
                settings=row.settings if row.settings else {},
                onboarded_at=row.onboarded_at,
                created_at=row.created_at,
                is_demo=bool(row.is_demo),
                derived_status=derived,
                setup_progress=facts.setup_progress,
                setup_total=SETUP_TOTAL,
                checklist=[
                    ChecklistItemResponse(**item) for item in checklist(facts, str(row.id))
                ],
                last_collection_at=facts.last_collection_at,
                visibility_pct=facts.visibility_pct,
                open_issues=facts.open_issues,
                pending_approvals=facts.pending_approvals,
                active_prompts=facts.active_prompts,
            )
        )
    return summaries


@router.get("/{client_id}", response_model=ClientResponse)
async def get_client(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Get a single client by ID. Checks access."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    result = await db.execute(
        text(
            "SELECT id, org_id, name, primary_domain, industry, country, "
            "COALESCE(language, 'en') AS language, city, COALESCE(currency, 'USD') AS currency, "
            "status, settings, onboarded_at, created_at, is_demo "
            "FROM clients WHERE id = :cid"
        ),
        {"cid": str(client_id)},
    )
    row = result.first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    return ClientResponse(
        id=row.id,
        org_id=row.org_id,
        name=row.name,
        primary_domain=row.primary_domain,
        industry=row.industry,
        country=row.country or "US",
        language=row.language or "en",
        city=row.city,
        currency=row.currency or "USD",
        status=row.status,
        settings=row.settings if row.settings else {},
        onboarded_at=row.onboarded_at,
        created_at=row.created_at,
        is_demo=bool(row.is_demo),
    )


@router.patch("/{client_id}", response_model=ClientResponse)
async def update_client_locale(
    client_id: UUID,
    body: ClientLocaleUpdateRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Update per-website country, language, city/region, currency, or industry."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    result = await db.execute(
        text(
            """
            UPDATE clients SET
                country = COALESCE(:country, country),
                language = COALESCE(:language, language),
                city = CASE WHEN :city_set THEN :city ELSE city END,
                currency = COALESCE(:currency, currency),
                industry = COALESCE(:industry, industry)
            WHERE id = :cid
            RETURNING id, org_id, name, primary_domain, industry, country,
                      COALESCE(language, 'en') AS language, city, COALESCE(currency, 'USD') AS currency,
                      status, settings, onboarded_at, created_at, is_demo
            """
        ),
        {
            "cid": str(client_id),
            "country": body.country.strip().upper() if body.country else None,
            "language": body.language.strip().lower() if body.language else None,
            "city_set": body.city is not None,
            "city": (body.city or "").strip() or None,
            "currency": body.currency.strip().upper() if body.currency else None,
            "industry": body.industry.strip() if body.industry else None,
        },
    )
    await db.commit()
    row = result.first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    return ClientResponse(
        id=row.id,
        org_id=row.org_id,
        name=row.name,
        primary_domain=row.primary_domain,
        industry=row.industry,
        country=row.country or "US",
        language=row.language or "en",
        city=row.city,
        currency=row.currency or "USD",
        status=row.status,
        settings=row.settings if row.settings else {},
        onboarded_at=row.onboarded_at,
        created_at=row.created_at,
        is_demo=bool(row.is_demo),
    )


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
async def create_client(
    body: ClientCreateRequest,
    user: Annotated[
        AuthUser,
        Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN)),
    ],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Create a new client in the user's organization."""
    if not user.org_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is not part of an organization",
        )

    result = await db.execute(
        text(
            "INSERT INTO clients (org_id, name, primary_domain, industry, country, language, city, currency) "
            "VALUES (:oid, :name, :domain, :industry, :country, :language, :city, :currency) "
            "RETURNING id, org_id, name, primary_domain, industry, country, language, city, currency, "
            "status, settings, onboarded_at, created_at"
        ),
        {
            "oid": str(user.org_id),
            "name": body.name,
            "domain": body.primary_domain,
            "industry": body.industry,
            "country": (body.country or "US").strip().upper(),
            "language": (body.language or "en").strip().lower(),
            "city": (body.city or "").strip() or None,
            "currency": (body.currency or "USD").strip().upper(),
        },
    )
    await db.commit()
    row = result.first()
    if not row:
        raise HTTPException(status_code=500, detail="Failed to create client")

    logger.info("client_created", client_id=str(row.id), client_name=body.name, org_id=str(user.org_id))

    return ClientResponse(
        id=row.id,
        org_id=row.org_id,
        name=row.name,
        primary_domain=row.primary_domain,
        industry=row.industry,
        country=row.country or "US",
        language=row.language or "en",
        city=row.city,
        currency=row.currency or "USD",
        status=row.status,
        settings=row.settings if row.settings else {},
        onboarded_at=row.onboarded_at,
        created_at=row.created_at,
        is_demo=False,
    )


@router.get("/{client_id}/export")
async def export_client(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: str = Query(default="json", pattern="^(json|csv)$"),
) -> Response:
    """Export all non-secret website data (answers, prompts, content, analytics, reports) as JSON or CSV."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    try:
        payload = await export_client_data(db, client_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="client.data_exported",
        entity="client",
        entity_id=client_id,
        meta={"client_id": str(client_id), "format": format, "counts": payload["counts"]},
    )
    await db.commit()

    if format == "csv":
        csv_body = export_client_data_csv(payload)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="footnote-export-{client_id}.csv"'},
        )

    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="footnote-export-{client_id}.json"'},
    )


@router.delete("/{client_id}")
async def delete_client(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = Query(default=False),
) -> Any:
    """Permanently delete a website and all associated DB rows, raw answers, screenshots, reports, and Feeds files."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    if dry_run:
        try:
            preview = await preview_client_deletion(db, client_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return JSONResponse(status_code=200, content=preview.model_dump())

    try:
        return await delete_client_completely(
            db,
            client_id,
            org_id=user.org_id,
            actor_id=user.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
