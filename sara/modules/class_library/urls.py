from django.urls import path

from . import views

app_name = "class_library"
urlpatterns = [
    path("class-tree/", views.class_tree, name="class_tree"),
    path("fields/", views.fields, name="fields"),
    path("value-lists/", views.value_lists, name="value_lists"),
    path("value-lists/groups/", views.value_list_groups, name="value_list_groups"),
    path("value-lists/<int:pk>/", views.value_list_items, name="value_list_items"),
    path("frequencies/", views.frequencies, name="frequencies"),
]
