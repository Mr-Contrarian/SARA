from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("s/<slug:key>/", views.section_page, name="section"),
    path("prefs/", views.prefs, name="prefs"),
    path("prefs/columns/<str:screen_key>/", views.grid_columns, name="grid_columns"),
    path("help/", views.help_index, name="help_index"),
    path("help/mode/", views.help_mode_toggle, name="help_mode_toggle"),
    path("help/<slug:page>/", views.help_page, name="help_page"),
]
