"""Moteur de l'assistant : comprend la question, répond depuis la base de connaissances
ou les données en direct, en tenant compte du rôle et de la page de l'utilisateur.

Fonctionne entièrement hors ligne. La recherche compare des groupes de lettres
(n-grammes) : elle tolère les fautes de frappe, les accents oubliés et les
formulations différentes. Si aucune fiche ne correspond assez, l'assistant le
dit honnêtement et propose les questions les plus proches (ou passe la main à
Claude si cette option est activée).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache

import numpy as np
from django.urls import NoReverseMatch, reverse
from sklearn.feature_extraction.text import TfidfVectorizer

from .knowledge import ENTRIES, GREETINGS, THANKS, Entry

MATCH_THRESHOLD = 0.30
CLEAR_MATCH = 0.50
AMBIGUITY_RATIO = 0.85  # si la 2e fiche est presque aussi proche, la question est ambiguë
SUGGESTION_THRESHOLD = 0.12
# Mots qui ne portent pas le sens de la question (ignorés pour vérifier le recoupement).
STOPWORDS = set("""
a au aux avec c ca ce ces cest comment d de des dire du elle en est et etre faire fait il je j l la le les
leur ma mais me mes moi mon ne n on ou par pas peut peux pour pourquoi pkoi qu que quel quelle quels quoi koi
qui sa se ses si son sur t ta te tes toi ton tu un une vos votre vous y veut veux sont ont quand combien
""".split())


@dataclass
class Reply:
    answer: str
    links: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    source: str = "base"  # base | donnees | claude | inconnu
    matched: str | None = None

    def as_dict(self) -> dict:
        return {"answer": self.answer, "links": self.links, "suggestions": self.suggestions,
                "source": self.source, "matched": self.matched}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[’'`]", " ", text)
    text = re.sub(r"[^a-z0-9₂ ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def visible(entry: Entry, role: str | None) -> bool:
    return entry.roles is None or (role in entry.roles)


def content_words(text: str) -> set[str]:
    return {w for w in normalize(text).split() if w not in STOPWORDS and len(w) >= 2}


def _overlaps(query_words: set[str], entry: Entry) -> bool:
    """Au moins un mot porteur de sens en commun (préfixe de 4 lettres, tolère pluriels et fautes de fin)."""
    entry_words = content_words(" ".join((*entry.questions, entry.title, entry.keywords)))
    for q in query_words:
        for w in entry_words:
            if q == w or (len(q) >= 4 and len(w) >= 4 and q[:4] == w[:4]):
                return True
    return False


@lru_cache(maxsize=8)
def _index(role: str | None):
    entries = [e for e in ENTRIES if visible(e, role)]
    docs, owners = [], []
    for i, entry in enumerate(entries):
        for text in (*entry.questions, entry.title, entry.keywords):
            if text:
                docs.append(normalize(text))
                owners.append(i)
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    matrix = vectorizer.fit_transform(docs)
    return entries, np.array(owners), vectorizer, matrix


def rank(question: str, role: str | None) -> list[tuple[Entry, float]]:
    entries, owners, vectorizer, matrix = _index(role)
    query = vectorizer.transform([normalize(question)])
    scores = (matrix @ query.T).toarray().ravel()
    best = np.zeros(len(entries))
    np.maximum.at(best, owners, scores)
    # Ressemblance de lettres sans aucun mot commun : correspondance douteuse, on la pénalise.
    words = content_words(question)
    if words:
        for i, entry in enumerate(entries):
            if not _overlaps(words, entry):
                best[i] *= 0.5
    order = np.argsort(-best)
    return [(entries[i], float(best[i])) for i in order]


def _links(entry: Entry) -> list[dict]:
    links = []
    for name, label in entry.links:
        try:
            links.append({"label": label, "url": reverse(name)})
        except NoReverseMatch:
            continue
    return links


def suggestions_for(page: str, role: str | None, exclude: str | None = None, limit: int = 4) -> list[str]:
    """Questions à proposer sur une page donnée (puis questions générales)."""
    entries = [e for e in ENTRIES if visible(e, role) and e.id != exclude]
    on_page = [e for e in entries if page and page in e.pages]
    general = [e for e in entries if not e.pages or "dashboard" in e.pages or "accounts:my_routes" in e.pages]
    picked, seen = [], set()
    for e in on_page + general + entries:
        if e.id not in seen:
            picked.append(e.questions[0][:1].upper() + e.questions[0][1:] + " ?")
            seen.add(e.id)
        if len(picked) >= limit:
            break
    return picked


# ---------------------------------------------------------------------------
# Réponses avec données en direct
# ---------------------------------------------------------------------------

def _live(question: str, role: str | None, user) -> Reply | None:
    from apps.logistics.models import Order, Vehicle
    from apps.routing.models import OptimizationJob, Route

    q = normalize(question)
    today = date.today()

    if role == "driver" and re.search(r"\b(ma|mes)\b.*\b(tournee|livraison|journee)", q):
        routes = (
            Route.objects.filter(vehicle__driver=user, optimization_job__status=OptimizationJob.Status.SUCCESS,
                                 optimization_job__delivery_date__gte=today)
            .select_related("optimization_job", "vehicle").order_by("optimization_job__delivery_date", "-optimization_job__created_at")
        )
        seen, lines = set(), []
        for r in routes:
            key = (r.vehicle_id, r.optimization_job.delivery_date)
            if key in seen:
                continue
            seen.add(key)
            day = "Aujourd'hui" if r.optimization_job.delivery_date == today else r.optimization_job.delivery_date.strftime("%d/%m")
            lines.append(f"• **{day}** : départ {r.start_time:%H:%M}, {r.stops.count()} livraisons, retour prévu {r.end_time:%H:%M}")
        if not lines:
            return Reply("Vous n'avez pas encore de tournée planifiée. Elle apparaîtra dès que le planificateur l'aura calculée.",
                         [{"label": "Mes tournées", "url": reverse("accounts:my_routes")}], source="donnees")
        return Reply("Vos prochaines tournées :\n" + "\n".join(lines[:5]),
                     [{"label": "Mes tournées", "url": reverse("accounts:my_routes")}], source="donnees")

    if role not in ("admin", "planner"):
        return None

    if re.search(r"\bcombien\b.*\bcommande", q) or re.search(r"\bcommandes?\b.*\b(aujourd|demain|a planifier)", q):
        tomorrow = today + timedelta(days=1)
        pending = Order.objects.filter(delivery_date=today, status=Order.Status.PENDING).count()
        planned = Order.objects.filter(delivery_date=today, status=Order.Status.PLANNED).count()
        booked_tomorrow = Order.objects.filter(delivery_date=tomorrow).exclude(status=Order.Status.CANCELLED).count()
        return Reply(
            f"Aujourd'hui : **{pending}** commande(s) à planifier et **{planned}** déjà planifiée(s).\n"
            f"Demain : **{booked_tomorrow}** commande(s) déjà reçue(s) — l'IA estime combien d'autres vont arriver dans « Commandes probables ».",
            [{"label": "Commandes du jour", "url": reverse("logistics:order_list") + f"?date={today.isoformat()}"},
             {"label": "Commandes probables", "url": reverse("routing:anticipation")}],
            source="donnees",
        )

    if re.search(r"\b(optimisation|tournee|calcul)s?\b.*\ben cours\b", q):
        running = OptimizationJob.objects.filter(status__in=["pending", "running"]).select_related("depot")
        if not running:
            return Reply("Aucune optimisation n'est en cours de calcul en ce moment.",
                         [{"label": "Tournées", "url": reverse("routing:optimization_job_list")}], source="donnees")
        lines = [f"• {j.depot.name} : {j.progress_message or 'en file d attente'}" for j in running[:5]]
        return Reply("Optimisations en cours :\n" + "\n".join(lines),
                     [{"label": "Tournées", "url": reverse("routing:optimization_job_list")}], source="donnees")

    if re.search(r"\b(vehicule|camion|flotte)s?\b.*\b(disponible|dispo)", q):
        available = Vehicle.objects.filter(is_available=True).count()
        total = Vehicle.objects.count()
        return Reply(f"**{available}** véhicule(s) disponible(s) sur {total}.",
                     [{"label": "Flotte", "url": reverse("logistics:vehicle_list")}], source="donnees")
    return None


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def answer(question: str, role: str | None, page: str = "", user=None) -> Reply:
    q = normalize(question)
    if not q:
        return Reply("Posez votre question en quelques mots, par exemple : « comment lancer une optimisation ? »",
                     suggestions=suggestions_for(page, role))

    words = q.split()
    if len(words) <= 3 and any(w in GREETINGS for w in words):
        return Reply("Bonjour ! Je peux vous expliquer comment utiliser Smart Delivery. Voici des questions fréquentes sur cette page :",
                     suggestions=suggestions_for(page, role))
    if len(words) <= 3 and any(q.startswith(t) for t in THANKS):
        return Reply("Avec plaisir ! N'hésitez pas si vous avez une autre question.", suggestions=suggestions_for(page, role))

    live = _live(question, role, user)
    if live:
        live.suggestions = suggestions_for(page, role)
        return live

    ranked = rank(question, role)
    best, score = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
    # Réponse sûre : score élevé, ou score correct avec une nette avance sur la 2e fiche.
    confident = score >= CLEAR_MATCH or (score >= MATCH_THRESHOLD and runner_up < score * AMBIGUITY_RATIO)
    if confident:
        related = [e.questions[0][:1].upper() + e.questions[0][1:] + " ?" for e, s in ranked[1:4] if s >= SUGGESTION_THRESHOLD]
        return Reply(best.answer, _links(best), related or suggestions_for(page, role, exclude=best.id),
                     source="base", matched=best.id)

    close = [e.questions[0][:1].upper() + e.questions[0][1:] + " ?" for e, s in ranked[:3] if s >= SUGGESTION_THRESHOLD]
    return Reply(
        "Je ne suis pas sûr d'avoir compris. Essayez de reformuler, ou choisissez une des questions ci-dessous.",
        [{"label": "Comprendre l'IA", "url": reverse("routing:ai_guide")}] if role in ("admin", "planner") else [],
        close or suggestions_for(page, role),
        source="inconnu",
    )
