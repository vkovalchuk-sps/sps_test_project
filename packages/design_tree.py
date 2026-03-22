"""Модель дерева дизайну (sps-view): Design + DesignNode."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class DesignNode:
    """Вузол дерева дизайну."""

    __slots__ = ("name", "level", "parent", "children", "dre_rules")

    def __init__(
        self,
        name: str,
        level: int,
        parent: Optional[DesignNode],
        *,
        dre_rules: Optional[List[Any]] = None,
    ) -> None:
        self.name = name
        self.level = level
        self.parent = parent
        self.children: List[DesignNode] = []
        self.dre_rules: List[Any] = list(dre_rules or [])

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "level": self.level,
            "parent_name": self.parent.name if self.parent else None,
            "dre_rules": list(self.dre_rules),
            "children": [c.to_dict() for c in self.children],
        }


class Design:
    """Дизайн пакета: кореневий вузол дерева + метадані."""

    __slots__ = ("org_id", "package_name", "root")

    def __init__(self, org_id: str, package_name: str, root: DesignNode) -> None:
        self.org_id = org_id
        self.package_name = package_name
        self.root = root

    def to_dict(self) -> Dict[str, Any]:
        return {
            "org_id": self.org_id,
            "package_name": self.package_name,
            "root": self.root.to_dict(),
        }


def _is_restriction(d: Dict[str, Any]) -> bool:
    return d.get("elementType") == "restriction"


def _is_item_attribute_node(d: Dict[str, Any]) -> bool:
    n = d.get("name")
    if n is None:
        return False
    return str(n).strip() == "ItemAttribute"


def _should_emit_node(d: Dict[str, Any], *, is_content_root: bool) -> bool:
    """У дереві лишаємо лише вузли з visible=true; restriction ніколи не додаємо."""
    if _is_item_attribute_node(d):
        return False
    if _is_restriction(d):
        return False
    if d.get("visible") is True:
        return True
    # корінь content часто без поля visible — показуємо один раз як контейнер
    if is_content_root and "visible" not in d:
        return True
    return False


def _label_for_dict(d: Dict[str, Any]) -> str:
    n = d.get("name")
    if n is not None and str(n).strip():
        return str(n)
    et = d.get("elementType")
    if et is not None and str(et).strip():
        tid = d.get("id")
        if tid is not None:
            return f"{et}[{tid}]"
        return str(et)
    dn = d.get("displayName")
    if dn is not None and str(dn).strip():
        return str(dn)
    tx = d.get("text")
    if tx is not None and str(tx).strip():
        t = str(tx).strip()
        return t[:80] + ("…" if len(t) > 80 else "")
    return "?"


def _expand_dict_to_nodes(
    d: Dict[str, Any],
    level: int,
    parent: Optional[DesignNode],
    *,
    is_content_root: bool,
) -> List[DesignNode]:
    """
    Будує список нод (0..N): для restriction / ItemAttribute / visible≠true піднімаємо дітей,
    не створюючи сам вузол (крім кореня content без поля visible).
    """
    if _should_emit_node(d, is_content_root=is_content_root):
        node = DesignNode(_label_for_dict(d), level, parent)
        for child in d.get("children") or []:
            if isinstance(child, dict):
                for sub in _expand_dict_to_nodes(
                    child, level + 1, node, is_content_root=False
                ):
                    node.children.append(sub)
        for attr in d.get("attributes") or []:
            if isinstance(attr, dict):
                for sub in _expand_dict_to_nodes(
                    attr, level + 1, node, is_content_root=False
                ):
                    node.children.append(sub)
        return [node]

    out: List[DesignNode] = []
    for child in d.get("children") or []:
        if isinstance(child, dict):
            out.extend(
                _expand_dict_to_nodes(child, level, parent, is_content_root=False)
            )
    for attr in d.get("attributes") or []:
        if isinstance(attr, dict):
            out.extend(
                _expand_dict_to_nodes(attr, level, parent, is_content_root=False)
            )
    return out


def _build_root_node(root_dict: Dict[str, Any]) -> DesignNode:
    parts = _expand_dict_to_nodes(
        root_dict, level=0, parent=None, is_content_root=True
    )
    if len(parts) == 1:
        return parts[0]
    root = DesignNode("(root)", 0, None)
    for ch in parts:
        ch.parent = root
        _shift_levels(ch, base=1)
        root.children.append(ch)
    return root


def _shift_levels(node: DesignNode, base: int) -> None:
    node.level = base
    for ch in node.children:
        _shift_levels(ch, base + 1)


def pick_sps_view_unit(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    for item in payload.get("results") or []:
        if item.get("fileType") == "sps-view":
            return item
    return None


def content_dict_from_sps_view_unit(unit: Dict[str, Any]) -> Dict[str, Any]:
    """
    Витягує корінь дерева з юніта sps-view.
    Очікується поле content (GET …/contents/?bundle=reportView).
    Якщо немає — пробуємо structureMapping (як у manifest пакетів).
    """
    c = unit.get("content")
    if isinstance(c, dict):
        return c
    sm = unit.get("structureMapping")
    if isinstance(sm, list) and sm:
        return {"name": "(sps-view)", "children": sm}
    raise ValueError(
        "Юніт sps-view не містить поля content і порожній structureMapping"
    )


def build_design_from_contents_payload(
    org_id: str, package_name: str, payload: Dict[str, Any]
) -> Design:
    unit = pick_sps_view_unit(payload)
    if unit is None:
        raise ValueError('У results немає запису з fileType == "sps-view"')
    root_dict = content_dict_from_sps_view_unit(unit)
    root = _build_root_node(root_dict)
    return Design(org_id, package_name, root)
