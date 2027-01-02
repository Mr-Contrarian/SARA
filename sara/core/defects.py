"""Defect status changes made by other modules (Quote Builder moves defects open -> quoted -> approved)."""
from .models import Defect


def set_status(defect_id: int, status: str, *, only_from: tuple = ()) -> bool:
    """Set a defect's status (audited by the model signals). With `only_from`, change it only when the defect is
    now in one of those statuses. Returns whether it changed."""
    if status not in Defect.Status.values:
        raise ValueError(f"'{status}' is not a defect status.")
    defect = Defect.objects.get(pk=defect_id)
    if only_from and defect.status not in only_from:
        return False
    if defect.status == status:
        return False
    defect.status = status
    defect.save()
    return True
