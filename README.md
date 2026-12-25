# ClipForge

Lokale Clip-App für **YouTube** und **Twitch**: Link einfügen, Highlights automatisch finden oder manuell schneiden, als 9:16, 1:1, 4:5 oder 16:9 mit Untertiteln in maximaler Qualität exportieren. Oberfläche umschaltbar zwischen **Apple Glass** und **Xiaomi Glass**, jeweils hell und dunkel.

Läuft komplett auf deinem Rechner: Python-Backend (FastAPI) + Web-Oberfläche im Browser unter `http://127.0.0.1:8765`.

## Schnellstart (Windows)

```powershell
git clone https://github.com/luca0405-gif/clipforge.git
cd clipforge
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -TwitchChat   # optional: -Cuda für NVIDIA-GPU
.\scripts\start.ps1
```

`setup.ps1` installiert fehlende Programme per `winget` (uv, Node.js, ffmpeg, Deno), richtet Python 3.12 ein, baut das Frontend und lädt optional TwitchDownloaderCLI für Chat-Highlights.
macOS/Linux: `./scripts/start.sh`.

Daten (Projekte, Exporte, Modelle, Einstellungen) liegen in `%USERPROFILE%\ClipForge`. Anderer Ort: Umgebungsvariable `CLIPFORGE_DATA_DIR`.

## Voraussetzungen

| Programm | Pflicht | Wofür | Installation |
|---|---|---|---|
| ffmpeg / ffprobe | ja | Schnitt, Render, Untertitel | `winget install Gyan.FFmpeg` |
| uv (Python 3.12) | ja | Backend | `winget install astral-sh.uv` |
| Node.js 20+ | nur zum Bauen | Frontend | `winget install OpenJS.NodeJS.LTS` |
| Deno | für YouTube | JS-Runtime, die yt-dlp seit Ende 2025 für YouTube braucht | `winget install DenoLand.Deno` |
| TwitchDownloaderCLI | optional | Twitch-Chat als Highlight-Signal | `setup.ps1 -TwitchChat` |
| NVIDIA-GPU + Treiber | optional | Whisper large-v3 auf der GPU, NVENC | `setup.ps1 -Cuda` |
| AMD/Intel-GPU + ffmpeg ≥ 8 mit whisper | optional | Schnelle Transkription über Vulkan | im Gyan-Build enthalten |

### Schnelle Transkription auf AMD/Intel-Grafikkarten

ffmpeg ab Version 8 bringt whisper.cpp als Filter mit, der über **Vulkan** auf jeder aktuellen Grafikkarte läuft.
ClipForge nutzt das automatisch, wenn keine NVIDIA-Karte (CUDA) da ist (Einstellung **Transkription → Automatisch**
oder **Schnell (GPU, Vulkan)**). Beim ersten Mal wird `ggml-large-v3-turbo.bin` (~1,5 GB) von huggingface.co nach
`data/models/ggml` geladen. Das VAD des Filters bleibt aus: ffmpeg rechnet es auf der CPU und bremst die GPU stark aus.

Gemessen auf einer RX 9070 XT (4 min Ton, large-v3-turbo): **24 s auf der GPU statt 151 s auf der CPU**. Der Text ist
fast gleich, die Wort-Zeiten weichen im Mittel ~0,13 s von faster-whisper ab. Wer die genauesten Wort-Zeiten will,
stellt **Genau (CPU)** ein. Scheitert die GPU (Treiber, Vulkan), weicht „Automatisch“ von selbst auf die CPU aus.

Bei Musik, Rufen oder verstellten Stimmen ist die GPU-Fassung spürbar ungenauer. Sie dient deshalb nur zum Finden der
Highlights: **Beim Export wird der gewählte Clip automatisch noch einmal mit dem genauesten Modell large-v3 auf der CPU transkribiert** (einige s je
Sekunde Clip), die Untertitel stammen also immer aus der genauen Fassung. Wer „Genau (CPU)“ einstellt und neu
analysiert, bekommt auch das ganze Projekt-Transkript neu.

### Untertitel-Text prüfen und korrigieren

Bei Rufen, Musik oder verstellten Stimmen liegt auch das beste Modell mal daneben. Im Editor unter **Export →
Untertitel-Text → „Text prüfen & bearbeiten“** erkennt ClipForge den Clip genau neu (large-v3, Sprache übers ganze
Video). Danach ist jedes Wort ein Eingabefeld: tippen zum Korrigieren, leeren zum Löschen. Unsichere Wörter sind orange
markiert, Klick auf ein Wort springt im Player dorthin. Die Wort-Zeiten bleiben erhalten. Der Export nutzt genau diesen
Text; wird der Clip später verlängert, muss der Text neu geprüft werden.

### Slang und Namen der Streamer

