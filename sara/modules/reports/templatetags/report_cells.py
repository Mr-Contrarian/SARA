from django import template

from sara.modules.reports.excel import cell_text

register = template.Library()


@register.filter
def cell(value):
    """A report cell as the page shows it: money with two decimals and thousands separators, dates as ISO."""
    return cell_text(value)
