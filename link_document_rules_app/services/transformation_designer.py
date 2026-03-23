"""Transformation Designer API: packages, contents, designs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import quote

import requests
from django.conf import settings

from .constants import API_BASE
from .paging import collection_page_limit, fetch_all_collection_pages


def fetch_packages_raw(
    org_id: Optional[str] = None,
    *,
    access_token: Optional[str] = None,
    page_limit: Optional[int] = None,
) -> Dict[str, Any]:
    """
    All packages (designs) pages: limit/offset or paging.next.url.
    page_limit — page size (default SPS_COLLECTION_PAGE_LIMIT or 100).
    """
    from oauth import get_access_token

    oid = (org_id or settings.DEFAULT_ORG_ID or "").strip()
    if not oid:
        raise ValueError(
            "DEFAULT_ORG_ID is empty: set in .env or pass org_id / org_ids in query"
        )

    token = access_token or get_access_token()
    url = f"{API_BASE}/orgs/{oid}/packages/"
    plim = page_limit if page_limit is not None else collection_page_limit()
    return fetch_all_collection_pages(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        base_params={"artifactType": "designs", "deleted": "false"},
        page_limit=plim,
    )


def extract_prod_viewed_schema_from_sps_view(unit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    manifest.files[]: first file with fileType == sps-view → viewedSchema
    (document, format, version, orgId, orgName for prod display).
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
    List of designs from Transformation Designer packages response.
    Each item: artifact_name, prod_viewed_schema (from sps-view viewedSchema or None).
    orgName is not included here — fetched from Identity API separately.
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
    package_name — design artifactName (URL-encoded as one path segment).
    """
    from oauth import get_access_token

    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is empty")

    pkg = (package_name or "").strip()
    if not pkg:
        raise ValueError("package_name is empty")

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
