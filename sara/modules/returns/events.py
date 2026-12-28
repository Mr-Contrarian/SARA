"""Events published by Return Review (spec 11a.6). Sent inside the approval transaction: a receiver that
raises rolls the approval back.

return_approved: return_id, round_id, user_id. Sent after the results, work order links and defects are written.
round_approved: round_id, user_id. Sent only when this approval made the round `approved` (the last copy imported).
"""
from django.dispatch import Signal

return_approved = Signal()
round_approved = Signal()

EVENTS = {"return_approved": return_approved, "round_approved": round_approved}
