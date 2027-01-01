from django.contrib import admin
from django.urls import include, path, re_path

from sara.core import views as core_views

urlpatterns = [
    re_path(r"^media/(?P<path>.*)$", core_views.local_media, name="local_media"),
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("pricing/", include("sara.modules.pricing.urls")),
    path("quotes/", include("sara.modules.quotes.urls")),
    path("work-order-rules/", include("sara.modules.work_order_rules.urls")),
    path("class-library/", include("sara.modules.class_library.urls")),
    path("rounds/", include("sara.modules.rounds.urls")),
    path("returns/", include("sara.modules.returns.urls")),
    path("reports/", include("sara.modules.reports.urls")),
    path("customer-reports/", include("sara.modules.customer_reports.urls")),
    path("register-import/", include("sara.modules.register_import.urls")),
    path("completed-import/", include("sara.modules.completed_import.urls")),
    path("reference-import/", include("sara.modules.reference_import.urls")),
    path("packages/", include("sara.modules.packages.urls")),
    path("", include("sara.core.urls")),
]

handler403 = "sara.core.views.permission_denied"
handler404 = "sara.core.views.not_found"
