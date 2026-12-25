import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CircleCheck } from "lucide-react";
import { useSearchParams } from "react-router";
import { toast } from "../../components/toasts";
import { api } from "../../lib/api";
import { EMBEDDED } from "../../lib/embed";
import { ConnectForm } from "./ConnectDialog";

/**
 * TikTok verbinden als eigene Seite ohne ClipForge-Navigation. Das Dashboard zeigt sie in seinem TikTok-Bereich,
 * damit Client Key und Secret bei ClipForge bleiben. Nach der Anmeldung landet der TikTok-Tab ebenfalls hier.
 */
export function ConnectPage() {
  const [params] = useSearchParams();
  const error = params.get("error");
  const q = useQuery({ queryKey: ["tiktok", "overview", "", 7], queryFn: () => api.tiktokOverview("", 7), refetchInterval: EMBEDDED && 5_000 });
  if (!EMBEDDED && params.get("connected")) {
    return (
      <main className="page-inner tt-connect">
        <div className="empty glass subtle" role="status"><CircleCheck /><h1>TikTok-Konto verbunden</h1><div>Du kannst diesen Tab schließen. Die Zahlen stehen im Dashboard.</div></div>
      </main>
    );
  }
  return (
    <main className="page-inner tt-connect">
      {error && <div className="error-box" role="alert"><AlertTriangle /><span><strong>TikTok-Anmeldung fehlgeschlagen:</strong> {error}</span></div>}
      <section className="card glass col" style={{ gap: "var(--space-4)" }}><ConnectForm accounts={q.data?.accounts ?? []} official
        onDone={() => toast.success("Weiter im neuen Tab", "Melde dich dort bei TikTok an und komm danach hierher zurück.")} /></section>
    </main>
  );
}
