/* Assistant Smart Delivery : fenêtre de discussion disponible sur toutes les pages. */
(function () {
    "use strict";
    const root = document.getElementById("assistant");
    if (!root) return;

    const fab = root.querySelector(".assistant-fab");
    const panel = root.querySelector(".assistant-panel");
    const log = root.querySelector(".assistant-log");
    const chips = root.querySelector(".assistant-chips");
    const form = root.querySelector(".assistant-form");
    const input = form.querySelector("input");
    const storeKey = "sd-assistant-" + root.dataset.user;
    const SOURCES = { base: "Aide intégrée", donnees: "Données en direct", claude: "Réponse rédigée par Claude", inconnu: "" };

    let state = { open: false, messages: [] };
    try { state = Object.assign(state, JSON.parse(sessionStorage.getItem(storeKey) || "{}")); } catch (e) { /* ignore */ }
    const save = () => sessionStorage.setItem(storeKey, JSON.stringify({ open: state.open, messages: state.messages.slice(-30) }));

    const escape = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    // Mise en forme minimale et sûre : texte échappé, puis **gras** et retours à la ligne.
    const format = (text) => escape(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>");

    function bubble(msg) {
        const el = document.createElement("div");
        el.className = "assistant-msg from-" + msg.role;
        el.innerHTML = `<div class="assistant-bubble">${format(msg.content)}</div>`;
        if (msg.links && msg.links.length) {
            const links = document.createElement("div");
            links.className = "assistant-links";
            msg.links.forEach((l) => {
                const a = document.createElement("a");
                a.href = l.url; a.className = "btn btn-sm"; a.textContent = l.label + " →";
                links.appendChild(a);
            });
            el.appendChild(links);
        }
        if (msg.role === "assistant" && SOURCES[msg.source]) {
            const tag = document.createElement("span");
            tag.className = "assistant-source";
            tag.textContent = SOURCES[msg.source];
            el.appendChild(tag);
        }
        log.appendChild(el);
    }

    function render() {
        log.innerHTML = "";
        state.messages.forEach(bubble);
        log.scrollTop = log.scrollHeight;
    }

    function setChips(list) {
        chips.innerHTML = "";
        (list || []).slice(0, 4).forEach((q) => {
            const b = document.createElement("button");
            b.type = "button"; b.className = "assistant-chip"; b.textContent = q;
            b.addEventListener("click", () => send(q));
            chips.appendChild(b);
        });
    }

    async function loadSuggestions() {
        try {
            const r = await fetch(`${root.dataset.suggestUrl}?page=${encodeURIComponent(root.dataset.page || "")}`, { headers: { Accept: "application/json" } });
            const data = await r.json();
            if (!state.messages.length) {
                state.messages.push({ role: "assistant", content: data.greeting, source: "" });
                save(); render();
            }
            setChips(data.suggestions);
        } catch (e) { /* hors ligne : on garde la fenêtre utilisable */ }
    }

    async function send(question) {
        question = question.trim();
        if (!question) return;
        state.messages.push({ role: "user", content: question });
        render(); save();
        input.value = "";
        const typing = document.createElement("div");
        typing.className = "assistant-msg from-assistant";
        typing.innerHTML = '<div class="assistant-bubble typing"><span></span><span></span><span></span></div>';
        log.appendChild(typing); log.scrollTop = log.scrollHeight;
        try {
            const history = state.messages.filter((m) => m.role === "user" || m.role === "assistant")
                .slice(-7, -1).map((m) => ({ role: m.role, content: m.content }));
            const r = await fetch(root.dataset.askUrl, {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-CSRFToken": root.dataset.csrf, Accept: "application/json" },
                body: JSON.stringify({ question, page: root.dataset.page || "", history }),
            });
            const data = await r.json();
            state.messages.push({ role: "assistant", content: data.answer || "Désolé, je n'ai pas pu répondre.", links: data.links, source: data.source });
            setChips(data.suggestions);
        } catch (e) {
            state.messages.push({ role: "assistant", content: "La connexion a échoué. Réessayez dans un instant.", source: "" });
        }
        save(); render();
    }

    function open(value) {
        state.open = value;
        panel.hidden = !value;
        fab.setAttribute("aria-expanded", String(value));
        root.classList.toggle("is-open", value);
        save();
        if (value) {
            render();
            loadSuggestions();
            setTimeout(() => input.focus(), 50);
        }
    }

    fab.addEventListener("click", () => open(!state.open));
    root.querySelector("[data-assistant-close]").addEventListener("click", () => open(false));
    root.querySelector("[data-assistant-clear]").addEventListener("click", () => { state.messages = []; save(); render(); loadSuggestions(); });
    form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.open) open(false); });

    if (state.open) open(true);
})();
