"""Parser service: mention judge (versioned), fuzzy brand detection, domain taxonomy.

Two judges are available and the version used for each answer is recorded in
``answers.judge_version``:

- ``rules-v2``  — deterministic, sentence-scoped rules (no API key needed).
  This is the default and the judge the golden-set harness gates.
- ``llm:<model>:v1`` — an OpenAI JSON judge, used when ``JUDGE_MODE=llm``.
  Any failure falls back to the rules judge (and records ``rules-v2``), so a
  missing/broken key can never silently fabricate labels.

The golden set lives in ``packages/evals/golden_set.json`` (>=30 hand-labelled
fixtures); ``packages/evals/judge_eval.py`` reports agreement.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field
from services.api.app.config import settings
from services.api.app.logging import get_logger

logger = get_logger(__name__)

JUDGE_RULES_VERSION = "rules-v2"


class DomainInfo(BaseModel):
    normalized_domain: str
    is_brand_owned: bool = False
    competitor_id: str | None = None


def normalize_domain(url: str) -> str:
    """Extract and normalize domain from URL. Strips www."""
    try:
        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return netloc
    except Exception:
        return "unknown"


def extract_citations(text: str, raw_json: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract citations from structured JSON if available, fallback to regex."""
    citations = []
    if "sources" in raw_json:
        for idx, src in enumerate(raw_json["sources"]):
            citations.append({"url": src["url"], "title": src.get("title", ""), "position": idx + 1})
        return citations

    # Fallback text regex for http(s) urls
    urls = re.findall(r'(https?://\S+)', text)
    for idx, u in enumerate(urls):
        clean_url = u.rstrip(').,"]')
        citations.append({"url": clean_url, "title": "", "position": idx + 1})

    return citations


# ───────────── Domain taxonomy (FR-12) ─────────────

_FORUM_DOMAINS = {
    "reddit.com", "quora.com", "stackoverflow.com", "stackexchange.com", "askubuntu.com",
    "serverfault.com", "superuser.com", "discourse.org", "discuss.huggingface.co",
}
_REVIEW_DOMAINS = {
    "g2.com", "capterra.com", "getapp.com", "softwareadvice.com", "trustpilot.com",
    "glassdoor.com", "clutch.co", "goodfirms.co", "sourceforge.net", "producthunt.com",
    "gartner.com", "g2crowd.co",
}
_WIKI_DOMAINS = {"wikipedia.org", "wikimedia.org", "wikidata.org", "wikihow.com", "fandom.com"}
_NEWS_DOMAINS = {
    "techcrunch.com", "reuters.com", "bbc.com", "bbc.co.uk", "cnn.com", "nytimes.com",
    "theguardian.com", "forbes.com", "bloomberg.com", "wsj.com", "wired.com",
    "theverge.com", "arstechnica.com", "businessinsider.com", "fastcompany.com",
    "inc.com", "entrepreneur.com", "zdnet.com", "venturebeat.com", "mashable.com",
    "economictimes.indiatimes.com", "timesofindia.indiatimes.com", "hindustantimes.com",
    "livemint.com", "business-standard.com", "ndtv.com", "indiatoday.in", "news18.com",
}
_PUBLISHER_DOMAINS = {"medium.com", "substack.com", "wordpress.com", "ghost.io", "blogger.com", "hubpages.com"}
_MARKETPLACE_DOMAINS = {
    "amazon.com", "amazon.in", "ebay.com", "etsy.com", "flipkart.com", "walmart.com",
    "aliexpress.com", "target.com", "bestbuy.com",
}


def classify_domain(domain: str) -> str:
    """Classify a citation domain into the ``domain_type_t`` taxonomy (FR-12).

    owned/competitor are assigned by the collector from client config; this
    covers the content-type buckets: forum, review_site, wiki, news, publisher,
    marketplace, gov_edu, other.
    """
    d = (domain or "").lower().strip()
    if not d or d == "unknown":
        return "other"
    if d.endswith(".gov") or ".gov." in d or d.endswith(".edu") or ".edu." in d:
        return "gov_edu"

    def matches(bucket: set[str]) -> bool:
        return any(d == root or d.endswith("." + root) for root in bucket)

    if matches(_WIKI_DOMAINS):
        return "wiki"
    if matches(_FORUM_DOMAINS):
        return "forum"
    if matches(_REVIEW_DOMAINS):
        return "review_site"
    if matches(_MARKETPLACE_DOMAINS):
        return "marketplace"
    if matches(_NEWS_DOMAINS):
        return "news"
    if matches(_PUBLISHER_DOMAINS):
        return "publisher"
    return "other"


