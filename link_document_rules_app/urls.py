from django.urls import path

from . import views

urlpatterns = [
    path("", views.PackagesHtmlView.as_view(), name="packages-html"),
    path("api/packages/", views.PackagesJsonAPIView.as_view(), name="packages-api"),
    path(
        "api/design/tree/",
        views.DesignTreeJsonAPIView.as_view(),
        name="design-tree-api",
    ),
    path(
        "design/tree/",
        views.DesignTreeHtmlView.as_view(),
        name="design-tree-html",
    ),
    path(
        "design/trees/rules/",
        views.DesignTreesWithRulesHtmlView.as_view(),
        name="design-trees-rules-html",
    ),
    path(
        "api/design/trees/rules/",
        views.DesignTreesRulesJsonAPIView.as_view(),
        name="design-trees-rules-api",
    ),
    path(
        "api/design/trees/rules/persist/",
        views.DesignTreeRulesPersistAPIView.as_view(),
        name="design-tree-rules-persist-api",
    ),
    path(
        "api/design/trees/rules/report/",
        views.DesignTreesRulesReportView.as_view(),
        name="design-trees-rules-report",
    ),
    path(
        "partnerships/",
        views.PartnershipsHtmlView.as_view(),
        name="partnerships-html",
    ),
    path(
        "api/dre/partnership/<str:partnership_id>/",
        views.DrePartnershipDetailJsonAPIView.as_view(),
        name="dre-partnership-detail-api",
    ),
]
