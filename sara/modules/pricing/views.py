"""Setup screens of Rate Card and Labour Card on the shell."""
from sara.core import lists
from sara.core.roles import require_perm

from .models import LabourClass, LabourRole, WorkType
from .screens import LABOUR_CLASSES, LABOUR_ROLES, WORK_TYPES, register_all

register_all()


@require_perm("pricing.view_labourclass")
def labour_classes(request):
    return lists.serve(request, LABOUR_CLASSES, LabourClass.objects.all(), empty="No labour classes yet.")


@require_perm("pricing.view_labourrole")
def labour_roles(request):
    return lists.serve(request, LABOUR_ROLES, LabourRole.objects.select_related("labour_class"),
                       empty="No labour roles yet. Add a labour class first.")


@require_perm("pricing.view_worktype")
def work_types(request):
    return lists.serve(request, WORK_TYPES, WorkType.objects.all(), empty="No work types yet.")
