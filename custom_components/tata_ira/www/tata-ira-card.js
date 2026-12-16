const TATA_MODELS = {
  punch: "Tata Punch",
  punch_kaziranga: "Tata Punch Kaziranga",
  punch_camo: "Tata Punch Camo",
  nexon: "Tata Nexon / Dark",
  harrier: "Tata Harrier / Dark",
  safari: "Tata Safari / Dark",
  altroz: "Tata Altroz / Dark",
  tiago: "Tata Tiago",
  tigor: "Tata Tigor",
  curvv: "Tata Curvv / Dark",
};

class TataIraCard extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _prefix() {
    if (this._config.prefix) return this._config.prefix;
    const svc = Object.keys(this._hass.states).find((k) =>
      k.startsWith("sensor.") && k.endsWith("_next_service_due_days")
    );
    return svc ? svc.replace(/^sensor\./, "").replace(/_next_service_due_days$/, "") : "tata_";
  }

  _entity(suffix) {
    const p = this._prefix();
    return Object.keys(this._hass.states).find((k) => k.endsWith(suffix) && k.includes(p));
  }

  _st(suffix, fallback = "—") {
    const id = this._entity(suffix);
    return id ? this._hass.states[id]?.state ?? fallback : fallback;
  }

  _press(suffix) {
    const id = this._entity(suffix);
    if (id && this._hass) {
      this._hass.callService("button", "press", { entity_id: id });
    }
  }

  _render() {
    if (!this._hass || !this._config) return;

    const p = this._prefix();
    const tracker = Object.values(this._hass.states).find(
      (s) => s.entity_id.startsWith("device_tracker.") && s.entity_id.includes(p)
    );
    const isHome = !tracker || tracker.state === "home";
    const locLabel = isHome ? "Home" : "Away";
    const connected = this._st("_connected", "off") === "on";
    const ignitionOn = this._st("_ignition", "off") === "on";
    const fuelRaw = parseFloat(this._st("_fuel", "0"));
    const fuelPct = Number.isFinite(fuelRaw) ? Math.min(100, Math.max(0, fuelRaw)) : 0;
    const fuelText = this._st("_fuel", "—");
    const range = this._st("_range", "—");
    const odo = this._st("_odometer", "—");
    const svcDaysRaw = parseFloat(this._st("_next_service_due_days", "0"));
    const svcPct = Number.isFinite(svcDaysRaw) ? Math.min(100, Math.max(5, Math.round((svcDaysRaw / 365) * 100))) : 0;
    const svcDays = this._st("_next_service_due_days", "—");
    const svcKm = this._st("_next_service_due_km", "—");
    const unlocked = this._st("_lock", "off") === "on";

    const modelName = (this._config.name !== undefined ? this._config.name : (TATA_MODELS[this._config.model] || "Tata iRA"));
    const driving = !isHome;
    const lightsOn = isHome && ignitionOn;

    const imgName = driving ? "driving" : lightsOn ? "lights_on" : "parked";
    const imgSrc = `/tata_ira/images/${imgName}.gif`;
    const renderKey = `${modelName}|${locLabel}|${odo}|${connected}|${driving}|${lightsOn}|${fuelPct}|${fuelText}|${range}|${svcDays}|${svcKm}|${unlocked}|${imgName}`;
    if (this._lastKey === renderKey) return;
    this._lastKey = renderKey;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        .card {
          padding: 20px;
          border-radius: 22px;
          background: rgba(20, 23, 29, 0.84);
          backdrop-filter: blur(20px);
          -webkit-backdrop-filter: blur(20px);
          border: 1px solid rgba(255, 255, 255, 0.1);
          box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
          color: #f3f4f6;
          font-family: "Inter", "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        }
        .header {
          text-align: center;
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 6px;
        }
        .title { font-size: 18px; font-weight: 700; letter-spacing: 0.01em; }
        .meta {
          display: flex;
          align-items: center;
          gap: 14px;
          font-size: 13px;
          color: rgba(255, 255, 255, 0.7);
          font-variant-numeric: tabular-nums;
        }
        .status-line {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          font-size: 13px;
          font-weight: 600;
          color: ${connected ? "#4ade80" : "#f87171"};
        }
        .dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: ${connected ? "#22c55e" : "#ef4444"};
          box-shadow: 0 0 8px ${connected ? "#22c55e" : "#ef4444"};
        }
        .car-stage {
          margin: 14px 0;
          border-radius: 14px;
          overflow: hidden;
          background: rgba(255, 255, 255, 0.02);
          display: flex;
          align-items: center;
          justify-content: center;
          min-height: 145px;
        }
        .car-img {
          width: 100%;
          max-height: 175px;
          object-fit: cover;
          display: block;
        }
        .bar-wrap { margin-bottom: 12px; }
        .bar-track {
          width: 100%;
          height: 16px;
          border-radius: 6px;
          background: rgba(0, 0, 0, 0.45);
          overflow: hidden;
          border: 1px solid rgba(255, 255, 255, 0.08);
        }
        .bar-fill-fuel {
          height: 100%;
          width: ${fuelPct}%;
          background: linear-gradient(90deg, #991b1b, #dc2626);
          border-radius: 5px;
          transition: width 0.4s ease;
        }
        .bar-fill-svc {
          height: 100%;
          width: ${svcPct}%;
          background: linear-gradient(90deg, #1d4ed8, #3b82f6);
          border-radius: 5px;
          transition: width 0.4s ease;
        }
        .bar-labels {
          display: flex;
          justify-content: space-between;
          font-size: 13px;
          font-weight: 600;
          margin-top: 6px;
          font-variant-numeric: tabular-nums;
        }
        .actions {
          display: flex;
          justify-content: space-around;
          align-items: center;
          margin-top: 16px;
          padding-top: 8px;
        }
        .btn {
          width: 44px;
          height: 44px;
          border-radius: 50%;
          border: none;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          background: rgba(255, 255, 255, 0.08);
          color: rgba(255, 255, 255, 0.85);
          transition: transform 0.15s ease, background 0.15s ease;
        }
        .btn:hover { transform: scale(1.07); background: rgba(255, 255, 255, 0.14); }
        .btn.locked { background: rgba(239, 68, 68, 0.22); color: #f87171; }
        .btn.unlocked { background: rgba(34, 197, 94, 0.22); color: #4ade80; }
        ha-icon { --mdc-icon-size: 20px; }
      </style>
      <div class="card">
        <div class="header">
          <div class="title">${modelName}</div>
          <div class="meta">
            <span>📍 ${locLabel}</span>
            <span>⏱ ${odo} km</span>
          </div>
          <div class="status-line">
            <span class="dot"></span>
            <span>${connected ? "Online" : "Offline"}${driving ? " • Driving" : ""}</span>
          </div>
        </div>

        <div class="car-stage">
          <img class="car-img" src="${imgSrc}" onerror="if(this.src.endsWith('.gif')){this.src='/tata_ira/images/${imgName}.jpg';}else if(this.src.endsWith('.jpg')){this.src='/tata_ira/images/${imgName}.jpeg';}else if(this.src.endsWith('.jpeg')){this.src='/tata_ira/images/${imgName}.png';}else{this.style.display='none';}" alt="${modelName}" />
        </div>

        <div class="bar-wrap">
          <div class="bar-track"><div class="bar-fill-fuel"></div></div>
          <div class="bar-labels">
            <span>${fuelText}% Fuel</span>
            <span>${range} km</span>
          </div>
        </div>

        ${isHome ? `
        <div class="bar-wrap">
          <div class="bar-track"><div class="bar-fill-svc"></div></div>
          <div class="bar-labels">
            <span>Service: ${svcDays} d left</span>
            <span>${svcKm} km</span>
          </div>
        </div>` : ""}

        <div class="actions">
          <div class="btn ${unlocked ? "unlocked" : "locked"}" id="lock_status" title="${unlocked ? "Unlocked" : "Locked"}">
            <ha-icon icon="${unlocked ? "mdi:lock-open-variant" : "mdi:lock"}"></ha-icon>
          </div>
          <button class="btn" id="btn_refresh" title="Refresh">
            <ha-icon icon="mdi:refresh"></ha-icon>
          </button>
        </div>
      </div>
    `;

    this.shadowRoot.querySelector("#btn_refresh")?.addEventListener("click", () => this._press("_refresh"));
  }

  static getConfigElement() {
    return document.createElement("tata-ira-card-editor");
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  static getStubConfig() {
    return {};
  }
}

class TataIraCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const existing = this.shadowRoot.querySelector("#name");
    if (existing) {
      if (this.shadowRoot.activeElement !== existing && this._config.name !== undefined) {
        existing.value = this._config.name;
      }
      return;
    }
    const model = this._config.model;
    this.shadowRoot.innerHTML = `
      <style>
        .ed { display: flex; flex-direction: column; gap: 12px; padding: 8px 0; font-family: sans-serif; }
        label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
        input { padding: 6px; border-radius: 6px; border: 1px solid #555; background: #1e222a; color: #fff; }
        .hint { font-size: 12px; color: #9ca3af; }
      </style>
      <div class="ed">
        <label>Car Name
          <input id="name" type="text" placeholder="e.g. Tata Nexon Dark" value="${this._config.name || TATA_MODELS[model] || "Tata iRA"}" />
        </label>
        <div class="hint">Place <b>parked</b>, <b>lights_on</b>, and <b>driving</b> (<code>.gif</code>, <code>.jpg</code>, <code>.jpeg</code>, or <code>.png</code>) inside <code>custom_components/tata_ira/www/images/</code>, then force-refresh your browser (<code>Ctrl+Shift+R</code>).</div>
      </div>
    `;
    this.shadowRoot.querySelector("#name").addEventListener("input", (e) => {
      this._config = { ...this._config, name: e.target.value };
      this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
    });
  }
}

customElements.define("tata-ira-card", TataIraCard);
customElements.define("tata-ira-card-editor", TataIraCardEditor);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "tata-ira-card",
  name: "Tata iRA Card",
  description: "Glassmorphic Tata iRA vehicle card",
});
