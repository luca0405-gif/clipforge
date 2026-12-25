/** LifeOS-Dashboard: Navigation, Seiten und Aktualisierung. Ohne Build-Schritt und ohne Bibliotheken. */
import "./clipforge-panel.js";
import config from "./config.js";
import { DEMO, daten } from "./daten.js";
import { adresse, euro, heute, html, monat, plus, prozent, symbol, tag, tagKurz, trend, vor, zahl } from "./hilfen.js";

const $ = (s) => document.querySelector(s);
const merken = { lies: (k) => { try { return localStorage.getItem(`lifeos.${k}`); } catch { return null; } },
  setze: (k, v) => { try { localStorage.setItem(`lifeos.${k}`, v); } catch { /* privates Fenster */ } } };

const PUNKTE = [
  { id: "start", name: "Start" },
  { id: "clipforge", name: "ClipForge", gruppe: "Clips" },
  { id: "tiktok", name: "TikTok" },
  { id: "einnahmen", name: "Einnahmen" },
  { id: "auftraege", name: "Aufträge", gruppe: "Claude" },
  { id: "agenten", name: "Agenten" },
];
const FARBEN = ["#338ced", "#e76624", "#00a888", "#d28e05"];

const zustand = { konto: merken.lies("konto") ?? "", tab: "dich", offen: null, alle: {}, laeuft: new Set(), clipforge: null };
const stand = {}; // Schlüssel → { wert, fehler }

// ------------------------------------------------------------------------------------------------ Daten laden
const quellen = {
  clips: () => daten.clips(),
  tiktok: () => daten.tiktok(zustand.konto),
  auftraege: () => daten.auftraege(),
  einnahmen: () => daten.einnahmen(),
  agenten: () => daten.agenten(),
};
const nummer = {};
async function lade(name, holen = quellen[name]) {
  const n = (nummer[name] = (nummer[name] ?? 0) + 1);
  let neu;
  try { neu = { wert: await holen(), fehler: "" }; }
  catch (e) { neu = { wert: stand[name]?.wert, fehler: e.name === "TypeError" || e.name === "TimeoutError" ? "nicht erreichbar" : e.message }; }
  if (n !== nummer[name]) return; // eine neuere Anfrage läuft schon
  stand[name] = neu;
  zeichne();
}
const ladeAlles = () => Promise.all([...Object.keys(quellen).map((k) => lade(k)), route().id === "tiktok" && route().rest && route().rest !== "verbinden" ? ladeVideo(route().rest) : null]);
const ladeVideo = (id) => lade(`video:${id}`, () => daten.video(id));

// ------------------------------------------------------------------------------------------------ Bausteine
const zeile = ({ titel, text, rechts = "", links = "", href }) => {
  const inhalt = html`${links}<span class="wachs"><span class="zt">${titel}</span>${text ? html`<span class="leise">${text}</span>` : ""}</span>${rechts}`;
  return href ? html`<a class="zeile" href="${href}" ${extern(href)}>${inhalt}${symbol(/^http/.test(href) ? "extern" : "pfeil")}</a>` : html`<div class="zeile">${inhalt}</div>`;
};
const extern = (href) => (/^http/.test(href) ? html`target="_blank" rel="noopener"` : "");
const karte = (titel, inhalt, rechts = "") => html`<section class="glas karte">${titel ? html`<div class="kopf"><h2>${titel}</h2>${rechts}</div>` : ""}${inhalt}</section>`;
const leer = (titel, text, knopf = "") => html`<section class="glas karte leer"><h2>${titel}</h2><p class="leise">${text}</p>${knopf}</section>`;
const kachel = (href, titel, wert, text) => html`<a class="glas kachel" href="${href}"><span class="kopf"><span class="leise">${titel}</span>${symbol("pfeil")}</span><span class="gross">${wert}</span><span>${text}</span></a>`;
const knopf = (text, aktion, id, haupt) => html`<button class="knopf ${haupt ? "haupt" : ""}" data-aktion="${aktion}" data-id="${id}" ${zustand.laeuft.has(`${aktion}:${id}`) ? "disabled" : ""}>${text}</button>`;
const umschalter = (name, auswahl, aktiv) => html`<div class="umschalter" role="group" aria-label="${name}">${auswahl.map(([id, text]) => html`<button data-aktion="${name}" data-id="${id}" aria-pressed="${id === aktiv}">${text}</button>`)}</div>`;
const warten = () => html`<p class="leise laden">Wird geladen …</p>`;
const clipforgeAus = (fehler) => leer(fehler === "nicht erreichbar" ? "ClipForge läuft nicht" : "ClipForge meldet einen Fehler",
  fehler === "nicht erreichbar" ? "Starte ClipForge, dann erscheinen die Zahlen hier von selbst." : fehler, html`<a class="knopf haupt" href="#/clipforge">ClipForge öffnen</a>`);

