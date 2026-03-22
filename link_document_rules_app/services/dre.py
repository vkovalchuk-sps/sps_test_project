"""DRE API: companies, partnerships, Document rules."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import requests

from .constants import DRE_API_BASE
from .parallel import map_parallel_ordered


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


def _fetch_partnership_detail_normalized_safe(
    partnership_id: str,
    *,
    access_token: str,
) -> Optional[Dict[str, Any]]:
    try:
        return fetch_partnership_detail_normalized(
            partnership_id, access_token=access_token
        )
    except Exception:
        return None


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
    pids: List[str] = []
    for p in partnerships:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or "").strip()
        if pid:
            pids.append(pid)
    merged: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    tok = access_token

    def _load_one(pid: str) -> Optional[Dict[str, Any]]:
        return _fetch_partnership_detail_normalized_safe(pid, access_token=tok)

    details_list = map_parallel_ordered(_load_one, pids)
    for detail in details_list:
        if not detail:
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
