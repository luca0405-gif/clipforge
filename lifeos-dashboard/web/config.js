/** Einstellungen des Dashboards. Nur diese Datei beim Einbau anpassen. */
export default {
  /** Adresse von ClipForge auf diesem PC. */
  clipforge: "http://127.0.0.1:8765",
  /** Schnittstelle aus backend.py, relativ zu dieser Seite. */
  api: "./api",
  /** Bisherige Auftragsseite. Sie erscheint unter „Aufträge“, solange die neue Liste nicht angebunden ist. */
  alteAuftraege: "/claude/",
  /**
   * Bereiche des bisherigen Dashboards, die es in der neuen Navigation nicht gibt. Jeder Eintrag bekommt einen Punkt
   * unter „Weitere“ und zeigt die alte Seite. So geht beim Umstieg nichts verloren.
   * Beispiel: { id: "tagebuch", name: "Tagebuch", pfad: "/tagebuch/" }
   */
  weitere: [],
};
