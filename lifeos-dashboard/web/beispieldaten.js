/** Beispieldaten für die Vorschau (?demo). Im normalen Betrieb wird diese Datei nie geladen. */
const TAG = 864e5;
const datum = (vorTagen) => new Date(Date.now() - vorTagen * TAG);
const iso = (vorTagen) => datum(vorTagen).toISOString();
const monatVor = (n) => { const d = new Date(); d.setDate(15); d.setMonth(d.getMonth() - n); return d.toISOString().slice(0, 7); };

const VIDEOS = [
  ["Der Chat hatte recht", 5, 19898, 2610, 19898, 1658, 66, 132, 221],
  ["1 gegen 4 mit 3 HP", 13, 41200, 1900, 14300, 3910, 212, 402, 510],
  ["Warum macht er das?", 17, 309029, 840, 9036, 25752, 1030, 2060, 3433],
  ["Dieser Boss war nicht geplant", 9, 8718, 330, 3526, 540, 31, 40, 52],
  ["Er merkt es erst 10 Sekunden später", 1, 2140, 1720, 2140, 178, 9, 14, 20],
].map(([title, alt, views, h24, w, likes, comments, shares, saves], i) => ({
  id: `v${i}`, account_id: "a", title, url: "", cover_url: "", posted_at: iso(alt), views, likes, comments, shares, saves,
  views_24h: h24, views_7d: w, engagement: 9.3,
}));
const KONTEN = [
  { id: "a", username: "eliwillisid_clips", display_name: "eliwillisid_clips", error: "" },
  { id: "b", username: "", display_name: "Neues Konto", error: "" },
];
const TAEGLICH = [5200, 4100, 6900, 9800, 7200, 5100, 8600, 4600, 3900, 5200, 12400, 9300, 6100, 7400];

let auftraege = [
  { id: "1", titel: "Eigenen Untertitel-Stil entwerfen", text: "Ein Stil nur für deine Clips, den du danach in ClipForge auswählst.", stand: "freigeben",
    schritte: ["Claude entwirft drei Varianten", "Du suchst eine aus", "Claude baut sie in ClipForge ein"], am: iso(0.2) },
  { id: "2", titel: "Fünf nächste Schritte vorschlagen", text: "Eine kurze Liste, was sich als Nächstes lohnt.", stand: "freigeben", schritte: [], am: iso(1) },
  { id: "3", titel: "Backup der Clips einrichten", text: "Fertige Clips werden jeden Abend auf die zweite Festplatte kopiert.", stand: "abnehmen", schritte: [], am: iso(0.1) },
  { id: "4", titel: "Dashboard neu aufbauen", text: "Neue Navigation und ruhigere Seiten.", stand: "arbeit", schritte: [], am: iso(0.3) },
  { id: "5", titel: "ClipForge auf dem PC einrichten", text: "", stand: "erledigt", schritte: [], am: iso(3) },
  { id: "6", titel: "Untertitel genauer machen", text: "", stand: "erledigt", schritte: [], am: iso(3) },
];

export const daten = {
  clips: async () => ({
    jobs: [{ id: "j", label: "Export", status: "running", progress: 0.64, stage: "Wird gerendert" }],
    latest_clips: [{ id: "x", title: "Der Boss fällt in einer Sekunde", virality: 86, published: 0 }, { id: "y", title: "Durch die Wand gesehen?!", virality: 64, published: 0 }],
    connections: {},
  }),
  tiktok: async (konto) => (konto === "b"
    ? { accounts: KONTEN, totals: {}, daily: [], videos: [], tracking_since: null, synced_at: null }
    : { accounts: KONTEN, totals: { views_7d: 48900 }, videos: VIDEOS, tracking_since: iso(20), synced_at: iso(0.002),
        daily: TAEGLICH.map((views, i) => ({ date: iso(13 - i).slice(0, 10), views, covers_days: 1 })) }),
  video: async (id) => ({ ...VIDEOS.find((v) => v.id === id), history: [2000, 5200, 12400, 15700, 17288, 19898].map((views, i) => ({ at: iso(5 - i), views: Math.round((views * VIDEOS.find((v) => v.id === id).views) / 19898) })) }),
  tiktokNeu: async () => ({}),
  auftraege: async () => ({ verbunden: true, auftraege }),
  auftragAktion: async (id, aktion) => {
    const neu = { freigeben: "arbeit", abnehmen: "erledigt" }[aktion];
    auftraege = auftraege.flatMap((a) => (a.id !== id ? [a] : neu ? [{ ...a, stand: neu }] : []));
    return {};
  },
  einnahmen: async () => ({
    verbunden: true,
    monate: [[0, 8.1], [0, 17.4], [64.2, 26.3], [92.5, 35.2], [118.3, 44.1], [141.6, 51.8]].map(([TikTok, YouTube], i) => ({ monat: monatVor(5 - i), betraege: { TikTok, YouTube } })),
    quellen: [{ name: "TikTok", hinweis: "Letzte Auszahlung", betrag: 141.6 }, { name: "YouTube", hinweis: "Dieser Monat bisher, geschätzt", betrag: 51.8 }],
  }),
  agenten: async () => ({
    cloud: { gemeldet: iso(0.0008), fehler: "" }, pc: { fehler: "" },
    agenten: [
      { id: "1", name: "Virale Clips finden", stand: "wartet", text: "Welche Clips sollen zuerst online gehen?", seit: iso(0.014), ort: "cloud", link: "" },
      { id: "2", name: "Neueste Streamer-Clips hochladen", stand: "arbeitet", text: "Schneidet gerade Clip 3 von 5", seit: iso(0.008), ort: "cloud", link: "" },
      { id: "3", name: "Dashboard neu aufbauen", stand: "arbeitet", text: "Baut die neue Navigation ein", seit: iso(0.003), ort: "pc", link: "" },
      { id: "4", name: "LifeOS-Aufträge abarbeiten", stand: "pausiert", text: "Macht weiter, sobald dein PC an ist", seit: iso(0.8), ort: "pc", link: "" },
      { id: "5", name: "TikTok-Auswertung anbinden", stand: "fertig", text: "", seit: iso(0.1), ort: "cloud", link: "" },
      { id: "6", name: "ClipForge ins Dashboard einbauen", stand: "fertig", text: "", seit: iso(0.2), ort: "cloud", link: "" },
      { id: "7", name: "Clip-App bauen", stand: "fertig", text: "", seit: iso(3), ort: "cloud", link: "" },
    ],
  }),
};
