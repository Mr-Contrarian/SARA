from django.urls import path

from . import views

app_name = "reports"
urlpatterns = [
    path("", views.index, name="index"),
    path("asset-register/", views.asset_register, name="asset_register"),
    path("assurance/", views.assurance, name="assurance"),
    path("defects/", views.defects, name="defects"),
    path("billing/", views.billing, name="billing"),
]
