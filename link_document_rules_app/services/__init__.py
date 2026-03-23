"""
SPS Transformation Designer client + field normalization from results.

Submodules: design_tree, dre_rule_attach, constants, parallel, identity, transformation_designer, dre, org_blocks, build_design_trees, db_operations, excel_report, paging.
"""

from __future__ import annotations

from .constants import API_BASE, DRE_API_BASE
from .build_design_trees import build_design_tree_blocks_parallel
from .dre import (
    company_name_from_partnerships_raw,
    fetch_dre_companies_by_name,
    fetch_dre_partnership_detail_raw,
    fetch_dre_partnerships_raw,
    fetch_partnership_detail_normalized,
    load_all_document_rules_for_dre_company,
    load_partnerships_for_dre_company,
    match_dre_company_id,
    normalize_document_rule,
    normalize_partnership_detail,
    resolve_dre_company_id_for_org_name,
    summarize_partnership_unit,
)
from .identity import (
    fetch_identity_org_raw,
    fetch_org_name_from_identity,
    parse_org_name_from_identity_payload,
)
from .org_blocks import (
    dedupe_preserve_order,
    fetch_multi_companies,
    fetch_single_org_block,
    fetch_summarized,
    parse_org_ids_from_get,
    parse_org_ids_from_query_params,
    parse_report_dre_company_ids_from_get,
    parse_report_org_ids_from_get,
    report_rules_get_query_error,
)
from .parallel import map_parallel_ordered
from .transformation_designer import (
    extract_prod_viewed_schema_from_sps_view,
    fetch_package_contents_raw,
    fetch_packages_raw,
    summarize_designs_from_payload,
)

__all__ = [
    "API_BASE",
    "DRE_API_BASE",
    "build_design_tree_blocks_parallel",
    "company_name_from_partnerships_raw",
    "dedupe_preserve_order",
    "extract_prod_viewed_schema_from_sps_view",
    "fetch_dre_companies_by_name",
    "fetch_dre_partnership_detail_raw",
    "fetch_dre_partnerships_raw",
    "fetch_identity_org_raw",
    "fetch_multi_companies",
    "fetch_org_name_from_identity",
    "fetch_package_contents_raw",
    "fetch_packages_raw",
    "fetch_partnership_detail_normalized",
    "fetch_single_org_block",
    "fetch_summarized",
    "load_all_document_rules_for_dre_company",
    "load_partnerships_for_dre_company",
    "map_parallel_ordered",
    "match_dre_company_id",
    "normalize_document_rule",
    "normalize_partnership_detail",
    "parse_org_ids_from_get",
    "parse_org_ids_from_query_params",
    "parse_report_dre_company_ids_from_get",
    "parse_report_org_ids_from_get",
    "report_rules_get_query_error",
    "parse_org_name_from_identity_payload",
    "resolve_dre_company_id_for_org_name",
    "summarize_designs_from_payload",
    "summarize_partnership_unit",
]
