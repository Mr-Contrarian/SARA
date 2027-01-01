from django.urls import path

from . import views

app_name = "reference_import"
urlpatterns = [
    path("classification/", views.classification, name="classification"),
    path("classification/result/", views.classification_result, name="classification_result"),
]