function saeulen(werte, { beschriften = () => true, text = zahl, legende } = {}) {
  // werte: [{ name, teile: [{ wert, farbe }], hinweis }]
  const B = 600, H = 220, unten = H - 28, oben = 26, schritt = B / werte.length, breite = Math.min(48, schritt - 10);
  const summe = (w) => w.teile.reduce((a, t) => a + t.wert, 0);
  const max = Math.max(1, ...werte.map(summe));
  const teile = werte.map((w, i) => {
    const x = i * schritt + (schritt - breite) / 2, sichtbar = w.teile.filter((t) => t.wert > 0);
    let y = unten;
    const formen = sichtbar.map((t, k) => {
      const letzte = k === sichtbar.length - 1, h = Math.max(1, ((unten - oben) * t.wert) / max - (k ? 2 : 0)), r = letzte ? Math.min(5, h) : 0;
      if (k) y -= 2;
      y -= h;
      return html`<path d="M${x} ${y + h}V${y + r}q0-${r} ${r}-${r}h${breite - 2 * r}q${r} 0 ${r} ${r}V${y + h}z" fill="${t.farbe}"/>`;
    });
    return html`<g><title>${w.name}: ${text(summe(w))}${w.hinweis ? `, ${w.hinweis}` : ""}</title><rect x="${i * schritt}" y="0" width="${schritt}" height="${unten}" fill="transparent"/>${formen}
      ${sichtbar.length && beschriften(w, i, max, summe) ? html`<text class="v" x="${x + breite / 2}" y="${y - 8}">${text(summe(w))}</text>` : ""}<text x="${x + breite / 2}" y="${H - 6}">${w.name}</text></g>`;
  });
  return html`<div class="bild">${legende ? html`<div class="legende">${legende.map(([n, f]) => html`<span><i style="background:${f}"></i>${n}</span>`)}</div>` : ""}
    <svg viewBox="0 0 ${B} ${H}" role="img" aria-label="${werte.map((w) => `${w.name}: ${text(summe(w))}`).join(", ")}"><path class="achse" d="M0 ${unten + 0.5}H${B}"/>${teile}</svg></div>`;
}

function linie(punkte) {
  const B = 600, H = 250, unten = H - 30, t0 = +new Date(punkte[0].at), t1 = +new Date(punkte.at(-1).at), max = Math.max(1, ...punkte.map((p) => p.views));
  const x = (p) => 14 + ((B - 28) * (new Date(p.at) - t0)) / Math.max(1, t1 - t0), y = (p) => unten - ((unten - 20) * p.views) / max;
  const pfad = punkte.map((p) => `${x(p).toFixed(1)} ${y(p).toFixed(1)}`).join("L"), ende = punkte.at(-1);
  return html`<svg class="verlauf" viewBox="0 0 ${B} ${H}" role="img" aria-label="Von ${zahl(punkte[0].views)} auf ${zahl(ende.views)} Aufrufe"><path class="achse" d="M0 ${unten + 0.5}H${B}"/>
    <path d="M${pfad}V${unten}H14z" fill="rgb(10 132 255/.18)"/><path d="M${pfad}" fill="none" stroke="#0a84ff" stroke-width="3" stroke-linejoin="round"/>
    ${punkte.map((p) => html`<circle cx="${x(p)}" cy="${y(p)}" r="9" fill="transparent"><title>${tagKurz(p.at)}: ${zahl(p.views)}</title></circle>`)}
    <circle cx="${x(ende)}" cy="${y(ende)}" r="6" fill="#0a84ff" stroke="#fff" stroke-width="2" pointer-events="none"/>
    <text x="14" y="${H - 6}" style="text-anchor:start">${tagKurz(punkte[0].at)}</text><text x="${B - 14}" y="${H - 6}" style="text-anchor:end">${tagKurz(ende.at)}</text></svg>`;
}

