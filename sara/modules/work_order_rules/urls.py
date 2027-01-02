from django.urls import path

from . import views

app_name = "work_order_rules"
urlpatterns = [
    path("", views.rules, name="rules"),
]
