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


# ---------------------------------------------------------------------------
# Langage simple pour l'IA
# ---------------------------------------------------------------------------

@register.simple_tag
def help(text):
    """Petite bulle « ? » qui affiche une explication au survol ou au clic (clavier compris)."""
    return format_html(
        '<span class="help-tip" tabindex="0" role="note" aria-label="{0}">?<span class="help-bubble">{0}</span></span>',
        text,
    )


@register.filter
def chance(probability):
    """0.13 → « environ 1 chance sur 8 » : plus parlant qu'un pourcentage."""
    if probability in (None, ""):
        return "—"
    p = float(probability)
    if p >= 0.95:
        return "quasi certain"
    if p >= 0.5:
        out_of_ten = round(p * 10)
        return f"environ {out_of_ten} chances sur 10"
    if p < 0.01:
        return "moins de 1 chance sur 100"
    return f"environ 1 chance sur {round(1 / p)}"


@register.filter
def risk_label(probability, kind="failure"):
    """Niveau de risque en mots, avec des seuils adaptés au type de prédiction."""
    if probability in (None, ""):
        return ""
    p = float(probability)
    high, medium = (0.25, 0.10) if kind == "failure" else (0.15, 0.08)
    if p >= high:
        return "Élevé"
    if p >= medium:
        return "À surveiller"
    return "Faible"


@register.filter
def risk_tone(probability, kind="failure"):
    label = risk_label(probability, kind)
    return {"Élevé": "red", "À surveiller": "amber", "Faible": "green"}.get(label, "")


@register.filter
def likelihood(probability):
    """Probabilité qu'un client commande, en mots."""
    if probability in (None, ""):
        return ""
    p = float(probability)
    if p >= 0.8:
        return "Très probable"
    if p >= 0.5:
        return "Probable"
    if p >= 0.3:
        return "Possible"
    return "Peu probable"


@register.simple_tag
def stars(count, total=5):
    count = int(count or 0)
    return format_html(
        '<span class="stars" aria-label="{} sur {}">{}<span class="off">{}</span></span>',
        count, total, "★" * count, "★" * (total - count),
    )
