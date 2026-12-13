"""Edge search, llms.txt generation, and AI crawler hit telemetry routes.

Service-to-service routes (/search, /bot-hit) validate the shared edge service token.
Operator telemetry routes (/bot-telemetry, /llms-txt) enforce user auth + client access.
"""

from __future__ import annotations

import hmac
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel
from services.api.app.auth import AuthUser, get_current_user, has_client_access
from services.api.app.config import settings
from services.api.app.db import get_db
from services.api.app.logging import get_logger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

router = APIRouter(prefix="/clients/{client_id}/edge", tags=["edge"])
feeds_public_router = APIRouter(tags=["feeds-public"])


async def require_edge_service(
    x_internal_service: Annotated[str | None, Header()] = None,
) -> None:
    """Validate the edge worker's shared service token (service-to-service auth)."""
    if not settings.edge_service_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Edge service token not configured",
        )
    if not x_internal_service or not hmac.compare_digest(x_internal_service, settings.edge_service_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid edge service credentials")


@router.get("/search")
async def edge_search(
    client_id: UUID,
    q: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[None, Depends(require_edge_service)],
) -> dict[str, Any]:
    """Keyword search over the client's published content, returned as a JSON-LD graph."""
    if not q:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing query parameter 'q'")

    pattern = f"%{q}%"
    res = await db.execute(
        text(
            """
            SELECT cv.title, ci.published_url, cv.body_md
            FROM content_items ci
            JOIN content_versions cv ON cv.id = ci.current_version_id
            WHERE ci.client_id = :cid
              AND ci.status = 'published'
              AND ci.published_url IS NOT NULL
              AND (cv.body_md ILIKE :pat OR cv.title ILIKE :pat)
            ORDER BY ci.published_at DESC NULLS LAST
            LIMIT 5
            """
        ),
        {"cid": str(client_id), "pat": pattern},
    )
    rows = res.fetchall()

    items = [
        {
            "@type": "Article",
            "headline": r.title,
            "url": r.published_url,
            "text": (r.body_md or "")[:2000],
        }
        for r in rows
    ]

    logger.info("edge_search_executed", client_id=str(client_id), query=q, matches=len(items))
    return {"@context": "https://schema.org", "@graph": items}


class BotHitRequest(BaseModel):
    bot_name: str
    path: str
    user_agent: str | None = None
    status_code: int = 200
    cache_hit: bool = False


@router.post("/bot-hit", status_code=status.HTTP_201_CREATED)
async def record_bot_hit(
    client_id: UUID,
    body: BotHitRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[None, Depends(require_edge_service)],
) -> dict[str, str]:
    """Ingest an AI crawler visit from the Cloudflare Edge worker."""
    await db.execute(
        text(
            """
            INSERT INTO edge_bot_hits (client_id, bot_name, path, user_agent, status_code, cache_hit)
            VALUES (:cid, :bot, :path, :ua, :code, :hit)
            """
        ),
        {
            "cid": str(client_id),
            "bot": body.bot_name[:80],
            "path": body.path[:500],
            "ua": (body.user_agent or "")[:400] or None,
            "code": body.status_code,
            "hit": body.cache_hit,
        },
    )
    await db.commit()
    return {"status": "recorded"}


@router.get("/bot-telemetry")
async def get_bot_telemetry(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = Query(30, ge=1, le=90),
) -> dict[str, Any]:
    """Return 30-day AI crawler hit telemetry by bot and top crawled paths."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    bot_rows = (
        await db.execute(
            text(
                """
                SELECT bot_name, COUNT(*) AS hits, MAX(created_at)::text AS last_seen
                FROM edge_bot_hits
                WHERE client_id = :cid AND created_at >= now() - (:days * interval '1 day')
                GROUP BY bot_name
                ORDER BY hits DESC
                """
            ),
            {"cid": str(client_id), "days": days},
        )
    ).all()

    path_rows = (
        await db.execute(
            text(
                """
                SELECT path, COUNT(*) AS hits
                FROM edge_bot_hits
                WHERE client_id = :cid AND created_at >= now() - (:days * interval '1 day')
                GROUP BY path
                ORDER BY hits DESC
                LIMIT 10
                """
            ),
            {"cid": str(client_id), "days": days},
        )
    ).all()

    total_hits = sum(int(r.hits) for r in bot_rows)
    return {
        "client_id": str(client_id),
        "days": days,
        "total_hits": total_hits,
        "by_bot": [
            {"bot_name": r.bot_name, "hits": int(r.hits), "last_seen": r.last_seen}
            for r in bot_rows
        ],
        "top_paths": [
            {"path": r.path, "hits": int(r.hits)}
            for r in path_rows
        ],
    }


@router.get("/llms-txt")
async def preview_llms_txt(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    """Generate a live /llms.txt draft from the website's brand profile and published content."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    c_row = (
        await db.execute(
            text(
                """
                SELECT c.name, c.primary_domain, bp.positioning
                FROM clients c
                LEFT JOIN brand_profiles bp ON bp.client_id = c.id
                WHERE c.id = :cid
                """
            ),
            {"cid": str(client_id)},
        )
    ).first()
    if not c_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    pub_rows = (
        await db.execute(
            text(
                """
                SELECT COALESCE(cv.title, ci.slug, 'Article') AS title, ci.published_url
                FROM content_items ci
                LEFT JOIN content_versions cv ON cv.id = ci.current_version_id
                WHERE ci.client_id = :cid AND ci.status = 'published' AND ci.published_url IS NOT NULL
                ORDER BY ci.published_at DESC NULLS LAST
                LIMIT 25
                """
            ),
            {"cid": str(client_id)},
        )
    ).all()

    summary = c_row.positioning or f"Official entity overview and published resources for {c_row.name}."
    lines = [
        f"# {c_row.name}",
        "",
        f"> {summary}",
        "",
        f"- Primary Domain: https://{c_row.primary_domain}",
        "",
        "## Canonical Resources",
    ]
    for r in pub_rows:
        lines.append(f"- [{r.title}]({r.published_url})")
    if not pub_rows:
        lines.append(f"- [Homepage](https://{c_row.primary_domain})")
    lines.append("")
    return {"client_id": str(client_id), "filename": "llms.txt", "content": "\n".join(lines)}


