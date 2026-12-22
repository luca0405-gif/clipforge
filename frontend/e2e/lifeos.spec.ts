import { expect, test, type Page } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { extname, join } from "node:path";

/** Neue Dashboard-Oberfläche (lifeos-dashboard/web). ClipForge und backend.py sind hier nachgestellt. */
const WEB = join(process.cwd(), "..", "lifeos-dashboard", "web");
const TYP: Record<string, string> = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml" };
let server: Server;
let base = "";

test.beforeAll(async () => {
  server = createServer((req, res) => {
    const pfad = new URL(req.url!, "http://x").pathname;
    const datei = join(WEB, pfad === "/" ? "index.html" : pfad);
    if (!existsSync(datei)) { res.writeHead(404).end(); return; }
    res.setHeader("Content-Type", TYP[extname(datei)] ?? "text/plain");
    res.end(readFileSync(datei));
  });
  await new Promise<void>((ok) => server.listen(0, "127.0.0.1", ok));
  base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
});
test.afterAll(() => new Promise((ok) => server.close(ok)));

async function api(page: Page, antworten: Record<string, unknown>) {
  await page.route(/\/api\//, (r) => {
    const pfad = new URL(r.request().url()).pathname;
    const treffer = Object.keys(antworten).find((k) => pfad.endsWith(k));
    return treffer ? r.fulfill({ json: antworten[treffer], headers: { "Access-Control-Allow-Origin": "*" } }) : r.abort();
  });
}

test("Dashboard zeigt ohne Verbindung ehrliche Hinweise statt Zahlen", async ({ page }) => {
  await api(page, { "/auftraege": { verbunden: false, auftraege: [] }, "/einnahmen": { verbunden: false }, "/agenten": { cloud: { gemeldet: null, fehler: "Es wurde noch kein Stand gemeldet" }, pc: { fehler: "" }, agenten: [] } });
  await page.goto(`${base}/`);
  await expect(page.getByRole("link", { name: /Verdient/ })).toContainText("Noch nicht verbunden");
  await expect(page.getByRole("link", { name: /TikTok, 7 Tage/ })).toContainText("ClipForge läuft nicht");
  await expect(page.getByText("Beispieldaten")).toHaveCount(0);
  await page.getByRole("link", { name: "Einnahmen" }).click();
  await expect(page.getByText("Einnahmen sind noch nicht verbunden")).toBeVisible();
  await page.getByRole("link", { name: "Agenten", exact: true }).click();
  await expect(page.getByText("Es wurde noch kein Stand gemeldet")).toBeVisible();
  await page.getByRole("link", { name: "Aufträge", exact: true }).click();
  await expect(page.locator("iframe[title=Aufträge]")).toHaveAttribute("src", "/claude/"); // bisherige Liste bleibt erreichbar
});

test("Dashboard führt fremden Text nicht als HTML aus", async ({ page }) => {
  const boese = '<img src=x onerror="window.gehackt=1">"\'';
  const video = { id: "v/1", account_id: "a", title: boese, url: "javascript:window.gehackt=1", cover_url: "javascript:1", posted_at: new Date().toISOString(), views: 5, views_7d: 5, likes: 1 };
  await api(page, {
    "/auftraege": { verbunden: true, auftraege: [{ id: boese, titel: boese, text: boese, stand: "freigeben", schritte: [boese] }] }, "/einnahmen": { verbunden: false },
    "/agenten": { cloud: { gemeldet: new Date().toISOString(), fehler: "" }, pc: { fehler: boese }, agenten: [{ id: "1", name: boese, stand: "wartet", text: boese, seit: null, ort: "pc", link: "javascript:window.gehackt=1" }] },
    "/overview": { accounts: [{ id: "a", username: boese, error: boese }], totals: {}, daily: [], videos: [video], tracking_since: null }, "/videos/v%2F1": { ...video, history: [] },
  });
  for (const seite of ["start", "tiktok", "tiktok/v%2F1", "auftraege", "agenten"]) {
    await page.goto(`${base}/#/${seite}`);
    await expect(page.getByText(boese).first()).toBeVisible();
  }
  expect(await page.evaluate(() => [(window as unknown as { gehackt?: number }).gehackt ?? 0, document.querySelectorAll('[href^="javascript"],img[src="x"]').length])).toEqual([0, 0]);
});

test("Dashboard: Auftrag freigeben, Konto wechseln, Handy ohne Überlauf", async ({ page }) => {
  await page.goto(`${base}/?demo#/auftraege`);
  await page.getByRole("button", { name: /Eigenen Untertitel-Stil/ }).click();
  await page.getByRole("button", { name: "Freigeben" }).click();
  await expect(page.getByRole("button", { name: "In Arbeit 2" })).toBeVisible();
  await page.getByRole("link", { name: "TikTok", exact: true }).click();
  await page.getByRole("button", { name: "Neues Konto" }).click();
  await expect(page.getByText("Noch keine Videos")).toBeVisible();
  await page.setViewportSize({ width: 360, height: 780 });
  for (const seite of ["start", "tiktok", "tiktok/v0", "einnahmen", "auftraege", "agenten"]) {
    await page.goto(`${base}/?demo#/${seite}`);
    await expect(page.locator("#seite .karte").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), seite).toBeLessThanOrEqual(0);
  }
});
