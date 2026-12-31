from django.urls import path

from . import views

app_name = "register_import"
urlpatterns = [
    path("", views.run_list, name="list"),
]
