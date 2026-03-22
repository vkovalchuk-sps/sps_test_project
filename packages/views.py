from __future__ import annotations

from django.conf import settings
from django.views.generic import TemplateView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import design_tree, services


class PackagesJsonAPIView(APIView):
    """
    GET /api/packages/
      ?org_id=...&org_id=...  або ?org_ids=id1,id2,id3
      або без параметрів — SPS_ORG_ID з .env

    Відповідь: JSON-масив об'єктів для кожної компанії (org):
      {"org_id", "orgName", "designs", "dre_company_id", "dre_lookup_error",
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
    """GET / — по одному блоку на компанію: org_id, orgName, список designs."""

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
