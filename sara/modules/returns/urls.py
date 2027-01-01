from django.urls import path

from . import views

app_name = "returns"
urlpatterns = [
    path("", views.return_list, name="return_list"),
    path("upload/", views.upload, name="upload"),
    path("<int:return_id>/", views.return_detail, name="return_detail"),
    path("<int:return_id>/approve/", views.approve, name="approve"),
    path("<int:return_id>/reject/", views.reject, name="reject"),
    path("<int:return_id>/accept-routine/", views.accept_routine, name="accept_routine"),
    path("<int:return_id>/recheck/", views.recheck, name="recheck"),
    path("<int:return_id>/send-back/", views.send_back, name="send_back"),
    path("<int:return_id>/marked/", views.download_marked, name="download_marked"),
    path("<int:return_id>/row/<int:row_id>/correct/", views.correct, name="correct"),
    path("<int:return_id>/row/<int:row_id>/no-access/", views.no_access, name="no_access"),
    path("exception/<int:exception_id>/resolve/", views.resolve, name="resolve"),
]
