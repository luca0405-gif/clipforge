# GitHub-Quellen

Welche Open-Source-Projekte ClipForge nutzt, wofür, warum und unter welcher Lizenz.
Lizenz und Wartung geprüft am **16.12.2026** (GitHub-API: Lizenz, letzter Push, Archiv-Status).

## Direkt eingebunden

| Projekt | Lizenz | Letzter Push | Wofür | Wie eingebunden | Warum gewählt |
|---|---|---|---|---|---|
| [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense | 14.12.2026 | Metadaten, Kapitel, „Meistgesehen“-Heatmap, Proxy-Download, Stream-URLs für den Export, YouTube-Live, TikTok-Profile für die Auswertung | Python-Dependency (`sources/ytdlp.py`, `social/tiktok.py`) | De-facto-Standard, sehr aktiv, unterstützt YouTube und Twitch, liefert Heatmap und Kapitel |
| [yt-dlp/ejs](https://github.com/yt-dlp/ejs) | Unlicense | aktiv | JS-Challenge-Löser, den YouTube seit Ende 2025 verlangt (mit Deno) | über `yt-dlp[default]` | ohne ihn liefert YouTube keine Formate |
| [anthropics/anthropic-sdk-python](https://github.com/anthropics/anthropic-sdk-python) | MIT | aktiv | Titel, Beschreibung, Hashtags pro Clip (optional, nur mit Anthropic-Zugang) | Python-Dependency (`publish/metadata.py`), strukturierte JSON-Ausgabe | offizielles SDK; ohne Zugang greift die lokale Heuristik |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg) | LGPL/GPL (Binary) | aktiv | Schnitt, Crop/Layouts, Untertitel (libass), Lautheit, Encoding, Live-Ringpuffer | CLI-Subprozess (`render/`, `sources/media.py`) | nur als externes Programm aufgerufen, nicht gelinkt |
| [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT | 25.11.2026 | Transkription mit Wort-Zeitstempeln, VAD | Python-Dependency (`analysis/transcript.py`) | 4× schneller als openai/whisper bei gleicher Genauigkeit, CPU int8 und CUDA |
| [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT | 26.11.2026 | Sprachaktivität (Stille überspringen) | indirekt über faster-whisper | spart Zeit bei langen VODs |
| [lay295/TwitchDownloader](https://github.com/lay295/TwitchDownloader) | MIT | 11.12.2026 | Twitch-VOD-Chat als JSON für Chat-Spike-Erkennung | CLI-Binary, optional (`sources/twitch_chat.py`) | aktivster Twitch-Chat-Downloader mit Windows-CLI |
| [Breakthrough/PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | BSD-3-Clause | 05.12.2026 | Szenenschnitte, an denen Clip-Grenzen einrasten | Python-Dependency (`analysis/scenes.py`) | robust, AdaptiveDetector funktioniert auch bei Gaming-Content |
| [ShiqiYu/YuNet](https://github.com/ShiqiYu/YuNet) | MIT (Modell aus [opencv_zoo](https://github.com/opencv/opencv_zoo)) | 19.12.2026 | Gesichtserkennung für Auto-Reframe und Facecam | Modell gebündelt (`assets/yunet`), läuft über OpenCV (`analysis/faces.py`) | findet auch kleine, entfernte Gesichter: 105 statt 94 von 109 Testbildern gegenüber MediaPipe |
| [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache-2.0; Modellgewichte [CED-mini](https://huggingface.co/mispeech/ced-mini) Apache-2.0 | 19.12.2026 | Lachen, Schreie und Jubel im Ton erkennen | Python-Dependency (`analysis/audio_events.py`), Modell wird einmalig geladen | schnell auf der CPU (762 s Ton in ~10 s), kein PyTorch nötig |
| [google-ai-edge/mediapipe](https://github.com/google-ai-edge/mediapipe) | Apache-2.0 | 16.12.2026 | Fallback-Gesichtserkennung, falls YuNet nicht läuft | Python-Dependency, optional (`analysis/faces.py`) | schnell auf CPU; Fallback auf OpenCV-Haar, wenn nicht installierbar |
| [opencv/opencv-python](https://github.com/opencv/opencv-python) | Apache-2.0 / MIT | aktiv | Fallback-Gesichtserkennung, Glas-Masken für Untertitel | Python-Dependency | kommt ohnehin mit PySceneDetect |
| [streamlink/streamlink](https://github.com/streamlink/streamlink) | BSD-2-Clause | 15.12.2026 | Twitch-Live-Stream-URL für den Ringpuffer | Python-Dependency (`live/recorder.py`) | zuverlässigste Twitch-Live-Anbindung |
| [fastapi/fastapi](https://github.com/fastapi/fastapi) | MIT | 15.12.2026 | REST-API und WebSocket | Python-Dependency | typisiert, async, Range-Requests über Starlette |
| [fastapi/sqlmodel](https://github.com/fastapi/sqlmodel) | MIT | 09.12.2026 | SQLite-Modelle (Projekte, Clips, Exporte, Jobs) | Python-Dependency | passt zu FastAPI, kein Server nötig |
| [katspaugh/wavesurfer.js](https://github.com/katspaugh/wavesurfer.js) | BSD-3-Clause | 16.12.2026 | Waveform-Timeline, Regions (Clips), Zoom, Zeitleiste | npm (`features/editor/Timeline.tsx`) | arbeitet mit vorberechneten Peaks und dem vorhandenen `<video>`; peaks.js wäre LGPL |
| [motiondivision/motion](https://github.com/motiondivision/motion) | MIT | 15.12.2026 | Spring-/Kurven-Animationen, Layout-Animationen, Overlays | npm | Theme-abhängige Springs aus CSS-Tokens |
| [radix-ui/primitives](https://github.com/radix-ui/primitives) | MIT | 16.12.2026 | Dialog, Popover, Slider, Switch, Tooltip | npm | barrierefreie, ungestylte Bausteine für eigenes Glass-Design |
| [TanStack/query](https://github.com/TanStack/query) | MIT | 16.12.2026 | Server-State, Cache-Invalidierung bei Job-Events | npm | |
| [pmndrs/zustand](https://github.com/pmndrs/zustand) | MIT | 14.12.2026 | Editor- und Darstellungs-State (persistiert) | npm | |
| [remix-run/react-router](https://github.com/remix-run/react-router) | MIT | aktiv | Routing | npm | |
| [lucide-icons/lucide](https://github.com/lucide-icons/lucide) | ISC | aktiv | Icons | npm | |
| [google/fonts](https://github.com/google/fonts) | OFL-1.1 / Apache-2.0 | aktiv | Untertitel-Schriften Anton, Bebas Neue, Bangers, Poppins ExtraBold, DM Serif Display (OFL), Permanent Marker (Apache-2.0), im Backend gebündelt | Font-Dateien + Lizenztexte | freie Lizenzen erlauben das Einbetten in Videos |
| [rsms/inter](https://github.com/rsms/inter) | OFL-1.1 | aktiv | UI-Schrift (`@fontsource-variable/inter`) und Untertitel-Schrift (Inter Display, im Backend gebündelt) | Font-Dateien | SF-Pro-ähnlich, frei, auf allen Systemen gleich |

## Übernommene Muster (kein Code kopiert)

| Projekt | Lizenz | Was übernommen wurde |
|---|---|---|
| [VII-Cae/hyalite--liquid-glass](https://github.com/VII-Cae/hyalite--liquid-glass) | MIT | Idee der Refraktion per SVG-Verschiebungskarte + `backdrop-filter: url()` (`design/RefractionFilter.tsx`) |
| [nikdelvin/liquid-glass](https://github.com/nikdelvin/liquid-glass) | MIT | Randlicht per Verlaufs-Kontur mit `mask-composite` (`.glass::before`) |
| [WyattBlue/auto-editor](https://github.com/WyattBlue/auto-editor) | Unlicense | Lautheits-Analyse über einen PCM-Stream statt Datei-Decoding (`analysis/audio.py`) |
| [Anil-matcha/AI-Youtube-Shorts-Generator](https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator) | MIT | Pipeline-Aufbau Transkript → Highlight → Vertical-Crop mit Gesichtsverfolgung |
| [artbyjazi/autoclip](https://github.com/artbyjazi/autoclip) | MIT | KI wählt Stellen über Satznummern statt Zeitangaben (`analysis/ai_select.py`) |
| [kleZ799/clipmint](https://github.com/kleZ799/clipmint) | MIT | Stream-Highlights aus Chat- und Audio-Spitzen |

## Geprüft und bewusst nicht verwendet

| Projekt | Grund |
|---|---|
| deezer/spleeter (über sherpa-onnx) | gemessen: Stimmtrennung vor Whisper half nicht (Fehlerquote bei lauter Musik 48 % statt 21 %) |
| RicherMans/CED (Quellcode) | GPL-3.0; nur die Apache-2.0-Gewichte werden genutzt |
| mutonby/openshorts | komplette eigene App, doppelt vorhandene Funktionen |
| wkaisertexas/tiktok-uploader | braucht Login-Cookies, Risiko für das Konto |
| bbc/peaks.js | LGPL-3.0; wavesurfer.js deckt das ab |
| remotion-dev/remotion | eigene Lizenz, für Firmen kostenpflichtig; ffmpeg-Filtergraphen reichen |
| m-bain/whisperX | schwere Abhängigkeiten (pyannote, HF-Token); faster-whisper liefert Wort-Zeitstempel |
| xenova/chat-downloader | seit 11/2025 kein Push |
| rdev/liquid-glass-react | seit 06/2025 inaktiv; WebGL-Glas (bilalgursen/liquid-glass, iyinchao/liquid-glass-studio) zu GPU-lastig neben Videowiedergabe |
| tailwindlabs/tailwindcss | im Plan vorgesehen, ersetzt durch reine CSS-Tokens: Themes sind ausschließlich Variablen, ohne Build-Abhängigkeit leichter anpassbar |
| AGPL-Clipper (z. B. AlexanderPatsukov/NekoClipper, Brisppy/twitch-archiver) | Copyleft würde die ganze App binden |
