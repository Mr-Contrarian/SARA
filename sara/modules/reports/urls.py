from django.urls import path

from . import lookup, views

app_name = "reports"
urlpatterns = [
    path("", views.index, name="index"),
    path("lookup/", lookup.lookup, name="lookup"),
    path("asset-register/", views.asset_register, name="asset_register"),
    path("assurance/", views.assurance, name="assurance"),
    path("defects/", views.defects, name="defects"),
    path("billing/", views.billing, name="billing"),
    path("service-summary/", views.service_summary, name="service_summary"),
]
