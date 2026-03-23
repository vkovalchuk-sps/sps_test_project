"""Збірка блоків org (packages + DRE + partnerships), multi-org, парсинг query."""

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
    Звіт /api/design/trees/rules/report/: лише повторювані org_id та dre_company_id
    (без org_ids / dre_company_ids і без кількох id через кому в одному значенні).
    """
    if (get.get("org_ids") or "").strip():
        return (
            "Параметр org_ids не підтримується; використовуйте кілька org_id=… "
            "з окремим значенням у кожному."
        )
    if (get.get("dre_company_ids") or "").strip():
        return (
            "Параметр dre_company_ids не підтримується; використовуйте кілька "
            "dre_company_id=… з окремим значенням у кожному."
        )
    for x in get.getlist("org_id"):
        s = str(x).strip() if x is not None else ""
        if s and "," in s:
            return (
                "У кожному org_id має бути одне значення без коми; використовуйте "
                "кілька параметрів org_id=…"
            )
    for x in get.getlist("dre_company_id"):
        s = str(x).strip() if x is not None else ""
        if s and "," in s:
            return (
                "У кожному dre_company_id має бути одне значення без коми; використовуйте "
                "кілька параметрів dre_company_id=…"
            )
    return None


def parse_report_org_ids_from_get(get: Any) -> List[str]:
    """Лише повторюваний org_id= (без org_ids); дедуплікація; інакше SPS_ORG_ID з .env."""
    ids: List[str] = []
    for x in get.getlist("org_id"):
        if x and str(x).strip():
            ids.append(str(x).strip())
    ids = dedupe_preserve_order(ids)
    if not ids:
        default = (settings.SPS_ORG_ID or "").strip()
        if default:
            ids = [default]
    return ids


def parse_report_dre_company_ids_from_get(get: Any) -> List[str]:
    """Лише повторюваний dre_company_id= (без dre_company_ids); порядок зберігається."""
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
    DRF Request.query_params: кілька ?org_id=a&org_id=b або ?org_ids=a,b,c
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
        default = (settings.SPS_ORG_ID or "").strip()
        if default:
            ids = [default]
    return ids


def parse_org_ids_from_get(get) -> List[str]:
    """Django request.GET (HTML-форма)."""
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
        default = (settings.SPS_ORG_ID or "").strip()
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
    Один SPS org_id: packages + DRE company; за load_partnerships — ще partnerships.

    partnerships_dre_company_id — override для запиту partnerships (лише якщо load_partnerships).
    У відповіді partnerships_dre_company_id — id для поля вводу (при load_partnerships=False лише авто з orgName).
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
            "error": "org_id порожній",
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
    Один access token на всі запити; org-и обробляються паралельно (ThreadPoolExecutor).
    load_partnerships=False — не викликати DRE partnerships (для головної HTML).
    partnerships_dre_overrides — лише при load_partnerships=True: override DRE id на org.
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
    """Один org: designs з packages + orgName з Identity + paging."""
    from oauth import get_access_token

    oid = (org_id or settings.SPS_ORG_ID or "").strip()
    token = get_access_token()
    org_name = fetch_org_name_from_identity(oid, access_token=token)
    raw = fetch_packages_raw(org_id=oid, access_token=token)
    out = summarize_designs_from_payload(oid, raw)
    out["orgName"] = org_name
    out["paging"] = raw.get("paging")
    out["raw_results_count"] = len(raw.get("results") or [])
    return out
