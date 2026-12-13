"""Application settings loaded from environment variables."""

from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All configuration is read from environment variables."""

    # Postgres (local default; override with DATABASE_URL, e.g. Neon pulls it into .env)
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/footnote"
    # Neon's direct (unpooled) endpoint, if present — preferred for migrations/tests
    database_url_unpooled: str = ""
    # Sync driver URL for psycopg2 tools (pytest, seed, migrate). Empty = derive (unpooled first).
    database_url_sync: str = ""
    # Neon branch name written by `neon link` / `neon deploy`
    neon_branch: str = ""

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Auth
    supabase_jwt_secret: str = "super-secret-jwt-key-for-local-dev-change-me"
    supabase_service_role_key: str = ""
    app_base_url: str = "http://localhost:3000"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 14
    require_verified_email: bool = True
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    auth_rate_limit_max: int = 20
    auth_rate_limit_window_seconds: int = 60
    auth_lockout_threshold: int = 5
    auth_lockout_minutes: int = 15

    # Transactional Email (SMTP; omitted in dev/test -> local in-memory outbox)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "noreply@example.com"
    smtp_use_tls: bool = True

    @property
    def effective_cookie_secure(self) -> bool:
        return self.cookie_secure or (self.environment or "").strip().lower() == "production"

    # Encryption for CMS creds and OAuth tokens (supports versioned key rotation)
    encryption_key: str = ""
    encryption_key_id: str = "v1"
    encryption_previous_keys: str = ""

    # Request hardening, outbound SSRF controls, and optional DB RLS role enforcement
    max_request_body_bytes: int = 2_097_152
    ssrf_allow_loopback_non_prod: bool = True
    rls_enforce_non_bypass_role: bool = False

    # Service-to-service auth for the Feeds edge worker (X-Internal-Service header)
    edge_service_token: str = ""

    # Engine provider API keys — when a key is set, the worker collects real
    # answers from that engine. When a key is missing the collector fails the
    # run with an explicit error UNLESS mock engines are opted in below.
    openai_api_key: str = ""
    gemini_api_key: str = ""
    perplexity_api_key: str = ""
    xai_api_key: str = ""
    anthropic_api_key: str = ""
    google_aio_api_key: str = ""

    # Milestone 2: mock engines are an explicit opt-in (never a silent fallback).
    # Mock answers are marked raw_json.mock=true and model_label gets a -mock suffix.
    allow_mock_engines: bool = False

    # Collection scheduling: jitter applied to the nightly fan-out (seconds),
    # and the default per-website daily API-call cap (clients.settings
    # billing_limits.max_daily_calls can lower/raise it per website).
    collection_jitter_seconds: int = 120
    default_daily_call_cap: int = 2000
    global_monthly_cost_cap_usd: float = 2500.0
    cost_alert_threshold_pct: float = 0.80

    # Per-engine estimated cost per collection run ($USD) and per agent workflow
    # (used cleanly by dry_run=true ActionPreview calculators; configurable via env).
    engine_price_chatgpt_usd: float = 0.008
    engine_price_gemini_usd: float = 0.002
    engine_price_google_aio_usd: float = 0.004
    engine_price_perplexity_usd: float = 0.006
    engine_price_grok_usd: float = 0.005
    engine_price_claude_usd: float = 0.012
    llm_agent_brief_est_usd: float = 0.02
    llm_agent_draft_est_usd: float = 0.06
    llm_agent_third_party_est_usd: float = 0.015
    llm_agent_memo_est_usd: float = 0.02

    @property
    def engine_price_per_call_usd(self) -> dict[str, float]:
        return {
            "chatgpt": self.engine_price_chatgpt_usd,
            "gemini": self.engine_price_gemini_usd,
            "google_aio": self.engine_price_google_aio_usd,
            "perplexity": self.engine_price_perplexity_usd,
            "grok": self.engine_price_grok_usd,
            "claude": self.engine_price_claude_usd,
        }

    # Mention judge: "rules" (deterministic, no key needed) or "llm" (OpenAI).
    judge_mode: str = "rules"
    judge_model: str = "gpt-5-mini"

    # PageSpeed Insights (site audit). Optional: without a key the audit records
    # an explicit "not_configured" state instead of calling the API (the keyless
    # endpoint shares an anonymous quota and returns 429 in practice).
    pagespeed_api_key: str = ""

    # Stripe webhook signature verification (HMAC secret); empty = webhook disabled
    stripe_webhook_secret: str = ""

    # Runtime
    environment: str = "development"
    log_level: str = "debug"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Sentry (optional)
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.05

    # Object Storage (S3 / Neon Object Storage / Cloudflare R2 / Local fallback)
    storage_provider: str = "s3"
    storage_bucket: str = "footnote-artifacts"
    storage_endpoint_url: str = ""
    storage_access_key: str = ""
    storage_secret_key: str = ""
    storage_region: str = "us-east-1"
    storage_public_url_prefix: str = ""

    # Google Search Console & GA4 (Service Account JSON or read-only OAuth)
    google_service_account_json_path: str = ""
    google_service_account_json: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = "http://localhost:3000/ops/websites"
    gsc_query_daily_row_cap: int = 250
    google_sync_max_qps: float = 4.0

    model_config = {"env_file": ".env", "case_sensitive": False}

    @model_validator(mode="after")
    def _normalize_db_urls(self) -> "Settings":
        """Accept the plain ``postgresql://`` URLs Neon writes into .env.

        - async engine (SQLAlchemy) needs the ``postgresql+asyncpg://`` driver prefix
        - psycopg2 tools (tests/seed/migrate) use Neon's unpooled endpoint when present
        - Neon hosts get sslmode=require when the URL doesn't specify it
        """
        def _ensure_ssl(url: str) -> str:
            if "neon.tech" in url and "sslmode=" not in url:
                sep = "&" if "?" in url else "?"
                return f"{url}{sep}sslmode=require"
            return url

        def _strip_libpq_only(url: str, *drop: str) -> str:
            """Drop params asyncpg can't accept as connect kwargs.

            Neon writes channel_binding=require (libpq-only); sslmode is also
            rejected by asyncpg.connect (TLS is passed via connect_args instead).
            """
            drop_set = {"channel_binding", *drop}
            if not any(key in url for key in drop_set):
                return url
            parts = urlsplit(url)
            pairs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in drop_set]
            return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), parts.fragment))

        if self.database_url.startswith("postgresql://"):
            self.database_url = "postgresql+asyncpg://" + self.database_url.removeprefix("postgresql://")
        # TLS for the async engine is supplied by db.py via connect_args={"ssl": True}.
        self.database_url = _strip_libpq_only(self.database_url, "sslmode")

        if self.database_url_unpooled.startswith("postgresql+asyncpg://"):
            self.database_url_unpooled = self.database_url_unpooled.replace(
                "postgresql+asyncpg://", "postgresql://", 1
            )
        self.database_url_unpooled = _ensure_ssl(self.database_url_unpooled)

        if not self.database_url_sync:
            self.database_url_sync = self.database_url_unpooled or self.database_url
        if self.database_url_sync.startswith("postgresql+asyncpg://"):
            self.database_url_sync = self.database_url_sync.replace(
                "postgresql+asyncpg://", "postgresql://", 1
            )
        self.database_url_sync = _strip_libpq_only(_ensure_ssl(self.database_url_sync))
        return self

    def assert_production_safe(self) -> None:
        """Fail closed in production if encryption key, JWT secret, or DB password is empty/default."""
        if (self.environment or "").strip().lower() != "production":
            return

        errors: list[str] = []

        enc = (self.encryption_key or "").strip()
        if (
            not enc
            or len(enc) < 16
            or enc.upper().startswith("CHANGE_ME")
            or "change-me" in enc.lower()
            or enc.lower().startswith("dev-")
        ):
            errors.append("ENCRYPTION_KEY must be set to a strong non-default value in production.")

        jwt_sec = (self.supabase_jwt_secret or "").strip()
        bad_jwts = {
            "super-secret-jwt-key-for-local-dev-change-me",
            "dev-secret-change-me",
            "test-secret",
            "secret",
        }
        if (
            not jwt_sec
            or len(jwt_sec) < 16
            or jwt_sec in bad_jwts
            or jwt_sec.upper().startswith("CHANGE_ME")
            or "change-me" in jwt_sec.lower()
        ):
            errors.append("SUPABASE_JWT_SECRET must be set to a strong non-default value (>=16 chars) in production.")

        bad_db_passwords = {"", "postgres", "password", "footnote", "dev", "1234", "CHANGE_ME_WP_DEV_PASSWORD"}
        for label, url_val in (("DATABASE_URL", self.database_url), ("DATABASE_URL_SYNC", self.database_url_sync)):
            if not url_val:
                continue
            parsed = urlsplit(url_val)
            pwd = unquote(parsed.password or "")
            if (
                not pwd
                or pwd in bad_db_passwords
                or pwd.upper().startswith("CHANGE_ME")
                or "change-me" in pwd.lower()
            ):
                errors.append(f"{label} password must not be empty or a default placeholder in production.")
                break

        if errors:
            raise RuntimeError("Production security check failed: " + " ".join(errors))


settings = Settings()
