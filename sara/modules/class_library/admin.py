from django.contrib import admin

from .models import TaskList


@admin.register(TaskList)
class TaskListAdmin(admin.ModelAdmin):
    list_display = ("asset_class", "frequency", "site", "task_count")
    list_filter = ("site", "frequency", "asset_class__group")  # Site filter: "Blank" shows the presets
    raw_id_fields = ("source_preset",)

    @admin.display(description="Tasks")
    def task_count(self, obj):
        return len(obj.tasks)
