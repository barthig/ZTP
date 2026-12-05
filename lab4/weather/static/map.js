"use strict";

const byId = id => document.getElementById(id);
const controls = Object.fromEntries(
    ["model", "run", "valid", "parameter", "product"].map(name => [name, byId(name)])
);
const modelNames = { gfs: "NOAA GFS", ifs: "ECMWF IFS" };
const parameters = { "2t": "Temperatura na 2 m", msl: "Ciśnienie na poziomie morza", prmsl: "Ciśnienie na poziomie morza" };
const dateFormat = new Intl.DateTimeFormat("pl-PL", { dateStyle: "short", timeStyle: "short", timeZone: "UTC" });
const numberFormat = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 2 });
let fields = [];
let map, overlay, bounds, maxLatitude, imageUrl, pending;

function fill(select, options) {
    const previous = select.value;
    select.replaceChildren(...Array.from(options, ([value, label]) => new Option(label, value)));
    if (Array.from(select.options).some(option => option.value === previous)) select.value = previous;
}

function parameterKey(field) {
    const key = field.key;
    return JSON.stringify([key.parameter.param_id, key.level_type, key.level, key.step_type, key.step_range]);
}

function parameterLabel(field) {
    const { parameter, level_type, level, step_type, step_range } = field.key;
    const name = parameters[parameter.short_name] || parameter.name;
    const interval = step_type === "instant" ? "" : ` · ${step_type} ${step_range}`;
    return `${name} · ${level_type} ${level}${interval}`;
}

function updateControls() {
    const inModel = fields.filter(field => field.key.run.model === controls.model.value);
    fill(controls.run, new Map(inModel.map(field => [
        field.key.run.initialized_at, dateFormat.format(new Date(field.key.run.initialized_at))
    ])));
    const inRun = inModel.filter(field => field.key.run.initialized_at === controls.run.value);
    fill(controls.valid, new Map(inRun.map(field => [field.key.valid_at, dateFormat.format(new Date(field.key.valid_at))])));
    const inTime = inRun.filter(field => field.key.valid_at === controls.valid.value);
    fill(controls.parameter, new Map(inTime.map(field => [parameterKey(field), parameterLabel(field)])));
    const matching = inTime.filter(field => parameterKey(field) === controls.parameter.value);
    const options = new Map();
    const selectedFields = new Map();
    for (const field of matching) {
        const value = field.member === null ? "det" : `member-${field.member}`;
        options.set(value, field.member === null ? "Prognoza deterministyczna" : `Człon ${field.member}`);
        selectedFields.set(value, [field, "member"]);
    }
    const ensemble = matching.find(field => field.available_members.length >= 2);
    if (ensemble) {
        const count = ensemble.available_members.length;
        options.set("mean", `Średnia (${count} czł.)`);
        options.set("spread", `Odchylenie standardowe (${count} czł.)`);
        selectedFields.set("mean", [ensemble, "mean"]);
        selectedFields.set("spread", [ensemble, "spread"]);
    }
    fill(controls.product, options);
    controls.product.disabled = options.size < 2;
    if (selectedFields.has(controls.product.value)) showRaster(...selectedFields.get(controls.product.value));
}

async function load(url, options) {
    const response = await fetch(url, options);
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(typeof error.detail === "string" ? error.detail : `HTTP ${response.status}`);
    }
    return response;
}

function clearRaster() {
    if (overlay) map.removeLayer(overlay);
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    overlay = imageUrl = null;
    byId("legend").hidden = byId("png").hidden = true;
}

function leafletBounds({ west, south, east, north }) {
    return [[south, west], [north, east]];
}

async function showRaster(field, product) {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    clearRaster();
    byId("status").textContent = "Wczytywanie warstwy…";
    const area = bounds;
    const query = new URLSearchParams({ ...area, product });
    try {
        const response = await load(`/api/fields/${field.id}/map.png?${query}`, { signal: request.signal });
        const image = await response.blob();
        if (request.signal.aborted) return;
        imageUrl = URL.createObjectURL(image);
        overlay = L.imageOverlay(imageUrl, leafletBounds(area), {
            opacity: 1 - Number(byId("opacity").value) / 100,
            alt: parameterLabel(field)
        }).addTo(map);
        const minimum = Number(response.headers.get("X-Scale-Min"));
        const maximum = Number(response.headers.get("X-Scale-Max"));
        const unit = response.headers.get("X-Scale-Unit");
        byId("min").textContent = numberFormat.format(minimum);
        byId("mid").textContent = numberFormat.format((minimum + maximum) / 2);
        byId("max").textContent = numberFormat.format(maximum);
        byId("unit").textContent = unit ? ` · ${unit === "degC" ? "°C" : unit}` : "";
        byId("legend").hidden = byId("png").hidden = false;
        byId("png").href = imageUrl;
        byId("status").textContent = "";
    } catch (error) {
        if (!request.signal.aborted) byId("status").textContent = `Nie udało się wczytać warstwy. ${error.message}`;
    }
}

async function start() {
    try {
        const [config, list] = await Promise.all([
            load("/api/map-config").then(response => response.json()),
            load("/api/fields").then(response => response.json())
        ]);
        if (!window.L) throw new Error("Biblioteka Leaflet jest niedostępna.");
        fields = list;
        bounds = config.bounds;
        maxLatitude = config.max_latitude;
        map = L.map("map").fitBounds(leafletBounds(bounds));
        L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        }).addTo(map);
        L.control.scale({ imperial: false }).addTo(map);
        if (fields.length === 0) {
            byId("status").textContent = "Katalog jest pusty. Pobierz prognozy i odśwież stronę.";
            return;
        }
        fill(controls.model, new Map(fields.map(field => [field.key.run.model, modelNames[field.key.run.model]])));
        byId("filters").disabled = false;
        for (const control of Object.values(controls)) control.addEventListener("change", updateControls);
        byId("opacity").addEventListener("input", event => overlay?.setOpacity(1 - Number(event.target.value) / 100));
        byId("viewport").addEventListener("click", () => {
            const visible = map.getBounds();
            const west = Math.max(-180, visible.getWest());
            const east = Math.min(180, visible.getEast());
            const south = Math.max(-maxLatitude, visible.getSouth());
            const north = Math.min(maxLatitude, visible.getNorth());
            if (west >= east || south >= north) {
                byId("status").textContent = "Przesuń mapę w granice obsługiwanego obszaru.";
                return;
            }
            bounds = { west, south, east, north };
            updateControls();
        });
        updateControls();
    } catch (error) {
        byId("status").textContent = `Nie udało się uruchomić mapy. ${error.message}`;
    }
}

start();
