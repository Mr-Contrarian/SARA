from django.urls import path
from django.views.generic import RedirectView

from . import account_views, backup_views, capture_views, contract_views, manufacturer_views, setup_views, views

urlpatterns = [
    path("", views.home, name="home"),
    path("setup/", RedirectView.as_view(url="/", permanent=False), name="setup_redirect"),
    path("setup/severity-scales/", setup_views.severity_scales, name="severity_scales"),
    path("setup/severity-scales/<int:pk>/", setup_views.severity_levels, name="severity_levels"),
    path("setup/technicians/", setup_views.technicians, name="technicians"),
    path("setup/company/", setup_views.company, name="company_details"),
    path("setup/backups/", backup_views.backups, name="backups"),
    path("setup/manufacturers/", manufacturer_views.manufacturer_list, name="manufacturers"),
    path("setup/manufacturers/<int:pk>/rename/", manufacturer_views.manufacturer_rename, name="manufacturer_rename"),
    path("setup/manufacturers/<int:pk>/merge/", manufacturer_views.manufacturer_merge, name="manufacturer_merge"),
    path("contracts/clients/", contract_views.clients, name="clients"),
    path("contracts/class-codes/", contract_views.class_codes, name="class_codes"),
    path("contracts/contracts/", contract_views.contracts, name="contracts"),
    path("contracts/sites/", contract_views.sites, name="sites"),
    path("contracts/locations/", contract_views.locations_list, name="locations"),
    path("contracts/locations/<int:pk>/move/", contract_views.location_move, name="location_move"),
    path("contracts/assets/", contract_views.assets, name="assets"),
    path("contracts/capture-next-visit/", capture_views.capture_next_visit, name="capture_next_visit"),
    path("contracts/assets/<int:pk>/", contract_views.asset_record, name="asset_record"),
    path("contracts/assets/<int:pk>/move/", contract_views.asset_move, name="asset_move"),
    path("contracts/assets/<int:pk>/replace/", contract_views.asset_replace, name="asset_replace"),
    path("contracts/assets/<int:pk>/status/<str:status>/", contract_views.asset_status, name="asset_status"),
    path("admin-area/users/", account_views.users, name="users"),
    path("admin-area/users/<int:pk>/password/", account_views.user_password, name="user_password"),
    path("admin-area/audit/", account_views.audit_log, name="audit_log"),
    path("admin-area/audit/<int:pk>/", account_views.audit_entry, name="audit_entry"),
    path("s/<slug:key>/", views.section_page, name="section"),
    path("prefs/", views.prefs, name="prefs"),
    path("prefs/columns/<str:screen_key>/", views.grid_columns, name="grid_columns"),
    path("help/", views.help_index, name="help_index"),
    path("help/mode/", views.help_mode_toggle, name="help_mode_toggle"),
    path("help/<slug:page>/", views.help_page, name="help_page"),
]
