from __future__ import annotations

from django.views.generic import TemplateView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import design_tree, dre_rule_attach, services


class PackagesJsonAPIView(APIView):
    """
    GET /api/packages/
      ?org_id=...&org_id=...  або ?org_ids=id1,id2,id3
      або без параметрів — SPS_ORG_ID з .env

    Відповідь: JSON-масив об'єктів для кожної компанії (org):
      {"org_id", "orgName" (Identity), "designs" (масив {artifact_name, prod_viewed_schema}),
       "dre_company_id", "dre_lookup_error",
       "partnerships_dre_company_id", "partnerships", "partnerships_error",
       "partnerships_company_name", "paging", "error"}.
    """

    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request, *args, **kwargs):
        org_ids = services.parse_org_ids_from_query_params(request.query_params)
        if not org_ids:
            return Response([], status=400)
        try:
            payload = services.fetch_multi_companies(org_ids)
        except Exception:
            return Response(
                [
                    {
                        "org_id": oid,
                        "orgName": None,
                        "designs": [],
                        "dre_company_id": None,
                        "dre_lookup_error": None,
                        "partnerships_dre_company_id": None,
                        "partnerships": [],
                        "partnerships_error": None,
                        "partnerships_company_name": None,
                        "paging": None,
                        "error": None,
                    }
                    for oid in org_ids
                ],
                status=502,
            )
        return Response(payload)


class PackagesHtmlView(TemplateView):
    """GET / — по одному блоку на компанію: org_id, orgName (Identity API), список designs."""

    template_name = "packages/index.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        org_ids = services.parse_org_ids_from_get(self.request.GET)
        ctx["org_ids"] = org_ids
        ctx["org_ids_text"] = "\n".join(org_ids)
        ctx["error"] = None
        ctx["orgs_sections"] = []

        if not org_ids:
            ctx["error"] = "Не задано жодного org id (org_id / org_ids або SPS_ORG_ID у .env)."
            return ctx

        try:
            sections = services.fetch_multi_companies(
                org_ids, load_partnerships=False
            )
            ctx["orgs_sections"] = sections
        except Exception as exc:
            ctx["error"] = str(exc)
        return ctx


class PartnershipsHtmlView(TemplateView):
    """GET /partnerships/?dre_company_id=… — partnerships без SPS org_id; назва з відповіді DRE."""

    template_name = "packages/partnerships.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["dre_company_id"] = (self.request.GET.get("dre_company_id") or "").strip()
        ctx["page_error"] = None
        ctx["company_name"] = None
        ctx["partnerships"] = []
        ctx["partnerships_error"] = None
        if not ctx["dre_company_id"]:
            ctx["page_error"] = "Потрібен query-параметр dre_company_id."
            return ctx
        try:
            from oauth import get_access_token

            token = get_access_token()
            bundle = services.load_partnerships_for_dre_company(
                ctx["dre_company_id"], access_token=token
            )
            ctx["company_name"] = bundle.get("company_name")
            ctx["partnerships"] = bundle.get("partnerships") or []
            ctx["partnerships_error"] = bundle.get("partnerships_error")
        except Exception as exc:
            ctx["page_error"] = str(exc)
        return ctx


class DrePartnershipDetailJsonAPIView(APIView):
    """
    GET /api/dre/partnership/{partnership_id}/
    Partnership + Document rules (нормалізовані поля для UI).
    """

    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request, partnership_id: str, *args, **kwargs):
        pid = (partnership_id or "").strip()
        if not pid:
            return Response({"detail": "partnership_id порожній"}, status=400)
        try:
            from oauth import get_access_token

            data = services.fetch_partnership_detail_normalized(
                pid, access_token=get_access_token()
            )
        except Exception as exc:
            return Response({"detail": str(exc)}, status=502)
        return Response(data)


