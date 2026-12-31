from django.urls import path

from . import views

app_name = "completed_import"
urlpatterns = [
    path("round/<int:round_id>/numbers/", views.import_numbers, name="numbers"),
    path("round/<int:round_id>/completed/", views.import_completed, name="completed"),
]
