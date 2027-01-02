"""Defect status changes made by other modules (Quote Builder moves defects open -> quoted -> approved)."""
from django.utils import timezone

from .audit import acting_user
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


# ---- the lifecycle (stage 4a9 B) ----
# open -> quoted -> approved are moved by the Quote Builder through set_status. Here: rectified, reopen, close.
# Each function runs inside acting_user(user) so the model audit records who and when; an illegal move raises
# DefectError with a message fit to show the user.

class DefectError(Exception):
    pass


D = Defect.Status


def number(defect_id) -> str:
    """The defect number users see, everywhere: D<id>."""
    return f"D{defect_id}"


def _get(defect) -> Defect:
    return defect if isinstance(defect, Defect) else Defect.objects.get(pk=defect)


def _save(d, user):
    with acting_user(user):
        d.save()
    return d


def mark_rectified(defect, user, *, on=None, note="") -> Defect:
    """open, quoted or approved -> rectified (quoted too: the work was done before the quote was approved).
    The defect keeps its quote link."""
    d = _get(defect)
    if d.status not in (D.OPEN, D.QUOTED, D.APPROVED):
        raise DefectError(f"{d.number} is {d.get_status_display().lower()}; only an open, quoted or approved "
                          "defect can be marked rectified.")
    d.status, d.rectified_on, d.rectified_by = D.RECTIFIED, on or timezone.localdate(), user
    d.rectified_note = (note or "").strip()
    return _save(d, user)


def mark_rectified_many(defect_ids, user, *, on=None, note="") -> tuple:
    """Several at once (Defect Report ticks, a quote). Returns (marked defects, messages for those skipped)."""
    marked, skipped = [], []
    for d in Defect.objects.filter(pk__in=list(defect_ids)).order_by("pk"):
        try:
            marked.append(mark_rectified(d, user, on=on, note=note))
        except DefectError as e:
            skipped.append(str(e))
    return marked, skipped


def reopen(defect, user, *, reason) -> Defect:
    """rectified -> open; a reason is required (it goes in the audit entry's note via the rectified note cleared)."""
    d = _get(defect)
    if not (reason or "").strip():
        raise DefectError("A reason is required to reopen a defect.")
    if d.status != D.RECTIFIED:
        raise DefectError(f"{d.number} is {d.get_status_display().lower()}; only a rectified defect can be reopened.")
    d.status, d.rectified_on, d.rectified_by = D.OPEN, None, None
    d.rectified_note = f"Reopened: {reason.strip()}"
    return _save(d, user)


def close(defect, user, *, reason, on=None, by_round=None) -> Defect:
    """Any status -> closed, with a reason (a coordinator's `Closed without rectification`, or a round's pass)."""
    d = _get(defect)
    if not (reason or "").strip():
        raise DefectError("A reason is required to close a defect.")
    if d.status == D.CLOSED:
        raise DefectError(f"{d.number} is already closed.")
    d.status, d.closed_on, d.closed_by, d.closed_by_round = D.CLOSED, on or timezone.localdate(), user, by_round
    d.closed_reason = reason.strip()
    return _save(d, user)


def close_by_pass(defect, user, *, serviced_on, round_) -> Defect:
    """rectified -> closed by a Pass in an approved return: closed on the date serviced, by the round."""
    d = _get(defect)
    if d.status != D.RECTIFIED:
        raise DefectError(f"{d.number} is not rectified.")
    return close(d, user, reason=f"Passed on round {round_.period_label}", on=serviced_on, by_round=round_)