# ───────────── Fuzzy brand/competitor mention detection ─────────────

_LEGAL_SUFFIX = re.compile(
    r"(?<!\w)(?:pvt\.?|private|ltd\.?|llc|inc\.?|corp\.?|corporation|co\.?|company|gmbh|plc|s\.?a\.?|bv|kk|sas|ag)(?!\w)\.?",
    re.IGNORECASE,
)
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?\u3002\uff01\uff1f])\s*")
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")

# Single common English words that frequently appear as non-brand nouns/verbs.
# Matches for these require domain, legal-suffix, context, or mid-sentence Proper-Noun cues.
_AMBIGUOUS_SINGLE_WORDS = {
    "apple", "stripe", "target", "square", "compass", "orbit", "beacon", "harbor",
    "loom", "linear", "notion", "segment", "monday", "slack", "zoom", "bolt",
    "mint", "delta", "summit", "aura", "spark", "sage", "bloom", "drift",
    "anchor", "craft", "front", "pitch", "level", "frame", "prime", "relay",
}

_BRAND_COMMERCIAL_CUE = re.compile(
    r"\b(?:platform|software|app|apps|api|apis|sdk|cloud|payments?|checkout|store|"
    r"pricing|plan|plans|subscription|account|tools?|provider|vendor|company|brand|"
    r"alternatives?|vs\.?|versus|review|reviews|integration|integrations|service|services|"
    r"hardware|device|devices|ios|mac|ecommerce)\b|[®™]|'s\b",
    re.IGNORECASE,
)

_NON_BRAND_COLLOCATIONS = re.compile(
    r"\b(?:apple\s+(?:pie|juice|cider|tree|trees|orchard|tart|slices?)|fresh\s+apple|red\s+apple|"
    r"green\s+apple|an\s+apple|blue\s+stripe|red\s+stripe|pinstripe|stripe\s+shirt|striped|"
    r"sales\s+target|revenue\s+target|target\s+(?:audience|market|group|date|price|metric|goal)|"
    r"on\s+target|hit\s+(?:the|its|our)\s+target)\b",
    re.IGNORECASE,
)


def _strip_accents(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _normalize(text: str) -> str:
    folded = _strip_accents(unicodedata.normalize("NFKC", text)).replace("_", " ")
    return _NON_WORD.sub(" ", folded.casefold()).strip()


def _sentence_variants(text: str) -> list[tuple[str, str]]:
    """(normalized sentence, original sentence) pairs."""
    out = []
    for sentence in _SENTENCE_SPLIT.split(text):
        norm = _normalize(sentence)
        if norm:
            out.append((norm, sentence))
    return out


def _word_tokens(value: str) -> list[str]:
    cleaned = _strip_accents(unicodedata.normalize("NFKC", value)).replace("_", " ")
    return [w for w in _NON_WORD.split(cleaned.casefold()) if w]


def _is_cjk(value: str) -> bool:
    return bool(_CJK_RE.search(value))


def _name_patterns(name: str) -> list[re.Pattern[str]]:
    """Boundary-safe patterns for exact, plural-tolerant, separator-free, and accented variants.

    ``Northwind Advisory`` matches "Northwind Advisory", "Northwind-Advisory" and
    "NorthwindAdvisory"; legal suffixes are optional so "Acme Corp" matches
    "Acme Corporation". Supports accented Unicode and CJK scripts cleanly.
    """
    cleaned = unicodedata.normalize("NFKC", name).strip()
    if not cleaned:
        return []
    if _is_cjk(cleaned):
        raw_no_space = re.sub(r"\s+", "", cleaned)
        return [
            re.compile(re.escape(cleaned), re.IGNORECASE),
            re.compile(re.escape(raw_no_space), re.IGNORECASE),
        ]
    words = _word_tokens(cleaned)
    if not words:
        return []
    body = r"[\s\-_\.]*".join(rf"{re.escape(w)}s?" for w in words)
    suffix = _LEGAL_SUFFIX.pattern
    return [
        re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE),
        re.compile(rf"(?<!\w){body}[\s\-_\.]*{suffix}", re.IGNORECASE),
    ]


