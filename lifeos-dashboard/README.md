# LifeOS-Dashboard: neue Oberfläche

Sechs Bereiche: Start, ClipForge, TikTok, Einnahmen, Aufträge, Agenten. Kein Build-Schritt, keine Bibliotheken im Browser.
Ansehen mit Beispieldaten: `cd backend && uv run python ../lifeos-dashboard/backend.py`, dann <http://127.0.0.1:8000/neu/?demo>.
Ohne `?demo` erscheinen nur echte Zahlen oder der Hinweis, dass etwas noch nicht verbunden ist.

| Datei | Zweck |
|---|---|
| `web/` | Oberfläche. Beim Einbau nur `config.js` anpassen. |
| `backend.py` | Schnittstelle unter `/neu/api` (FastAPI) |
| `agenten.py`, `agenten_melden.py` | Agenten-Stand lesen und melden |
| `windows/` | Desktop-Symbol und Startskript |

## Einbau in lifeos-tradeengine

1. **Bestand aufnehmen.** Alle Bereiche des bisherigen Dashboards auflisten. Was keinen Platz in der neuen Navigation hat, kommt in `web/config.js` unter `weitere` und erscheint als eigener Punkt mit der alten Seite. Nichts entfernen, ohne Luca zu fragen.
2. **Dateien kopieren.** Den Ordner ins Dashboard-Projekt kopieren (ohne `tests/`) und einbinden:
   ```python
   einbauen(app, Einstellungen(clipforge=Path(r"C:\Clips\clipforge"), auftraege=MeineAuftraege()))
   ```
   Die neue Oberfläche liegt unter `/neu/`, die alte bleibt bis zu Lucas Abnahme unter ihrer Adresse. Ist das Dashboard keine FastAPI-App, dieselben Adressen in dessen Technik nachbauen, einschließlich der Prüfung in `nur_dashboard`. Eine Anmeldung gibt es nicht, deshalb nur auf 127.0.0.1 betreiben.
3. **Aufträge anbinden.** `Auftraege` aus `backend.py` mit der vorhandenen Auftragsliste umsetzen (`liste`, `aktion`). Bis dahin zeigt der Bereich die bisherige Seite `/claude/`. Freigeben, ablehnen und abnehmen darf nur Luca über die Knöpfe.
4. **ClipForge** muss diesen Stand haben (`scripts\setup.ps1`, dann neu starten). Setzt das Dashboard eine Content-Security-Policy, braucht sie `frame-src` und `connect-src` für `http://127.0.0.1:8765`, dazu `img-src https:` für die TikTok-Vorschaubilder.
5. **Desktop-Symbol.** `windows\lifeos-start.beispiel.json` als `lifeos-start.json` kopieren, den echten Startbefehl des Dashboards eintragen, dann `windows\verknuepfung.ps1` ausführen. `argumente` darf nicht leer sein. Argumente mit Leerzeichen brauchen eigene Anführungszeichen (`"\"C:\\Mein Ordner\\app.py\""`).

## Agenten-Stand

- **Cloud:** Claude bietet dafür keine Schnittstelle, deshalb wird gemeldet. `agenten_melden.py` schreibt `agenten.json` auf den Zweig `agenten-status`, das Dashboard holt sie höchstens einmal pro Minute mit `git fetch`. Luca möchte, dass die Meldungen immer kommen:
  - Jeder Thread meldet sich selbst, wenn er anfängt, auf Luca wartet oder fertig ist (`--thread`).
  - Eine geplante Aufgabe meldet stündlich alle Threads (Antwort von `list_threads`). Das fängt abgebrochene Threads auf, die sich nicht mehr melden. Kürzer als stündlich lassen geplante Aufgaben normalerweise nicht zu.
  - Angezeigt wird die Zeit der letzten Gesamtmeldung. Nach drei Stunden erscheint ein Hinweis.
- **PC:** `claude agents --json`, live.

## Einnahmen

`Einstellungen.einnahmen` ist eine Funktion mit dieser Antwort. Ohne sie steht dort „noch nicht verbunden“.

```json
{"verbunden": true,
 "monate": [{"monat": "2026-12", "betraege": {"YouTube": 51.8}}],
 "quellen": [{"name": "YouTube", "hinweis": "Dieser Monat bisher, geschätzt", "betrag": 51.8}]}
```

## Prüfen

```
cd backend && uv run pytest ../lifeos-dashboard/tests
cd frontend && pnpm e2e lifeos.spec.ts
```

Ungetestet, weil dafür der PC nötig ist: Einbau ins echte Dashboard, die Windows-Skripte (nur Syntax geprüft), `claude agents --json` unter Windows.
