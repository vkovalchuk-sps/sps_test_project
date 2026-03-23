"""Identity API: organization profile."""

from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import quote

import requests
from django.conf import settings


def fetch_identity_org_raw(
    org_id: str,
    *,
    access_token: str,
) -> Dict[str, Any]:
    """GET {SPS_IDENTITY_BASE}/identity/orgs/{org_id}/ — organization profile (JSON)."""
    from oauth import get_access_token

    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id for Identity API is empty")

    token = access_token or get_access_token()
    enc = quote(oid, safe="")
    url = f"{settings.SPS_IDENTITY_BASE}/identity/orgs/{enc}/"
    r = requests.get(
        url,
        headers={
            "Accept": "application/json, text/plain, */*",
            "Authorization": f"Bearer {token}",
        },
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"Identity org API {r.status_code}: {r.text[:2000]}")
    data = r.json()
    if not isinstance(data, dict):
        raise RuntimeError("Identity org API: expected JSON object")
    return data


def parse_org_name_from_identity_payload(payload: Dict[str, Any]) -> Optional[str]:
    """Organization name — organization_name field in Identity API response."""
    v = payload.get("organization_name")
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def fetch_org_name_from_identity(
    org_id: str,
    *,
    access_token: str,
) -> Optional[str]:
    """Organization name from Identity; on error — None (packages/DRE flow continues)."""
    try:
        raw = fetch_identity_org_raw(org_id, access_token=access_token)
        return parse_org_name_from_identity_payload(raw)
    except Exception:
        return None
