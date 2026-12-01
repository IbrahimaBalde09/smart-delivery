/* Smart Delivery — helpers partagés (cartes Leaflet, graphiques Chart.js, suivi des jobs). */
(function () {
    "use strict";

    const SD = (window.SD = {});

    SD.colors = {
        brand: "#4f46e5",
        brandSoft: "rgba(79, 70, 229, .12)",
        green: "#059669",
        amber: "#d97706",
        red: "#dc2626",
        teal: "#0d9488",
        muted: "#64748b",
        grid: "#eef1f6",
        text: "#0f172a",
    };

    SD.data = function (id) {
        const node = document.getElementById(id);
        return node ? JSON.parse(node.textContent) : null;
    };

    SD.escape = function (value) {
        return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    };

    // ---------------------------------------------------------------- Cartes
    SD.map = function (elementId, options) {
        const map = L.map(elementId, Object.assign({ zoomControl: true, scrollWheelZoom: false }, options || {}));
        const tiles = window.SD_TILES || {};
        L.tileLayer(tiles.url || "https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: tiles.attribution || "&copy; OpenStreetMap",
            className: "sd-tiles",
        }).addTo(map);
        map.on("click", () => map.scrollWheelZoom.enable());
        return map;
    };

    SD.depotIcon = function () {
        return L.divIcon({
            className: "",
            html: '<div class="depot-marker"><svg class="icon"><use href="#i-warehouse"></use></svg></div>',
            iconSize: [34, 34],
            iconAnchor: [17, 17],
            popupAnchor: [0, -16],
        });
    };

    SD.stopIcon = function (label, color) {
        return L.divIcon({
            className: "",
            html: `<div class="stop-marker" style="background:${color}">${SD.escape(label)}</div>`,
            iconSize: [24, 24],
            iconAnchor: [12, 12],
            popupAnchor: [0, -10],
        });
    };

    // ------------------------------------------------------------- Graphiques
    SD.setupCharts = function () {
        if (!window.Chart || SD._chartsReady) return;
        SD._chartsReady = true;
        Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
        Chart.defaults.font.size = 12;
        Chart.defaults.color = SD.colors.muted;
        Chart.defaults.borderColor = SD.colors.grid;
        Chart.defaults.plugins.legend.labels.usePointStyle = true;
        Chart.defaults.plugins.legend.labels.boxWidth = 8;
        Chart.defaults.plugins.tooltip.backgroundColor = "#0f172a";
        Chart.defaults.plugins.tooltip.padding = 10;
        Chart.defaults.plugins.tooltip.cornerRadius = 8;
        Chart.defaults.plugins.tooltip.titleFont = { weight: "600" };
        Chart.defaults.maintainAspectRatio = false;
    };

    SD.shortDate = function (iso) {
        const d = new Date(iso + "T00:00:00");
        return d.toLocaleDateString("fr-FR", { day: "2-digit", month: "short" });
    };

    // ------------------------------------------------------------ Suivi job
    SD.pollJob = function (url, onUpdate, interval) {
        let stopped = false;
        async function tick() {
            if (stopped) return;
            try {
                const response = await fetch(url, { headers: { Accept: "application/json" } });
                const data = await response.json();
                onUpdate(data);
                if (data.finished) return;
            } catch (error) {
                console.warn("Suivi du job interrompu", error);
            }
            setTimeout(tick, interval || 1200);
        }
        tick();
        return () => (stopped = true);
    };

    // ------------------------------------------------- Confirmation d'actions
    document.addEventListener("submit", (event) => {
        const message = event.target.getAttribute("data-confirm");
        if (message && !window.confirm(message)) event.preventDefault();
    });

    // Bandeaux de découverte de l'IA : masquables, mémorisés dans le navigateur.
    document.querySelectorAll("[data-onboarding]").forEach((box) => {
        const key = "sd-onboarding-" + box.dataset.onboarding;
        if (!localStorage.getItem(key)) box.classList.remove("hidden");
        const close = box.querySelector("[data-dismiss-onboarding]");
        if (close) close.addEventListener("click", () => { localStorage.setItem(key, "1"); box.remove(); });
    });

    // Les toasts disparaissent seuls.
    window.addEventListener("load", () => {
        setTimeout(() => document.querySelectorAll(".toast").forEach((t) => t.remove()), 7000);
    });
})();
