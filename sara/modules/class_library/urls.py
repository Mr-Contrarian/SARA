from django.urls import path

from . import views

app_name = "class_library"
urlpatterns = [
    path("class-tree/", views.class_tree, name="class_tree"),
]