Für Marli, CoachLim, SidneyEweka, EliasN97 und NiklasWilson gibt es je eine Wortliste mit Namen und Ausdrücken aus ihren
Clip- und Stream-Titeln, dazu deutschen Twitch-Slang („Crashout“, „Digga“, „Ragebait“ …). ClipForge erkennt den Clip damit
zweimal: einmal ohne und einmal mit Liste. Es gilt der Text ohne Liste; daraus ersetzt werden nur Wörter, die an derselben
Stelle ähnlich klingen und unsicher erkannt wurden. So kann die Liste keine Wörter hinzufügen, die niemand gesagt hat. Die
genaue Erkennung dauert dadurch etwa doppelt so lange.
Die Sprache steht für diese Kanäle fest auf Deutsch, damit Clips mit englischen Sätzen nicht übersetzt werden.

Korrigierst du im Editor ein verhörtes Wort, merkt sich ClipForge die richtige Schreibweise für diesen Kanal
(`learned_words.json` im Datenordner, höchstens 30 je Kanal). Die festen Listen stehen in `backend/clipforge/analysis/vocab.py`.

Die App prüft alles unter **Einstellungen → Systemprüfung** und zeigt den passenden Installationsbefehl, wenn etwas fehlt.

## Nutzung

1. **Neuer Clip**: YouTube-Video, YouTube-Live-Aufzeichnung, Twitch-VOD (`twitch.tv/videos/…`), Twitch-Clip oder lokale Datei einfügen. `?t=` in Links wird als Startpunkt übernommen.
2. ClipForge lädt eine **Arbeitskopie** (≤ 480p) für Vorschau und Analyse. Danach läuft (wenn aktiviert) die **Highlight-Analyse**:
   - Transkript mit Whisper (Wort-Zeitstempel)
   - Lautstärke-Spitzen gegenüber dem Grundpegel
   - YouTube-„Meistgesehen“-Heatmap und Kapitel
   - Twitch-Chat-Spikes (Nachrichtenrate, Emotes wie KEKW/Pog, um die Reaktionszeit verschoben)
   - Lachen, Schreie und Jubel direkt im Ton (lokal, lädt einmalig 46 MB, abschaltbar)
   - Optional: Auswahl nach Inhalt mit Claude (Einstellungen → „Highlights nach Inhalt auswählen“, standardmäßig aus, braucht einen API-Schlüssel und kostet pro Analyse)
   - Szenenschnitte, an denen Clip-Grenzen einrasten
3. **Editor**: Vorschläge prüfen (standardmäßig **nach Viralität sortiert**, umschaltbar auf Zeit), in der Waveform-Timeline Bereiche ziehen oder verschieben, Transkript durchsuchen (Klick springt, Shift+Klick wählt den Satz).
4. **Upload-Tab**: Viralitäts-Aufschlüsselung des Clips sowie **Titel, Beschreibung und Hashtags** – bearbeitbar, einzeln oder komplett kopierbar, per Klick neu schreiben.
5. **Export**: Format, Layout, Untertitel-Stil (Galerie mit Live-Vorschau, Animation, Anpassen), Auflösung, Encoder und Qualität wählen. Fortschritt erscheint live unten rechts.
6. **Bibliothek**: viralste Exporte zuerst, Vorschau, Download, SRT, Upload-Texte, Ordner öffnen, Nachbearbeiten – und **Link zum veröffentlichten Short/TikTok/Reel eintragen** (Score-Feedback).
7. **Live**: **Auto-Watch** für Twitch-Kanäle (siehe unten) und Live-Puffer: Kanal oder laufenden YouTube-Stream puffern und mit einem Klick die letzten 30 s bis 5 Min. als Projekt sichern.

### Viralitäts-Score (0–100)

Jeder Clip – automatisch gefunden oder manuell angelegt – bekommt einen Score, der beim Verschieben der Grenzen sofort neu berechnet wird:

| Komponente | Gewicht | Was zählt |
|---|---|---|
| Chat-Hype / Zuschauer | 22 % | YouTube „Meistgesehen“, Twitch-Chat-Spikes im Clip |
| Hook | 21 % | Ausschlag in den ersten 3 s; Bonus für gesprochene Frage/Ausruf am Anfang |
| Intensität | 16 % | oberstes Drittel des Highlight-Signals über die ganze Länge |
| Emotion / Lacher | 8 % | Lachen (haha, lol, xD, KEKW, „[Lachen]“ …), Hype-Wörter und Ausrufe im Transkript, dazu Lachen, Schreie und Jubel im Ton |
| Höhepunkt | 9 % | stärkster Moment im Clip relativ zum ganzen Video |
| Payoff | 9 % | Höhepunkt zwischen 35 % und 90 % (Aufbau davor, kurze Auflösung danach) |
| Länge | 9 % | 15–40 s ideal, länger sinkt die Durchsehrate |
| Tempo | 6 % | Wörter pro Sekunde (Untertitel halten Zuschauer) |

Fehlende Signale (z. B. kein Chat bei YouTube) werden aus der Gewichtung herausgenommen. Ab 75 gilt ein Clip als „heiß“ (Flammen-Badge).

