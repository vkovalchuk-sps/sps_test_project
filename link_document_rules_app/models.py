"""
Збереження нод дерева дизайну з прилінкованими Document rules.

Три рівні нормалізації: зріз дизайну (контекст org + DRE + artifact) → нода (шлях у дереві) → зв’язок правила (rule_id + path_fields).
"""

from __future__ import annotations

from django.db import models


class DesignTreeRuleSnapshot(models.Model):
    """
    Один збережений зріз на комбінацію org + DRE company + artifact (дизайн).
    Оновлення (Add/Update) перезаписує дочірні ноди та правила в транзакції.
    """

    org_id = models.CharField(max_length=128, db_index=True)
    dre_company_id = models.CharField(max_length=128, db_index=True)
    artifact_name = models.CharField(max_length=512, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["org_id", "dre_company_id", "artifact_name"],
                name="uniq_design_tree_rule_snapshot_context",
            ),
        ]
        indexes = [
            models.Index(fields=["org_id", "dre_company_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.artifact_name} ({self.org_id[:8]}…)"


class SnapshotNode(models.Model):
    """Нода дерева, на якій є хоча б одне прилінковане правило."""

    snapshot = models.ForeignKey(
        DesignTreeRuleSnapshot,
        on_delete=models.CASCADE,
        related_name="nodes",
    )
    path_key = models.CharField(
        max_length=64,
        db_index=True,
        help_text="SHA-256 hex від канонічного JSON шляху (сегменти від кореня).",
    )
    path_segments = models.TextField(
        help_text="JSON-масив імен вузлів від кореня до цієї ноди (TextField для сумісності з SQLite у Django 3.2).",
    )
    node_name = models.CharField(max_length=512)
    level = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["snapshot", "path_key"],
                name="uniq_snapshot_node_path",
            ),
        ]
        indexes = [
            models.Index(fields=["snapshot", "path_key"]),
        ]

    def __str__(self) -> str:
        return self.node_name


class SnapshotNodeRule(models.Model):
    """Одне правило на ноді (унікальне по rule_id у межах ноди)."""

    node = models.ForeignKey(
        SnapshotNode,
        on_delete=models.CASCADE,
        related_name="rule_links",
    )
    rule_id = models.CharField(max_length=128, db_index=True)
    rule_name = models.CharField(max_length=512, blank=True)
    path_fields = models.TextField(
        default="[]",
        help_text="JSON-масив полів шляху (criteria, fieldToModify, …).",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["node", "rule_id"],
                name="uniq_snapshot_node_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["node", "rule_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.rule_id} @ {self.node_id}"
