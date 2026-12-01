import json

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import llm
from .engine import Reply, answer, suggestions_for

GREETING = {
    "driver": "Bonjour {name} ! Une question sur votre tournée, la feuille de route ou le GPS ? Je suis là.",
    None: "Bonjour {name} ! Je peux vous expliquer chaque page, les indicateurs et les conseils de l'IA. Posez votre question.",
}


@require_GET
def suggestions_view(request):
    role = getattr(request, "role", None)
    name = request.user.first_name or request.user.username
    greeting = GREETING.get(role, GREETING[None]).format(name=name)
    return JsonResponse({
        "greeting": greeting,
        "suggestions": suggestions_for(request.GET.get("page", ""), role),
        "llm": llm.is_enabled(),
    })


@require_POST
def ask_view(request):
    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Requête invalide."}, status=400)
    question = str(payload.get("question", ""))[:500]
    page = str(payload.get("page", ""))[:80]
    history = payload.get("history") if isinstance(payload.get("history"), list) else []
    role = getattr(request, "role", None)

    reply = answer(question, role, page, request.user)
    if reply.source == "inconnu":
        text = llm.ask(question, history, role, page, request.user)
        if text:
            reply = Reply(text, reply.links, reply.suggestions, source="claude")
    return JsonResponse(reply.as_dict())
