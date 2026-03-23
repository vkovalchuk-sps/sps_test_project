"""
Звіт по деревах дизайну з прилінкованими Document rules (Excel / JSON).
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .build_design_trees import build_design_tree_blocks_parallel
from .dre import load_all_document_rules_for_dre_company
from .identity import fetch_org_name_from_identity
from .transformation_designer import fetch_packages_raw, summarize_designs_from_payload


def _document_type_label(pvs: Any) -> str:
    if not isinstance(pvs, dict):
        return ""
    parts: List[str] = []
    doc = pvs.get("document")
    fmt = pvs.get("format")
    ver = pvs.get("version")
    if doc is not None and str(doc).strip():
        parts.append(str(doc).strip())
    if fmt is not None and str(fmt).strip():
        parts.append(str(fmt).strip())
    if ver is not None and str(ver).strip():
        parts.append(f"v{ver}".strip())
    return " / ".join(parts) if parts else ""


def _direct_rule_ids_ordered(node: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for br in node.get("dre_rules") or []:
        if not isinstance(br, dict):
            continue
        rid = str(br.get("rule_id") or "").strip()
        if rid and rid not in seen:
            seen.add(rid)
            out.append(rid)
    return out


def _subtree_rule_ids(node: Dict[str, Any]) -> Set[str]:
    s = set(_direct_rule_ids_ordered(node))
    for ch in node.get("children") or []:
        if isinstance(ch, dict):
            s |= _subtree_rule_ids(ch)
    return s


def _flatten_preorder(node: Dict[str, Any], path_names: List[str]) -> List[Tuple[str, Dict[str, Any]]]:
    name = (node.get("name") or "?").strip() or "?"
    cur = path_names + [name]
    path_str = "/".join(cur)
    out: List[Tuple[str, Dict[str, Any]]] = [(path_str, node)]
    for ch in node.get("children") or []:
        if isinstance(ch, dict):
            out.extend(_flatten_preorder(ch, cur))
    return out


def rows_for_design_block(
    org_id: str,
    org_name: Optional[str],
    dre_company_id: str,
    artifact_name: str,
    document_type: str,
    root: Optional[Dict[str, Any]],
    error: Optional[str],
) -> List[Dict[str, Any]]:
    base = {
        "org_id": org_id,
        "org_name": org_name or "",
        "dre_company_id": dre_company_id,
        "design_name": artifact_name,
        "document_type": document_type,
    }
    if error:
        return [
            {
                **base,
                "node_path": "",
                "direct_rule_count": 0,
                "direct_rule_ids": "",
                "subtree_rule_count": 0,
                "has_direct_dr": False,
                "notes": error,
            }
        ]
    if not root or not isinstance(root, dict):
        return [
            {
                **base,
                "node_path": "",
                "direct_rule_count": 0,
                "direct_rule_ids": "",
                "subtree_rule_count": 0,
                "has_direct_dr": False,
                "notes": "немає дерева",
            }
        ]
    rows: List[Dict[str, Any]] = []
    for path_str, node in _flatten_preorder(root, []):
        direct = _direct_rule_ids_ordered(node)
        sub = _subtree_rule_ids(node)
        rows.append(
            {
                **base,
                "node_path": path_str,
                "direct_rule_count": len(direct),
                "direct_rule_ids": ",".join(direct),
                "subtree_rule_count": len(sub),
                "has_direct_dr": len(direct) > 0,
                "notes": "",
            }
        )
    return rows


def build_rows_for_organization(
    org_id: str,
    dre_company_id: str,
    access_token: str,
    rules: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Повертає (рядки звіту, partnerships_error або None).
    rules — якщо вже завантажені (спільний набір для одного dre_company_id).
    """
    oid = (org_id or "").strip()
    dre = (dre_company_id or "").strip()
    if not oid or not dre:
        return [], None

    org_name = fetch_org_name_from_identity(oid, access_token=access_token)

    if rules is None:
        rules, ps_err = load_all_document_rules_for_dre_company(
            dre, access_token=access_token
        )
    else:
        ps_err = None

    try:
        raw = fetch_packages_raw(org_id=oid, access_token=access_token)
        summary = summarize_designs_from_payload(oid, raw)
    except Exception as exc:
        return [
            {
                "org_id": oid,
                "org_name": org_name or "",
                "dre_company_id": dre,
                "design_name": "",
                "document_type": "",
                "node_path": "",
                "direct_rule_count": 0,
                "direct_rule_ids": "",
                "subtree_rule_count": 0,
                "has_direct_dr": False,
                "notes": str(exc),
            }
        ], ps_err

    designs = summary.get("designs") or []
    doc_type_by_artifact: Dict[str, str] = {}
    artifact_names: List[str] = []
    for d in designs:
        if not isinstance(d, dict):
            continue
        an = (d.get("artifact_name") or "").strip()
        if not an:
            continue
        artifact_names.append(an)
        doc_type_by_artifact[an] = _document_type_label(d.get("prod_viewed_schema"))

    blocks, _ = build_design_tree_blocks_parallel(
        oid,
        artifact_names,
        rules,
        access_token=access_token,
    )

    all_rows: List[Dict[str, Any]] = []
    for block in blocks:
        an = (block.get("artifact_name") or "").strip()
        all_rows.extend(
            rows_for_design_block(
                oid,
                org_name,
                dre,
                an,
                doc_type_by_artifact.get(an, ""),
                block.get("root") if isinstance(block.get("root"), dict) else None,
                block.get("error"),
            )
        )
    return all_rows, ps_err