**Begründung:** Jeder Score wird erklärt. In der Clip-Liste stehen die zwei stärksten Treiber mit ihren Punkten und der größte Bremser („Hook +13“, „Länge“). Ein Klick darauf öffnet im Editor (Tab *Upload*) und in der Bibliothek die vollständige Aufschlüsselung: pro Faktor Messwert, Gewichtung, Punkte am Score (die Punkte ergeben zusammen genau den Score) und das Messdetail, z. B. „Erste 3 s erreichen 82 % des Spitzenwerts“ oder „5 Lacher, 3 Hype-Wörter in 24 s“. Fehlende Signale stehen ausgegraut mit Grund dabei. Bewertungen aus älteren Versionen werden beim Öffnen einmalig neu berechnet.

### Stabilität: Fortsetzen nach Abbruch

- **Neustart/Absturz:** Jobs, die beim Beenden liefen, werden beim nächsten Start automatisch fortgesetzt (höchstens 2-mal, danach per „Fortsetzen“).
- **Netzwerkfehler:** Download- und Netzwerkfehler werden nach 15 s und 60 s automatisch erneut versucht.
- **Hängende Renders:** Kommt ffmpeg 30 s lang nicht weiter, wird der Render beendet und bis zu viermal neu gestartet, statt die Export-Warteschlange zu blockieren.
- **Fortsetzen von Hand:** Abgebrochene oder fehlgeschlagene Jobs bleiben 24 h im Aufgaben-Dock, zusätzlich gibt es „Fortsetzen“ an Projektkarten und Exporten in der Bibliothek.
- **Zwischenstände:** Downloads laufen über yt-dlp-Teildateien weiter, eine vollständige Arbeitskopie wird nicht neu geladen. Die Transkription speichert alle 20 s und macht ab dem letzten fertigen Satz weiter. Szenen, Gesichtsverfolgung, Clip-Transkript, Lautheitsmessung und der fertige Render werden als Checkpoints gespeichert und beim Fortsetzen übersprungen.

### Speicher aufräumen

Einstellungen → *Speicher* zeigt die Belegung (Quellvideos, Exporte, Analyse, Modelle, Cache) und räumt automatisch auf (beim Start und alle 6 h, abschaltbar):

- Zwischendateien abgebrochener Jobs (`*.part`, `out.tmp.mp4`, Resume-WAVs) nach 24 h, Render-Zwischenstände fertiger Exporte, Reste gelöschter Projekte, Vorschau-Cache nach 7 Tagen, alte Live-Puffer.
- Arbeitskopien (Quellvideos) von Projekten, die 14 Tage nicht benutzt wurden (einstellbar, 0 = nie).
- Optionales Speicherlimit: darüber werden die am längsten unbenutzten Quellvideos zuerst gelöscht.

Fertige Exporte, Analyse, Transkript, Clips und Scores bleiben immer erhalten, eigene lokale Dateien werden nie angefasst. Eine gelöschte Arbeitskopie holt „Quelle neu laden“ im Projekt zurück. „Vorschau“ zeigt vorher, was gelöscht würde.

### Score-Feedback (Kalibrierung mit echten Aufrufen)

In der Bibliothek trägst du pro Export den Link zum veröffentlichten Beitrag ein (YouTube Shorts, TikTok, Instagram Reels). ClipForge ruft die Aufrufe anonym über yt-dlp ab – sofort und danach alle 6 Stunden (einstellbar). Ab 6 Beiträgen mit Aufrufen lernt der Score:

- Leistung = Rang der log-Aufrufe **je Plattform** (die Kontogröße fällt heraus).
- Nicht-negative kleinste Quadrate führen die Leistung auf die Score-Komponenten zurück.
- Die gelernten Gewichte werden mit den Standardgewichten gemischt (Gewicht der Daten = n / (n + 15)), damit wenige Ausreißer nichts kaputtmachen.
- Danach werden alle Clips neu bewertet. Die Bibliothek zeigt die Treffsicherheit (Rangkorrelation Score ↔ Aufrufe) vorher und nachher.

Instagram liefert Aufrufe oft nur angemeldet: dafür in den Einstellungen „Cookies aus Browser“ setzen.

### TikTok-Auswertung

Seite **TikTok**: Aufrufe, Likes, Kommentare, Geteilt, Gespeichert, Engagement und Zuwachs (24 Std./7 Tage) für jedes hochgeladene Video, dazu neue Aufrufe pro Tag und der Verlauf je Video. Mehrere Konten sind möglich. Videos, deren Link in der Bibliothek eingetragen ist, zeigen zusätzlich ihren Viralitäts-Score.

| Weg | Voraussetzung | Liefert |
|---|---|---|
| **Nutzername** | öffentliches Profil, kein Login | alle Kennzahlen inkl. Gespeichert (über yt-dlp; kann ausfallen, wenn TikTok die Webseite ändert) |
| **Offizielle Anmeldung** | eigene App auf developers.tiktok.com (Sandbox reicht für eigene Konten) | Display API v2: Aufrufe, Likes, Kommentare, Geteilt |