// ------------------------------------------------------------------------------------------------ Auswertungen
const auftraege = () => (stand.auftraege?.wert?.verbunden ? stand.auftraege.wert.auftraege : null);
const fuerDich = () => auftraege()?.filter((a) => a.stand === "freigeben" || a.stand === "abnehmen") ?? [];
const agenten = (...art) => stand.agenten?.wert?.agenten.filter((a) => art.includes(a.stand)) ?? [];
const kontoName = (a) => a.username || a.display_name || "Konto";

function woche(t) {
  const erster = new Date(); erster.setHours(12, 0, 0, 0); erster.setDate(erster.getDate() - 13);
  const tage = Array.from({ length: 14 }, (_, i) => { const d = new Date(erster); d.setDate(d.getDate() + i); return d; });
  const nachTag = new Map(t.daily.map((d) => [d.date, d]));
  const reihe = tage.map((d) => { const x = nachTag.get(new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10)); return { d, wert: x?.views ?? 0, tage: x?.covers_days ?? 1 }; });
  const summe = (r) => r.reduce((a, x) => a + x.wert, 0);
  const lange = t.tracking_since && Date.now() - new Date(t.tracking_since) >= 14 * 864e5;
  return { neu: t.daily.length ? summe(reihe.slice(7)) : t.totals.views_7d ?? null, trend: lange ? prozent(summe(reihe.slice(7)), summe(reihe.slice(0, 7))) : null, reihe: reihe.slice(7) };
}
const monatSumme = (m) => Object.values(m?.betraege ?? {}).reduce((a, b) => a + b, 0);
function geld() {
  const e = stand.einnahmen?.wert;
  if (!e?.verbunden || !e.monate.length) return null;
  const jetzt = e.monate.at(-1), davor = e.monate.at(-2);
  return { ...e, jetzt, summe: monatSumme(jetzt), trend: davor ? prozent(monatSumme(jetzt), monatSumme(davor)) : null, davor };
}

// ------------------------------------------------------------------------------------------------ Seiten
const auftragKnopf = (a) => (a.stand === "freigeben" ? knopf("Freigeben", "freigeben", a.id, true) : html`<a class="knopf" href="#/auftraege/${encodeURIComponent(a.id)}">Ansehen</a>`);
const agentKnopf = (a, haupt) => (adresse(a.link) ? html`<a class="knopf ${haupt ? "haupt" : ""}" href="${a.link}" target="_blank" rel="noopener">Antworten</a>` : "");

