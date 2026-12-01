"""Option : réponses libres par Claude, quand la base de connaissances ne suffit pas.

Désactivée par défaut. Pour l'activer :
    ASSISTANT_LLM_ENABLED=true
et des identifiants Anthropic (variable ANTHROPIC_API_KEY, ou profil `ant auth login`).

Ce qui est envoyé à Claude : la question, les derniers échanges de la discussion,
la base de connaissances de l'application, le rôle et la page de l'utilisateur, et
quelques chiffres agrégés (nombre de commandes, de véhicules…). **Jamais** de nom,
de téléphone ni d'adresse de client.
"""

from __future__ import annotations

import logging
from datetime import date

import anthropic
from django.conf import settings
from django.core.cache import cache

from .knowledge import ENTRIES

logger = logging.getLogger(__name__)

HOURLY_LIMIT = 30
ROLE_NAMES = {"admin": "administrateur", "planner": "planificateur", "driver": "chauffeur"}


def _knowledge_text() -> str:
    """Base de connaissances complète, figée (préfixe stable → mise en cache côté API)."""
    blocks = []
    for e in ENTRIES:
        who = "tous" if e.roles is None else ", ".join(sorted(ROLE_NAMES.get(r, r) for r in e.roles))
        blocks.append(f"## {e.title} (pour : {who})\n{e.answer}")
    return "\n\n".join(blocks)


SYSTEM_PROMPT = f"""Tu es l'assistant intégré de Smart Delivery, une application web d'optimisation de tournées de livraison.
Tu aides des utilisateurs de tous niveaux (planificateurs, chauffeurs, administrateurs) à comprendre et utiliser l'application.

Règles :
- Réponds en français, simplement, sans jargon technique ; phrases courtes, 120 mots maximum sauf si une liste d'étapes est nécessaire.
- Appuie-toi en priorité sur la base de connaissances ci-dessous. N'invente aucune fonction, page ou bouton qui n'y figure pas ; si tu ne sais pas, dis-le et oriente vers un administrateur.
- Tiens compte du rôle de l'utilisateur : n'explique pas à un chauffeur des pages qu'il ne peut pas ouvrir ; indique quand une action est réservée aux administrateurs.
- Tu peux utiliser **gras** et des listes à puces « • ». Pas de titres, pas de tableaux.
- Si la question n'a aucun rapport avec l'application ou la livraison, réponds poliment que tu es là pour aider sur Smart Delivery.

# Base de connaissances de Smart Delivery

{_knowledge_text()}
"""


def is_enabled() -> bool:
    return bool(getattr(settings, "ASSISTANT_LLM_ENABLED", False))


def _facts(role: str | None, user) -> str:
    """Quelques chiffres agrégés, sans aucune donnée personnelle de client."""
    from apps.logistics.models import Order, Vehicle
    from apps.routing.models import OptimizationJob, Route

    today = date.today()
    if role == "driver":
        routes = Route.objects.filter(vehicle__driver=user, optimization_job__delivery_date=today,
                                      optimization_job__status=OptimizationJob.Status.SUCCESS)
        return f"Tournées du chauffeur aujourd'hui : {routes.count()}."
    return (
        f"Commandes aujourd'hui : {Order.objects.filter(delivery_date=today, status=Order.Status.PENDING).count()} à planifier, "
        f"{Order.objects.filter(delivery_date=today, status=Order.Status.PLANNED).count()} planifiées. "
        f"Véhicules disponibles : {Vehicle.objects.filter(is_available=True).count()}. "
        f"Optimisations en cours : {OptimizationJob.objects.filter(status__in=['pending', 'running']).count()}."
    )


def _within_quota(user) -> bool:
    key = f"assistant-llm:{getattr(user, 'pk', 'anon')}:{date.today()}:{__import__('time').localtime().tm_hour}"
    count = cache.get(key, 0)
    if count >= HOURLY_LIMIT:
        return False
    cache.set(key, count + 1, 3600)
    return True


def ask(question: str, history: list[dict], role: str | None, page: str, user) -> str | None:
    """Réponse de Claude, ou None si indisponible (l'assistant garde alors sa réponse hors ligne)."""
    if not is_enabled() or not _within_quota(user):
        return None

    messages = []
    for turn in history[-6:]:
        if turn.get("role") in ("user", "assistant") and isinstance(turn.get("content"), str):
            messages.append({"role": turn["role"], "content": turn["content"][:2000]})
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    context = (
        f"<contexte>Rôle de l'utilisateur : {ROLE_NAMES.get(role, 'inconnu')}. Page ouverte : {page or 'inconnue'}. "
        f"{_facts(role, user)}</contexte>"
    )
    messages.append({"role": "user", "content": f"{context}\n\nQuestion : {question[:1000]}"})

    try:
        client = anthropic.Anthropic(timeout=30.0, max_retries=1)
        response = client.beta.messages.create(
            model=settings.ASSISTANT_LLM_MODEL,
            max_tokens=16000,
            # Réponses de discussion : effort faible = réponses rapides et économiques.
            output_config={"effort": "low"},
            # Si Claude refuse pour raison de sécurité, l'API bascule automatiquement sur un modèle de secours.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
        )
    except anthropic.AuthenticationError:
        logger.warning("Assistant : identifiants Anthropic invalides ou absents.")
        return None
    except anthropic.RateLimitError:
        logger.info("Assistant : limite de débit Anthropic atteinte.")
        return None
    except anthropic.APIStatusError as error:
        logger.warning("Assistant : erreur API Anthropic %s", error.status_code)
        return None
    except anthropic.APIConnectionError:
        logger.info("Assistant : API Anthropic injoignable.")
        return None

    if response.stop_reason == "refusal":
        return "Je ne peux pas répondre à cette question. Je suis là pour vous aider à utiliser Smart Delivery."
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    return text or None