- Abruf im selben Intervall wie das Score-Feedback (Standard 6 Std.), solange ClipForge läuft, oder über „Aktualisieren“.
- TikTok liefert nur den aktuellen Stand. Den Verlauf zeichnet ClipForge ab dem Verbinden selbst auf; „–“ heißt: Für diesen Zeitraum fehlt noch ein Vergleichsstand.
- Wiedergabezeit, Zuschauerbindung und Traffic-Quellen gibt es auf beiden Wegen nicht, nur in TikTok Studio.
- Client Secret und Zugangstokens liegen lokal im Datenordner (`settings.json`, `clipforge.db`) und werden nie an den Browser gesendet.

**Im LifeOS-Dashboard:** Diese Endpunkte darf das Dashboard direkt abrufen (Freigabe siehe [LifeOS-Dashboard](#lifeos-dashboard)):

| Endpunkt | Inhalt |
|---|---|
| `GET http://127.0.0.1:8765/api/tiktok/overview?days=28&account=<id>` | `accounts`, `totals`, `daily` (neue Aufrufe pro Tag), `videos` mit allen Kennzahlen, `synced_at` |
| `GET http://127.0.0.1:8765/api/tiktok/videos/<id>` | ein Video mit `history` |
| `POST http://127.0.0.1:8765/api/tiktok/sync` | Zahlen jetzt abrufen (ohne Body senden) |

### LifeOS-Dashboard

ClipForge lässt sich mit allen Funktionen als Bereich ins Dashboard einbetten. Es bleibt ein eigenes Programm mit eigenen Daten, das Dashboard zeigt nur die Oberfläche. Einbetten und abrufen dürfen es `http://127.0.0.1:8000` und `http://localhost:8000` (Einstellung `dashboard_origins`, Umgebungsvariable `CLIPFORGE_DASHBOARD_ORIGINS`), andere Webseiten blockiert der Browser.

**1. Bereich einbauen:** `frontend/public/clipforge-panel.js` in die statischen Dateien des Dashboards kopieren (nicht von ClipForge laden, sonst fehlt der Bereich, wenn ClipForge nicht läuft):

```html
<script src="/static/clipforge-panel.js" defer></script>
<clip-forge path="/" mode="dark" start-url="/clipforge/start" style="height: calc(100vh - 32px)"></clip-forge>
```

| Schnittstelle | Bedeutung |
|---|---|
| `path` / `navigate(path)` | Seite: `/`, `/projects`, `/library`, `/tiktok`, `/live`, `/settings`, `/p/<Projekt-ID>` |
| `mode`, `theme` | `light`/`dark`/`system` und `apple`/`xiaomi`; bei Änderung folgt ClipForge sofort |
| `start-url` | POST-Adresse im Dashboard, die ClipForge startet; ohne sie erscheint kein Startknopf |
| Ereignis `clipforge-status` | `detail: {online, running}`, z. B. für ein Zeichen in der Navigation (`running` = laufende Aufgaben) |
| Ereignis `clipforge-route` | `detail: {path}`, z. B. um die Seite in der Adresse zu merken |

**2. Startknopf (optional):** Endpunkt im Dashboard-Backend, Beispiel für FastAPI unter Windows:

```python
@app.post("/clipforge/start", status_code=202)
def start_clipforge() -> dict:
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                      r"C:\Clips\clipforge\scripts\start.ps1", "-NoBrowser"], creationflags=subprocess.CREATE_NO_WINDOW)
    return {"started": True}
```

**3. Kachel auf der Startseite (optional):** `GET http://127.0.0.1:8765/api/dashboard/summary?limit=6` liefert `projects`, `clips_done`, `jobs` (laufend, mit Fortschritt), `top_clips` (nach Viralität), `latest_clips` (neueste zuerst; je Clip auch `channel` und `clip_created_at`, der Zeitpunkt auf Twitch) und `connections` (Twitch-Kanäle, Live-Puffer, TikTok-Konten, Claude). Jeder Eintrag in `jobs` und den Clip-Listen hat einen `path` für das Panel.

Zum Verbinden eines TikTok-Kontos gibt es die Seite `/tiktok/verbinden` ohne ClipForge-Navigation; das Dashboard zeigt sie mit `<clip-forge path="/tiktok/verbinden">` in seinem TikTok-Bereich. Client Key und Secret bleiben so bei ClipForge.

Die offizielle TikTok-Anmeldung öffnet sich aus dem Dashboard heraus in einem neuen Tab, weil TikTok sich nicht einbetten lässt.

### Auto-Watch (Twitch)

Unter **Live → Auto-Watch** Kanäle hinzufügen. ClipForge prüft sie alle 2 Minuten (anonym, kein API-Schlüssel). Endet ein Stream, wird das neue VOD gesucht (Twitch braucht dafür oft einige Minuten), als Projekt angelegt und mit Chat, Audio und Transkript analysiert. Mit **Auto-Export** werden danach die besten *N* Clips ab einem Mindest-Score in deinem Wunschformat gerendert – inklusive Titel, Beschreibung und Hashtags. „Neuestes VOD clippen“ verarbeitet das letzte VOD sofort. Voraussetzung: ClipForge läuft, und der Kanal hat öffentliche VODs.

### Neueste Clips automatisch (Twitch → TikTok-Entwurf)

Unter **Live → Auto-Watch** „Neueste Clips“ wählen und Kanäle hinzufügen. ClipForge fragt alle 10 Minuten die Clip-Liste des Kanals ab (anonym) und sucht unter den Clips der letzten 24 Stunden die Szenen, die **mehrere Zuschauer geclippt** haben (weitere Clips innerhalb von 3 Minuten). Aufrufe zählen nicht. Hat ein Kanal höchstens 20 Clips, kommen alle in Frage. Dreimal so viele wie nötig werden geprüft, und zwar vor allem darauf, ob sie **lustig** sind: erkanntes Lachen im Ton und Clip-Namen wie „ich lach mich tot“, dazu Sprache, Lautstärke und Stille. Vorgeschlagen wird nur, was lustig und gut ist: ein deutlicher Lacher als Höhepunkt, genug Sprache zum Verstehen und keine 4 Sekunden Stille. Lieber kein Vorschlag als ein mittelmäßiger (trockenen Humor ohne Lacher erkennt ClipForge nicht); findet sich nichts, kommt von dem Kanal nichts. Projekte zu weggelassenen oder aussortierten Clips blendet die Projektliste aus; unter **Projekte → Aussortiert** holst du sie zurück, gelöscht wird nichts. Stiller Anfang und stilles Ende werden abgeschnitten. Der ganze Clip wird mit Untertiteln, Titel und Hashtags im Wunschformat exportiert.

- **Erst Einstellungen, dann erstellen** (Standard): Geholte Clips werden analysiert und warten dann unter **Live → Neue Clips warten auf dich**. „Einstellungen“ öffnet den Editor im Reiter Export, vorbelegt mit den Vorgaben des Kanals. Änderungen werden für den Clip gemerkt und lassen sich für alle wartenden (und künftige) Clips übernehmen; Ausschnitt und Facecam-Bereich bleiben je Clip. Erstellt wird mit „Erstellen“ oder „Alle erstellen“. Abschaltbar je Kanal mit „Vor dem Erstellen fragen“. Schnittstelle: `GET /api/waiting`, `PUT /api/waiting/settings`, `POST /api/waiting/export`; im Dashboard-Überblick `waiting_clips`.

- **Clips pro Tag** begrenzt je Kanal, wie viele in 24 Stunden geholt werden (Standard 1). Geprüfte und weggelassene Clips zählen nicht mit.
- Kein Clip wird doppelt geholt. Clips, die im Abstand von unter 3 Minuten entstanden sind, gelten als dieselbe Szene. Clips unter 5 Sekunden werden übersprungen.
- **Als Entwurf senden an** (optional) legt fertige Clips ins Postfach des gewählten TikTok-Kontos. Gepostet wird erst in der TikTok-App von Hand. Ohne Auswahl bleibt der Clip nur in der Bibliothek.

**Einzeln hochladen:** In der **Bibliothek** hat jedes fertige Video den Knopf **Hochladen**. Er legt genau dieses Video als Entwurf ins Postfach des gewählten TikTok-Kontos und zeigt danach den Stand. Ohne berechtigtes Konto öffnet er die offizielle Anmeldung. Schnittstelle: `POST /api/tiktok/drafts` mit `export_id` und `account_id`.

Voraussetzungen für Entwürfe: in der eigenen TikTok-App zusätzlich das Produkt „Content Posting API“ und die Berechtigung `video.upload`, das Konto unter „Target users“, dann **TikTok → Konten → Offizielle Anmeldung** mit eingeschaltetem „Clips als Entwurf“.

| Grenze von TikTok | Folge in ClipForge |
|---|---|
| Höchstens 5 nicht gepostete Entwürfe in 24 Stunden | weitere Clips warten, der neueste ist zuerst dran, nach 48 Stunden verfallen sie |
| Entwürfe übernehmen keinen Beschreibungstext | Text kommt aufs Handy (siehe unten) oder über „Text“ in der Liste *TikTok-Entwürfe* |
| Direkt-Posten mit Text: ungeprüfte Apps nur, wenn das ganze Konto gerade privat ist, und nur als privates Video | nicht eingebaut |
| Höchstens 5 Hashtags je Beitrag | der Text enthält höchstens 5 |

**Text aufs Handy:** Unter *TikTok-Entwürfe* einschalten, auf dem Android-Handy die App [ntfy](https://ntfy.sh) (ab 1.23) installieren und den QR-Code scannen. Liegt ein Clip im TikTok-Postfach, kommt eine Benachrichtigung mit Titel, `@Name` des Streamers und Hashtags und dem Knopf „Text kopieren“. Das Handy muss den PC dafür nicht erreichen. Der Text läuft über ntfy.sh (eigener Server möglich: `phone_server` in `settings.json`), mitlesen kann nur, wer das zufällige Thema kennt. Den TikTok-Namen des Streamers trägst du je Kanal unter Auto-Watch ein; für Marli, CoachLim, SidneyEweka und NiklasWilson ist er vorbelegt, sonst steht der Twitch-Link im Text.

Nach dem Posten trägt ClipForge den Link beim Export ein, sofern TikTok ihn liefert (nur öffentliche Videos), damit Auswertung und Score-Feedback ihn finden.

### Upload-Texte (Titel, Beschreibung, Hashtags)

- **Mit Claude** (empfohlen): Ist ein Anthropic-Zugang vorhanden (`ANTHROPIC_API_KEY` als Umgebungsvariable, `ant auth login` oder Schlüssel in den Einstellungen), schreibt Claude (`claude-opus-5-5`, strukturierte JSON-Ausgabe) Titel, Beschreibung und 5–8 Hashtags aus Transkript, Kanal, Kategorie und den Stärken laut Viralitäts-Score.
- **Twitch-Clips lokal**: der Name des Clips als Titel, sofern er brauchbar ist (sonst „Neuer Clip von …“), Hashtags aus Kanal, Kategorie und Plattform.
- **Lokal** (ohne Netz/Kosten): Titel aus der stärksten Aussage (Ausruf/Frage bevorzugt), Beschreibung aus den ersten Sätzen plus Kanal, Hashtags aus Kanal, Kategorie, Schlagwörtern und Plattform.
- Fällt Claude aus, wird automatisch lokal erzeugt (mit Hinweis). Der Schlüssel wird in der Oberfläche nur maskiert angezeigt.

### Tastenkürzel im Editor

| Taste | Aktion |
|---|---|
| `Space` | Abspielen/Pause |
| `←` / `→` (`Shift`: 5 s) | 1 s springen |
| `,` / `.` | Einzelbild zurück/vor |
| `I` / `O` | In-/Out-Punkt |
| `N` | Clip aus Auswahl anlegen |
| `L` | Schleife an/aus |
| `Esc` | Auswahl aufheben |

### Layouts

| Layout | Beschreibung |
|---|---|
| Blur (Standard) | ganzes Bild in der Mitte, darüber und darunter dasselbe Video unscharf; Untertitel stehen in der freien Fläche unter dem Bild |
| Gesicht | folgt dem Hauptgesicht mit ruhiger Kameraführung (Totzone + Glättung) |
| Crop | fester Ausschnitt, im Player ziehbar |
| Facecam | Facecam oben, Gameplay unten; Facecam automatisch erkennen oder Rechteck ziehen |
| Fit | ganzes Bild mit Balken |

### Überschrift

Zwei bis drei Wörter stehen die ganze Zeit über dem Bild (schwarz auf weiß, Export-Tab „Überschrift“, leer = keine). Für vorgeschlagene Clips ist sie vorbelegt: mit Claude aus dem Transkript, ohne Zugang aus den Namen, die Zuschauer den Clips derselben Szene gegeben haben, sonst Streamer und auffälligstes Hauptwort. Die lokalen Vorschläge treffen den Inhalt nur manchmal, deshalb vor dem Erstellen ansehen.

### Untertitel-Stile

Im Export-Tab gibt es eine **Stil-Galerie**: jede Kachel ist ein echtes libass-Standbild auf einem Bild aus dem gewählten Clip, darunter eine große **Live-Vorschau** des gewählten Stils inklusive aller Anpassungen (genau so, wie es später im Video aussieht). Zusätzlich wird immer eine SRT-Datei erzeugt.

| Preset | Schrift | Look | Standard-Animation |
|---|---|---|---|
| **Impact** (Standard) | Anton | große Großbuchstaben, dicke Kontur, gelber Akzent, 2 Wörter | Bounce |
| Apple Glass | Inter Display | Text auf echter Glas-Pille (Weichzeichner, Randlicht, Schatten), dunkel/hell | Wort für Wort |
| Bold Pop | Inter Black | kräftig, aktives Wort ploppt farbig | Wort für Wort |
| Karaoke | Inter Bold | ganze Zeile, gesprochenes Wort färbt sich | Highlight |
| Highlight-Box | Inter Bold | farbige Box hinter dem aktiven Wort | Highlight |
| Neon | Poppins ExtraBold | weißer Kern, farbige Kontur, weicher Glow | Wort für Wort |
| Comic | Bangers | gelb mit schwarzer Kontur, rotes Aktivwort | Bounce |
| Marker | Permanent Marker | Handschrift, leicht schräg | Pop |
| Cinematic | Bebas Neue | schmale Großbuchstaben, Sperrung | Fade |
| Elegant | DM Serif Display | Serifenschrift | Slide |
| Typewriter | Inter Display | Buchstaben tippen sich ein | Typewriter |
| Clean / Minimal | Inter Display | dezent, klein, ohne bzw. mit dünner Kontur | Zeile / Fade |

**Animation** (für jeden Stil wählbar, „Preset“ = Standard des Stils):

| Animation | Wirkung |
|---|---|
| Wort für Wort | Wörter erscheinen beim Sprechen und federn ein (78 % → 108 % → 100 %), die Zeile wächst zentriert |
| Pop | ganze Zeile sichtbar, das gesprochene Wort federt auf |
| Bounce | Wörter springen mit starkem Überschwingen ins Bild (40 % → 125 % → 92 % → 100 %) |
| Highlight | ganze Zeile sichtbar, das gesprochene Wort wird farbig (bzw. bekommt die Box) |
| Fade | Wörter blenden nacheinander weich ein |
| Typewriter | Buchstaben tippen sich innerhalb der Sprechdauer des Wortes ein |
| Slide | Zeile gleitet von unten ein |
| Zeile | ganze Zeile blendet weich ein |

**Anpassen** (pro Export, „Auf Preset zurücksetzen“ stellt alles zurück): Schrift (9 gebündelte Schriften), Textfarbe, Farbe des aktiven Worts, Kontur-, Box- und Glow-Farbe, Größe (50–180 %), vertikale Position (oben bis unten), Konturstärke, Wörter pro Zeile (1–8), Großbuchstaben.

Emojis in Untertiteln sind nicht möglich: libass (der Untertitel-Renderer von ffmpeg) kann keine Farb-Emojis zeichnen.

### Qualität

| Preset | Video | Audio |
|---|---|---|
| **Maximal** (Standard) | GPU: NVENC `p7` + `tune hq`, Zwei-Pass in voller Auflösung (`multipass fullres`), CQ 17, Lookahead 32, räumliche + zeitliche AQ, B-Frames als Referenz · ohne GPU: x264 `slow` CRF 16, `tune film`, AQ-Modus 3 | AAC-LC 384 kbit/s, 48 kHz Stereo |
| Hoch | GPU-Encoder (NVENC p6 / QSV / AMF), CQ 19 | AAC 256 kbit/s |
| Schnell | GPU oder x264 `veryfast` | AAC 192 kbit/s |

Upload-optimiert für YouTube Shorts, TikTok und Instagram Reels (gemäß YouTubes Upload-Empfehlung):

- **Quelle**: beste SDR-Spur bis 4K mit höchster Bildrate und Bitrate (Video und Audio). HDR-Quellen (PQ/HLG) werden per Hable-Tonemapping sauber nach BT.709 gebracht, sonst wirken sie nach dem Upload ausgewaschen.
- **Bildrate**: Quell-Bildrate bleibt erhalten (auch 59,94/29,97), konstant (Twitch-VODs sind teils variabel), maximal 60.
- **Farbe**: BT.709, TV-Range, 4:2:0, korrekt getaggt; SD-Quellen werden von BT.601 umgerechnet.
- **GOP**: geschlossen, Keyframe alle 0,5 s, 2 B-Frames, `faststart`.
- **Skalierung**: Lanczos mit exakter Rundung; hochskalierte Ausschnitte (z. B. 1080p-Crop → 1080×1920, Faktor 1,78) werden dezent mit Contrast Adaptive Sharpening nachgeschärft – vor Glas-Pille und Schrift, damit Text nicht überschärft wird.
- **Auflösung**: 9:16 als 1080×1920 (TikTok/Reels) oder **2160×3840 „4K für Shorts“** – YouTube vergibt 4K-Uploads den hochwertigeren VP9/AV1-Encode, auch bei Wiedergabe in 1080p.
- **Lautheit**: Zwei-Pass-`loudnorm` auf −14 LUFS / −1 dBTP (linear, kein Pumpen), hochwertiges SoX-Resampling. Im Export-Bereich regelt **Lautstärke** das fertige Video von stumm bis 200 % (100 % = normal, Spitzen werden abgefangen). Derselbe Wert ist unter **Live** direkt am wartenden Clip und in der **Bibliothek** am fertigen Video änderbar; dort wird nur der Ton neu geschrieben, immer ausgehend vom ursprünglichen Video. Der Regler oben auf jeder Seite (im Dashboard in der Leiste) und am Player gilt nur fürs Anhören.

Der Export liest nur den benötigten Abschnitt direkt aus der Originalquelle (framegenau, ein einziger Encode). 16:9 behält die Quellauflösung. Im Export-Panel lässt sich der Encoder pro Clip auf Auto/GPU/CPU stellen.

## Design-System

Alle Komponenten nutzen ausschließlich semantische CSS-Variablen. Ein Theme ist nur eine Belegung dieser Variablen:

```
frontend/src/design/
├─ tokens/core.css     Typo, Abstände, Radien, Bewegung (Springs), Ebenen
├─ tokens/apple.css    Apple Glass – hell/dunkel
├─ tokens/xiaomi.css   Xiaomi Glass – hell/dunkel
├─ tokens/fx.css       Effektstufen full / lite / off
├─ base.css            Glas-Material (.glass), Umgebungs-Hintergrund
└─ components.css      Bausteine
```

Achsen auf `<html>`: `data-theme="apple|xiaomi"`, `data-mode="light|dark"`, `data-fx="full|lite|off"`.

| Token | Bedeutung |
|---|---|
| `--glass-bg`, `--glass-bg-strong` | Füllung von Flächen bzw. Overlays |
| `--glass-blur`, `--glass-saturate` | Stärke der Hintergrund-Unschärfe und Sättigung |
| `--glass-highlight`, `--glass-highlight-angle` | Specular-Randlicht |
| `--glass-noise-opacity`, `--glass-layer-2` | Frost-Korn und zweite Frost-Ebene (Xiaomi) |
| `--motion-type`, `--motion-stiffness`, `--motion-damping`, `--motion-duration`, `--motion-bezier` | Spring (Apple) oder Kurve (Xiaomi) für alle Animationen |
| `--motion-scale-in`, `--motion-lift` | Wie Overlays erscheinen |
| `--ambient-1..3` | Umgebungsfarben, live aus dem Video abgeleitet |

**Performance-Fallback**: Bei `Auto` misst die App beim Start kurz die Bildrate und prüft `backdrop-filter`-Unterstützung und `prefers-reduced-transparency`. Unter 50 fps → `lite`, unter 30 fps → `off`. Die SVG-Refraktion (Apple) läuft nur in Chromium-Browsern; während der Wiedergabe pausiert der animierte Hintergrund. Manuell unter Darstellung umschaltbar.

## Fehlermeldungen

Jeder Fehler hat einen stabilen Code, eine Meldung und einen Lösungshinweis, z. B.:

`BINARY_MISSING` · `JS_RUNTIME_MISSING` · `INVALID_URL` · `UNSUPPORTED_SITE` · `DRM_PROTECTED` · `GEO_BLOCKED` · `LOGIN_REQUIRED` · `AGE_RESTRICTED` · `SUBSCRIBER_ONLY` · `PRIVATE_VIDEO` · `LIVE_NOT_STARTED` · `NOT_LIVE` · `VOD_EXPIRED` · `RATE_LIMITED` · `NETWORK_ERROR` · `CERTIFICATE_ERROR` · `DISK_FULL` · `RENDER_FAILED` · `TRANSCRIBE_FAILED`

**Virenscanner mit HTTPS-Prüfung** (Norton, Kaspersky, Avast, ESET) signieren Verbindungen mit einem eigenen Zertifikat neu. ClipForge prüft Zertifikate deshalb gegen den Windows-Zertifikatsspeicher (Paket `truststore`), die Skripte setzen `UV_NATIVE_TLS` für `uv`. Der Virenscanner kann anbleiben. Kommt trotzdem `CERTIFICATE_ERROR`, im Virenscanner die HTTPS-/Webschutz-Prüfung für `python.exe` ausnehmen.

Bei Login-, Alters- oder Mitgliedersperren: in den Einstellungen „Cookies aus Browser“ wählen. DRM-geschützte Inhalte werden bewusst nicht unterstützt.

## Entwicklung

```powershell
.\scripts\dev.ps1          # Backend mit Reload (8765) + Vite (5173)
```

### Tests

```bash
cd backend && uv run pytest                 # URL-Parser, Fehler, Scoring, Viralität, Kalibrierung, Auto-Watch, Untertitel, Encoder-Argumente, HDR, E2E-Render
cd frontend && pnpm test                    # Vitest
cd frontend && pnpm e2e                     # Playwright: Theme-Switch, Fehlermeldung, Editor → Export → Bibliothek, Viralität/Upload/Auto-Watch
```

Für `pnpm e2e` muss das Backend mit gebautem Frontend laufen und mindestens ein Projekt existieren. Lokale Testdatei: `curl -X POST localhost:8765/api/projects -H "Content-Type: application/json" -d "{\"url\":\"C:/Videos/test.mp4\"}"`. Eigener Chrome: `CHROME_PATH=…`.

### Struktur

```
backend/clipforge/
├─ api/        REST + WebSocket
├─ core/       Konfiguration, Fehlercodes, Pfade
├─ sources/    URL-Erkennung, yt-dlp-Adapter, ffmpeg-Hilfen, Twitch-Chat
├─ analysis/   Audio, Whisper, Szenen, Gesichter, Signale, Scoring, Viralität
├─ render/     Filtergraph-Builder, Untertitel (ASS/SRT), Render-Pipeline
├─ jobs/       Job-Queue (SQLite + asyncio), Handler
├─ live/       Live-Ringpuffer, Twitch-Auto-Watch
├─ feedback/   Aufrufe abrufen, Score-Kalibrierung
├─ publish/    Titel, Beschreibung, Hashtags (Claude/lokal)
└─ system/     Programm- und Encoder-Erkennung
frontend/src/
├─ design/     Tokens, Glas-Material, Motion, Refraktion, Umgebungsfarben
├─ components/ UI-Bausteine, Toasts, Theme-Switcher, Job-Dock
├─ features/   home, editor, library, live, settings
└─ lib/        API-Client, WebSocket, Typen
```

## Rechtliches

ClipForge ist für eigene Inhalte oder Inhalte gedacht, für die du eine Erlaubnis hast. Die Nutzungsbedingungen von YouTube und Twitch erlauben das Herunterladen fremder Inhalte in der Regel nicht. Verwendete Open-Source-Projekte: [GITHUB_SOURCES.md](GITHUB_SOURCES.md).
