"""
Persisted design tree nodes with linked Document rules.

Three levels: design snapshot (org + DRE + artifact context) → node (path in tree) → rule link (rule_id + path_fields).
"""

from __future__ import annotations

from django.db import models


class DesignTreeRuleSnapshot(models.Model):
    """
    One saved snapshot per org + DRE company + artifact (design).
    Add/Update replaces child nodes and rules in a transaction.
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
    """Tree node with at least one linked rule."""

    snapshot = models.ForeignKey(
        DesignTreeRuleSnapshot,
        on_delete=models.CASCADE,
        related_name="nodes",
    )
    path_key = models.CharField(
        max_length=64,
        db_index=True,
        help_text="SHA-256 hex of canonical JSON path (segments from root).",
    )
    path_segments = models.TextField(
        help_text="JSON array of node names from root to this node (TextField for SQLite compatibility in Django 3.2).",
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
    """One rule per node (unique by rule_id within node)."""

    node = models.ForeignKey(
        SnapshotNode,
        on_delete=models.CASCADE,
        related_name="rule_links",
    )
    rule_id = models.CharField(max_length=128, db_index=True)
    rule_name = models.CharField(max_length=512, blank=True)
    path_fields = models.TextField(
        default="[]",
        help_text="JSON array of path fields (criteria, fieldToModify, …).",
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
