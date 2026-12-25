from django.apps import AppConfig


class ClassLibraryConfig(AppConfig):
    name = "sara.modules.class_library"
    label = "class_library"
    verbose_name = "Class Library"
    sara_module = {
        "name": "Class Library",
        "menu": [
            ("Class tree", "admin:core_classgroup_changelist"),
            ("Fields", "admin:core_field_changelist"),
            ("Value lists", "admin:core_valuelist_changelist"),
            ("Frequencies", "admin:core_frequency_changelist"),
            ("Asset classes", "admin:core_assetclass_changelist"),
            ("Task lists", "admin:class_library_tasklist_changelist"),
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
