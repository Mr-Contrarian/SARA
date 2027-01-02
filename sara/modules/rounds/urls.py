from django.urls import path

from . import views

app_name = "rounds"
urlpatterns = [
    path("", views.round_list, name="round_list"),
    path("new/", views.plan, name="plan"),
    path("templates/", views.sheet_templates, name="sheet_templates"),
    path("templates/<int:template_id>/columns/", views.template_columns, name="template_columns"),
    path("copy/<int:copy_id>/download/", views.download, name="download"),
    path("<int:round_id>/", views.round_detail, name="round_detail"),
    path("<int:round_id>/allocate/", views.allocate, name="allocate"),
    path("<int:round_id>/numbers/", views.numbers, name="numbers"),
    path("<int:round_id>/generate/", views.generate, name="generate"),
]
