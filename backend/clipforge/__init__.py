"""ClipForge – Highlights aus YouTube- und Twitch-Videos als Shorts/TikToks/Reels."""
import os
import sys

# Zertifikate gegen den Speicher des Betriebssystems prüfen statt gegen das mitgelieferte certifi-Bündel.
# Virenscanner mit HTTPS-Prüfung (Norton, Kaspersky, Avast, ESET …) und Firmen-Proxys signieren Verbindungen
# mit einem eigenen Stammzertifikat neu, das nur im Windows-/macOS-Speicher liegt – sonst schlagen yt-dlp,
# Modell-Downloads und Claude-Aufrufe mit CERTIFICATE_VERIFY_FAILED fehl.
if sys.platform in ("win32", "darwin") and not os.environ.get("CLIPFORGE_NO_TRUSTSTORE"):
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 – ohne truststore weiter mit certifi
        pass
