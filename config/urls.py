from django.urls import include, path

urlpatterns = [
    path("", include("packages.urls")),
]