def _is_disambiguated(
    match_text: str,
    match_start: int,
    sentence: str,
    full_text: str,
    *,
    domain: str | None = None,
    context_terms: Iterable[str] | None = None,
) -> bool:
    """Disambiguate common single-word brand names using domain, case, and context cues."""
    tokens = _word_tokens(_LEGAL_SUFFIX.sub(" ", match_text))
    if len(tokens) != 1 or tokens[0] not in _AMBIGUOUS_SINGLE_WORDS:
        return True

    # Explicit non-brand idiom/collocation check wins unless domain is directly cited
    dom_norm = normalize_domain(f"https://{domain}") if domain and "://" not in domain else (
        normalize_domain(domain) if domain else ""
    )
    has_domain_cue = bool(dom_norm and dom_norm != "unknown" and dom_norm in full_text.casefold())
    if has_domain_cue:
        return True

    if _NON_BRAND_COLLOCATIONS.search(sentence):
        return False

    # Legal suffix attached ("Apple Inc.", "Stripe LLC") -> unambiguous
    if _LEGAL_SUFFIX.search(match_text):
        return True

    # Caller context terms (product/category keywords >= 3 chars)
    sent_fold = _strip_accents(sentence).casefold()
    if context_terms:
        for term in context_terms:
            for tok in _word_tokens(term):
                if len(tok) >= 3 and re.search(rf"(?<!\w){re.escape(tok)}(?!\w)", sent_fold):
                    return True

    # Commercial/product/comparison cue in the same sentence with capitalized token
    is_capitalized = bool(match_text and match_text[0].isupper())
    if not is_capitalized:
        return False
    if _BRAND_COMMERCIAL_CUE.search(sentence):
        return True

    # Mid-sentence Proper-Noun (not just sentence-initial word) with another Proper Noun or brand list
    stripped_prefix = sentence[: max(0, match_start)].strip()
    is_mid_sentence = bool(stripped_prefix) and not stripped_prefix.endswith((".", "!", "?"))
    return bool(is_mid_sentence)


def _fuzzy_word_match(name_words: list[str], sentence_words: list[str]) -> bool:
    """True when every name word appears in the sentence, edit distance <= 1 allowed."""
    if not name_words:
        return False
    remaining = list(sentence_words)
    for word in name_words:
        found_at = None
        for i, cand in enumerate(remaining):
            if cand == word or (len(word) >= 6 and _edit_distance_le1(word, cand)):
                found_at = i
                break
        if found_at is None:
            return False
        remaining.pop(found_at)
    return True


