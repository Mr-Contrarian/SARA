from django.urls import path

from . import assetid_views, ratecard_views, tasklist_views, views

app_name = "reference_import"
urlpatterns = [
    path("task-lists/", tasklist_views.task_lists, name="task_lists"),
    path("task-lists/result/", tasklist_views.task_result, name="task_result"),
    path("rate-card/", ratecard_views.rate_card, name="rate_card"),
    path("rate-card/result/", ratecard_views.rate_result, name="rate_result"),
    path("asset-ids/", assetid_views.asset_ids, name="asset_ids"),
    path("asset-ids/result/", assetid_views.asset_id_result, name="asset_id_result"),
    path("classification/", views.classification, name="classification"),
    path("classification/result/", views.classification_result, name="classification_result"),
]
