/* Page chauffeur : actions de livraison, position GPS et file d'attente hors connexion. */
(function () {
    "use strict";
    const root = document.getElementById("driver");
    if (!root) return;

    const csrf = root.dataset.csrf;
    const queueKey = "sd-driver-queue-" + root.dataset.routeId;
    const offlineBanner = document.getElementById("offline-banner");
    const offlineText = document.getElementById("offline-text");
    let lastFix = null;

    // ------------------------------------------------------------ File d'envoi
    const loadQueue = () => { try { return JSON.parse(localStorage.getItem(queueKey) || "[]"); } catch (e) { return []; } };
    const saveQueue = (q) => localStorage.setItem(queueKey, JSON.stringify(q));

    function dataUrlToBlob(dataUrl) {
        const [head, body] = dataUrl.split(",");
        const mime = head.match(/data:(.*?);/)[1];
        const bin = atob(body);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        return new Blob([bytes], { type: mime });
    }

    async function post(item) {
        const form = new FormData();
        Object.entries(item.fields).forEach(([k, v]) => { if (v !== null && v !== undefined && v !== "") form.append(k, v); });
        if (item.photo) form.append("photo", dataUrlToBlob(item.photo), "photo." + (item.photo.includes("image/png") ? "png" : "jpg"));
        const r = await fetch(item.url, { method: "POST", body: form, headers: { "X-CSRFToken": csrf, Accept: "application/json" } });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) {
            const err = new Error(data.error || "Erreur " + r.status);
            err.permanent = r.status >= 400 && r.status < 500;  // erreur de saisie : inutile de réessayer
            throw err;
        }
        return data;
    }

    function showQueue() {
        const q = loadQueue();
        offlineBanner.classList.toggle("hidden", q.length === 0);
        if (q.length) offlineText.textContent = `${q.length} action(s) en attente d'envoi : elles partiront dès que le réseau revient.`;
        document.querySelectorAll("[data-queued]").forEach((b) => b.classList.add("hidden"));
        q.forEach((item) => { if (item.stopId) document.querySelector(`#stop-${item.stopId} [data-queued]`)?.classList.remove("hidden"); });
    }

    async function flush() {
        let q = loadQueue();
        let sent = false;
        while (q.length) {
            try {
                await post(q[0]);
                sent = true;
            } catch (e) {
                if (!e.permanent) break;  // toujours hors connexion : on réessaiera plus tard
                alert("Une action n'a pas pu être enregistrée : " + e.message);
            }
            q.shift();
            saveQueue(q);
        }
        showQueue();
        if (sent && !q.length) location.reload();
    }

    async function submit(item) {
        item.fields.client_time = new Date().toISOString();
        if (lastFix) { item.fields.lat = lastFix.lat; item.fields.lon = lastFix.lon; }
        if (navigator.onLine) {
            try {
                await post(item);
                location.reload();
                return true;
            } catch (e) {
                if (e.permanent) throw e;
            }
        }
        const q = loadQueue();
        q.push(item);
        saveQueue(q);
        showQueue();
        return true;
    }

    window.addEventListener("online", flush);
    setInterval(() => { if (navigator.onLine && loadQueue().length) flush(); }, 20000);
    showQueue();
    if (navigator.onLine) flush();

    // ---------------------------------------------------------- Actions tournée
    document.querySelectorAll("[data-route-action]").forEach((btn) => btn.addEventListener("click", async () => {
        btn.disabled = true;
        try { await submit({ url: root.dataset.routeUrl, fields: { action: btn.dataset.routeAction } }); }
        catch (e) { alert(e.message); btn.disabled = false; }
    }));

    // ------------------------------------------------------------ Actions arrêt
    let currentStop = null;
    document.querySelectorAll("[data-stop-action]").forEach((btn) => btn.addEventListener("click", async () => {
        const card = btn.closest("[data-stop-url]");
        btn.disabled = true;
        try { await submit({ url: card.dataset.stopUrl, stopId: card.dataset.stopId, fields: { action: btn.dataset.stopAction } }); }
        catch (e) { alert(e.message); btn.disabled = false; }
    }));
    document.querySelectorAll("[data-open]").forEach((btn) => btn.addEventListener("click", () => {
        currentStop = btn.closest("[data-stop-url]");
        const dlg = document.getElementById("dlg-" + btn.dataset.open);
        dlg.querySelector("form").reset();
        dlg.querySelector("[data-error]").classList.add("hidden");
        if (btn.dataset.open === "deliver") clearSignature();
        dlg.showModal();
    }));
    document.querySelectorAll("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));

    function fileToDataUrl(file) {
        return new Promise((resolve, reject) => {
            if (!file) return resolve(null);
            if (file.size > 8 * 1024 * 1024) return reject(new Error("Photo trop lourde (8 Mo maximum)."));
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = () => reject(new Error("Lecture de la photo impossible."));
            reader.readAsDataURL(file);
        });
    }

    async function handleDialog(form, fields) {
        const error = form.querySelector("[data-error]");
        const submitBtn = form.querySelector("[type=submit]");
        submitBtn.disabled = true;
        try {
            const photo = await fileToDataUrl(form.querySelector("input[type=file]").files[0]);
            await submit({ url: currentStop.dataset.stopUrl, stopId: currentStop.dataset.stopId, fields, photo });
            form.closest("dialog").close();
        } catch (e) {
            error.textContent = e.message;
            error.classList.remove("hidden");
        } finally {
            submitBtn.disabled = false;
        }
    }

    document.getElementById("form-deliver").addEventListener("submit", (e) => {
        e.preventDefault();
        handleDialog(e.target, { action: "deliver", recipient: e.target.recipient.value, signature: signed ? pad.toDataURL("image/png") : "" });
    });
    document.getElementById("form-fail").addEventListener("submit", (e) => {
        e.preventDefault();
        const reason = e.target.querySelector("input[name=reason]:checked");
        if (!reason) {
            const err = e.target.querySelector("[data-error]");
            err.textContent = "Choisissez la raison de l'échec.";
            err.classList.remove("hidden");
            return;
        }
        handleDialog(e.target, { action: "fail", reason: reason.value, note: e.target.note.value });
    });

    // --------------------------------------------------------- Zone de signature
    const pad = document.querySelector(".signature-pad");
    const ctx = pad.getContext("2d");
    let drawing = false, signed = false;
    function clearSignature() {
        ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, pad.width, pad.height);
        ctx.strokeStyle = "#0f172a"; ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.lineJoin = "round";
        signed = false;
    }
    const point = (e) => {
        const r = pad.getBoundingClientRect();
        return [(e.clientX - r.left) * (pad.width / r.width), (e.clientY - r.top) * (pad.height / r.height)];
    };
    pad.addEventListener("pointerdown", (e) => { drawing = true; signed = true; pad.setPointerCapture(e.pointerId); ctx.beginPath(); ctx.moveTo(...point(e)); });
    pad.addEventListener("pointermove", (e) => { if (!drawing) return; ctx.lineTo(...point(e)); ctx.stroke(); });
    ["pointerup", "pointercancel"].forEach((t) => pad.addEventListener(t, () => (drawing = false)));
    document.querySelector("[data-clear-signature]").addEventListener("click", clearSignature);
    clearSignature();

    // ------------------------------------------------------------ Position GPS
    const gpsStatus = document.getElementById("gps-status");
    if (root.dataset.tracking === "1") {
        if (!("geolocation" in navigator)) {
            if (gpsStatus) gpsStatus.textContent = "Position indisponible sur cet appareil.";
        } else {
            let lastSent = 0;
            navigator.geolocation.watchPosition((pos) => {
                lastFix = { lat: pos.coords.latitude.toFixed(6), lon: pos.coords.longitude.toFixed(6) };
                if (gpsStatus) gpsStatus.textContent = `Position partagée (précision ${Math.round(pos.coords.accuracy)} m)`;
                const now = Date.now();
                if (now - lastSent < 60000 || !navigator.onLine) return;  // une position par minute
                lastSent = now;
                post({ url: root.dataset.routeUrl, fields: { action: "position", lat: lastFix.lat, lon: lastFix.lon,
                                                                 accuracy: Math.round(pos.coords.accuracy), client_time: new Date().toISOString() } })
                    .catch(() => {});
            }, () => {
                if (gpsStatus) gpsStatus.textContent = "Position non partagée : autorisez la localisation dans le navigateur.";
            }, { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 });
        }
    }
})();
