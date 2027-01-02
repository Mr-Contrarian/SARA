from django.urls import path

from . import held_views, views

app_name = "register_import"
urlpatterns = [
    path("", views.run_list, name="list"),
    path("new/", views.run_new, name="new"),
    path("outstanding/", held_views.outstanding, name="outstanding"),
    path("<int:pk>/", views.run_detail, name="detail"),
    path("<int:pk>/map/", views.run_map, name="map"),
    path("<int:pk>/resolve/", views.run_resolve, name="resolve"),
    path("<int:pk>/preview/", views.run_preview, name="preview"),
    path("<int:pk>/skipped.xlsx", views.run_skipped, name="skipped"),
    path("<int:pk>/barcode-changes.xlsx", views.run_barcodes, name="barcodes"),
    path("<int:pk>/undo/", views.run_undo, name="undo"),
    path("<int:pk>/delete/", views.run_delete, name="delete"),
]
