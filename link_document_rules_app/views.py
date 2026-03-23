from __future__ import annotations

import io
import json
from datetime import datetime, timezone

from django.http import FileResponse, HttpResponse, JsonResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.generic import TemplateView
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .services import db_operations, excel_report
from .services import design_tree, dre_rule_attach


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

    template_name = "link_document_rules_app/index.html"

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

    template_name = "link_document_rules_app/partnerships.html"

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

    template_name = "link_document_rules_app/design_tree.html"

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


@method_decorator(ensure_csrf_cookie, name="dispatch")
class DesignTreesWithRulesHtmlView(TemplateView):
    """
    GET /design/trees/rules/?org_id=&dre_company_id=
    Усі designs орг.: дерева sps-view + ярлики Document rules на нодах; неприкріплені — внизу.
    """

    template_name = "link_document_rules_app/design_trees_rules.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q = self.request.GET
        ctx["org_id"] = (q.get("org_id") or "").strip()
        ctx["dre_company_id"] = (q.get("dre_company_id") or "").strip()
        ctx["page_error"] = None
        ctx["trees_page_json"] = []
        ctx["orphan_rules"] = []
        ctx["partnerships_load_error"] = None
        ctx["persist_meta"] = {}
        ctx["org_name"] = None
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
            ctx["org_name"] = services.fetch_org_name_from_identity(
                ctx["org_id"], access_token=token
            )
            rules, ps_err = services.load_all_document_rules_for_dre_company(
                ctx["dre_company_id"], access_token=token
            )
            ctx["partnerships_load_error"] = ps_err
            raw = services.fetch_packages_raw(
                org_id=ctx["org_id"], access_token=token
            )
            summary = services.summarize_designs_from_payload(ctx["org_id"], raw)
            designs = summary.get("designs") or []
            artifact_names = [
                (d.get("artifact_name") or "").strip()
                for d in designs
                if (d.get("artifact_name") or "").strip()
            ]
            blocks, globally_attached = services.build_design_tree_blocks_parallel(
                ctx["org_id"],
                artifact_names,
                rules,
                access_token=token,
            )
            saved_names = db_operations.list_persisted_artifact_names(
                ctx["org_id"],
                ctx["dre_company_id"],
                artifact_names,
            )
            for block in blocks:
                an = (block.get("artifact_name") or "").strip()
                block["persisted_in_db"] = an in saved_names
            ctx["trees_page_json"] = blocks
            ctx["persist_meta"] = {
                "persist_url": reverse("design-tree-rules-persist-api"),
                "org_id": ctx["org_id"],
                "dre_company_id": ctx["dre_company_id"],
            }
            ctx["orphan_rules"] = [
                r for r in rules if dre_rule_attach.rule_is_orphan(r, globally_attached)
            ]
        except Exception as exc:
            ctx["page_error"] = str(exc)
        return ctx


class DesignTreeRulesPersistAPIView(APIView):
    """
    POST — зберегти ноди з прилінкованими DR у БД (upsert по org + dre_company_id + artifact).
    DELETE — видалити збережений зріз (JSON body: org_id, dre_company_id, artifact_name).
    """

    authentication_classes: list = []
    permission_classes: list = []

    def post(self, request, *args, **kwargs):
        data = request.data
        if not isinstance(data, dict):
            return Response({"detail": "Очікується JSON-об'єкт."}, status=400)
        org_id = (data.get("org_id") or "").strip()
        dre_company_id = (data.get("dre_company_id") or "").strip()
        artifact_name = (data.get("artifact_name") or "").strip()
        root = data.get("root")
        if not isinstance(root, dict):
            return Response({"detail": "Поле root має бути об'єктом дерева."}, status=400)
        try:
            snap, node_count, rule_count = db_operations.persist_design_tree_rules(
                org_id, dre_company_id, artifact_name, root
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(
            {
                "ok": True,
                "updated_at": snap.updated_at.isoformat(),
                "node_count": node_count,
                "rule_link_count": rule_count,
            }
        )

    def delete(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return Response({"detail": "Невалідний JSON у тілі запиту."}, status=400)
        if not isinstance(data, dict):
            return Response({"detail": "Очікується JSON-об'єкт."}, status=400)
        org_id = (data.get("org_id") or "").strip()
        dre_company_id = (data.get("dre_company_id") or "").strip()
        artifact_name = (data.get("artifact_name") or "").strip()
        n = db_operations.delete_design_tree_rules_snapshot(
            org_id, dre_company_id, artifact_name
        )
        if not n:
            return Response({"detail": "Запис у БД не знайдено."}, status=404)
        return Response({"ok": True})


class DesignTreesRulesReportView(View):
    """
    GET звіт по деревах + DR для кількох org.

    Query: лише повторювані org_id=… та dre_company_id=… (без org_ids / dre_company_ids
    і без кількох id через кому в одному значенні); format=xlsx|json (за замовч. xlsx).
    """

    def get(self, request, *args, **kwargs):
        qerr = services.report_rules_get_query_error(request.GET)
        if qerr:
            return HttpResponse(
                qerr,
                status=400,
                content_type="text/plain; charset=utf-8",
            )
        org_ids = services.parse_report_org_ids_from_get(request.GET)
        dre_list = services.parse_report_dre_company_ids_from_get(request.GET)
        fmt = (request.GET.get("format") or "xlsx").strip().lower()
        if not org_ids:
            return HttpResponse(
                "Потрібен хоча б один org_id (повторюваний) або SPS_ORG_ID у .env.",
                status=400,
                content_type="text/plain; charset=utf-8",
            )
        if not dre_list:
            return HttpResponse(
                "Потрібен хоча б один dre_company_id (повторюваний параметр).",
                status=400,
                content_type="text/plain; charset=utf-8",
            )
        n_org = len(org_ids)
        n_dre = len(dre_list)
        if n_dre != 1 and n_dre != n_org:
            return HttpResponse(
                f"Очікується 1 dre_company_id для всіх org або {n_org} значень "
                f"у тій самій послідовності, що й org; отримано {n_dre}.",
                status=400,
                content_type="text/plain; charset=utf-8",
            )
        try:
            from oauth import get_access_token

            token = get_access_token()
            if n_dre == 1:
                pairs = [(oid, dre_list[0]) for oid in org_ids]
            else:
                pairs = list(zip(org_ids, dre_list))
            rows = excel_report.build_rows_multi_org_pairs(pairs, token)
        except Exception as exc:
            return HttpResponse(
                str(exc),
                status=502,
                content_type="text/plain; charset=utf-8",
            )
        if fmt == "json":
            return JsonResponse(
                excel_report.rows_to_json_payload(rows),
                json_dumps_params={"ensure_ascii": False},
            )
        data = excel_report.rows_to_xlsx_bytes(rows)
        fname = (
            "design-rules-report-"
            f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.xlsx"
        )
        return FileResponse(
            io.BytesIO(data),
            as_attachment=True,
            filename=fname,
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