def _edit_distance_le1(a: str, b: str) -> bool:
    """Cheap Levenshtein <= 1 check (for words >= 6 chars)."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = sum(1 for x, y in zip(a, b, strict=True) if x != y)
        return diffs <= 1
    short, long_ = (a, b) if la < lb else (b, a)
    i = j = 0
    edits = 0
    while i < len(short) and j < len(long_):
        if short[i] == long_[j]:
            i += 1
            j += 1
        else:
            edits += 1
            if edits > 1:
                return False
            j += 1
    return True


class MentionMatch(BaseModel):
    name: str
    excerpt: str


def find_mention(
    text: str,
    *names: str,
    domain: str | None = None,
    context_terms: Iterable[str] | None = None,
) -> MentionMatch | None:
    """Find the first mention of any name/alias in ``text`` (exact, accent-folded, domain, then fuzzy).

    Disambiguates common single-word brands (e.g. "Apple", "Stripe", "Target") using
    domain and context cues so everyday non-brand words do not produce false positives.
    """
    candidates = sorted({n.strip() for n in names if n and n.strip()}, key=len, reverse=True)
    if not candidates or not text:
        return None

    sentences = _SENTENCE_SPLIT.split(text)
    folded_text = _strip_accents(unicodedata.normalize("NFKC", text))

    for name in candidates:
        for pattern in _name_patterns(name):
            for search_target, orig_sentences in ((text, sentences), (folded_text, sentences)):
                for match in pattern.finditer(search_target):
                    # Locate containing sentence cleanly
                    pos = match.start()
                    acc = 0
                    matched_sent = match.group(0)
                    local_start = 0
                    for s in orig_sentences:
                        end_idx = acc + len(s)
                        if pos <= end_idx + 2:
                            matched_sent = s
                            local_start = max(0, pos - acc)
                            break
                        acc = end_idx + 1
                    if _is_disambiguated(
                        match.group(0),
                        local_start,
                        matched_sent,
                        text,
                        domain=domain,
                        context_terms=context_terms,
                    ):
                        return MentionMatch(name=name, excerpt=matched_sent.strip()[:500])

    # Explicit owned/competitor domain mention in text (e.g. "Try stripe.com")
    dom_norm = normalize_domain(f"https://{domain}") if domain and "://" not in domain else (
        normalize_domain(domain) if domain else ""
    )
    if dom_norm and dom_norm != "unknown":
        dom_pat = re.compile(rf"(?<!\w){re.escape(dom_norm)}(?!\w)", re.IGNORECASE)
        if dom_pat.search(text):
            excerpt = next((s for s in sentences if dom_pat.search(s)), dom_norm)
            return MentionMatch(name=candidates[0], excerpt=excerpt.strip()[:500])

    # Fuzzy pass: token-level match with plural + 1-edit tolerance, per sentence.
    normalized_sentences = _sentence_variants(text)
    for name in candidates:
        if _is_cjk(name):
            continue
        name_words = _word_tokens(_LEGAL_SUFFIX.sub(" ", name))
        if len(name_words) == 1 and (len(name_words[0]) < 5 or name_words[0] in _AMBIGUOUS_SINGLE_WORDS):
            continue  # short or ambiguous single words never fuzzy-match
        for norm_sentence, original in normalized_sentences:
            if _fuzzy_word_match(name_words, norm_sentence.split()):
                return MentionMatch(name=name, excerpt=original.strip()[:500])
    return None


# ───────────── Mention judge ─────────────

class JudgeResult(BaseModel):
    recommended: bool
    sentiment: str = Field(pattern="^(positive|neutral|negative|mixed)$")
    rank_in_answer: int | None
    excerpt: str
    judge_version: str = JUDGE_RULES_VERSION


# Recommendation is denied when negation targets "recommend" near the brand mention,
# or when the answer recommends *against* the brand.
_NEGATED_RECOMMEND = re.compile(
    r"(?:"
    r"\b(?:do(?:es)?n['\u2019]t|do(?:es)? not|did(?:n['\u2019]t| not)|never|not|no|can(?:not|['\u2019]t)"
    r"|should(?:n['\u2019]t| not)|would(?:n['\u2019]t| not)|avoid|\w+n['\u2019]t)\b"
    r"[^.!?]{0,60}\brecommend(?:ed|s|ing)?\b"
    r"|"
    r"\brecommend(?:ed|s|ing)?\s+(?:against|not\b|avoiding)"
    r")",
    re.IGNORECASE,
)
# Explicit non-recommendation / failure phrasing around the mention.
_ADVERSE = re.compile(
    r"\b(?:lacks?|poor|weak|worst|overpriced|slow|buggy|limited|avoid|unreliable|difficult|expensive"
    r"|does(?:n['\u2019]t| not) deliver|fails? to|disappointing|not worth|worse|broken|underwhelming)\b",
    re.IGNORECASE,
)
# Contrast markers that make an answer mixed rather than positive.
_CONTRAST = re.compile(r"\b(?:while|although|though|however|despite|whereas|but|except)\b", re.IGNORECASE)
# Comparative preference toward another option in the same sentence.
_PREFERENCE_ELSEWHERE = re.compile(
    r"\b(?:prefer(?:red|s)?|better|superior|instead(?: of)?|rather(?: than)?|more capable|best for"
    r"|pick(?:s|ed|ing)?|choos(?:e|es|ing))\b",
    re.IGNORECASE,
)
_POSITIVE = re.compile(
    r"\b(?:leading|best|better|excellent|great|comprehensive|strong(?:er|est)?|top|highly recommended"
    r"|recommend(?:ed|s)?|widely considered|ideal|reliable|powerful|improved|improving"
    r"|outperform(?:s|ed)?|wins over|edges out)\b",
    re.IGNORECASE,
)
_NEGATIVE = re.compile(
    r"\b(?:don['\u2019]t recommend|does(?:n['\u2019]t| not) recommend|not recommend|isn['\u2019]t recommended"
    r"|lacks?|worst|poor|avoid|overpriced|unreliable|difficult|worse)\b",
    re.IGNORECASE,
)


def _mention_pattern(*names: str) -> re.Pattern[str] | None:
    """Boundary-safe pattern for the brand and its aliases (longest first)."""
    cleaned = sorted({n.strip() for n in names if n and n.strip()}, key=len, reverse=True)
    if not cleaned:
        return None
    parts = [re.escape(n) if _is_cjk(n) else rf"(?<!\w){re.escape(n)}(?!\w)" for n in cleaned]
    return re.compile("|".join(parts), re.IGNORECASE)


async def evaluate_mention(
    text: str,
    brand_name: str,
    brand_aliases: list[str],
    *,
    domain: str | None = None,
    context_terms: Iterable[str] | None = None,
) -> JudgeResult | None:
    """Rules judge (versioned): sentence-scoped detection of negated
    recommendations, adverse wording, contrast + alternative preference, and
    positive framing. Returns None when the brand is not mentioned at all.
    """
    mention = find_mention(text, brand_name, *brand_aliases, domain=domain, context_terms=context_terms)
    if mention is None:
        return None
    pattern = _mention_pattern(brand_name, *brand_aliases, mention.name)
    excerpt_target = mention.excerpt
    match_surface = mention.name

    # Judge the sentences that actually mention the brand.
    sentences = _SENTENCE_SPLIT.split(text)
    mentioning = [s for s in sentences if pattern and pattern.search(s)]
    if not mentioning and excerpt_target:
        mentioning = [excerpt_target]
    context = " ".join(mentioning) if mentioning else text

    negated = bool(_NEGATED_RECOMMEND.search(context))
    adverse = bool(_ADVERSE.search(context))
    contrast = bool(_CONTRAST.search(context))
    other_preferred = bool(_PREFERENCE_ELSEWHERE.search(context))

    recommended = not (negated or (contrast and other_preferred) or adverse)

    if _NEGATIVE.search(context) or negated or adverse:
        sentiment = "negative"
    elif contrast and other_preferred:
        sentiment = "mixed"
    elif _POSITIVE.search(context):
        sentiment = "positive"
    else:
        sentiment = "neutral"

    excerpt = mentioning[0].strip() if mentioning else match_surface
    return JudgeResult(
        recommended=recommended,
        sentiment=sentiment,
        rank_in_answer=1 if recommended else None,
        excerpt=excerpt[:500],
        judge_version=JUDGE_RULES_VERSION,
    )


_LLM_JUDGE_SYSTEM = (
    "You are a strict brand-visibility judge. Given an AI answer and a brand, decide: "
    "mentioned (brand/alias appears), recommended (the answer endorses choosing it), "
    "sentiment (positive|neutral|negative|mixed), and a short excerpt of the mentioning "
    "sentence. 'recommended' is false for negated or adverse mentions. "
    "Reply with JSON only: {\"mentioned\": bool, \"recommended\": bool, "
    "\"sentiment\": \"positive|neutral|negative|mixed\", \"excerpt\": str}."
)


async def _llm_judge(
    text: str,
    brand_name: str,
    brand_aliases: list[str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> JudgeResult | None:
    """OpenAI JSON judge (``JUDGE_MODE=llm``). Raises on any failure so the
    caller can fall back to the rules judge and record that version instead."""
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY not configured")
    payload = {
        "model": settings.judge_model,
        "messages": [
            {"role": "system", "content": _LLM_JUDGE_SYSTEM},
            {
                "role": "user",
                "content": json.dumps(
                    {"brand": brand_name, "aliases": brand_aliases, "answer": text},
                    ensure_ascii=False,
                ),
            },
        ],
        "response_format": {"type": "json_object"},
    }
    async with httpx.AsyncClient(transport=transport, timeout=60.0) as client:
        response = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        response.raise_for_status()
        data = response.json()

    content = data["choices"][0]["message"]["content"]
    parsed = json.loads(content)
    if not parsed.get("mentioned"):
        return None
    sentiment = str(parsed.get("sentiment", "neutral"))
    if sentiment not in ("positive", "neutral", "negative", "mixed"):
        sentiment = "neutral"
    return JudgeResult(
        recommended=bool(parsed.get("recommended", False)),
        sentiment=sentiment,
        rank_in_answer=1 if parsed.get("recommended") else None,
        excerpt=str(parsed.get("excerpt", ""))[:500],
        judge_version=f"llm:{settings.judge_model}:v1",
    )


async def judge_mention(
    text: str,
    brand_name: str,
    brand_aliases: list[str],
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    domain: str | None = None,
    context_terms: Iterable[str] | None = None,
) -> JudgeResult | None:
    """Configured judge (``JUDGE_MODE``): rules by default, LLM when opted in.

    The LLM judge falls back to the rules judge on any error, and the returned
    ``judge_version`` always says which judge actually produced the label.
    """
    if settings.judge_mode != "llm":
        return await evaluate_mention(text, brand_name, brand_aliases, domain=domain, context_terms=context_terms)
    try:
        result = await _llm_judge(text, brand_name, brand_aliases, transport=transport)
        return result
    except Exception as exc:  # fallback is the contract, never fabricate
        logger.warning("llm_judge_fallback", error=str(exc)[:200])
        return await evaluate_mention(text, brand_name, brand_aliases, domain=domain, context_terms=context_terms)


def judge_version_for(result: JudgeResult | None) -> str | None:
    return result.judge_version if result else None


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true", "yes")


_DRIFT_PHRASES = (
    "discontinued",
    "shut down",
    "out of business",
    "no longer available",
    "no longer exists",
    "deprecated",
    "defunct",
    "scam",
)


def check_brand_accuracy(
    answer_text: str,
    brand_name: str,
    brand_aliases: list[str] | None = None,
    *,
    banned_claims: list[str] | None = None,
    products: list[Any] | None = None,
    positioning: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Audit an AI answer mentioning the brand for banned claims and factual drift.

    Returns ``(accuracy_status, hallucination_flags)`` where ``accuracy_status``
    is one of ``accurate | drift | hallucination | unverified``.
    """
    if not answer_text:
        return "unverified", []

    lowered = answer_text.casefold()
    flags: list[dict[str, Any]] = []

    for claim in banned_claims or []:
        c_norm = (claim or "").strip()
        if c_norm and c_norm.casefold() in lowered:
            flags.append(
                {
                    "kind": "banned_claim",
                    "severity": "high",
                    "detail": f"Answer contains banned claim: '{c_norm}'",
                }
            )

    names = [n.strip().casefold() for n in [brand_name, *(brand_aliases or [])] if n and n.strip()]
    sentences = re.split(r"(?<=[.!?])\s+|\n+", answer_text)
    for sent in sentences:
        s_low = sent.casefold()
        if any(n in s_low for n in names):
            for phrase in _DRIFT_PHRASES:
                if phrase in s_low:
                    flags.append(
                        {
                            "kind": "negative_drift",
                            "severity": "high",
                            "detail": f"Negative/shutdown claim '{phrase}' near brand mention: {sent.strip()[:180]}",
                        }
                    )
                    break

    has_profile = bool((banned_claims or []) or (products or []) or (positioning and positioning.strip()))
    if flags:
        return "hallucination", flags
    if not has_profile:
        return "unverified", []
    return "accurate", []


__all__ = [
    "JUDGE_RULES_VERSION",
    "DomainInfo",
    "JudgeResult",
    "MentionMatch",
    "check_brand_accuracy",
    "classify_domain",
    "evaluate_mention",
    "extract_citations",
    "find_mention",
    "judge_mention",
    "judge_version_for",
    "normalize_domain",
]
