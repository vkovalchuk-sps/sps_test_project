"""
Прикріплення Document rules до вузлів дерева дизайну за шляхами criteria / fieldToModify / fieldToMatch.
Слеші всередині `[...]` не ділять шлях; після виділення сегментів вміст `[...]` у кожному сегменті відкидається.
Послідовності `//` згортаються як один роздільник (як `/`).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .design_tree import DesignNode

RULE_PATH_FIELDS = ("criteria", "fieldToModify", "fieldToMatch")

_bracket_re = re.compile(r"\[.*?\]")
_slash_run_re = re.compile(r"/+")


def normalize_path_slashes(path: str) -> str:
    """Послідовності '/' згортаються в один; ведучі/кінцеві слеші прибираються (// як /)."""
    p = (path or "").strip()
    if not p:
        return ""
    p = _slash_run_re.sub("/", p)
    return p.strip("/")


def strip_brackets_from_segment(segment: str) -> str:
    s = (segment or "").strip()
    if not s:
        return ""
    return _bracket_re.sub("", s).strip()


def split_path_on_slashes_outside_brackets(path: str) -> List[str]:
    """Розбити по '/', ігнуючи слеші всередині `[...]` (умови в XPath-подібних шляхах)."""
    out: List[str] = []
    cur: List[str] = []
    depth = 0
    for ch in path:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        if ch == "/" and depth == 0:
            chunk = "".join(cur).strip()
            if chunk:
                out.append(chunk)
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        out.append(tail)
    return out


def path_to_segments(path: Optional[Any]) -> Optional[List[str]]:
    """
    Нормалізація слешів (// та кілька / → один рівень), потім розбиття по '/'
    лише поза квадратними дужками; у кожному сегменті вміст `[...]` відкидається.
    """
    if path is None:
        return None
    p = normalize_path_slashes(str(path).strip())
    if not p:
        return None
    parts: List[str] = []
    for raw_seg in split_path_on_slashes_outside_brackets(p):
        cleaned = strip_brackets_from_segment(raw_seg)
        if cleaned:
            parts.append(cleaned)
    return parts if parts else None


def node_matches_segment(node: DesignNode, segment: str) -> bool:
    if not segment:
        return False
    name = (node.name or "").strip()
    if name == segment:
        return True
    if name.startswith(segment + "["):
        return True
    return False


def find_node_for_path(root: DesignNode, segments: List[str]) -> Optional[DesignNode]:
    """
    Знайти вузол, що відповідає ланцюгу сегментів: перший збіг у pre-order,
    з якого вниз по дітях проходить увесь хвіст шляху.
    """
    if not segments:
        return None

    def walk(node: DesignNode) -> Optional[DesignNode]:
        if node_matches_segment(node, segments[0]):
            cur: Optional[DesignNode] = node
            for i in range(1, len(segments)):
                assert cur is not None
                nxt: Optional[DesignNode] = None
                for ch in cur.children:
                    if node_matches_segment(ch, segments[i]):
                        nxt = ch
                        break
                if nxt is None:
                    cur = None
                    break
                cur = nxt
            if cur is not None:
                return cur
        for ch in node.children:
            hit = walk(ch)
            if hit is not None:
                return hit
        return None

    return walk(root)


def _merge_rule_attachment(node: DesignNode, field: str, rule: Dict[str, Any]) -> None:
    """
    Один запис на (нода, rule_id): path_fields накопичує criteria / fieldToModify / fieldToMatch.
    """
    rid_str = str(rule.get("id") or "").strip()
    if not rid_str:
        return
    for entry in node.dre_rules:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("rule_id") or "").strip() != rid_str:
            continue
        pfs = entry.get("path_fields")
        if not isinstance(pfs, list):
            pfs = []
            old = entry.get("path_field")
            if isinstance(old, str) and old.strip():
                pfs.append(old.strip())
            entry.pop("path_field", None)
            entry["path_fields"] = pfs
        if field not in pfs:
            pfs.append(field)
        return
    node.dre_rules.append(
        {
            "rule_id": rule.get("id"),
            "rule_name": rule.get("name"),
            "rule": dict(rule),
            "path_fields": [field],
        }
    )


def attach_rule_paths_to_tree(
    root: DesignNode,
    rule: Dict[str, Any],
) -> Set[str]:
    """
    Для кожного непорожнього criteria / fieldToModify / fieldToMatch — цільовий вузол;
    той самий rule_id на одній ноді не дублюється, поля додаються в path_fields.
    Повертає множину полів, для яких знайшовся вузол.
    """
    matched_fields: Set[str] = set()
    for field in RULE_PATH_FIELDS:
        raw = rule.get(field)
        segs = path_to_segments(raw)
        if not segs:
            continue
        target = find_node_for_path(root, segs)
        if target is None:
            continue
        matched_fields.add(field)
        _merge_rule_attachment(target, field, rule)
    return matched_fields


def attach_all_rules_to_tree(
    root: DesignNode,
    rules: List[Dict[str, Any]],
) -> Set[Tuple[str, str]]:
    """
    Повертає множину (rule_id_str, path_field) для кожного успішного прикріплення.
    """
    attached: Set[Tuple[str, str]] = set()
    for rule in rules:
        rid = str(rule.get("id") or "")
        if not rid:
            continue
        fields_hit = attach_rule_paths_to_tree(root, rule)
        for f in fields_hit:
            attached.add((rid, f))
    return attached


def rule_is_orphan(
    rule: Dict[str, Any],
    globally_attached: Set[Tuple[str, str]],
) -> bool:
    """Правило «не оброблене», якщо жоден з наявних шляхів не прикріпився ні до однієї ноди."""
    rid = str(rule.get("id") or "")
    if not rid:
        return True
    had_any_path = False
    for field in RULE_PATH_FIELDS:
        if path_to_segments(rule.get(field)):
            had_any_path = True
            if (rid, field) in globally_attached:
                return False
    return True


def _unique_rule_ids_in_tree_dict(root: Optional[Dict[str, Any]]) -> Set[str]:
    """Унікальні rule_id серед усіх dre_rules у піддереві."""
    ids: Set[str] = set()
    if not root or not isinstance(root, dict):
        return ids
    for br in root.get("dre_rules") or []:
        if isinstance(br, dict):
            rid = str(br.get("rule_id") or "").strip()
            if rid:
                ids.add(rid)
    for ch in root.get("children") or []:
        if isinstance(ch, dict):
            ids |= _unique_rule_ids_in_tree_dict(ch)
    return ids


def count_unique_dre_rules_in_tree_dict(root: Optional[Dict[str, Any]]) -> int:
    """Кількість різних Document rule (за rule_id) у піддереві, без повторів між нодами."""
    return len(_unique_rule_ids_in_tree_dict(root))
