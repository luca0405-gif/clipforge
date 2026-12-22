import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { createServer, type Server } from "node:http";

/** Stellt das LifeOS-Dashboard nach: eigene Seite auf Port 8000, ClipForge per <clip-forge> eingebettet. */
const APP = process.env.CLIPFORGE_URL ?? "http://127.0.0.1:8765";
const panel = readFileSync("public/clipforge-panel.js");
let server: Server;
let starts = 0;

const html = (attrs: string) => `<!doctype html><meta charset="utf-8"><body style="margin:0;height:100vh;background:#101218;color:#fff;font-family:sans-serif">
  <script>window.events = []; for (const n of ["status", "route"]) addEventListener("clipforge-" + n, (e) => events.push([n, e.detail]));</script>
  <script src="/panel.js"></script><clip-forge ${attrs}></clip-forge>`;

test.beforeAll(async () => {
  server = createServer((req, res) => {
    const url = new URL(req.url!, "http://x");
    if (url.pathname === "/start") { starts++; res.end("{}"); return; }
    res.setHeader("Content-Type", url.pathname === "/panel.js" ? "text/javascript" : "text/html");
    res.end(url.pathname === "/panel.js" ? panel : html(url.searchParams.get("attrs") ?? ""));
  });
  await new Promise<void>((ok, fail) => server.once("error", fail).listen(8000, "127.0.0.1", ok));
});
test.afterAll(() => new Promise((ok) => server.close(ok)));

const open = (page: Page, attrs: string, host = "127.0.0.1") => page.goto(`http://${host}:8000/?attrs=${encodeURIComponent(attrs)}`);

test("Dashboard: ClipForge eingebettet, Navigation, Hell/Dunkel und Status", async ({ page }) => {
  await open(page, `src="${APP}" path="/library" mode="light"`);
  const app = page.frameLocator("clip-forge iframe");
  await expect(app.locator("html")).toHaveAttribute("data-embed", "");
  await expect(app.locator("html")).toHaveAttribute("data-mode", "light");
  await expect(app.getByRole("link", { name: "Bibliothek" })).toHaveClass(/active/);
  await expect(app.locator(".topbar")).toBeHidden();
  for (const name of ["Neuer Clip", "Projekte", "Bibliothek", "TikTok", "Live", "Einstellungen"]) {
    await app.getByRole("link", { name, exact: true }).click();
    await expect(app.getByRole("link", { name, exact: true })).toHaveClass(/active/);
  }
  await page.locator("clip-forge").evaluate((el) => { el.setAttribute("mode", "dark"); (el as HTMLElement & { navigate(p: string): void }).navigate("/tiktok"); });
  await expect(app.locator("html")).toHaveAttribute("data-mode", "dark");
  await expect(app.getByRole("link", { name: "TikTok" })).toHaveClass(/active/);
  const events = await page.evaluate(() => (window as unknown as { events: [string, Record<string, unknown>][] }).events);
  expect(events).toContainEqual(["status", { online: true, running: 0 }]);
  expect(events.at(-1)).toEqual(["route", { path: "/tiktok" }]);
});

test("Dashboard: Punkte, die das Dashboard selbst hat, fehlen in der ClipForge-Navigation", async ({ page }) => {
  await open(page, `src="${APP}" hide="/tiktok"`);
  const app = page.frameLocator("clip-forge iframe");
  await expect(app.getByRole("link", { name: "Bibliothek" })).toBeVisible();
  await expect(app.getByRole("link", { name: "TikTok" })).toHaveCount(0);
  await page.evaluate(() => document.querySelector("clip-forge")!.removeAttribute("hide"));
  await expect(app.getByRole("link", { name: "TikTok" })).toBeVisible();
});

test("Dashboard: Rückfragen vor dem Löschen erscheinen auch eingebettet", async ({ page }) => {
  await open(page, `src="${APP}"`);
  await expect(page.frameLocator("clip-forge iframe").locator("html")).toHaveAttribute("data-embed", "");
  let asked = "";
  page.on("dialog", (d) => { asked = d.message(); void d.accept(); });
  expect(await page.frames()[1].evaluate(() => window.confirm("Löschen?"))).toBe(true);
  expect(asked).toBe("Löschen?");
});

test("Dashboard: ClipForge aus → Hinweis und Startknopf, danach von selbst da", async ({ page }) => {
  let up = false;
  await page.route(`${APP}/api/ping`, (r) => (up ? r.continue() : r.abort()));
  await open(page, `src="${APP}" start-url="/start"`);
  await expect(page.getByText("ClipForge läuft nicht")).toBeVisible();
  await page.getByRole("button", { name: "ClipForge starten" }).click();
  await expect(page.getByText("ClipForge startet …")).toBeVisible();
  expect(starts).toBe(1);
  up = true;
  await expect(page.frameLocator("clip-forge iframe").getByTestId("url-input")).toBeVisible();
});

test("Fremde Seiten dürfen ClipForge nicht einbetten", async ({ page }) => {
  // Gleicher Rechner, anderer Port: nicht in dashboard_origins, also blockiert der Browser den Frame
  const foreign = createServer((_, res) => { res.setHeader("Content-Type", "text/html"); res.end(`<iframe src="${APP}/"></iframe>`); });
  await new Promise<void>((ok) => foreign.listen(8001, "127.0.0.1", ok));
  try {
    await page.goto("http://127.0.0.1:8001/");
    await expect.poll(() => page.frames()[1]?.url()).toBe("chrome-error://chromewebdata/");
  } finally {
    foreign.close();
  }
});
