"""Transformation Designer API: packages, contents, designs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import quote

import requests
from django.conf import settings

from .constants import API_BASE


def fetch_packages_raw(
    org_id: Optional[str] = None,
    *,
    access_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Повна JSON-відповідь packages (OAuth через пакет oauth)."""
    from oauth import get_access_token

    oid = (org_id or settings.SPS_ORG_ID or "").strip()
    if not oid:
        raise ValueError("SPS_ORG_ID порожній: задайте у .env або query org_id / org_ids")

    token = access_token or get_access_token()
    url = f"{API_BASE}/orgs/{oid}/packages/"
    r = requests.get(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        params={"artifactType": "designs", "deleted": "false"},
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"SPS API {r.status_code}: {r.text[:2000]}")
    return r.json()


def extract_prod_viewed_schema_from_sps_view(unit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    manifest.files[]: перший файл з fileType == sps-view → viewedSchema
    (document, format, version, orgId, orgName для відображення як prod).
    """
    manifest = unit.get("manifest") if isinstance(unit.get("manifest"), dict) else {}
    for f in manifest.get("files") or []:
        if not isinstance(f, dict):
            continue
        ft = f.get("fileType")
        if str(ft or "").strip().lower() != "sps-view":
            continue
        vs = f.get("viewedSchema")
        if not isinstance(vs, dict):
            return None
        return {
            "document": vs.get("document"),
            "format": vs.get("format"),
            "version": vs.get("version"),
            "org_id": vs.get("orgId"),
            "org_name": vs.get("orgName"),
        }
    return None


def summarize_designs_from_payload(org_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Список designs з відповіді Transformation Designer packages.
    Кожен елемент: artifact_name, prod_viewed_schema (з sps-view viewedSchema або None).
    orgName сюди не входить — береться з Identity API окремо.
    """
    designs: List[Dict[str, Any]] = []
    for unit in payload.get("results") or []:
        if not isinstance(unit, dict):
            continue
        an = unit.get("artifactName")
        if an is None:
            continue
        s = str(an).strip()
        if not s:
            continue
        designs.append(
            {
                "artifact_name": s,
                "prod_viewed_schema": extract_prod_viewed_schema_from_sps_view(unit),
            }
        )
    return {
        "org_id": org_id,
        "orgName": None,
        "designs": designs,
    }


def fetch_package_contents_raw(
    org_id: str,
    package_name: str,
    *,
    access_token: Optional[str] = None,
    bundle: str = "reportView",
) -> Dict[str, Any]:
    """
    GET …/orgs/{orgId}/packages/{packageName}/contents/?bundle=reportView
    package_name — artifactName дизайну (URL-кодується як один сегмент шляху).
    """
    from oauth import get_access_token

    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id порожній")

    pkg = (package_name or "").strip()
    if not pkg:
        raise ValueError("package_name порожній")

    token = access_token or get_access_token()
    enc = quote(pkg, safe="")
    url = f"{API_BASE}/orgs/{oid}/packages/{enc}/contents/"
    r = requests.get(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        params={"bundle": bundle},
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"SPS contents API {r.status_code}: {r.text[:2000]}")
    return r.json()
