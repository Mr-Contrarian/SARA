from django.urls import path

from . import views

app_name = "packages"
urlpatterns = [
    path("export/", views.export, name="export"),
    path("export-client/", views.export_client, name="export_client"),
    path("import/", views.import_package, name="import"),
]
