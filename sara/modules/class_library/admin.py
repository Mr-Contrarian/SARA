from django.contrib import admin

from .models import TaskList


@admin.register(TaskList)
class TaskListAdmin(admin.ModelAdmin):
    list_display = ("asset_class", "frequency", "task_count")
    list_filter = ("frequency", "asset_class__subsystem")

    @admin.display(description="Tasks")
    def task_count(self, obj):
        return len(obj.tasks)
