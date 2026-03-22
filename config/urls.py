from django.urls import include, path

urlpatterns = [
    path("", include("link_document_rules_app.urls")),
]