@feeds_public_router.get("/feeds/{client_id}/{filename}")
async def serve_built_feed_file(
    client_id: UUID,
    filename: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Serve pre-rendered Hosted Edge Feeds HTML/sitemap ONLY for published content items."""
    from pathlib import Path

    from services.workers.app.feeds_builder import FEEDS_BUILD_BASE

    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith((".html", ".xml")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid feed filename")

    client_row = (
        await db.execute(text("SELECT id FROM clients WHERE id = :cid LIMIT 1"), {"cid": str(client_id)})
    ).first()
    if client_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feed page not found")

    if safe_name in ("index.html", "sitemap.xml"):
        pub_exists = (
            await db.execute(
                text("SELECT 1 FROM content_items WHERE client_id = :cid AND status = 'published' LIMIT 1"),
                {"cid": str(client_id)},
            )
        ).first()
        if pub_exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No published feed content")
    else:
        slug_part = safe_name[:-5]
        pub_match = (
            await db.execute(
                text(
                    """
                    SELECT 1
                    FROM content_items ci
                    WHERE ci.client_id = :cid
                      AND ci.status = 'published'
                      AND (ci.slug = :slug OR ci.published_url LIKE :suffix)
                    LIMIT 1
                    """
                ),
                {"cid": str(client_id), "slug": slug_part, "suffix": f"%/{safe_name}"},
            )
        ).first()
        if pub_match is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feed page not found")

    base_dir = (FEEDS_BUILD_BASE / str(client_id)).resolve()
    target_path = (base_dir / safe_name).resolve()
    if not str(target_path).startswith(str(base_dir)) or not target_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feed page not found")

    media_type = "application/xml" if safe_name.endswith(".xml") else "text/html; charset=utf-8"
    return Response(content=target_path.read_text(encoding="utf-8"), media_type=media_type)
