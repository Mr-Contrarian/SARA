from django.urls import path

from . import views

app_name = "pricing"
urlpatterns = [
    path("labour-classes/", views.labour_classes, name="labour_classes"),
    path("labour-roles/", views.labour_roles, name="labour_roles"),
    path("work-types/", views.work_types, name="work_types"),
    path("rate-lines/", views.rate_lines, name="rate_lines"),
    path("contract-labour-rates/", views.contract_labour_rates, name="contract_labour_rates"),
]