def build_rows_multi_org_pairs(
    org_dre_pairs: List[Tuple[str, str]],
    access_token: str,
) -> List[Dict[str, Any]]:
    """
    Пари (org_id, dre_company_id) у заданому порядку.
    Правила DRE кешуються по dre_company_id, щоб не дублювати HTTP-запити.
    """
    rules_cache: Dict[str, List[Dict[str, Any]]] = {}
    combined: List[Dict[str, Any]] = []
    for oid, dre in org_dre_pairs:
        oid = (oid or "").strip()
        dre = (dre or "").strip()
        if not oid or not dre:
            continue
        if dre not in rules_cache:
            rules_cache[dre], _ = load_all_document_rules_for_dre_company(
                dre, access_token=access_token
            )
        rules = rules_cache[dre]
        part, _ = build_rows_for_organization(oid, dre, access_token, rules=rules)
        combined.extend(part)
    return combined


def build_rows_multi_org(
    org_ids: List[str],
    dre_company_id: str,
    access_token: str,
) -> List[Dict[str, Any]]:
    """Кілька org з одним dre_company_id; правила DRE завантажуються один раз на унікальний id."""
    dre = (dre_company_id or "").strip()
    if not org_ids or not dre:
        return []
    pairs = [(oid, dre) for oid in org_ids]
    return build_rows_multi_org_pairs(pairs, access_token)


_FILL_DR = PatternFill(
    start_color="FFF3E0", end_color="FFF3E0", fill_type="solid"
)  # light orange
_FONT_PATH_DR = Font(color="B71C1C", bold=True)
_FONT_NORMAL = Font()
_HEADER_FONT = Font(bold=True)


def workbook_from_rows(rows: List[Dict[str, Any]]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Design rules report"
    titles = [
        "org_id",
        "org_name",
        "Document rules company id",
        "design_name",
        "document_type",
        "node_path",
        "direct_rule_count",
        "direct_rule_ids",
        "subtree_rule_count",
        "notes",
    ]
    for col, title in enumerate(titles, start=1):
        c = ws.cell(row=1, column=col, value=title)
        c.font = _HEADER_FONT
        c.alignment = Alignment(vertical="center", wrap_text=True)

    for r_idx, row in enumerate(rows, start=2):
        values = [
            row.get("org_id", ""),
            row.get("org_name", ""),
            row.get("dre_company_id", ""),
            row.get("design_name", ""),
            row.get("document_type", ""),
            row.get("node_path", ""),
            row.get("direct_rule_count", 0),
            row.get("direct_rule_ids", ""),
            row.get("subtree_rule_count", 0),
            row.get("notes", ""),
        ]
        has_dr = bool(row.get("has_direct_dr"))
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=r_idx, column=col_idx, value=val)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if has_dr:
                cell.fill = _FILL_DR
                if col_idx == 6:
                    cell.font = _FONT_PATH_DR
                else:
                    cell.font = _FONT_NORMAL
    for col in range(1, len(titles) + 1):
        letter = get_column_letter(col)
        ws.column_dimensions[letter].width = min(48, 14 + (4 if col == 6 else 0))
    ws.freeze_panes = "A2"
    return wb


def rows_to_xlsx_bytes(rows: List[Dict[str, Any]]) -> bytes:
    wb = workbook_from_rows(rows)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def rows_to_json_payload(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    out_rows = []
    for r in rows:
        out_rows.append(
            {
                "org_id": r.get("org_id"),
                "org_name": r.get("org_name"),
                "dre_company_id": r.get("dre_company_id"),
                "design_name": r.get("design_name"),
                "document_type": r.get("document_type"),
                "node_path": r.get("node_path"),
                "direct_rule_count": r.get("direct_rule_count"),
                "direct_rule_ids": r.get("direct_rule_ids"),
                "subtree_rule_count": r.get("subtree_rule_count"),
                "has_direct_dr": r.get("has_direct_dr"),
                "notes": r.get("notes"),
            }
        )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "row_count": len(out_rows),
        "rows": out_rows,
    }
