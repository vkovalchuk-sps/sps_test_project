"""Побудова дерев дизайну + прикріплення Document rules (паралельно)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from . import design_tree as _design_tree
from . import dre_rule_attach as _dra
from .parallel import map_parallel_ordered
from .transformation_designer import fetch_package_contents_raw


def build_design_tree_blocks_parallel(
    org_id: str,
    artifact_names: List[str],
    rules: List[Dict[str, Any]],
    *,
    access_token: str,
    max_workers: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], Set[Tuple[str, str]]]:
    """
    Паралельне завантаження contents + побудова дерев та прикріплення rules.
    Повертає (blocks у порядку artifact_names, об'єднану множину attach для orphan-логіки).
    """
    oid = (org_id or "").strip()
    tok = access_token

    def work(name: str) -> Tuple[Dict[str, Any], Set[Tuple[str, str]]]:
        pkg = (name or "").strip()
        if not pkg:
            return (
                {
                    "artifact_name": name or "",
                    "root": None,
                    "error": "artifact_name порожній",
                    "linked_rule_count": 0,
                },
                set(),
            )
        try:
            contents = fetch_package_contents_raw(oid, pkg, access_token=tok)
            des = _design_tree.build_design_from_contents_payload(oid, pkg, contents)
            att = _dra.attach_all_rules_to_tree(des.root, rules)
            root_dict = des.root.to_dict()
            block = {
                "artifact_name": pkg,
                "root": root_dict,
                "error": None,
                "linked_rule_count": _dra.count_unique_dre_rules_in_tree_dict(
                    root_dict
                ),
            }
            return block, att
        except Exception as exc:
            return (
                {
                    "artifact_name": pkg,
                    "root": None,
                    "error": str(exc),
                    "linked_rule_count": 0,
                },
                set(),
            )

    pairs: List[Tuple[Dict[str, Any], Set[Tuple[str, str]]]] = map_parallel_ordered(
        work,
        artifact_names,
        max_workers=max_workers,
    )
    blocks = [p[0] for p in pairs]
    combined: Set[Tuple[str, str]] = set()
    for p in pairs:
        combined |= p[1]
    return blocks, combined
