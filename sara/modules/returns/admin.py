from django.contrib import admin

from .models import Return, RoundResult


@admin.register(Return)
class ReturnAdmin(admin.ModelAdmin):
    list_display = ("id", "copy", "status", "uploaded_by", "uploaded_at")
    list_filter = ("status",)


@admin.register(RoundResult)
class RoundResultAdmin(admin.ModelAdmin):
    list_display = ("round", "asset", "result", "tech_initials", "date_serviced")
    list_filter = ("result",)
    filter_horizontal = ("frequencies", "technicians")
