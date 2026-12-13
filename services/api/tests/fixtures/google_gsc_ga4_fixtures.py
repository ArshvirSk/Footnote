"""Recorded synthetic Google Search Console & GA4 REST fixtures for offline tests.

All property IDs, domains, and emails are strictly fictional (*.example).
Private keys for JWT tests are generated ephemerally in RAM at test runtime.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

FICTIONAL_GSC_SITE = "sc-domain:northwind-advisory.example"
FICTIONAL_GA4_PROPERTY = "properties/987654321"
FICTIONAL_SA_EMAIL = "footnote-sync@northwind-demo.iam.gserviceaccount.com"


def generate_ephemeral_service_account_json() -> dict[str, str]:
    """Generate a temporary RSA keypair in memory for Service Account JWT tests."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    return {
        "type": "service_account",
        "project_id": "northwind-demo",
        "private_key_id": "ephemeral-test-key-01",
        "private_key": pem,
        "client_email": FICTIONAL_SA_EMAIL,
        "token_uri": "https://oauth2.googleapis.com/token",
    }


GSC_SITES_LIST_RESPONSE: dict[str, Any] = {
    "siteEntry": [
        {"siteUrl": FICTIONAL_GSC_SITE, "permissionLevel": "siteRestrictedUser"},
        {"siteUrl": "https://docs.northwind-advisory.example/", "permissionLevel": "siteFullUser"},
    ]
}

GA4_ACCOUNT_SUMMARIES_PAGE1: dict[str, Any] = {
    "accountSummaries": [
        {
            "account": "accounts/111222",
            "displayName": "Northwind Advisory Global",
            "propertySummaries": [
                {
                    "property": FICTIONAL_GA4_PROPERTY,
                    "displayName": "Northwind Marketing Site",
                }
            ],
        }
    ],
    "nextPageToken": "page-2-token",
}

GA4_ACCOUNT_SUMMARIES_PAGE2: dict[str, Any] = {
    "accountSummaries": [
        {
            "account": "accounts/333444",
            "displayName": "Northwind Docs",
            "propertySummaries": [
                {
                    "property": "properties/987654322",
                    "displayName": "Northwind Docs Hub",
                }
            ],
        }
    ]
}


def build_gsc_daily_response(end_day: date, days: int = 3) -> dict[str, Any]:
    rows = []
    for i in range(days):
        d = end_day - timedelta(days=i)
        rows.append(
            {
                "keys": [d.isoformat()],
                "clicks": 120 + i * 5,
                "impressions": 2400 + i * 100,
                "ctr": round((120 + i * 5) / (2400 + i * 100), 4),
                "position": round(6.4 + i * 0.2, 2),
            }
        )
    return {"rows": rows, "responseAggregationType": "byProperty"}


def build_gsc_query_response(end_day: date) -> dict[str, Any]:
    day1 = end_day.isoformat()
    day2 = (end_day - timedelta(days=1)).isoformat()
    return {
        "rows": [
            {
                "keys": [day1, "best b2b treasury advisory platform", "https://northwind-advisory.example/platform"],
                "clicks": 48,
                "impressions": 610,
                "ctr": 0.0787,
                "position": 4.2,
            },
            {
                "keys": [day1, "northwind vs legacy consulting", "https://northwind-advisory.example/compare"],
                "clicks": 32,
                "impressions": 420,
                "ctr": 0.0762,
                "position": 5.1,
            },
            {
                "keys": [day1, "long tail low click query", "https://northwind-advisory.example/faq"],
                "clicks": 2,
                "impressions": 90,
                "ctr": 0.0222,
                "position": 14.3,
            },
            {
                "keys": [day2, "best b2b treasury advisory platform", "https://northwind-advisory.example/platform"],
                "clicks": 40,
                "impressions": 540,
                "ctr": 0.0741,
                "position": 4.5,
            },
        ]
    }


def build_ga4_run_report_response(end_day: date) -> dict[str, Any]:
    d1 = end_day.strftime("%Y%m%d")
    d2 = (end_day - timedelta(days=1)).strftime("%Y%m%d")
    rows = [
        {
            "dimensionValues": [{"value": d1}, {"value": "chatgpt.com"}, {"value": "referral"}],
            "metricValues": [{"value": "42"}, {"value": "34"}, {"value": "5"}],
        },
        {
            "dimensionValues": [{"value": d1}, {"value": "perplexity.ai"}, {"value": "referral"}],
            "metricValues": [{"value": "19"}, {"value": "15"}, {"value": "2"}],
        },
        {
            "dimensionValues": [{"value": d1}, {"value": "google"}, {"value": "organic"}],
            "metricValues": [{"value": "310"}, {"value": "210"}, {"value": "11"}],
        },
        {
            "dimensionValues": [{"value": d2}, {"value": "claude.ai"}, {"value": "referral"}],
            "metricValues": [{"value": d2 and "claude.ai"}, {"value": "referral"}] if False else [],
        },
    ]
    rows[3] = {
        "dimensionValues": [{"value": d2}, {"value": "claude.ai"}, {"value": "referral"}],
        "metricValues": [{"value": "12"}, {"value": "9"}, {"value": "1"}],
    }
    return {"rows": rows, "rowCount": len(rows)}