const seiten = {
  start() {
    const dich = [
      ...fuerDich().map((a) => zeile({ titel: a.titel, text: a.stand === "freigeben" ? "Neuer Auftrag" : "Auftrag ist fertig", rechts: auftragKnopf(a) })),
      ...agenten("wartet", "fehler").map((a) => zeile({ titel: a.text || a.name, text: a.stand === "fehler" ? "Agent ist abgebrochen" : a.text ? `Frage von „${a.name}“` : "Agent wartet auf dich", rechts: agentKnopf(a) })),
    ];
    const alt = stand.auftraege && !auftraege() ? zeile({ titel: "Aufträge ansehen", text: "Freigaben findest du in der bisherigen Liste", href: "#/auftraege" }) : "";
    const t = stand.tiktok?.wert, w = t && woche(t), g = geld(), c = stand.clips?.wert;
    const bereit = c?.latest_clips.filter((x) => !x.published).length, laufend = c?.jobs.length ?? 0;
    const aus = (s) => (s?.fehler ? "ClipForge läuft nicht" : "Wird geladen …");
    return html`${karte("Wartet auf dich", dich.length || alt ? html`${dich}${alt}` : html`<p class="leise ruhe">${stand.agenten && stand.auftraege ? "Gerade nichts. Alles erledigt." : "Wird geladen …"}</p>`)}
      <div class="drei">${kachel("#/tiktok", "TikTok, 7 Tage", t ? zahl(w.neu) : "–", t ? (w.trend == null ? html`<span class="leise">${t.accounts.length ? "neue Aufrufe" : "Noch kein Konto verbunden"}</span>` : trend(w.trend, "Aufrufe")) : html`<span class="leise">${aus(stand.tiktok)}</span>`)}
      ${kachel("#/einnahmen", g ? `Verdient im ${monat(g.jetzt.monat)}` : "Verdient", g ? euro(g.summe) : "–", g ? trend(g.trend, g.davor ? `zum ${monat(g.davor.monat)}` : "") : html`<span class="leise">Noch nicht verbunden</span>`)}
      ${kachel("#/clipforge/library", "Bereit zum Hochladen", c ? (bereit === 1 ? "1 Clip" : `${bereit} Clips`) : "–", html`<span class="leise">${c ? (laufend ? `${laufend} ${laufend === 1 ? "Aufgabe läuft" : "Aufgaben laufen"}` : "Gerade läuft nichts") : aus(stand.clips)}</span>`)}</div>
      ${config.weitere.length ? html`<div class="nur-handy">${karte("Weitere Bereiche", config.weitere.map((x) => zeile({ titel: x.name, href: `#/weitere/${x.id}` })))}</div>` : ""}`;
  },

  tiktok(id) {
    // Eigene kleine ClipForge-Seite: Client Key und Secret bleiben bei ClipForge, das Dashboard sieht sie nie
    if (id === "verbinden") return html`<clip-forge class="verbinden" src="${config.clipforge}" path="/tiktok/verbinden" mode="dark" theme="apple" start-url="${config.api}/clipforge/start"></clip-forge>`;
    if (id) return video(id);
    const s = stand.tiktok, t = s?.wert;
    if (!t) return s?.fehler ? clipforgeAus(s.fehler) : warten();
    if (!t.accounts.length) return leer("Noch kein TikTok-Konto verbunden", "Melde dich einmal bei TikTok an, dann kommen die Zahlen von selbst.", html`<a class="knopf haupt" href="#/tiktok/verbinden">Konto verbinden</a>`);
    const w = woche(t), fehler = t.accounts.filter((a) => a.error && (!zustand.konto || a.id === zustand.konto));
    if (!t.videos.length) return leer("Noch keine Videos", "Sobald auf diesem Konto ein Video online ist, erscheint es hier.");
    const v = [...t.videos].sort((a, b) => (b.views_7d ?? -1) - (a.views_7d ?? -1) || (b.views ?? 0) - (a.views ?? 0)), alle = zustand.alle.videos;
    const luecke = w.reihe.some((x) => x.tage > 1);
    return html`${fehler.map((a) => html`<p class="meldung">${kontoName(a)}: ${a.error}</p>`)}
      <section class="glas karte oben"><div><p class="riesig">${zahl(w.neu)}</p><p class="leise">neue Aufrufe in 7 Tagen</p><p>${trend(w.trend, "zur Vorwoche")}</p></div>
      ${t.daily.length ? saeulen(w.reihe.map((x) => ({ name: tagKurz(x.d), teile: [{ wert: x.wert, farbe: "#0a84ff" }], hinweis: x.tage > 1 ? `Zuwachs aus ${x.tage} Tagen` : "" })), { beschriften: (x, i, max, summe) => summe(x) === max || i === 6 }) : html`<p class="leise">Der Verlauf beginnt mit dem ersten Abruf.</p>`}</section>
      ${luecke ? html`<p class="leise klein">War der PC aus, steckt der Zuwachs mehrerer Tage in einer Säule.</p>` : ""}
      ${karte("Videos", html`${(alle ? v : v.slice(0, 4)).map((x) => zeile({ titel: x.title || "Ohne Titel", text: x.posted_at ? tag(x.posted_at) : "", href: `#/tiktok/${encodeURIComponent(x.id)}`, links: bild(x), rechts: html`<span class="wert">${plus(x.views_7d)}</span>` }))}
        ${v.length > 4 ? html`<button class="mehr" data-aktion="mehr" data-id="videos">${alle ? "Weniger anzeigen" : `Alle ${v.length} anzeigen`}</button>` : ""}`, html`<span class="leise">Zuwachs in 7 Tagen</span>`)}`;
  },

  einnahmen() {
    const s = stand.einnahmen, g = geld();
    if (!s) return warten();
    if (!g) return leer("Einnahmen sind noch nicht verbunden", s.fehler ? `Die Einnahmen sind gerade ${s.fehler === "nicht erreichbar" ? s.fehler : `nicht abrufbar: ${s.fehler}`}.` : "Sobald YouTube oder TikTok die Beträge liefert, erscheinen sie hier von selbst. Eintragen musst du nichts.");
    const namen = [...new Set(g.monate.flatMap((m) => Object.keys(m.betraege)))], farbe = (n) => FARBEN[namen.indexOf(n) % FARBEN.length];
    return html`<section class="glas karte oben"><div><p class="riesig">${euro(g.summe)}</p><p class="leise">im ${monat(g.jetzt.monat)}${g.jetzt.monat === heute().slice(0, 7) ? " bisher" : ""}</p><p>${g.davor ? trend(g.trend, `zum ${monat(g.davor.monat)}`) : ""}</p></div>
      ${saeulen(g.monate.slice(-6).map((m) => ({ name: monat(m.monat, "short"), teile: namen.map((n) => ({ wert: m.betraege[n] ?? 0, farbe: farbe(n) })) })), { text: (n) => `${zahl(n)} €`, legende: namen.length > 1 ? namen.map((n) => [n, farbe(n)]) : null })}</section>
      ${karte("Woher das Geld kommt", g.quellen.map((q) => zeile({ titel: q.name, text: q.hinweis, links: html`<i class="farbe" style="background:${farbe(q.name)}"></i>`, rechts: html`<span class="wert">${euro(q.betrag)}</span>` })))}`;
  },

  auftraege() {
    const s = stand.auftraege, a = auftraege();
    if (!s) return warten();
    if (!a) return s.fehler ? leer("Aufträge sind nicht erreichbar", s.fehler, html`<a class="knopf" href="${config.alteAuftraege}">Bisherige Liste öffnen</a>`) : rahmen("Aufträge", config.alteAuftraege);
    const liste = { dich: fuerDich(), arbeit: a.filter((x) => x.stand === "arbeit"), erledigt: a.filter((x) => x.stand === "erledigt") }[zustand.tab];
    if (!liste.length) return leer({ dich: "Gerade wartet nichts auf dich", arbeit: "Gerade ist nichts in Arbeit", erledigt: "Noch nichts erledigt" }[zustand.tab], "Neue Aufträge erscheinen hier von selbst.");
    const unter = { freigeben: "Noch nicht freigegeben", abnehmen: "Fertig, wartet auf deine Abnahme", arbeit: "In Arbeit", erledigt: "Erledigt" };
    return karte("", liste.map((x) => { const offen = x.id === zustand.offen; return html`<div class="auftrag"><button class="zeile" data-aktion="auf" data-id="${x.id}" aria-expanded="${offen}"><span class="wachs"><span class="zt">${x.titel}</span><span class="leise">${unter[x.stand]}${x.am ? `, ${tag(x.am)}` : ""}</span></span>${symbol("pfeil")}</button>
      ${offen ? html`<div class="details">${x.text ? html`<p>${x.text}</p>` : ""}${x.schritte?.length ? html`<ol>${x.schritte.map((y) => html`<li>${y}</li>`)}</ol>` : ""}
        ${x.stand === "freigeben" ? html`<div class="knoepfe">${knopf("Freigeben", "freigeben", x.id, true)}${knopf("Ablehnen", "ablehnen", x.id)}</div>` : x.stand === "abnehmen" ? html`<div class="knoepfe">${knopf("Abnehmen", "abnehmen", x.id, true)}</div>` : ""}</div>` : ""}</div>`; }));
  },

  agenten() {
    const s = stand.agenten, w = s?.wert;
    if (!w) return s?.fehler ? leer("Agenten sind nicht erreichbar", s.fehler) : warten();
    if (!w.agenten.length) return html`${hinweise(w)}${leer("Noch keine Agenten gemeldet", "Sobald ein Agent arbeitet, erscheint er hier.")}`;
    const ort = (a) => (a.ort === "pc" ? "auf dem PC" : "in der Cloud");
    const reihe = (a, extra) => zeile({ titel: a.name, text: [a.text, `${ort(a)}${a.seit ? `, zuletzt aktiv ${vor(a.seit)}` : a.start ? `, gestartet ${vor(a.start)}` : ""}`].filter(Boolean).join(" · "), ...extra });
    const marke = (art, n) => html`<span class="marke ${art}">${symbol(art)}${n}</span>`;
    const klappe = (name, art, liste) => (liste.length ? html`<div class="auftrag"><button class="zeile" data-aktion="mehr" data-id="${art}" aria-expanded="${!!zustand.alle[art]}"><span class="wachs"><span class="zt">${name}</span>${zustand.alle[art] ? "" : html`<span class="leise">${liste.length > 1 ? "Zuletzt: " : ""}${liste[0].name}</span>`}</span>${marke(art, liste.length)}${symbol("pfeil")}</button>
      ${zustand.alle[art] ? html`<div class="details dicht">${liste.map((a) => reihe(a, { href: adresse(a.link) }))}</div>` : ""}</div>` : "");
    const wartet = agenten("wartet", "fehler"), arbeitet = agenten("arbeitet"), pausiert = agenten("pausiert"), fertig = agenten("fertig");
    return html`${hinweise(w)}${wartet.length ? karte("Wartet auf dich", wartet.map((a) => reihe(a.stand === "fehler" ? { ...a, text: a.text || "Abgebrochen" } : a, { rechts: agentKnopf(a, true) })), marke("frage", wartet.length)) : ""}
      ${arbeitet.length ? karte("Arbeitet gerade", arbeitet.map((a) => reihe(a, { href: adresse(a.link) })), marke("arbeit", arbeitet.length)) : leer("Gerade arbeitet kein Agent", "Sobald einer loslegt, siehst du ihn hier.")}
      ${pausiert.length || fertig.length ? karte("", html`${klappe("Pausiert", "pause", pausiert)}${klappe("Fertig", "fertig", fertig)}`) : ""}`;
  },

  weitere(id) {
    const x = config.weitere.find((w) => w.id === id);
    return x ? rahmen(x.name, x.pfad) : leer("Diesen Bereich gibt es nicht", "Vielleicht wurde er umbenannt.");
  },
};
const rahmen = (name, pfad) => (DEMO ? leer(name, "Hier erscheint die bisherige Seite.") : html`<iframe class="glas rahmen" title="${name}" src="${pfad}"></iframe>`);
const hinweise = (w) => [w.cloud?.fehler && `Cloud-Agenten: ${w.cloud.fehler}`, w.pc?.fehler && `Agenten auf dem PC: ${w.pc.fehler}`].filter(Boolean).map((t) => html`<p class="meldung">${t}</p>`);
const bild = (v) => (adresse(v.cover_url) ? html`<img class="cover" src="${v.cover_url}" alt="" loading="lazy" referrerpolicy="no-referrer">` : html`<span class="cover">${symbol("clipforge")}</span>`);

