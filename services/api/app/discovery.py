"""Propose-only onboarding crawl (respecting robots.txt) and multi-source competitor discovery.

Never auto-applies extracted claims, brand profile edits, personas, or competitors:
everything generated from crawling or answer citations is saved with ``status='proposed'``
and explicit ``source_url`` / ``confidence`` metadata for human review before saving.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from uuid import UUID

import httpx
from services.api.app.audit import parse_html
from services.api.app.logging import get_logger
from services.workers.app.parser import classify_domain, normalize_domain
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

USER_AGENT = "Footnote-Onboarding/1.0"
_INTERNAL_HINTS = ("about", "product", "service", "solution", "pricing", "vs", "compare", "alternative", "feature")
_PROOF_RE = re.compile(
    r"(?:\b\d[\d,]*\+?\s*(?:years?|customers?|clients?|companies|teams?|businesses|countries|locations|orders|students|professionals|reviews|stars?)\b"
    r"|\b\d+(?:\.\d+)?%\b|\bSOC\s?2\b|\bISO\s?\d{4,5}\b|\bHIPAA\b|\bGDPR\b|\bsince\s+(?:19|20)\d{2}\b)",
    re.IGNORECASE,
)
_VS_PATTERNS = [
    re.compile(r"\b{brand}\s+(?:vs\.?|versus)\s+([A-Z][A-Za-z0-9&\-\s]{1,40})"),
    re.compile(r"\bAlternatives?\s+to\s+([A-Z][A-Za-z0-9&\-\s]{1,40})"),
    re.compile(r"\bCompare\s+{brand}\s+(?:with|and|to)\s+([A-Z][A-Za-z0-9&\-\s]{1,40})"),
]
_COMP_STOPWORDS = {
    "the", "legacy", "traditional", "other", "competitors", "alternatives",
    "tools", "software", "agencies", "providers", "solutions", "vendors",
    "pricing", "features", "reviews", "enterprise", "small", "business",
}
_CURRENCY_SYMBOLS = [
    ("€", "EUR"),
    ("£", "GBP"),
    ("¥", "JPY"),
    ("₹", "INR"),
    ("AUD", "AUD"),
    ("CAD", "CAD"),
    ("$", "USD"),
]


def _detect_currency(text_body: str, fallback: str = "USD") -> str:
    for marker, code in _CURRENCY_SYMBOLS:
        if marker in text_body:
            return code
    return fallback


class _SiteHtmlParser(HTMLParser):
    """Lightweight stdlib HTML extractor (zero external dependencies)."""

    def __init__(self) -> None:
        super().__init__()
        self.lang: str = "en"
        self.headings: list[str] = []
        self.links: list[dict[str, str]] = []
        self.text_parts: list[str] = []
        self._skip_depth: int = 0
        self._in_heading: bool = False
        self._heading_buf: list[str] = []
        self._link_href: str | None = None
        self._link_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        low = tag.lower()
        if low == "html" and attr_map.get("lang"):
            raw_lang = str(attr_map["lang"]).split("-")[0].strip().lower()
            if 2 <= len(raw_lang) <= 5:
                self.lang = raw_lang
        if low in ("script", "style", "noscript"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if low in ("h1", "h2", "h3"):
            self._in_heading = True
            self._heading_buf = []
        elif low == "a" and attr_map.get("href"):
            href = str(attr_map["href"]).strip()
            if href and not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                self._link_href = href
                self._link_buf = []

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if low in ("h1", "h2", "h3") and self._in_heading:
            txt = " ".join("".join(self._heading_buf).split())
            if txt:
                self.headings.append(txt)
            self._in_heading = False
            self._heading_buf = []
        elif low == "a" and self._link_href is not None:
            ltxt = " ".join("".join(self._link_buf).split())
            self.links.append({"href": self._link_href, "text": ltxt})
            self._link_href = None
            self._link_buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        if self._in_heading:
            self._heading_buf.append(data)
        if self._link_href is not None:
            self._link_buf.append(data)
        self.text_parts.append(data)


def _extract_visible_sentences(html: str) -> tuple[list[str], list[dict[str, str]], list[str], str]:
    """Return (headings, links, sentences, lang) from raw HTML cleanly."""
    p = _SiteHtmlParser()
    p.feed(html)
    raw_text = " ".join(" ".join(p.text_parts).split())
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", raw_text)
        if 20 <= len(s.strip()) <= 280
    ]
    return p.headings, p.links, sentences, p.lang


def _extract_proof_points(sentences: list[str], source_url: str, seen: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in sentences:
        if not _PROOF_RE.search(s):
            continue
        key = s.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append({"claim": s, "source_url": source_url, "status": "proposed"})
        if len(out) >= 6:
            break
    return out


def _extract_comparison_competitors(
    brand_name: str,
    headings: list[str],
    sentences: list[str],
    source_url: str,
    seen_names: set[str],
) -> list[dict[str, Any]]:
    escaped = re.escape(brand_name.strip())
    pats = [
        re.compile(p.pattern.replace("{brand}", escaped), re.IGNORECASE)
        for p in _VS_PATTERNS
    ]
    out: list[dict[str, Any]] = []
    brand_low = brand_name.casefold().strip()
    for line in [*headings, *sentences]:
        for pat in pats:
            for m in pat.finditer(line):
                raw_cand = re.split(r"[,.;:|\u2013\u2014()\n]", m.group(1))[0].strip()
                # Trim trailing lowercase descriptor words ("for B2B teams", "pricing")
                tokens = [t for t in raw_cand.split() if t]
                kept: list[str] = []
                for tok in tokens:
                    if tok.lower() in {"for", "in", "on", "with", "pricing", "review", "reviews", "vs"}:
                        break
                    kept.append(tok)
                cand = " ".join(kept[:4]).strip()
                cand_low = cand.casefold()
                if (
                    len(cand) < 2
                    or cand_low == brand_low
                    or cand_low in brand_low
                    or all(w.lower() in _COMP_STOPWORDS for w in cand.split())
                    or cand_low in seen_names
                ):
                    continue
                seen_names.add(cand_low)
                out.append(
                    {
                        "name": cand,
                        "domain": None,
                        "source_type": "site_comparison",
                        "source_url": source_url,
                        "confidence": 0.8,
                        "evidence": {"matched_text": line[:200]},
                        "status": "proposed",
                    }
                )
    return out


def _normalize_origin_url(domain: str) -> str:
    if domain.startswith(("http://", "https://")):
        return domain
    scheme = "http" if domain.startswith(("127.0.0.1", "localhost")) else "https"
    return f"{scheme}://{domain}"


async def crawl_site_for_proposals(
    domain: str,
    brand_name: str,
    *,
    default_currency: str = "USD",
) -> dict[str, Any]:
    """Crawl a website respecting robots.txt and return proposed-only onboarding artifacts."""
    from services.api.app.ssrf import SSRFBlockedError, safe_fetch, validate_outbound_url

    base_url = _normalize_origin_url(domain)
    try:
        base_url = await validate_outbound_url(base_url)
    except SSRFBlockedError as exc:
        return {
            "robots_allowed": False,
            "pages_crawled": [],
            "brand_profile": None,
            "proof_points": [],
            "personas": [],
            "competitors": [],
            "warnings": [f"Blocked target URL ({exc})."],
        }

    parsed_base = urlparse(base_url)
    origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
    robots_url = f"{origin}/robots.txt"

    rp = RobotFileParser()
    robots_allowed = True
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as http:
        try:
            r_resp = await safe_fetch(
                robots_url,
                client=http,
                headers={"User-Agent": USER_AGENT},
                max_bytes=256 * 1024,
                max_redirects=2,
            )
            if r_resp.status_code == 200:
                rp.parse(r_resp.text.splitlines())
                robots_allowed = rp.can_fetch(USER_AGENT, base_url)
        except SSRFBlockedError as exc:
            return {
                "robots_allowed": False,
                "pages_crawled": [],
                "brand_profile": None,
                "proof_points": [],
                "personas": [],
                "competitors": [],
                "warnings": [f"Blocked target URL ({exc})."],
            }
        except Exception:
            robots_allowed = True

        if not robots_allowed:
            return {
                "robots_allowed": False,
                "robots_url": robots_url,
                "pages_crawled": [],
                "brand_profile": None,
                "proof_points": [],
                "personas": [],
                "competitors": [],
                "warnings": [f"Crawling blocked by {robots_url} for {USER_AGENT}; enter details manually."],
            }

        try:
            home_resp = await safe_fetch(base_url, client=http, headers={"User-Agent": USER_AGENT})
        except Exception as exc:
            return {
                "robots_allowed": True,
                "pages_crawled": [],
                "brand_profile": None,
                "proof_points": [],
                "personas": [],
                "competitors": [],
                "warnings": [f"Could not reach {base_url}: {str(exc)[:160]}"],
            }

        if home_resp.status_code >= 400:
            return {
                "robots_allowed": True,
                "pages_crawled": [],
                "brand_profile": None,
                "proof_points": [],
                "personas": [],
                "competitors": [],
                "warnings": [f"Homepage returned HTTP {home_resp.status_code}"],
            }

        pages_crawled: list[str] = [str(home_resp.url)]
        home_insights = parse_html(home_resp.text)
        headings, links, sentences, detected_lang = _extract_visible_sentences(home_resp.text)
        detected_currency = _detect_currency(home_resp.text, fallback=default_currency)

        seen_proof: set[str] = set()
        proof_points = _extract_proof_points(sentences, str(home_resp.url), seen_proof)
        seen_comps: set[str] = set()
        comp_proposals = _extract_comparison_competitors(
            brand_name, headings, sentences, str(home_resp.url), seen_comps
        )

        # Pick up to 4 internal subpages allowed by robots.txt
        sub_urls: list[str] = []
        seen_urls = {str(home_resp.url).rstrip("/")}
        for lnk in links:
            full = urljoin(origin, lnk["href"]).split("#")[0]
            p = urlparse(full)
            if p.netloc != parsed_base.netloc:
                continue
            norm_u = full.rstrip("/")
            if norm_u in seen_urls:
                continue
            combined = f"{p.path.lower()} {lnk['text'].lower()}"
            if any(h in combined for h in _INTERNAL_HINTS) and rp.can_fetch(USER_AGENT, full):
                seen_urls.add(norm_u)
                sub_urls.append(full)
            if len(sub_urls) >= 4:
                break

        extra_products: list[dict[str, Any]] = []
        for sub in sub_urls:
            try:
                sr = await safe_fetch(sub, client=http, headers={"User-Agent": USER_AGENT})
                if sr.status_code >= 400:
                    continue
                pages_crawled.append(str(sr.url))
                s_head, _, s_sent, _ = _extract_visible_sentences(sr.text)
                is_comp_page = any(k in sub.lower() for k in ("/vs", "/compare", "/alternative"))
                if s_head and not is_comp_page and len(extra_products) < 4:
                    extra_products.append(
                        {
                            "name": s_head[0][:100],
                            "description": (s_sent[0] if s_sent else s_head[0])[:240],
                            "source_url": str(sr.url),
                            "status": "proposed",
                        }
                    )
                proof_points.extend(_extract_proof_points(s_sent, str(sr.url), seen_proof))
                comp_proposals.extend(
                    _extract_comparison_competitors(brand_name, s_head, s_sent, str(sr.url), seen_comps)
                )
            except Exception:
                continue

    title_seg = (home_insights.title or home_insights.og_title or "").split("|")[0].split("\u2014")[0].strip()
    positioning = home_insights.description or title_seg or f"{brand_name} ({parsed_base.netloc})"
    home_product_name = (headings[0][:100] if headings else "") or title_seg[:100] or brand_name
    products = [
        {
            "name": home_product_name,
            "description": positioning[:240],
            "source_url": pages_crawled[0],
            "status": "proposed",
        },
        *extra_products,
    ]
    offering_label = products[0]["name"]

    brand_profile_proposal = {
        "voice": "Clear, factual, buyer-focused",
        "positioning": positioning[:500],
        "products": products[:5],
        "icp": {"summary": f"Buyers researching or comparing {offering_label}"},
        "language": detected_lang,
        "currency": detected_currency,
        "source_url": pages_crawled[0],
        "status": "proposed",
    }
    persona_proposals = [
        {
            "name": "Primary Buyer",
            "description": f"Evaluates {offering_label} for quality, outcomes, value, and total cost.",
            "source_url": pages_crawled[0],
            "status": "proposed",
        },
        {
            "name": "Comparison Researcher",
            "description": f"Compares {brand_name} against alternative options, specs, and buyer reviews.",
            "source_url": pages_crawled[0],
            "status": "proposed",
        },
    ]

    return {
        "robots_allowed": True,
        "robots_url": robots_url,
        "pages_crawled": pages_crawled,
        "brand_profile": brand_profile_proposal,
        "proof_points": proof_points[:8],
        "personas": persona_proposals,
        "competitors": comp_proposals[:8],
        "warnings": [],
    }


async def store_onboarding_proposals(
    db: AsyncSession,
    client_id: UUID,
    crawl_result: dict[str, Any],
) -> list[dict[str, Any]]:
    """Replace pending unreviewed proposals for this client and persist new 'proposed' rows."""
    await db.execute(
        text("DELETE FROM onboarding_proposals WHERE client_id = :cid AND status = 'proposed'"),
        {"cid": str(client_id)},
    )
    saved: list[dict[str, Any]] = []

    async def _ins(ptype: str, payload: dict[str, Any], source_url: str | None, conf: float) -> None:
        row = (
            await db.execute(
                text(
                    """
                    INSERT INTO onboarding_proposals (client_id, proposal_type, payload, source_url, confidence, status)
                    VALUES (:cid, :pt, CAST(:pl AS jsonb), :src, :conf, 'proposed')
                    RETURNING id, proposal_type, payload, source_url, confidence, status
                    """
                ),
                {
                    "cid": str(client_id),
                    "pt": ptype,
                    "pl": json.dumps(payload),
                    "src": source_url,
                    "conf": conf,
                },
            )
        ).mappings().first()
        if row:
            saved.append(dict(row))

    bp = crawl_result.get("brand_profile")
    if isinstance(bp, dict):
        await _ins("brand_profile", bp, bp.get("source_url"), 0.8)
    for pp in crawl_result.get("proof_points") or []:
        await _ins("proof_point", pp, pp.get("source_url"), 0.85)
    for per in crawl_result.get("personas") or []:
        await _ins("persona", per, per.get("source_url"), 0.7)
    for comp in crawl_result.get("competitors") or []:
        await _ins("competitor", comp, comp.get("source_url"), float(comp.get("confidence", 0.75)))

    await db.commit()
    return saved


_EXCLUDED_DISCOVERY_TYPES = {"owned", "forum", "review_site", "wiki", "news", "publisher", "marketplace", "gov_edu"}


async def discover_competitors(
    db: AsyncSession,
    client_id: UUID,
    *,
    operator_candidates: list[dict[str, str]] | None = None,
    crawl_site: bool = True,
) -> list[dict[str, Any]]:
    """Discover candidate competitors from:
    (a) domains/brands cited in collected real/demo answers for this client,
    (b) comparison/alternatives pages on the client's website (respecting robots.txt),
    (c) explicit operator seed list.

    Never invents competitors. Every candidate enters ``competitor_candidates``
    with ``status='proposed'`` and requires operator approval.
    """
    client_row = (
        await db.execute(
            text("SELECT name, primary_domain FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()
    if not client_row:
        raise ValueError("Client not found")

    brand_name = str(client_row.name)
    owned_dom = normalize_domain(f"https://{client_row.primary_domain}")

    existing_comp_names = {
        str(r[0]).casefold()
        for r in (
            await db.execute(text("SELECT name FROM competitors WHERE client_id = :cid"), {"cid": str(client_id)})
        ).all()
    }
    discovered: list[dict[str, Any]] = []

    # (a) Domains cited in collected answers (exclude non-competitor & owned domains)
    cite_rows = (
        await db.execute(
            text(
                """
                SELECT d.domain, d.domain_type::text AS dtype, COUNT(*) AS hits, MIN(ac.url) AS sample_url
                FROM answer_citations ac
                JOIN domains d ON d.id = ac.domain_id
                JOIN answers a ON a.id = ac.answer_id
                WHERE ac.client_id = :cid
                  AND a.status = 'succeeded'
                  AND ac.is_brand_owned = false
                GROUP BY d.domain, d.domain_type
                ORDER BY hits DESC
                LIMIT 15
                """
            ),
            {"cid": str(client_id)},
        )
    ).all()
    for r in cite_rows:
        dom = str(r.domain).lower()
        if dom == owned_dom or dom.endswith("." + owned_dom):
            continue
        if r.dtype in _EXCLUDED_DISCOVERY_TYPES or classify_domain(dom) in _EXCLUDED_DISCOVERY_TYPES:
            continue
        cand_name = dom.split(".")[0].replace("-", " ").title()
        if cand_name.casefold() in existing_comp_names or cand_name.casefold() == brand_name.casefold():
            continue
        conf = round(min(0.95, 0.45 + 0.12 * int(r.hits)), 3)
        discovered.append(
            {
                "name": cand_name,
                "domain": dom,
                "source_type": "answer_citations",
                "source_url": r.sample_url,
                "confidence": conf,
                "evidence": {"citation_count": int(r.hits), "domain": dom},
            }
        )

    # (b) Site's own comparison / alternatives pages (robots.txt respected)
    if crawl_site:
        crawl = await crawl_site_for_proposals(str(client_row.primary_domain), brand_name)
        for comp in crawl.get("competitors") or []:
            if str(comp["name"]).casefold() in existing_comp_names:
                continue
            discovered.append(
                {
                    "name": str(comp["name"]),
                    "domain": comp.get("domain"),
                    "source_type": "site_comparison",
                    "source_url": comp.get("source_url"),
                    "confidence": float(comp.get("confidence", 0.8)),
                    "evidence": comp.get("evidence") or {},
                }
            )

    # (c) Explicit operator-supplied candidates (still proposed + require approval)
    for item in operator_candidates or []:
        cname = str(item.get("name") or "").strip()
        if not cname or cname.casefold() in existing_comp_names:
            continue
        cdom = (item.get("domain") or "").strip().lower().removeprefix("www.") or None
        discovered.append(
            {
                "name": cname,
                "domain": cdom,
                "source_type": "operator",
                "source_url": None,
                "confidence": 0.95,
                "evidence": {"submitted_by": "operator"},
            }
        )

    for d in discovered:
        await db.execute(
            text(
                """
                INSERT INTO competitor_candidates (
                    client_id, name, domain, source_type, source_url, confidence, evidence, status
                )
                VALUES (:cid, :name, :dom, :st, :src, :conf, CAST(:ev AS jsonb), 'proposed')
                ON CONFLICT (client_id, lower(name)) DO UPDATE SET
                    domain = COALESCE(EXCLUDED.domain, competitor_candidates.domain),
                    source_type = EXCLUDED.source_type,
                    source_url = COALESCE(EXCLUDED.source_url, competitor_candidates.source_url),
                    confidence = GREATEST(competitor_candidates.confidence, EXCLUDED.confidence),
                    evidence = competitor_candidates.evidence || EXCLUDED.evidence
                """
            ),
            {
                "cid": str(client_id),
                "name": d["name"],
                "dom": d["domain"],
                "st": d["source_type"],
                "src": d["source_url"],
                "conf": d["confidence"],
                "ev": json.dumps(d["evidence"]),
            },
        )
    await db.commit()

    rows = (
        await db.execute(
            text(
                """
                SELECT id, client_id, name, domain, source_type, source_url, confidence, evidence, status
                FROM competitor_candidates
                WHERE client_id = :cid
                ORDER BY confidence DESC, name
                """
            ),
            {"cid": str(client_id)},
        )
    ).mappings().all()
    return [dict(r) for r in rows]
