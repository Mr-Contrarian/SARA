from django.urls import path

from . import views

app_name = "packages"
urlpatterns = [
    path("export/", views.export, name="export"),
    path("import/", views.import_package, name="import"),
]