function video(id) {
  const s = stand[`video:${id}`], v = s?.wert;
  if (!v) return s?.fehler ? clipforgeAus(s.fehler) : warten();
  const h = v.history.filter((x) => x.views != null);
  return html`<div class="video">${adresse(v.cover_url) ? html`<img class="glas poster" src="${v.cover_url}" alt="" referrerpolicy="no-referrer">` : ""}<div class="stapel">
    <section class="glas karte"><p class="riesig">${zahl(v.views)}</p><p class="leise">${v.posted_at ? `Aufrufe seit dem ${tag(v.posted_at)}` : "Aufrufe"}</p>${h.length > 1 ? linie(h) : html`<p class="leise ruhe">Der Verlauf erscheint nach dem zweiten Abruf.</p>`}</section>
    <section class="glas karte vier">${[["likes", "Likes"], ["comments", "Kommentare"], ["shares", "Geteilt"], ["saves", "Gespeichert"]].filter(([k]) => v[k] != null).map(([k, n]) => html`<div><p class="mittel">${zahl(v[k])}</p><p class="leise">${n}</p></div>`)}</section>
    ${adresse(v.url) ? html`<a class="knopf" href="${v.url}" target="_blank" rel="noopener">Auf TikTok ansehen</a>` : ""}</div></div>`;
}

