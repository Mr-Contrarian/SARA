from django.urls import path

from . import views

urlpatterns = [
    path("setup/", views.setup_home, name="setup_home"),
    path("help/", views.help_index, name="help_index"),
    path("help/mode/", views.help_mode_toggle, name="help_mode_toggle"),
    path("help/<slug:page>/", views.help_page, name="help_page"),
]
