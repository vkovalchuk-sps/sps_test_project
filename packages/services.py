"""Клієнт SPS Transformation Designer + нормалізація полів з results."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import requests
from django.conf import settings

API_BASE = (
    "https://integration.api.sps-internal.com/trading-partner/transformation-designer/v2"
)
DRE_API_BASE = "https://integration.api.sps-internal.com/dre/v2"


def fetch_identity_org_raw(
    org_id: str,
    *,
    access_token: str,
) -> Dict[str, Any]:
    """GET {SPS_IDENTITY_BASE}/identity/orgs/{org_id}/ — профіль організації (JSON)."""
    from oauth import get_access_token

    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id для Identity API порожній")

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
        raise RuntimeError("Identity org API: очікувався JSON-об'єкт")
    return data


def parse_org_name_from_identity_payload(payload: Dict[str, Any]) -> Optional[str]:
    """Назва організації — поле organization_name у відповіді Identity API."""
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
    """Ім'я організації з Identity; при помилці — None (packages/DRE логіка не ламається)."""
    try:
        raw = fetch_identity_org_raw(org_id, access_token=access_token)
        return parse_org_name_from_identity_payload(raw)
    except Exception:
        return None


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


def fetch_dre_companies_by_name(
    name: str,
    *,
    access_token: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """GET /dre/v2/companies?name=…&limit=… (той самий Bearer, що й Transformation Designer)."""
    from oauth import get_access_token

    q = (name or "").strip()
    if not q:
        raise ValueError("name для DRE companies порожній")

    token = access_token or get_access_token()
    url = f"{DRE_API_BASE}/companies"
    r = requests.get(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        params={"name": q, "limit": limit},
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"DRE API {r.status_code}: {r.text[:2000]}")
    return r.json()


def match_dre_company_id(payload: Dict[str, Any], hub_name: str) -> Optional[str]:
    """
    Шукає в payload['results'] перший запис, у якого name збігається з hub_name
    без урахування регістру; повертає id.
    """
    want = hub_name.strip().lower()
    if not want:
        return None
    for unit in payload.get("results") or []:
        if not isinstance(unit, dict):
            continue
        n = unit.get("name")
        if n is None:
            continue
        if str(n).strip().lower() != want:
            continue
        cid = unit.get("id")
        if cid is None:
            continue
        s = str(cid).strip()
        if s:
            return s
    return None


def fetch_dre_partnership_detail_raw(
    partnership_id: str,
    *,
    access_token: Optional[str] = None,
) -> Dict[str, Any]:
    """GET /dre/v2/partnerships/{id} — partnership + rules (Document rules)."""
    from urllib.parse import quote

    from oauth import get_access_token

    pid = str(partnership_id or "").strip()
    if not pid:
        raise ValueError("partnership_id порожній")

    token = access_token or get_access_token()
    enc = quote(pid, safe="")
    url = f"{DRE_API_BASE}/partnerships/{enc}"
    r = requests.get(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"DRE partnership detail {r.status_code}: {r.text[:2000]}")
    return r.json()


def _party_pair(d: Any) -> Dict[str, Any]:
    if not isinstance(d, dict):
        return {"id": None, "name": None}
    return {"id": d.get("id"), "name": d.get("name")}


def _document_type_block(d: Any) -> Dict[str, Any]:
    if not isinstance(d, dict):
        return {
            "id": None,
            "name": None,
            "format": None,
            "version": None,
            "ediType": None,
        }
    return {
        "id": d.get("id"),
        "name": d.get("name"),
        "format": d.get("format"),
        "version": d.get("version"),
        "ediType": d.get("ediType"),
    }


def normalize_document_rule(rule: Dict[str, Any]) -> Dict[str, Any]:
    """
    Поля Document Rule (згідно зі специфікацією UI): плюс sender/receiver/documentType з відповіді API.
    """
    return {
        "id": rule.get("id"),
        "name": rule.get("name"),
        "type": rule.get("type"),
        "action": rule.get("action"),
        "parent": rule.get("parent"),
        "order": rule.get("order"),
        "criteria": rule.get("criteria"),
        "fieldToModify": rule.get("fieldToModify"),
        "newValue": rule.get("newValue"),
        "fieldToMatch": rule.get("fieldToMatch"),
        "setMatchRequired": rule.get("setMatchRequired"),
        "setValues": rule.get("setValues"),
        "modifiedBy": rule.get("modifiedBy"),
        "modifiedDateTime": rule.get("modifiedDateTime"),
        "sender": _party_pair(rule.get("sender")),
        "receiver": _party_pair(rule.get("receiver")),
        "documentType": _document_type_block(rule.get("documentType")),
    }


def normalize_partnership_detail(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Partnership + нормалізовані Document rules для JSON API / UI."""
    rules: List[Dict[str, Any]] = []
    for r in payload.get("rules") or []:
        if isinstance(r, dict):
            rules.append(normalize_document_rule(r))
    return {
        "id": payload.get("id"),
        "sender": _party_pair(payload.get("sender")),
        "receiver": _party_pair(payload.get("receiver")),
        "documentType": _document_type_block(payload.get("documentType")),
        "rules": rules,
    }


def fetch_partnership_detail_normalized(
    partnership_id: str,
    *,
    access_token: Optional[str] = None,
) -> Dict[str, Any]:
    raw = fetch_dre_partnership_detail_raw(
        partnership_id, access_token=access_token
    )
    return normalize_partnership_detail(raw)


def load_all_document_rules_for_dre_company(
    dre_company_id: Optional[str],
    *,
    access_token: str,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Усі нормалізовані Document rules з усіх partnerships DRE-компанії (дедуп по rule id).
    Повертає (rules, partnerships_error або None).
    """
    cid = (dre_company_id or "").strip()
    if not cid:
        return [], "dre_company_id порожній"

    bundle = load_partnerships_for_dre_company(cid, access_token=access_token)
    err_msg: Optional[str] = bundle.get("partnerships_error")
    partnerships = bundle.get("partnerships") or []
    merged: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    for p in partnerships:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or "").strip()
        if not pid:
            continue
        try:
            detail = fetch_partnership_detail_normalized(pid, access_token=access_token)
        except Exception:
            continue
        for r in detail.get("rules") or []:
            if not isinstance(r, dict):
                continue
            rid = str(r.get("id") or "").strip()
            if not rid or rid in seen_ids:
                continue
            seen_ids.add(rid)
            rc = dict(r)
            rc["_partnership_id"] = detail.get("id")
            merged.append(rc)
    return merged, err_msg if err_msg else None


def fetch_dre_partnerships_raw(
    dre_company_id: str,
    *,
    access_token: Optional[str] = None,
    limit: int = 100,
    is_sender: bool = True,
    is_receiver: bool = True,
) -> Dict[str, Any]:
    """GET /dre/v2/companies/{id}/partnerships?isSender=&isReceiver=&limit=."""
    from urllib.parse import quote

    from oauth import get_access_token

    cid = str(dre_company_id or "").strip()
    if not cid:
        raise ValueError("dre_company_id для partnerships порожній")

    token = access_token or get_access_token()
    enc = quote(cid, safe="")
    url = f"{DRE_API_BASE}/companies/{enc}/partnerships"
    r = requests.get(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        params={
            "isSender": str(is_sender).lower(),
            "isReceiver": str(is_receiver).lower(),
            "limit": limit,
        },
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"DRE partnerships API {r.status_code}: {r.text[:2000]}")
    return r.json()


def company_name_from_partnerships_raw(
    raw: Dict[str, Any], dre_company_id: str
) -> Optional[str]:
    """
    Ім'я компанії з results partnerships: сторона sender/receiver, у якої id збігається з dre_company_id.
    """
    cid = str(dre_company_id or "").strip()
    if not cid:
        return None
    for u in raw.get("results") or []:
        if not isinstance(u, dict):
            continue
        for role in ("sender", "receiver"):
            party = u.get(role)
            if not isinstance(party, dict):
                continue
            if str(party.get("id", "")).strip() != cid:
                continue
            n = party.get("name")
            if n is not None and str(n).strip():
                return str(n).strip()
    return None


def summarize_partnership_unit(unit: Dict[str, Any]) -> Dict[str, Any]:
    """Плоскі поля + sender/receiver/documentType (як у detail API) для рядка списку та UI."""
    sender = unit.get("sender") if isinstance(unit.get("sender"), dict) else {}
    receiver = unit.get("receiver") if isinstance(unit.get("receiver"), dict) else {}
    doc = unit.get("documentType") if isinstance(unit.get("documentType"), dict) else {}
    pid = unit.get("id")
    return {
        "id": str(pid).strip() if pid is not None else "",
        "sender_name": sender.get("name"),
        "receiver_name": receiver.get("name"),
        "document_name": doc.get("name"),
        "document_format": doc.get("format"),
        "document_version": doc.get("version"),
        "document_edi_type": doc.get("ediType"),
        "sender": _party_pair(unit.get("sender")),
        "receiver": _party_pair(unit.get("receiver")),
        "documentType": _document_type_block(unit.get("documentType")),
    }


def load_partnerships_for_dre_company(
    dre_company_id: Optional[str],
    *,
    access_token: str,
    limit: int = 100,
) -> Dict[str, Any]:
    """
    Повертає partnerships, partnerships_error, company_name (з results за id компанії).
    """
    out: Dict[str, Any] = {
        "partnerships": [],
        "partnerships_error": None,
        "company_name": None,
    }
    if not dre_company_id or not str(dre_company_id).strip():
        return out
    did = str(dre_company_id).strip()
    try:
        raw = fetch_dre_partnerships_raw(
            did,
            access_token=access_token,
            limit=limit,
        )
        out["company_name"] = company_name_from_partnerships_raw(raw, did)
        items: List[Dict[str, Any]] = []
        for u in raw.get("results") or []:
            if isinstance(u, dict):
                items.append(summarize_partnership_unit(u))
        out["partnerships"] = items
        return out
    except Exception as exc:
        out["partnerships_error"] = str(exc)
        return out


def resolve_dre_company_id_for_org_name(
    org_name: Optional[str],
    *,
    access_token: Optional[str] = None,
) -> Dict[str, Optional[str]]:
    """
    Повертає dre_company_id та dre_lookup_error (текст помилки або «не знайдено»).
    """
    from oauth import get_access_token

    out: Dict[str, Optional[str]] = {
        "dre_company_id": None,
        "dre_lookup_error": None,
    }
    if not org_name or not str(org_name).strip():
        return out

    hub = str(org_name).strip()
    token = access_token or get_access_token()
    try:
        raw = fetch_dre_companies_by_name(hub, access_token=token)
        cid = match_dre_company_id(raw, hub)
        if cid:
            out["dre_company_id"] = cid
            return out
        out["dre_lookup_error"] = (
            "У DRE results немає запису з таким name (без урахування регістру)."
        )
        return out
    except Exception as exc:
        out["dre_lookup_error"] = str(exc)
        return out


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


def fetch_multi_companies(
    org_ids: List[str],
    *,
    load_partnerships: bool = True,
    partnerships_dre_overrides: Optional[Dict[str, Optional[str]]] = None,
) -> List[Dict[str, Any]]:
    """
    Один access token на всі запити.
    load_partnerships=False — не викликати DRE partnerships (для головної HTML).
    partnerships_dre_overrides — лише при load_partnerships=True: override DRE id на org.
    """
    from oauth import get_access_token

    if not org_ids:
        return []

    token = get_access_token()
    out: List[Dict[str, Any]] = []
    for oid in org_ids:
        ovr: Optional[str] = None
        if partnerships_dre_overrides is not None and oid in partnerships_dre_overrides:
            ovr = partnerships_dre_overrides[oid]
        out.append(
            fetch_single_org_block(
                oid,
                access_token=token,
                partnerships_dre_company_id=ovr,
                load_partnerships=load_partnerships,
            )
        )
    return out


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
