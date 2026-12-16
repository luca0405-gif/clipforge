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

Die App prüft alles unter **Einstellungen → Systemprüfung** und zeigt den passenden Installationsbefehl, wenn etwas fehlt.

## Nutzung

1. **Neuer Clip**: YouTube-Video, YouTube-Live-Aufzeichnung, Twitch-VOD (`twitch.tv/videos/…`), Twitch-Clip oder lokale Datei einfügen. `?t=` in Links wird als Startpunkt übernommen.
2. ClipForge lädt eine **Arbeitskopie** (≤ 480p) für Vorschau und Analyse. Danach läuft (wenn aktiviert) die **Highlight-Analyse**:
   - Transkript mit Whisper (Wort-Zeitstempel)
   - Lautstärke-Spitzen gegenüber dem Grundpegel
   - YouTube-„Meistgesehen“-Heatmap und Kapitel
   - Twitch-Chat-Spikes (Nachrichtenrate, Emotes wie KEKW/Pog, um die Reaktionszeit verschoben)
   - Szenenschnitte, an denen Clip-Grenzen einrasten
3. **Editor**: Vorschläge prüfen, in der Waveform-Timeline Bereiche ziehen oder verschieben, Transkript durchsuchen (Klick springt, Shift+Klick wählt den Satz).
4. **Export**: Format, Layout, Untertitel und Qualität wählen. Fortschritt erscheint live unten rechts.
5. **Bibliothek**: Vorschau, Download, SRT, Ordner öffnen, Nachbearbeiten.
6. **Live**: Kanal (`twitch.tv/<name>`) oder laufenden YouTube-Stream puffern und mit einem Klick die letzten 30 s bis 5 Min. als Projekt sichern.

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
| Auto | folgt dem Hauptgesicht mit ruhiger Kameraführung (Totzone + Glättung) |
| Crop | fester Ausschnitt, im Player ziehbar |
| Facecam | Facecam oben, Gameplay unten; Facecam automatisch erkennen oder Rechteck ziehen |
| Blur | ganzes Bild auf unscharfem Hintergrund |
| Fit | ganzes Bild mit Balken |

### Untertitel-Stile

**Apple Glass** (Standard: Text auf echter Glas-Pille mit weichgezeichnetem Hintergrund, Randlicht und Schatten, dunkel oder hell), **Karaoke** (aktives Wort farbig), **Bold Pop** (große Großbuchstaben, Wort ploppt), **Clean**. Zusätzlich wird immer eine SRT-Datei erzeugt.

### Qualität

| Preset | Video | Audio |
|---|---|---|
| **Maximal** (Standard) | beste Quelle bis 4K, Lanczos-Skalierung, x264 `slow` CRF 16, High Profile, Original-FPS (max. 60) | AAC 320 kbit/s, 48 kHz |
| Hoch | GPU-Encoder (NVENC p6 / QSV / AMF), CQ 19 | AAC 256 kbit/s |
| Schnell | GPU oder x264 `veryfast` | AAC 192 kbit/s |

Der Export liest nur den benötigten Abschnitt direkt aus der Originalquelle (framegenau, ein einziger Encode). Lautheit wird optional auf −14 LUFS normalisiert. 16:9 behält die Quellauflösung, 9:16 wird 1080×1920.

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

`BINARY_MISSING` · `JS_RUNTIME_MISSING` · `INVALID_URL` · `UNSUPPORTED_SITE` · `DRM_PROTECTED` · `GEO_BLOCKED` · `LOGIN_REQUIRED` · `AGE_RESTRICTED` · `SUBSCRIBER_ONLY` · `PRIVATE_VIDEO` · `LIVE_NOT_STARTED` · `NOT_LIVE` · `VOD_EXPIRED` · `RATE_LIMITED` · `NETWORK_ERROR` · `DISK_FULL` · `RENDER_FAILED` · `TRANSCRIBE_FAILED`

Bei Login-, Alters- oder Mitgliedersperren: in den Einstellungen „Cookies aus Browser“ wählen. DRM-geschützte Inhalte werden bewusst nicht unterstützt.

## Entwicklung

```powershell
.\scripts\dev.ps1          # Backend mit Reload (8765) + Vite (5173)
```

### Tests

```bash
cd backend && uv run pytest                 # 34 Tests: URL-Parser, Fehler-Mapping, Scoring, Untertitel, E2E-Render aller Layouts
cd frontend && pnpm test                    # Vitest
cd frontend && pnpm e2e                     # Playwright: Theme-Switch, Fehlermeldung, Editor → Export → Bibliothek
```

Für `pnpm e2e` muss das Backend mit gebautem Frontend laufen und mindestens ein Projekt existieren. Lokale Testdatei: `curl -X POST localhost:8765/api/projects -H "Content-Type: application/json" -d "{\"url\":\"C:/Videos/test.mp4\"}"`. Eigener Chrome: `CHROME_PATH=…`.

### Struktur

```
backend/clipforge/
├─ api/        REST + WebSocket
├─ core/       Konfiguration, Fehlercodes, Pfade
├─ sources/    URL-Erkennung, yt-dlp-Adapter, ffmpeg-Hilfen, Twitch-Chat
├─ analysis/   Audio, Whisper, Szenen, Gesichter, Signale, Scoring
├─ render/     Filtergraph-Builder, Untertitel (ASS/SRT), Render-Pipeline
├─ jobs/       Job-Queue (SQLite + asyncio), Handler
├─ live/       Live-Ringpuffer
└─ system/     Programm- und Encoder-Erkennung
frontend/src/
├─ design/     Tokens, Glas-Material, Motion, Refraktion, Umgebungsfarben
├─ components/ UI-Bausteine, Toasts, Theme-Switcher, Job-Dock
├─ features/   home, editor, library, live, settings
└─ lib/        API-Client, WebSocket, Typen
```

## Rechtliches

ClipForge ist für eigene Inhalte oder Inhalte gedacht, für die du eine Erlaubnis hast. Die Nutzungsbedingungen von YouTube und Twitch erlauben das Herunterladen fremder Inhalte in der Regel nicht. Verwendete Open-Source-Projekte: [GITHUB_SOURCES.md](GITHUB_SOURCES.md).