// ------------------------------------------------------------------------------------------------ Rahmen
function route() {
  const [id, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  let r = rest.join("/");
  try { r = decodeURIComponent(r); } catch { /* kaputte Adresse, so lassen */ }
  return { id: id === "clipforge" || Object.hasOwn(seiten, id) ? id : "start", rest: r };
}

function kopfzeile({ id, rest }) {
  const t = stand.tiktok?.wert, a = auftraege();
  let titel = PUNKTE.find((p) => p.id === id)?.name ?? config.weitere.find((w) => w.id === rest)?.name ?? "LifeOS", extra = "", zurueck = "";
  if (id === "tiktok" && rest) { titel = rest === "verbinden" ? "TikTok verbinden" : stand[`video:${rest}`]?.wert?.title || "Video"; zurueck = html`<a class="knopf rund" href="#/tiktok" aria-label="Zurück zu TikTok">${symbol("zurueck")}</a>`; }
  else if (id === "tiktok" && t?.accounts.length) extra = html`<a class="knopf" href="#/tiktok/verbinden">Konto verbinden</a>${t.accounts.length > 1 ? umschalter("konto", [["", t.accounts.length === 2 ? "Beide" : "Alle"], ...t.accounts.map((x) => [x.id, kontoName(x)])], zustand.konto) : ""}
    <button class="knopf rund" data-aktion="neu" data-id="" aria-label="Zahlen jetzt aktualisieren" title="${t.synced_at ? `Stand ${vor(t.synced_at)}` : "Jetzt aktualisieren"}" ${zustand.laeuft.has("neu:") ? "disabled" : ""}>${symbol("neu")}</button>`;
  else if (id === "auftraege" && a) { const n = (s) => a.filter((x) => x.stand === s).length; extra = umschalter("tab", [["dich", `Für dich ${fuerDich().length}`], ["arbeit", `In Arbeit ${n("arbeit")}`], ["erledigt", `Erledigt ${n("erledigt")}`]], zustand.tab); }
  else if (id === "agenten" && stand.agenten?.wert?.cloud?.gemeldet) extra = html`<span class="leise">Stand ${vor(stand.agenten.wert.cloud.gemeldet)}</span>`;
  document.title = `${titel} – LifeOS`;
  return html`${zurueck}<h1>${titel}</h1>${extra}${DEMO ? html`<span class="demo">Beispieldaten</span>` : ""}`;
}

function navigation({ id, rest }) {
  const zeichen = { auftraege: [fuerDich().length, "zahl", "warten auf dich"], agenten: [agenten("arbeitet").length, "aktiv", "arbeiten gerade"], clipforge: [zustand.clipforge ?? stand.clips?.wert?.jobs.length ?? 0, "aktiv", "Aufgaben laufen"] };
  const punkt = (p, href, aktiv, sym) => { const [n, art, wort] = zeichen[p.id] ?? [0]; return html`${p.gruppe ? html`<span class="gruppe">${p.gruppe}</span>` : ""}<a href="${href}" ${aktiv ? html`aria-current="page"` : ""} class="${p.klasse ?? ""}"><span class="sym">${symbol(sym)}</span><span>${p.name}</span>${n ? html`<b class="${art}"><span>${n}</span><span class="nur-vorlesen"> ${wort}</span></b>` : ""}</a>`; };
  return html`<span class="logo"><img src="lifeos.svg" alt="" width="30" height="30">LifeOS</span>${PUNKTE.map((p) => punkt(p, `#/${p.id}`, p.id === id, p.id))}
    ${config.weitere.map((w, i) => punkt({ id: "", name: w.name, gruppe: i ? "" : "Weitere", klasse: "extra" }, `#/weitere/${w.id}`, id === "weitere" && rest === w.id, "weitere"))}`;
}

const zuletzt = {};
function setze(wo, inhalt) {
  const neu = String(inhalt);
  if (zuletzt[wo] === neu) return; // unverändert: Fokus, Scrollposition und eingebettete Seiten bleiben erhalten
  const el = $(wo), f = el.contains(document.activeElement) ? document.activeElement : null, ds = f?.dataset.aktion && `[data-aktion="${CSS.escape(f.dataset.aktion)}"][data-id="${CSS.escape(f.dataset.id)}"]`, hr = f?.getAttribute("href");
  el.innerHTML = zuletzt[wo] = neu;
  if (f) (ds ? el.querySelector(ds) : hr ? el.querySelector(`[href="${CSS.escape(hr)}"]`) : null)?.focus({ preventScroll: true });
}

function zeichne() {
  const r = route(), cf = r.id === "clipforge";
  setze("#nav", navigation(r));
  setze("#kopf", kopfzeile(r));
  $("#clipforge").hidden = !cf;
  $("#seite").hidden = cf;
  if (cf) zeigeClipforge(`/${r.rest}`); else setze("#seite", html`<div class="stapel">${seiten[r.id](r.rest)}</div>`);
}

let letzterPfad = null;
function zeigeClipforge(pfad) {
  const el = $("#clipforge");
  if (DEMO) { if (!el.firstChild) el.innerHTML = String(leer("ClipForge", "In dieser Vorschau ist ClipForge nicht enthalten. Auf dem PC erscheint hier dein ganzes ClipForge.")); return; }
  let p = el.querySelector("clip-forge");
  if (!p) { // erst beim ersten Öffnen laden, danach bestehen lassen: Ein offener Schnitt geht beim Wechseln nicht verloren
    p = document.createElement("clip-forge");
    for (const [k, v] of Object.entries({ src: config.clipforge, path: pfad, mode: "dark", theme: "apple", hide: "/tiktok", "start-url": `${config.api}/clipforge/start` })) p.setAttribute(k, v);
    p.addEventListener("clipforge-status", (e) => { zustand.clipforge = e.detail.running; if (e.detail.online && stand.clips?.fehler) ladeAlles(); zeichne(); });
    el.append(p);
  } else if (pfad !== letzterPfad && pfad !== "/") p.navigate(pfad);
  letzterPfad = pfad;
}

function melde(text) { const m = $("#meldung"); m.textContent = text; m.hidden = !text; }

const aktionen = {
  konto: (id) => { zustand.konto = id; merken.setze("konto", id); return lade("tiktok"); },
  tab: (id) => { zustand.tab = id; },
  auf: (id) => { zustand.offen = zustand.offen === id ? null : id; },
  mehr: (id) => { zustand.alle[id] = !zustand.alle[id]; },
  neu: async () => { await daten.tiktokNeu(); await lade("tiktok"); },
  ...Object.fromEntries(["freigeben", "ablehnen", "abnehmen"].map((a) => [a, async (id) => { await daten.auftragAktion(id, a); await lade("auftraege"); }])),
};
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-aktion]");
  if (!b || b.disabled) return;
  const { aktion, id } = b.dataset, k = `${aktion}:${id}`;
  if (zustand.laeuft.has(k)) return;
  zustand.laeuft.add(k); melde("");
  try { const p = aktionen[aktion](id); zeichne(); await p; }
  catch (f) { melde(`Das hat nicht geklappt: ${f.message}`); }
  finally { zustand.laeuft.delete(k); zeichne(); }
});
// TikTok-Vorschaubilder laufen ab: dann lieber gar kein Bild als ein kaputtes
document.addEventListener("error", (e) => { if (e.target instanceof HTMLImageElement) e.target.style.visibility = "hidden"; }, true);

function gewechselt() {
  const r = route();
  melde("");
  if (r.id === "auftraege" && r.rest) { zustand.offen = r.rest; zustand.tab = "dich"; }
  if (r.id === "tiktok" && r.rest !== "verbinden") r.rest ? ladeVideo(r.rest) : lade("tiktok");
  zeichne();
  scrollTo(0, 0);
}
addEventListener("hashchange", gewechselt);
document.addEventListener("visibilitychange", () => { if (!document.hidden) ladeAlles(); });
setInterval(() => { if (!document.hidden) ladeAlles(); }, 60000);
gewechselt();
await ladeAlles();
// Gemerktes Konto gibt es nicht mehr
if (zustand.konto && stand.tiktok?.fehler && stand.tiktok.fehler !== "nicht erreichbar") { zustand.konto = ""; merken.setze("konto", ""); lade("tiktok"); }
