"""Build org blocks (packages + DRE + partnerships), multi-org, query parsing."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.conf import settings

from .dre import load_partnerships_for_dre_company, resolve_dre_company_id_for_org_name
from .identity import fetch_org_name_from_identity
from .parallel import map_parallel_ordered
from .transformation_designer import fetch_packages_raw, summarize_designs_from_payload


def dedupe_preserve_order(ids: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for x in ids:
        s = (x or "").strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def report_rules_get_query_error(get: Any) -> Optional[str]:
    """
    GET /api/design/trees/rules/report/ and GET /api/design/trees/rules/: only repeated
    org_id and dre_company_id (no org_ids / dre_company_ids and no multiple ids in one
    comma-separated value).
    """
    if (get.get("org_ids") or "").strip():
        return (
            "Parameter org_ids is not supported; use multiple org_id=… "
            "with a separate value each time."
        )
    if (get.get("dre_company_ids") or "").strip():
        return (
            "Parameter dre_company_ids is not supported; use multiple "
            "dre_company_id=… with a separate value each time."
        )
    for x in get.getlist("org_id"):
        s = str(x).strip() if x is not None else ""
        if s and "," in s:
            return (
                "Each org_id must be a single value without commas; use "
                "multiple org_id=… parameters."
            )
    for x in get.getlist("dre_company_id"):
        s = str(x).strip() if x is not None else ""
        if s and "," in s:
            return (
                "Each dre_company_id must be a single value without commas; use "
                "multiple dre_company_id=… parameters."
            )
    return None


def parse_report_org_ids_from_get(get: Any) -> List[str]:
    """Only repeated org_id= (no org_ids); dedupe; else DEFAULT_ORG_ID from .env."""
    ids: List[str] = []
    for x in get.getlist("org_id"):
        if x and str(x).strip():
            ids.append(str(x).strip())
    ids = dedupe_preserve_order(ids)
    if not ids:
        default = (settings.DEFAULT_ORG_ID or "").strip()
        if default:
            ids = [default]
    return ids


def parse_report_dre_company_ids_from_get(get: Any) -> List[str]:
    """Only repeated dre_company_id= (no dre_company_ids); order preserved."""
    out: List[str] = []
    for x in get.getlist("dre_company_id"):
        if x is None:
            continue
        s = str(x).strip()
        if s:
            out.append(s)
    return out


def parse_org_ids_from_query_params(query_params) -> List[str]:
    """
    DRF Request.query_params: multiple ?org_id=a&org_id=b or ?org_ids=a,b,c
    """
    ids: List[str] = []
    for x in query_params.getlist("org_id"):
        if x and str(x).strip():
            ids.append(str(x).strip())
    raw_ids = (query_params.get("org_ids") or "").strip()
    if raw_ids:
        for part in raw_ids.replace(",", "\n").split("\n"):
            p = part.strip()
            if p:
                ids.append(p)
    ids = dedupe_preserve_order(ids)
    if not ids:
        default = (settings.DEFAULT_ORG_ID or "").strip()
        if default:
            ids = [default]
    return ids


def parse_org_ids_from_get(get) -> List[str]:
    """Django request.GET (HTML form)."""
    ids: List[str] = []
    for x in get.getlist("org_id"):
        if x and str(x).strip():
            ids.append(str(x).strip())
    raw = (get.get("org_ids") or "").strip()
    if raw:
        for part in raw.replace(",", "\n").split("\n"):
            p = part.strip()
            if p:
                ids.append(p)
    ids = dedupe_preserve_order(ids)
    if not ids:
        default = (settings.DEFAULT_ORG_ID or "").strip()
        if default:
            ids = [default]
    return ids


def fetch_single_org_block(
    org_id: str,
    *,
    access_token: str,
    partnerships_dre_company_id: Optional[str] = None,
    load_partnerships: bool = True,
) -> Dict[str, Any]:
    """
    One SPS org_id: packages + DRE company; if load_partnerships — also partnerships.

    partnerships_dre_company_id — override for partnerships request (only if load_partnerships).
    Response partnerships_dre_company_id — id for input field (if load_partnerships=False only auto from orgName).
    """
    oid = (org_id or "").strip()
    if not oid:
        return {
            "org_id": "",
            "orgName": None,
            "designs": [],
            "dre_company_id": None,
            "dre_lookup_error": None,
            "partnerships_dre_company_id": None,
            "partnerships": [],
            "partnerships_error": None,
            "partnerships_company_name": None,
            "paging": None,
            "error": "org_id is empty",
        }
    org_name = fetch_org_name_from_identity(oid, access_token=access_token)
    try:
        raw = fetch_packages_raw(org_id=oid, access_token=access_token)
        block = summarize_designs_from_payload(oid, raw)
        block["orgName"] = org_name
        dre = resolve_dre_company_id_for_org_name(
            org_name, access_token=access_token
        )
        block["dre_company_id"] = dre["dre_company_id"]
        block["dre_lookup_error"] = dre["dre_lookup_error"]
        resolved = (block["dre_company_id"] or "").strip() or None
        override = (partnerships_dre_company_id or "").strip() or None
        if load_partnerships:
            effective = override or resolved
            block["partnerships_dre_company_id"] = effective
            ps = load_partnerships_for_dre_company(
                effective, access_token=access_token
            )
            block["partnerships"] = ps["partnerships"]
            block["partnerships_error"] = ps["partnerships_error"]
            block["partnerships_company_name"] = ps.get("company_name")
        else:
            block["partnerships_dre_company_id"] = resolved
            block["partnerships"] = []
            block["partnerships_error"] = None
            block["partnerships_company_name"] = None
        block["paging"] = raw.get("paging")
        block["error"] = None
        return block
    except Exception as exc:
        return {
            "org_id": oid,
            "orgName": org_name,
            "designs": [],
            "dre_company_id": None,
            "dre_lookup_error": None,
            "partnerships_dre_company_id": None,
            "partnerships": [],
            "partnerships_error": None,
            "partnerships_company_name": None,
            "paging": None,
            "error": str(exc),
        }


def _fetch_single_org_for_multi(
    oid: str,
    *,
    token: str,
    load_partnerships: bool,
    ovr_map: Optional[Dict[str, Optional[str]]],
) -> Dict[str, Any]:
    ovr: Optional[str] = None
    if ovr_map is not None and oid in ovr_map:
        ovr = ovr_map[oid]
    return fetch_single_org_block(
        oid,
        access_token=token,
        partnerships_dre_company_id=ovr,
        load_partnerships=load_partnerships,
    )


def fetch_multi_companies(
    org_ids: List[str],
    *,
    load_partnerships: bool = True,
    partnerships_dre_overrides: Optional[Dict[str, Optional[str]]] = None,
) -> List[Dict[str, Any]]:
    """
    One access token for all requests; orgs processed in parallel (ThreadPoolExecutor).
    load_partnerships=False — do not call DRE partnerships (main HTML).
    partnerships_dre_overrides — only when load_partnerships=True: override DRE id per org.
    """
    from oauth import get_access_token

    if not org_ids:
        return []

    token = get_access_token()

    def worker(oid: str) -> Dict[str, Any]:
        return _fetch_single_org_for_multi(
            oid,
            token=token,
            load_partnerships=load_partnerships,
            ovr_map=partnerships_dre_overrides,
        )

    return map_parallel_ordered(worker, org_ids)


def fetch_summarized(org_id: Optional[str] = None) -> Dict[str, Any]:
    """One org: designs from packages + orgName from Identity + paging."""
    from oauth import get_access_token

    oid = (org_id or settings.DEFAULT_ORG_ID or "").strip()
    token = get_access_token()
    org_name = fetch_org_name_from_identity(oid, access_token=token)
    raw = fetch_packages_raw(org_id=oid, access_token=token)
    out = summarize_designs_from_payload(oid, raw)
    out["orgName"] = org_name
    out["paging"] = raw.get("paging")
    out["raw_results_count"] = len(raw.get("results") or [])
    return out
