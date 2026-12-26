from django.apps import AppConfig


class ClassLibraryConfig(AppConfig):
    name = "sara.modules.class_library"
    label = "class_library"
    verbose_name = "Class Library"
    sara_module = {
        "name": "Class Library",
        "menu": [
            {"section": "setup", "label": "Class tree", "url": "admin:core_classgroup_changelist", "perm": "core.view_classgroup"},
            {"section": "setup", "label": "Asset classes", "url": "admin:core_assetclass_changelist", "perm": "core.view_assetclass"},
            {"section": "setup", "label": "Fields", "url": "admin:core_field_changelist", "perm": "core.view_field"},
            {"section": "setup", "label": "Value lists", "url": "admin:core_valuelist_changelist", "perm": "core.view_valuelist"},
            {"section": "setup", "label": "Frequencies", "url": "admin:core_frequency_changelist", "perm": "core.view_frequency"},
            {"section": "setup", "label": "Task lists", "url": "admin:class_library_tasklist_changelist", "perm": "class_library.view_tasklist"},
        ],
        "help_pages": ["class-library", "class-tree", "fields-and-value-lists", "containers"],
        "report_providers": [],
        "exception_providers": [],
    }

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import events

        post_save.connect(events.publish_saved, sender="class_library.TaskList", dispatch_uid="cl_task_saved")
        post_delete.connect(events.publish_deleted, sender="class_library.TaskList", dispatch_uid="cl_task_deleted")
