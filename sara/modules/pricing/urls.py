from django.urls import path

from . import views

app_name = "pricing"
urlpatterns = [
    path("labour-classes/", views.labour_classes, name="labour_classes"),
    path("labour-roles/", views.labour_roles, name="labour_roles"),
    path("work-types/", views.work_types, name="work_types"),
]
