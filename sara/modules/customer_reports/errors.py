"""Refusals of a fill: the message is shown to the user as written."""


class FillRefused(ValueError):
    """A fill cannot be done (bad scope, unapproved round, template without room)."""
