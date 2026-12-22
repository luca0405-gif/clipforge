/**
 * <clip-forge> – ClipForge als Bereich im LifeOS-Dashboard. Ohne Abhängigkeiten.
 * Diese Datei ins Dashboard kopieren (nicht von ClipForge laden: sonst fehlt der Bereich, wenn ClipForge nicht läuft).
 *
 *   <script src="/static/clipforge-panel.js" defer></script>
 *   <clip-forge path="/library" mode="dark" start-url="/clipforge/start"></clip-forge>
 *
 * Attribute:  src (Standard http://127.0.0.1:8765), path (Startseite), mode (light|dark|system), theme (apple|xiaomi),
 *             hide (Punkte der ClipForge-Navigation ausblenden, die das Dashboard selbst hat, z. B. "/tiktok"; mehrere mit Komma),
 *             start-url (POST-Adresse im Dashboard, die ClipForge startet; ohne sie fehlt der Startknopf)
 * Ereignisse: clipforge-status {online, running}, clipforge-route {path}
 */
(() => {
  const STYLE = `
    :host { display: block; position: relative; height: 100%; min-height: 640px; border-radius: 24px; overflow: hidden; }
    iframe { width: 100%; height: 100%; min-height: inherit; border: 0; display: block; opacity: 0; transition: opacity .35s ease; color-scheme: auto; }
    iframe.ready { opacity: 1; }
    .state { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; gap: 12px; padding: 24px; text-align: center; font: 15px/1.45 inherit; font-family: inherit; }
    .state[hidden] { display: none; }
    .title { font-size: 20px; font-weight: 650; letter-spacing: -.02em; }
    .text { opacity: .7; max-width: 44ch; }
    button { font: inherit; font-weight: 600; padding: 10px 20px; border: 0; border-radius: 999px; color: #fff; background: #0a84ff; cursor: pointer; }
    button:disabled { opacity: .55; cursor: default; }
    @media (prefers-reduced-motion: reduce) { iframe { transition: none; } }`;

  class ClipForge extends HTMLElement {
    static observedAttributes = ["path", "mode", "theme", "hide"];
    #frame; #state; #title; #text; #button; #timer; #readyTimer; #online = null; #running = 0; #ready = false; #starting = 0;

    constructor() {
      super();
      this.attachShadow({ mode: "open" }).innerHTML =
        `<style>${STYLE}</style><div class="state" role="status"><div class="title"></div><div class="text"></div><button hidden>ClipForge starten</button></div>`;
      const $ = (s) => this.shadowRoot.querySelector(s);
      this.#state = $(".state"); this.#title = $(".title"); this.#text = $(".text"); this.#button = $("button");
      this.#button.addEventListener("click", () => this.#start());
    }

    get base() { return new URL(this.getAttribute("src") || "http://127.0.0.1:8765").origin; }

    connectedCallback() {
      window.addEventListener("message", this.#onMessage);
      this.#show("ClipForge wird geladen …");
      this.#check();
    }

    disconnectedCallback() {
      window.removeEventListener("message", this.#onMessage);
      clearTimeout(this.#timer); clearTimeout(this.#readyTimer);
      this.#frame?.remove(); this.#frame = null; this.#ready = false; this.#online = null;
    }

    attributeChangedCallback(name, before, value) {
      if (!this.#ready || before === value) return;
      if (name === "path") this.navigate(value || "/");
      else this.#sendAppearance();
    }

    /** Seite in ClipForge öffnen, z. B. navigate("/library"). */
    navigate(path) {
      if (this.#ready) this.#send("navigate", { path });
      else this.setAttribute("path", path);
    }

    #send(type, data) { this.#frame?.contentWindow?.postMessage({ type: `clipforge:${type}`, ...data }, this.base); }
    #sendAppearance() { this.#send("appearance", { mode: this.getAttribute("mode"), theme: this.getAttribute("theme"),
      hide: (this.getAttribute("hide") || "").split(",").map((x) => x.trim()).filter(Boolean) }); }
    #emit(name, detail) { this.dispatchEvent(new CustomEvent(`clipforge-${name}`, { detail, bubbles: true, composed: true })); }

    #show(title, text = "", canStart = false) {
      this.#state.hidden = false;
      this.#title.textContent = title;
      this.#text.textContent = text;
      this.#button.hidden = !(canStart && this.hasAttribute("start-url"));
      this.#button.disabled = false;
    }

    #setOnline(online) {
      if (online === this.#online) return;
      this.#online = online;
      if (!online) this.#running = 0;
      this.#emit("status", { online, running: this.#running });
    }

    async #ping() {
      try {
        const r = await fetch(`${this.base}/api/ping`, { signal: AbortSignal.timeout(3000), cache: "no-store" });
        return (await r.json()).app === "clipforge";
      } catch { return false; }
    }

    async #check() {
      clearTimeout(this.#timer);
      const online = await this.#ping();
      if (!this.isConnected) return;
      this.#setOnline(online);
      if (online) { this.#starting = 0; if (!this.#frame) this.#load(); }
      else if (!this.#frame && Date.now() > this.#starting) {
        // Ist ClipForge schon geöffnet und fällt kurz aus, bleibt die Ansicht stehen: Sie verbindet sich selbst neu.
        this.#show("ClipForge läuft nicht", this.hasAttribute("start-url")
          ? "Starte ClipForge, dann erscheint es hier von selbst."
          : "Starte ClipForge über die Verknüpfung auf dem Desktop, dann erscheint es hier von selbst.", true);
      }
      this.#timer = setTimeout(() => this.#check(), online ? 15000 : 2500);
    }

    #load() {
      const path = this.getAttribute("path") || "/";
      this.#show("ClipForge wird geladen …");
      this.#frame = Object.assign(document.createElement("iframe"), { title: "ClipForge", allow: "clipboard-write; fullscreen; autoplay" });
      this.#frame.src = this.base + (path.startsWith("/") ? path : `/${path}`);
      this.shadowRoot.append(this.#frame);
      this.#readyTimer = setTimeout(() => this.#show("ClipForge lässt sich hier nicht anzeigen",
        `Vermutlich fehlt ${location.origin} in der ClipForge-Einstellung „dashboard_origins“, oder ClipForge ist zu alt.`), 10000);
    }

    async #start() {
      this.#show("ClipForge startet …", "Das dauert meist nur ein paar Sekunden.", true);
      this.#button.disabled = true;
      this.#starting = Date.now() + 60000;
      try {
        const r = await fetch(this.getAttribute("start-url"), { method: "POST" });
        if (!r.ok) throw new Error(`Fehler ${r.status}`);
        this.#check();
      } catch (e) {
        this.#starting = Date.now() + 8000;
        this.#show("ClipForge ließ sich nicht starten", e.message, true);
      }
    }

    #onMessage = (ev) => {
      if (!this.#frame || ev.source !== this.#frame.contentWindow || ev.origin !== this.base) return;
      const d = ev.data ?? {};
      if (d.type === "clipforge:ready") {
        clearTimeout(this.#readyTimer);
        this.#ready = true;
        this.#state.hidden = true;
        this.#frame.classList.add("ready");
        this.#sendAppearance();
      } else if (d.type === "clipforge:route") this.#emit("route", { path: d.path });
      else if (d.type === "clipforge:status") {
        this.#running = d.running;
        this.#online = d.connected;
        this.#emit("status", { online: d.connected, running: d.running });
      }
    };
  }

  if (!customElements.get("clip-forge")) customElements.define("clip-forge", ClipForge);
})();
