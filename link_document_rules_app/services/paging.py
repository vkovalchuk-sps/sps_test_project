"""
Fetch all pages of SPS/DRE collections (results + paging).
Supports: paging.next.url (chain), else limit/offset per https://spscommerce.github.io/sps-api-standards/standards/collections.html
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import requests

_DEFAULT_PAGE_LIMIT = 100
_MAX_SAFETY_ITEMS = 100_000


def collection_page_limit() -> int:
    raw = (os.environ.get("SPS_COLLECTION_PAGE_LIMIT") or "").strip()
    if raw.isdigit():
        n = int(raw)
        return max(1, min(n, 1000))
    return _DEFAULT_PAGE_LIMIT


def _extract_next_url(paging: Any) -> Optional[str]:
    if not isinstance(paging, dict):
        return None
    nxt = paging.get("next")
    if nxt is None:
        return None
    if isinstance(nxt, dict):
        u = nxt.get("url")
        if u is not None and str(u).strip():
            return str(u).strip()
    return None


def fetch_all_collection_pages(
    url: str,
    *,
    headers: Dict[str, str],
    base_params: Dict[str, Any],
    page_limit: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Returns object like API: results — merged list, paging — from last response.
    """
    lim = page_limit if page_limit is not None else collection_page_limit()
    all_results: List[Any] = []
    last_paging: Dict[str, Any] = {}

    params: Dict[str, Any] = dict(base_params)
    params["limit"] = lim
    params["offset"] = 0

    r = requests.get(url, headers=headers, params=params, timeout=120)
    if not r.ok:
        raise RuntimeError(f"Collection GET {r.status_code}: {r.text[:2000]}")
    data = r.json()
    if not isinstance(data, dict):
        raise RuntimeError("Collection: expected JSON object with results.")

    chunk = list(data.get("results") or [])
    all_results.extend(chunk)
    last_paging = dict(data.get("paging") or {})

    next_url = _extract_next_url(data.get("paging"))
    if next_url:
        while next_url and len(all_results) < _MAX_SAFETY_ITEMS:
            r2 = requests.get(next_url, headers=headers, timeout=120)
            if not r2.ok:
                raise RuntimeError(f"Collection next {r2.status_code}: {r2.text[:2000]}")
            data2 = r2.json()
            if not isinstance(data2, dict):
                break
            ch2 = list(data2.get("results") or [])
            all_results.extend(ch2)
            last_paging = dict(data2.get("paging") or last_paging)
            next_url = _extract_next_url(data2.get("paging"))
            if not ch2:
                break
        return {"results": all_results, "paging": last_paging}

    # offset paging (if next.url is absent)
    total = last_paging.get("totalCount")
    offset = len(chunk)
    while (
        len(chunk) == lim
        and len(all_results) < _MAX_SAFETY_ITEMS
        and (total is None or offset < total)
    ):
        params = dict(base_params)
        params["limit"] = lim
        params["offset"] = offset
        r3 = requests.get(url, headers=headers, params=params, timeout=120)
        if not r3.ok:
            raise RuntimeError(f"Collection GET offset={offset} {r3.status_code}: {r3.text[:2000]}")
        data3 = r3.json()
        if not isinstance(data3, dict):
            break
        chunk = list(data3.get("results") or [])
        if not chunk:
            break
        all_results.extend(chunk)
        last_paging = dict(data3.get("paging") or last_paging)
        offset += len(chunk)
        if len(chunk) < lim:
            break
        if total is not None and len(all_results) >= total:
            break

    return {"results": all_results, "paging": last_paging}
