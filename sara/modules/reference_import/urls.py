from django.urls import path

from . import tasklist_views, views

app_name = "reference_import"
urlpatterns = [
    path("task-lists/", tasklist_views.task_lists, name="task_lists"),
    path("task-lists/result/", tasklist_views.task_result, name="task_result"),
    path("classification/", views.classification, name="classification"),
    path("classification/result/", views.classification_result, name="classification_result"),
]
