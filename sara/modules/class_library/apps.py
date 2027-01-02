from django.apps import AppConfig


class ClassLibraryConfig(AppConfig):
    name = "sara.modules.class_library"
    label = "class_library"
    verbose_name = "Class Library"
    sara_module = {
        "name": "Class Library",
        "menu": [
            {"section": "setup", "label": "Class tree", "url": "class_library:class_tree", "perm": "core.view_classgroup"},
            {"section": "setup", "label": "Fields", "url": "class_library:fields", "perm": "core.view_field"},
            {"section": "setup", "label": "Value lists", "url": "class_library:value_lists", "perm": "core.view_valuelist"},
            {"section": "setup", "label": "Frequencies", "url": "class_library:frequencies", "perm": "core.view_frequency"},
            {"section": "setup", "label": "Task lists", "url": "class_library:task_lists", "perm": "class_library.view_tasklist"},
        ],
        "help_pages": ["class-library", "class-tree", "fields-and-value-lists", "containers"],
        "report_providers": [],
        "exception_providers": [],
        "package_providers": ["sara.modules.class_library.package_sections.TaskListPresets",
                              "sara.modules.class_library.package_sections.SiteTaskLists"],
    }

    def ready(self):
        from django.db.models.signals import post_delete, post_save

        from . import events

        post_save.connect(events.publish_saved, sender="class_library.TaskList", dispatch_uid="cl_task_saved")
        post_delete.connect(events.publish_deleted, sender="class_library.TaskList", dispatch_uid="cl_task_deleted")
