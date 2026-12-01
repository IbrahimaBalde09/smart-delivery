"""Petits helpers de présentation pour les templates."""

from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name, size=""):
    css = f"icon icon-{size}" if size else "icon"
    return format_html('<svg class="{}" aria-hidden="true"><use href="#i-{}"></use></svg>', css, name)


@register.filter
def duration(minutes):
    """125 → « 2 h 05 »."""
    if minutes in (None, ""):
        return "—"
    minutes = int(round(float(minutes)))
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest:02d}" if hours else f"{rest} min"


@register.filter
def pct(value, digits=0):
    """0.953 → « 95 % »."""
    if value in (None, ""):
        return "—"
    return f"{float(value) * 100:.{int(digits)}f} %".replace(".", ",")


@register.filter
def pct_int(value):
    if value in (None, ""):
        return 0
    return max(0, min(100, round(float(value) * 100)))


@register.filter
def risk_class(probability):
    if probability is None:
        return ""
    if probability >= 0.9:
        return "green"
    if probability >= 0.7:
        return "amber"
    return "red"


@register.filter
def get(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def fr_number(value, digits=0):
    """Nombre au format français : 12 345,6."""
    if value in (None, ""):
        return "—"
    text = f"{float(value):,.{int(digits)}f}"
    return text.replace(",", " ").replace(".", ",")
