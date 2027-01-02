from django.urls import path

from . import views

app_name = "quotes"
urlpatterns = [
    path("", views.quotes, name="quotes"),
    path("new/", views.quote_new, name="quote_new"),
    path("<int:pk>/", views.quote_record, name="quote_record"),
    path("<int:pk>/pdf/", views.quote_pdf, name="quote_pdf"),
    path("<int:pk>/xlsx/", views.quote_xlsx, name="quote_xlsx"),
]
