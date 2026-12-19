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

const DEMO = import.meta.env.VITE_DEMO === "1";
if (DEMO) installDemo();
const Router = DEMO ? MemoryRouter : BrowserRouter;

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: false } } });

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