class DesignTreeJsonAPIView(APIView):
    """
    GET /api/design/tree/?org_id=…&package=…
    Повертає дерево sps-view (поле root) з Design.to_dict().
    """

    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request, *args, **kwargs):
        org_id = (request.query_params.get("org_id") or "").strip()
        package = (request.query_params.get("package") or "").strip()
        if not org_id or not package:
            return Response(
                {"detail": "Потрібні query-параметри org_id та package (artifactName)."},
                status=400,
            )
        try:
            from oauth import get_access_token

            token = get_access_token()
            raw = services.fetch_package_contents_raw(
                org_id, package, access_token=token
            )
            design = design_tree.build_design_from_contents_payload(
                org_id, package, raw
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=422)
        except Exception as exc:
            return Response({"detail": str(exc)}, status=502)
        return Response(design.to_dict())


class DesignTreeHtmlView(TemplateView):
    """GET /design/tree/ — форма + розгортання дерева (+)."""

    template_name = "packages/design_tree.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q = self.request.GET
        ctx["org_id"] = (q.get("org_id") or "").strip()
        ctx["package"] = (q.get("package") or "").strip()
        ctx["error"] = None
        ctx["tree_obj"] = None
        if not ctx["org_id"] or not ctx["package"]:
            return ctx
        try:
            from oauth import get_access_token

            token = get_access_token()
            raw = services.fetch_package_contents_raw(
                ctx["org_id"], ctx["package"], access_token=token
            )
            design = design_tree.build_design_from_contents_payload(
                ctx["org_id"], ctx["package"], raw
            )
            ctx["tree_obj"] = design.to_dict()
        except Exception as exc:
            ctx["error"] = str(exc)
        return ctx


class DesignTreesWithRulesHtmlView(TemplateView):
    """
    GET /design/trees/rules/?org_id=&dre_company_id=
    Усі designs орг.: дерева sps-view + ярлики Document rules на нодах; неприкріплені — внизу.
    """

    template_name = "packages/design_trees_rules.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q = self.request.GET
        ctx["org_id"] = (q.get("org_id") or "").strip()
        ctx["dre_company_id"] = (q.get("dre_company_id") or "").strip()
        ctx["page_error"] = None
        ctx["trees_page_json"] = []
        ctx["orphan_rules"] = []
        ctx["partnerships_load_error"] = None
        if not ctx["org_id"]:
            ctx["page_error"] = "Потрібен query-параметр org_id."
            return ctx
        if not ctx["dre_company_id"]:
            ctx["page_error"] = (
                "Потрібен query-параметр dre_company_id (Document rules company id)."
            )
            return ctx
        try:
            from oauth import get_access_token

            token = get_access_token()
            rules, ps_err = services.load_all_document_rules_for_dre_company(
                ctx["dre_company_id"], access_token=token
            )
            ctx["partnerships_load_error"] = ps_err
            raw = services.fetch_packages_raw(
                org_id=ctx["org_id"], access_token=token
            )
            summary = services.summarize_designs_from_payload(ctx["org_id"], raw)
            designs = summary.get("designs") or []
            globally_attached: set = set()
            blocks: list = []
            for d in designs:
                name = (d.get("artifact_name") or "").strip()
                if not name:
                    continue
                try:
                    contents = services.fetch_package_contents_raw(
                        ctx["org_id"], name, access_token=token
                    )
                    des = design_tree.build_design_from_contents_payload(
                        ctx["org_id"], name, contents
                    )
                    att = dre_rule_attach.attach_all_rules_to_tree(des.root, rules)
                    globally_attached |= att
                    root_dict = des.root.to_dict()
                    blocks.append(
                        {
                            "artifact_name": name,
                            "root": root_dict,
                            "error": None,
                            "linked_rule_count": dre_rule_attach.count_unique_dre_rules_in_tree_dict(
                                root_dict
                            ),
                        }
                    )
                except Exception as exc:
                    blocks.append(
                        {
                            "artifact_name": name,
                            "root": None,
                            "error": str(exc),
                            "linked_rule_count": 0,
                        }
                    )
            ctx["trees_page_json"] = blocks
            ctx["orphan_rules"] = [
                r for r in rules if dre_rule_attach.rule_is_orphan(r, globally_attached)
            ]
        except Exception as exc:
            ctx["page_error"] = str(exc)
        return ctx
