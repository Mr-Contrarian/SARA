from django.urls import path

from . import views

app_name = "customer_reports"
urlpatterns = [
    path("fill/", views.fill, name="fill"),
]
