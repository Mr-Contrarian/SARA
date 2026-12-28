"""Receivers of returns' events (stage 4 brief 2.3, 4.2, 4.3). They run inside the approval transaction."""


def on_return_approved(sender, return_id, round_id, user_id, **kwargs):
    from . import lines

    lines.write_asset_lines(return_id, round_id)


def on_round_approved(sender, round_id, user_id, **kwargs):
    from . import lines

    lines.write_lump_sums(round_id)
