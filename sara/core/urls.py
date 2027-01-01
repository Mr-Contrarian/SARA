from django.urls import path
from django.views.generic import RedirectView

from . import setup_views, views

urlpatterns = [
    path("", views.home, name="home"),
    path("setup/", RedirectView.as_view(url="/", permanent=False), name="setup_redirect"),
    path("setup/severity-scales/", setup_views.severity_scales, name="severity_scales"),
    path("setup/severity-scales/<int:pk>/", setup_views.severity_levels, name="severity_levels"),
    path("setup/technicians/", setup_views.technicians, name="technicians"),
    path("setup/company/", setup_views.company, name="company_details"),
    path("s/<slug:key>/", views.section_page, name="section"),
    path("prefs/", views.prefs, name="prefs"),
    path("prefs/columns/<str:screen_key>/", views.grid_columns, name="grid_columns"),
    path("help/", views.help_index, name="help_index"),
    path("help/mode/", views.help_mode_toggle, name="help_mode_toggle"),
    path("help/<slug:page>/", views.help_page, name="help_page"),
]
