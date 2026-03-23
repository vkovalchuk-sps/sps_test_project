"""Build design trees + attach Document rules (parallel)."""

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
    Parallel contents fetch + tree build and rule attachment.
    Returns (blocks in artifact_names order, merged attach set for orphan logic).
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
                    "error": "artifact_name is empty",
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


def flatten_tree_nodes_with_rules(
    artifact_name: str,
    root: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Flat pre-order: each node with node_path and dre_rules (as in to_dict())."""
    if not root or not isinstance(root, dict):
        return []
    rows: List[Dict[str, Any]] = []

    def walk(n: Dict[str, Any], path_names: List[str]) -> None:
        name = (n.get("name") or "?").strip() or "?"
        cur = path_names + [name]
        path_str = "/".join(cur)
        rows.append(
            {
                "artifact_name": artifact_name,
                "node_path": path_str,
                "level": n.get("level"),
                "dre_rules": list(n.get("dre_rules") or []),
            }
        )
        for ch in n.get("children") or []:
            if isinstance(ch, dict):
                walk(ch, cur)

    walk(root, [])
    return rows


def build_design_trees_rules_api_payload(
    org_id: str,
    dre_company_id: str,
    *,
    access_token: str,
) -> Dict[str, Any]:
    """
    Same data source as HTML /design/trees/rules/: trees with DR, flat node list, orphan rules.
    """
    from .db_operations import list_persisted_artifact_names
    from .dre import load_all_document_rules_for_dre_company
    from .identity import fetch_org_name_from_identity
    from .transformation_designer import fetch_packages_raw, summarize_designs_from_payload

    oid = (org_id or "").strip()
    dre = (dre_company_id or "").strip()
    if not oid or not dre:
        raise ValueError("org_id and dre_company_id are required.")

    org_name = fetch_org_name_from_identity(oid, access_token=access_token)
    rules, ps_err = load_all_document_rules_for_dre_company(
        dre, access_token=access_token
    )
    raw = fetch_packages_raw(org_id=oid, access_token=access_token)
    summary = summarize_designs_from_payload(oid, raw)
    designs = summary.get("designs") or []
    artifact_names = [
        (d.get("artifact_name") or "").strip()
        for d in designs
        if (d.get("artifact_name") or "").strip()
    ]
    blocks, globally_attached = build_design_tree_blocks_parallel(
        oid,
        artifact_names,
        rules,
        access_token=access_token,
    )
    saved = list_persisted_artifact_names(oid, dre, artifact_names)

    designs_out: List[Dict[str, Any]] = []
    nodes: List[Dict[str, Any]] = []
    for block in blocks:
        an = (block.get("artifact_name") or "").strip()
        designs_out.append(
            {
                "artifact_name": block.get("artifact_name"),
                "root": block.get("root"),
                "error": block.get("error"),
                "linked_rule_count": block.get("linked_rule_count", 0),
                "persisted_in_db": an in saved,
            }
        )
        root = block.get("root")
        if isinstance(root, dict):
            nodes.extend(flatten_tree_nodes_with_rules(an, root))

    orphan_rules = [
        r for r in rules if _dra.rule_is_orphan(r, globally_attached)
    ]

    return {
        "org_id": oid,
        "org_name": org_name,
        "dre_company_id": dre,
        "partnerships_load_error": ps_err,
        "designs": designs_out,
        "nodes": nodes,
        "orphan_rules": orphan_rules,
    }
