"""Screens of the register import (stage 4a4 brief 5). Filled in at section 5."""
from django.http import HttpResponse

from sara.core.roles import require_perm

CHANGE = "register_import.change_importrun"


@require_perm(CHANGE)
def run_list(request):
    return HttpResponse("")
