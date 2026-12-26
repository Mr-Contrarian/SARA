from django.urls import path

from . import views

app_name = "returns"
urlpatterns = [
    path("", views.return_list, name="return_list"),
    path("upload/", views.upload, name="upload"),
    path("<int:return_id>/", views.return_detail, name="return_detail"),
    path("<int:return_id>/approve/", views.approve, name="approve"),
    path("<int:return_id>/reject/", views.reject, name="reject"),
    path("exception/<int:exception_id>/resolve/", views.resolve, name="resolve"),
]
