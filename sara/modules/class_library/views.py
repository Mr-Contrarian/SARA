"""Setup screens of the class library, on the shell (stage 4b-1 section 2)."""
from sara.core import trees
from sara.core.roles import require_perm

from .screens import CLASS_TREE, register_all

register_all()


@require_perm("core.view_classgroup")
def class_tree(request):
    return trees.serve_tree(request, CLASS_TREE)
