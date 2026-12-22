import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, MemoryRouter } from "react-router";
import { App } from "./app/App";
import "@fontsource-variable/inter";
import "./design/base.css";
import "./design/components.css";
import { installDemo } from "./demo/mock";
import { EMBEDDED } from "./lib/embed";

const DEMO = import.meta.env.VITE_DEMO === "1";
if (DEMO) installDemo();
if (EMBEDDED) document.documentElement.dataset.embed = "";
const Router = DEMO ? MemoryRouter : BrowserRouter;

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: EMBEDDED } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <MotionConfig reducedMotion="user">
        <Router>
          <App />
        </Router>
      </MotionConfig>
    </QueryClientProvider>
  </StrictMode>,
);
