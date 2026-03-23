"""Збір нод з dre_rules і атомарний upsert у БД."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

from django.db import transaction

from ..models import DesignTreeRuleSnapshot, SnapshotNode, SnapshotNodeRule


def path_key_from_segments(segments: List[str]) -> str:
    raw = json.dumps(segments, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _rule_display_name(br: Dict[str, Any]) -> str:
    n = br.get("rule_name")
    if n is not None and str(n).strip():
        return str(n).strip()[:512]
    rule = br.get("rule")
    if isinstance(rule, dict):
        rn = rule.get("name")
        if rn is not None and str(rn).strip():
            return str(rn).strip()[:512]
    return ""


def iter_nodes_with_dre_rules(
    node: Dict[str, Any],
    path_segments: Optional[List[str]] = None,
) -> Iterator[Dict[str, Any]]:
    """Обхід to_dict()-дерева: лише ноди з непорожнім dre_rules (за rule_id)."""
    path_segments = path_segments or []
    name = (node.get("name") or "?").strip() or "?"
    segs = path_segments + [name]
    rules_out: List[Dict[str, Any]] = []
    for br in node.get("dre_rules") or []:
        if not isinstance(br, dict):
            continue
        rid = br.get("rule_id")
        if rid is None:
            continue
        rid_s = str(rid).strip()
        if not rid_s:
            continue
        pfs = br.get("path_fields")
        if isinstance(pfs, list):
            fields = [str(x) for x in pfs if x is not None and str(x).strip()]
        else:
            pf = br.get("path_field")
            fields = [str(pf).strip()] if pf is not None and str(pf).strip() else []
        rules_out.append(
            {
                "rule_id": rid_s[:128],
                "rule_name": _rule_display_name(br),
                "path_fields": fields,
            }
        )
    if rules_out:
        try:
            lvl = int(node.get("level") or 0)
        except (TypeError, ValueError):
            lvl = 0
        if lvl < 0:
            lvl = 0
        if lvl > 65535:
            lvl = 65535
        yield {
            "path_segments": segs,
            "node_name": name[:512],
            "level": lvl,
            "rules": rules_out,
        }
    for ch in node.get("children") or []:
        if isinstance(ch, dict):
            yield from iter_nodes_with_dre_rules(ch, segs)


def list_persisted_artifact_names(
    org_id: str,
    dre_company_id: str,
    artifact_names: List[str],
) -> Set[str]:
    """Множина artifact_name, для яких уже є зріз у БД."""
    org_id = (org_id or "").strip()
    dre_company_id = (dre_company_id or "").strip()
    names = [a.strip() for a in artifact_names if (a or "").strip()]
    if not org_id or not dre_company_id or not names:
        return set()
    return set(
        DesignTreeRuleSnapshot.objects.filter(
            org_id=org_id,
            dre_company_id=dre_company_id,
            artifact_name__in=names,
        ).values_list("artifact_name", flat=True)
    )


@transaction.atomic
def persist_design_tree_rules(
    org_id: str,
    dre_company_id: str,
    artifact_name: str,
    root_dict: Dict[str, Any],
) -> Tuple[DesignTreeRuleSnapshot, int, int]:
    """
    Створює або оновлює зріз: видаляє старі ноди з каскадом і записує поточний набір.
    Повертає (snapshot, node_count, rule_link_count).
    """
    org_id = (org_id or "").strip()
    dre_company_id = (dre_company_id or "").strip()
    artifact_name = (artifact_name or "").strip()
    if not org_id or not dre_company_id or not artifact_name:
        raise ValueError("org_id, dre_company_id та artifact_name обов'язкові.")
    if not root_dict or not isinstance(root_dict, dict):
        raise ValueError("root має бути об'єктом дерева.")
    nodes_payload = list(iter_nodes_with_dre_rules(root_dict, []))
    if not nodes_payload:
        raise ValueError("Немає нод із прилінкованими Document rules для збереження.")

    snap, _created = DesignTreeRuleSnapshot.objects.update_or_create(
        org_id=org_id,
        dre_company_id=dre_company_id,
        artifact_name=artifact_name,
        defaults={},
    )
    SnapshotNode.objects.filter(snapshot=snap).delete()

    node_count = 0
    rule_count = 0
    for n in nodes_payload:
        pk = path_key_from_segments(n["path_segments"])
        sn = SnapshotNode.objects.create(
            snapshot=snap,
            path_key=pk,
            path_segments=json.dumps(n["path_segments"], ensure_ascii=True),
            node_name=n["node_name"],
            level=n["level"],
        )
        node_count += 1
        for r in n["rules"]:
            SnapshotNodeRule.objects.create(
                node=sn,
                rule_id=r["rule_id"],
                rule_name=r.get("rule_name") or "",
                path_fields=json.dumps(r.get("path_fields") or [], ensure_ascii=True),
            )
            rule_count += 1
    return snap, node_count, rule_count


def delete_design_tree_rules_snapshot(
    org_id: str,
    dre_company_id: str,
    artifact_name: str,
) -> int:
    """Повертає кількість видалених зрізів (0 або 1)."""
    org_id = (org_id or "").strip()
    dre_company_id = (dre_company_id or "").strip()
    artifact_name = (artifact_name or "").strip()
    if not org_id or not dre_company_id or not artifact_name:
        return 0
    deleted, _ = DesignTreeRuleSnapshot.objects.filter(
        org_id=org_id,
        dre_company_id=dre_company_id,
        artifact_name=artifact_name,
    ).delete()
    return deleted
