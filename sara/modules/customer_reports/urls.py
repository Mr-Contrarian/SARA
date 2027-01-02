from django.urls import path

from . import combine_screen, editor, views

app_name = "customer_reports"
urlpatterns = [
    path("", editor.template_list, name="list"),
    path("new/", editor.template_new, name="new"),
    path("fill/", views.fill, name="fill"),
    path("fill/missing/", views.missing, name="missing"),
    path("<int:pk>/", editor.template_detail, name="detail"),
    path("<int:pk>/combine/<slug:target>/", combine_screen.template_combine, name="combine"),
    path("<int:pk>/<slug:action>/", editor.template_action, name="action"),
]
