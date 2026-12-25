import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => localStorage.setItem("clipforge.appearance", JSON.stringify({ state: { theme: "apple", mode: "dark", fx: "full" }, version: 0 })));
  await page.reload();
});

test("Theme-Switch Apple ↔ Xiaomi, Modus und Effektstufe", async ({ page }) => {
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", "apple");
  const radiusApple = await page.locator(".sidebar").evaluate((el) => getComputedStyle(el).borderRadius);

  await page.getByTestId("theme-switcher").click();
  await page.getByTestId("theme-xiaomi").click();
  await expect(html).toHaveAttribute("data-theme", "xiaomi");
  const blur = await page.locator(".sidebar").evaluate((el) => getComputedStyle(el).backdropFilter);
  expect(blur).toContain("blur(52px)");
  // Radius wird animiert – auf Endwert warten
  await expect.poll(() => page.locator(".sidebar").evaluate((el) => getComputedStyle(el).borderRadius)).not.toBe(radiusApple);

  await page.getByRole("button", { name: "Hell" }).click();
  await expect(html).toHaveAttribute("data-mode", "light");
  await page.getByRole("button", { name: "Aus" }).click();
  await expect(html).toHaveAttribute("data-fx", "off");
  expect(await page.locator(".sidebar").evaluate((el) => getComputedStyle(el).backdropFilter)).toBe("none");

  await page.getByTestId("theme-apple").click();
  await expect(html).toHaveAttribute("data-theme", "apple");
  // Persistenz über Reload
  await page.reload();
  await expect(html).toHaveAttribute("data-mode", "light");
  await expect(html).toHaveAttribute("data-fx", "off");
});

test("Ungültiger Link zeigt klare Fehlermeldung", async ({ page }) => {
  await page.getByTestId("url-input").fill("https://vimeo.com/12345");
  await page.getByRole("button", { name: /Clips erstellen/ }).click();
  await expect(page.getByRole("alert")).toContainText("wird nicht unterstützt");
});

test("Editor: Clip wählen, exportieren, in der Bibliothek ansehen", async ({ page }) => {
  await page.goto("/projects");
  await page.getByTestId("project-card").first().click();
  await expect(page.getByTestId("timeline")).toBeVisible();
  await page.getByTestId("clip-item").first().click();
  await page.getByRole("button", { name: /Export/ }).first().click();
  await page.getByRole("button", { name: "Blur" }).click();
  await page.getByRole("button", { name: "Schnell" }).click();
  // Untertitel-Galerie: Preset wählen, echte Vorschau lädt, Anpassen öffnet Schrift/Farben
  await page.getByTestId("cap-beast").click();
  await expect(page.getByTestId("cap-preview")).toHaveJSProperty("complete", true);
  await expect.poll(() => page.getByTestId("cap-preview").evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  await page.getByTestId("cap-customize").click();
  await page.getByTestId("cap-font").selectOption("bangers");
  await expect(page.locator(".cap-preview-label")).toContainText("angepasst");
  await page.getByRole("option", { name: /Keine/ }).click();
  await page.getByTestId("export").click();
  await expect(page.getByTestId("jobs-dock")).toBeVisible();
  await expect(page.locator(".toast").filter({ hasText: "Export fertig" })).toBeVisible({ timeout: 200_000 });
  await page.getByRole("link", { name: "Bibliothek" }).click();
  await page.getByTestId("export-card").first().click();
  await expect(page.locator(".dialog video")).toBeVisible();
  await expect(page.getByRole("link", { name: /Herunterladen/ })).toBeVisible();
});

test("Viralität: Clips sortiert, Upload-Texte, Bibliothek und Auto-Watch", async ({ page }) => {
  await page.goto("/projects");
  await page.getByTestId("project-card").first().click();
  await expect(page.getByTestId("clip-item").first()).toBeVisible();
  const badges = page.getByTestId("clip-item").getByTestId("virality");
  const nums = (await badges.evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-score")))));
  expect(nums.length).toBeGreaterThan(0);
  expect([...nums].sort((a, b) => b - a)).toEqual(nums);
  await page.getByTestId("clip-item").first().click();
  await page.getByRole("button", { name: /Upload/ }).first().click();
  await expect(page.getByTestId("post-title")).not.toHaveValue("");
  await expect(page.locator(".viral-ring")).toBeVisible();

  await page.getByRole("link", { name: "Bibliothek" }).click();
  await expect(page.getByTestId("feedback-bar")).toBeVisible();
  await expect(page.getByTestId("export-card").first().getByTestId("virality")).toBeVisible();

  await page.getByRole("link", { name: "Live" }).click();
  await page.getByRole("button", { name: "Ganze Streams" }).click();
  await page.getByTestId("watch-channel").fill("ungültig kanal");
  await page.getByRole("button", { name: "Beobachten" }).click();
  await expect(page.getByText(/kein gültiger Twitch-Kanal/)).toBeVisible();
  await page.getByTestId("watch-channel").fill(`twitch.tv/e2e_${Date.now() % 100000}`);
  await page.getByRole("button", { name: "Beobachten" }).click();
  await expect(page.getByTestId("watch-card").first()).toBeVisible();
});

test("Score-Begründung in Liste und Editor, Speicher-Karte", async ({ page }) => {
  await page.goto("/projects");
  await page.getByTestId("project-card").first().click();
  const first = page.getByTestId("clip-item").first();
  await expect(first.getByTestId("virality-why")).toBeVisible();
  await expect(first.getByTestId("virality-why")).toContainText("+");
  const score = Number(await first.getByTestId("virality").getAttribute("data-score"));
  await first.getByTestId("virality-why").click();
  const explain = page.getByTestId("virality-explain");
  await expect(explain).toBeVisible();
  await expect(explain).toContainText("Warum dieser Score?");
  expect(await explain.getByTestId("virality-factor").count()).toBeGreaterThanOrEqual(5);
  // Punkte aller Faktoren ergeben den Score
  const pts = await explain.locator(".viral-factor:not(.missing) .pts").allInnerTexts();
  const sum = pts.reduce((s, t) => s + Number(t.replace("+", "")), 0);
  expect(Math.abs(sum - score)).toBeLessThanOrEqual(1.5);

  await page.goto("/settings");
  const card = page.getByTestId("storage-card");
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Vorschau" }).click();
  await expect(page.getByTestId("cleanup-preview")).toBeVisible();
});

test("TikTok-Auswertung: Zahlen pro Video, Sortierung, Verlauf und Verbinden", async ({ page }) => {
  const video = (id: string, views: number, extra = {}) => ({
    id, account_id: "a", title: `Clip ${id}`, url: `https://www.tiktok.com/@kanal/video/${id}`, cover_url: "", duration: 20,
    posted_at: `2026-12-0${id}T12:00:00+00:00`, updated_at: "2026-12-10T12:00:00+00:00", listed: true, views, likes: 10, comments: 1, shares: 1, saves: null,
    views_24h: null, views_7d: 50, engagement: 1.2, vs_median: 1, clip: null, ...extra,
  });
  const videos = [video("2", 1000), video("1", 5000)];
  await page.route("**/api/tiktok/overview*", (r) => r.fulfill({ json: {
    accounts: [{ id: "a", source: "public", username: "kanal", display_name: "Kanal", avatar_url: "", error: "", synced_at: "2026-12-10T12:00:00+00:00" }],
    totals: { views: 6000, likes: 20, comments: 2, shares: 2, saves: null, views_24h: null, views_7d: 100, videos: 2, engagement: 0.4 },
    daily: [{ date: "2026-12-09", views: 40, covers_days: 1 }, { date: "2026-12-10", views: 60, covers_days: 1 }],
    videos, tracking_since: "2026-12-08T12:00:00+00:00", synced_at: "2026-12-10T12:00:00+00:00" } }));
  await page.route("**/api/tiktok/videos/1", (r) => r.fulfill({ json: { ...videos[1], history: [
    { at: "2026-12-08T12:00:00+00:00", views: 4000 }, { at: "2026-12-10T12:00:00+00:00", views: 5000 }] } }));
  await page.getByRole("link", { name: "TikTok" }).click();
  await expect(page.getByTestId("tiktok-stats")).toContainText("6.000");
  await expect(page.getByTestId("daily-chart")).toBeVisible();
  const rows = page.getByTestId("tiktok-row");
  await expect(rows.first()).toContainText("Clip 2");
  await page.getByRole("button", { name: "Aufrufe", exact: true }).click();
  await expect(rows.first()).toContainText("Clip 1");
  await rows.first().click();
  await expect(page.getByTestId("history-chart")).toBeVisible();
  await page.getByRole("button", { name: "Schließen" }).click();
  await page.getByRole("button", { name: "Konten" }).click();
  await page.getByTestId("tiktok-username").fill("a b");
  await page.locator(".dialog").getByRole("button", { name: "Verbinden", exact: true }).click();
  await expect(page.getByText(/kein gültiger TikTok-Nutzername/)).toBeVisible();
});

test("TikTok verbinden: Seite für das Dashboard", async ({ page }) => {
  await page.route("**/api/tiktok/login", (r) => r.fulfill({ json: { redirect_uri: "http://127.0.0.1:8765/api/tiktok/callback/", scopes: ["user.info.basic", "video.list"], upload_scope: "video.upload", configured: false } }));
  await page.goto("/tiktok/verbinden");
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await expect(page.getByText("user.info.basic, video.list, video.upload")).toBeVisible();
  const start = page.getByRole("button", { name: "Bei TikTok anmelden" });
  await expect(start).toBeDisabled();
  await page.getByLabel("Client Key").fill("k");
  await page.getByLabel("Client Secret").fill("s");
  await expect(start).toBeEnabled();
  await page.goto("/tiktok/verbinden?error=Abgebrochen");
  await expect(page.getByRole("alert")).toContainText("Abgebrochen");
  await page.goto("/tiktok/verbinden?connected=1");
  await expect(page.getByText("TikTok-Konto verbunden")).toBeVisible();
});

test("Neueste Clips: Kanal anlegen und TikTok-Entwürfe", async ({ page }) => {
  const draft = (id: string, status: string, extra = {}) => ({
    id, export_id: "x", project_id: "p", account_id: "a", account: "kanal", title: `Clip ${id}`, channel: "marli", text: "Titel #tag", status,
    clip_created_at: new Date().toISOString(), created_at: new Date().toISOString(), sent_at: null, attempts: 0, error: "", has_file: false, ...extra,
  });
  await page.route("**/api/tiktok/overview*", (r) => r.fulfill({ json: {
    accounts: [{ id: "a", source: "api", username: "kanal", display_name: "Kanal", avatar_url: "", error: "", synced_at: null, can_upload: true },
      { id: "b", source: "public", username: "nurlesen", display_name: "", avatar_url: "", error: "", synced_at: null, can_upload: false }],
    totals: {}, daily: [], videos: [], tracking_since: null, synced_at: null } }));
  await page.route("**/api/tiktok/drafts", (r) => r.fulfill({ json: [draft("1", "inbox"), draft("2", "error", { error: "Anmeldung abgelaufen." }), draft("3", "discarded")] }));
  let on = false;
  const phone = () => ({ enabled: on, topic: on ? "clipforge-abc" : "", server: "https://ntfy.sh", link: "", qr: "" });
  await page.route("**/api/tiktok/phone", (r) => { if (r.request().method() === "PUT") on = r.request().postDataJSON().enabled; return r.fulfill({ json: phone() }); });
  await page.goto("/live");
  await expect(page.getByLabel("Als Entwurf senden an").first().locator("option")).toHaveText(["Nicht senden, nur schneiden", "@kanal"]);
  const name = `e2e_${Date.now() % 100000}`;
  await page.getByTestId("watch-channel").fill(name);
  await page.getByRole("button", { name: "Beobachten" }).click();
  const card = page.getByTestId("watch-card").filter({ hasText: name });
  await expect(card).toContainText("Neueste Clips");
  await expect(card).toContainText("1 Clip pro Tag");
  await expect(page.getByTestId("tiktok-draft")).toHaveCount(2);
  await expect(page.getByTestId("tiktok-draft").first()).toContainText("Im TikTok-Postfach");
  await expect(page.getByTestId("tiktok-draft").nth(1).getByRole("button", { name: "Erneut" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Handy" })).toHaveCount(0);
  await page.getByRole("switch", { name: "Text aufs Handy schicken" }).click();
  await expect(page.getByTestId("phone-setup")).toContainText("clipforge-abc");
  await expect(page.getByRole("button", { name: "Handy" })).toHaveCount(2);
  await card.getByPlaceholder("@name (optional)").fill("@neuer.name");
  await card.getByPlaceholder("@name (optional)").blur();
  await expect(card.getByPlaceholder("@name (optional)")).toHaveValue("neuer.name");
  await card.getByRole("button", { name: "Kanal entfernen" }).click();
  await expect(card).toHaveCount(0);
});

test("Wartende Clips: Übersicht und Erstellen", async ({ page }) => {
  let rows = ["a", "b"].map((id) => ({ id, project_id: id, title: `Clip ${id}`, channel: "marli", duration: 21, clip_created_at: new Date().toISOString(),
    settings: { aspect: "9:16", captions: "beast" }, reasons: ["4 weitere Clips derselben Szene"], thumb_url: "", path: `/p/${id}?tab=export` }));
  const sent: unknown[] = [];
  await page.route("**/api/waiting", (r) => r.fulfill({ json: rows }));
  const removed = [{ ...rows[0], id: "z", title: "Weg" }];
  await page.route("**/api/waiting?removed=true", (r) => r.fulfill({ json: removed }));
  await page.route("**/api/waiting/export", (r) => {
    const ids = r.request().postDataJSON().clip_ids as string[] | null;
    sent.push(ids);
    const gone = rows.filter((x) => !ids || ids.includes(x.id));
    rows = rows.filter((x) => !gone.includes(x));
    return r.fulfill({ status: 202, json: gone });
  });
  await page.goto("/live");
  await expect(page.getByTestId("waiting-clip")).toHaveCount(2);
  await expect(page.getByTestId("waiting-clip").first()).toContainText("Untertitel Impact");
  await page.getByRole("button", { name: "Alle 2 erstellen" }).waitFor();
  await page.screenshot({ path: "/tmp/waiting.png" });
  await page.getByTestId("waiting-clip").first().getByRole("button", { name: "Erstellen", exact: true }).click();
  await expect(page.getByTestId("waiting-clip")).toHaveCount(1);
  await page.getByRole("button", { name: "Clip erstellen" }).click();
  await expect(page.getByTestId("waiting-clip")).toHaveCount(0);
  await page.getByRole("button", { name: "Aussortiert (1) anzeigen" }).click();
  await expect(page.getByRole("button", { name: "Zurückholen" })).toBeVisible();
  expect(sent).toEqual([["a"], null]);
});

test("Projekte: aussortierte ausblenden und zurückholen", async ({ page }) => {
  const project = (id: string, sorted_out_clip: string | null) => ({ id, url: "u", platform: "twitch", kind: "clip", source_id: "", title: `Projekt ${id}`,
    channel: "marli", duration: 20, thumbnail: "", width: 0, height: 0, fps: 30, status: "analyzed", error: null, meta: {}, has_proxy: false,
    has_transcript: true, has_analysis: true, created_at: new Date().toISOString(), clip_count: 1, sorted_out_clip });
  let out: string | null = "c2";
  await page.route("**/api/projects", (r) => r.fulfill({ json: [project("1", null), project("2", out)] }));
  await page.route("**/api/clips/c2", (r) => {
    expect(r.request().postDataJSON()).toEqual({ waiting: true });
    out = null;
    return r.fulfill({ json: {} });
  });
  await page.goto("/projects");
  const cards = page.getByTestId("project-card");
  await expect(cards).toHaveCount(1);
  await page.getByText("Aussortiert (1)").click();
  await expect(cards).toHaveText([/Projekt 2/]);  // Array: wartet, bis die andere Karte ausgeblendet ist
  await page.screenshot({ path: "/tmp/projects.png" });
  await page.getByRole("button", { name: "Zurückholen", exact: true }).click();
  await page.getByText("Alle", { exact: true }).click();
  await expect(cards).toHaveCount(2);
});

test("Lautstärke: im fertigen Video und beim Anhören", async ({ page }) => {
  await page.goto("/projects");
  await page.getByTestId("project-card").filter({ hasText: /\d Clips/ }).first().click();
  await page.getByTestId("clip-item").first().click();
  await page.getByRole("button", { name: /Export/ }).first().click();
  const volume = () => page.getByTestId("player").evaluate((v: HTMLVideoElement) => v.volume);
  const clip = page.getByRole("slider", { name: "Lautstärke im Video" });
  await clip.focus();
  await clip.press("Home");
  await expect(page.getByText("Stumm", { exact: true })).toBeVisible();
  for (let i = 0; i < 10; i++) await clip.press("ArrowRight");
  await expect(page.getByText("50 %", { exact: true })).toBeVisible();
  expect(await volume()).toBeCloseTo(0.5);
  const listen = page.getByRole("slider", { name: "Lautstärke beim Anhören" });
  await listen.focus();
  for (let i = 0; i < 10; i++) await listen.press("ArrowLeft");
  expect(await volume()).toBeCloseTo(0.25);
  await page.screenshot({ path: "/tmp/volume.png" });
  let sent: { volume?: number } = {};
  await page.route("**/api/clips/*/export", (r) => { sent = r.request().postDataJSON(); return r.abort(); });
  await page.getByTestId("export").click();
  await expect.poll(() => sent.volume).toBeCloseTo(0.5);
  await page.reload();
  await expect(listen).toHaveAttribute("aria-valuenow", "0.5"); // Anhören bleibt gemerkt
});

test("Lautstärke: überall derselbe Regler, wartende und fertige Clips", async ({ page }) => {
  let volume = 1;
  await page.route("**/api/waiting", (r) => r.fulfill({ json: [{ id: "a", project_id: "a", title: "Clip a", channel: "marli", duration: 21, clip_created_at: null,
    settings: { aspect: "9:16", captions: "beast", volume }, reasons: [], thumb_url: "", path: "/p/a?tab=export" }] }));
  await page.route("**/api/clips/a", (r) => { volume = r.request().postDataJSON().settings.volume; return r.fulfill({ json: {} }); });
  const ex = { id: "e", clip_id: "a", project_id: "a", project_title: "P", job_id: "", title: "Fertig", status: "done", path: "x", thumb_path: "x", srt_path: "", aspect: "9:16",
    virality: 0, virality_info: {}, published: [], width: 1080, height: 1920, duration: 20, size_bytes: 1000, settings: {} as Record<string, unknown>, error: null, created_at: new Date().toISOString() };
  await page.route("**/api/exports", (r) => r.fulfill({ json: [ex] }));
  await page.route("**/api/exports/e/volume", (r) => { ex.settings = r.request().postDataJSON(); return r.fulfill({ json: ex }); });

  await page.goto("/live");
  const row = page.getByRole("slider", { name: "Lautstärke von Clip a" });
  await row.focus();
  await row.press("ArrowRight");
  await row.press("ArrowRight");
  await expect(page.getByTestId("waiting-clip")).toContainText("110 %");
  await expect.poll(() => volume).toBeCloseTo(1.1);
  await page.screenshot({ path: "/tmp/live-volume.png" });

  const everywhere = page.getByRole("slider", { name: "Lautstärke in ClipForge" });
  await everywhere.focus();
  await everywhere.press("Home");
  for (let i = 0; i < 6; i++) await everywhere.press("ArrowRight");
  await page.getByRole("link", { name: "Bibliothek" }).click();
  await expect(everywhere).toHaveAttribute("aria-valuenow", "0.3");
  await page.getByTestId("export-card").first().click();
  const video = page.locator(".dialog video");
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => (v.muted ? 0 : v.volume))).toBeCloseTo(0.3);
  const finished = page.getByRole("slider", { name: "Lautstärke im fertigen Video" });
  await finished.focus();
  await finished.press("End");
  await page.getByRole("button", { name: "Übernehmen" }).click();
  await expect(page.locator(".toast").filter({ hasText: "Lautstärke geändert" })).toBeVisible();
  expect(ex.settings).toEqual({ volume: 2 });
  await expect(video).toHaveAttribute("src", /v=2$/);
  await page.screenshot({ path: "/tmp/lib-volume.png" });
  // Regler im Videofenster stellt die gemeinsame Lautstärke um
  await video.evaluate((v: HTMLVideoElement) => { v.volume = 0.8; });
  await page.keyboard.press("Escape");
  await expect(everywhere).toHaveAttribute("aria-valuenow", "0.8");
});

test("Nach einem Update lädt sich die Oberfläche neu, aber nicht im Editor", async ({ page }) => {
  let updated = true; // der Server liefert schon die neue Fassung, die Seite ist noch die alte
  let loads = 0;
  page.on("request", (r) => {
    if (!r.isNavigationRequest()) return;
    if (++loads > 1) updated = false;
  });
  await page.route(/:\d+\/$/, async (r) => {
    if (r.request().isNavigationRequest() || !updated) return r.continue();
    return r.fulfill({ contentType: "text/html", body: '<script type="module" src="/assets/index-neu.js"></script>' });
  });
  await page.goto("/p/x");
  await page.waitForTimeout(1500);
  expect(loads).toBe(1);
  await page.getByRole("link", { name: "Projekte" }).click();
  await expect.poll(() => loads).toBe(2);
  await page.waitForTimeout(1500);
  expect(loads).toBe(2);
});

test("Hochladen-Knopf: Konto wählen, Entwurf senden, Stand sehen", async ({ page }) => {
  const now = new Date().toISOString();
  const ex = (id: string, status = "done") => ({ id, clip_id: "c", project_id: "p", project_title: "Projekt", job_id: "", title: `Video ${id}`, status, path: "x", thumb_path: "", srt_path: "", aspect: "9:16",
    virality: 0, virality_info: {}, published: [], width: 1080, height: 1920, duration: 20, size_bytes: 1000, settings: {}, error: null, created_at: now });
  const account = (id: string, username: string, can_upload: boolean) => ({ id, source: can_upload ? "api" : "public", username, display_name: "", avatar_url: "", error: "", synced_at: null, can_upload });
  let accounts = [account("b", "erstes", false)];
  const drafts: Record<string, unknown>[] = [];
  const sent: unknown[] = [];
  await page.route("**/api/exports", (r) => r.fulfill({ json: [ex("eins"), ex("zwei"), ex("kaputt", "error")] }));
  await page.route("**/api/tiktok/overview*", (r) => r.fulfill({ json: { accounts, totals: {}, daily: [], videos: [], tracking_since: null, synced_at: null } }));
  await page.route("**/api/tiktok/drafts*", (r) => {
    if (r.request().method() === "GET") return r.fulfill({ json: drafts });
    const body = r.request().postDataJSON();
    sent.push(body);
    drafts.unshift({ ...body, id: "d", project_id: "p", account: "zweites", title: "Video eins", channel: "marli", text: "Titel #tag", status: "inbox", clip_created_at: now, created_at: now, sent_at: now, attempts: 0, error: "", has_file: true });
    return r.fulfill({ status: 204 });
  });
  await page.goto("/library");
  await expect(page.getByTestId("upload-card")).toHaveCount(2); // nur fertige Videos
  const card = page.getByTestId("export-card").filter({ hasText: "Video eins" });
  await card.getByTestId("upload-card").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveCount(1); // öffnet nicht zusätzlich die Detailansicht
  await expect(dialog.getByRole("button", { name: "Bei TikTok anmelden" })).toBeVisible();
  await page.screenshot({ path: "/tmp/upload-connect.png" });

  accounts = [account("b", "erstes", false), account("a", "zweites", true)]; // Anmeldung in einem anderen Tab
  await expect(dialog.getByTestId("upload-account")).toHaveCount(1, { timeout: 8000 });
  await expect(dialog.getByTestId("upload-account")).toContainText("@zweites");
  expect(sent).toEqual([]);
  await page.screenshot({ path: "/tmp/upload-ready.png" });
  await dialog.getByRole("button", { name: "Hochladen" }).click();
  await expect(dialog.getByTestId("upload-account")).toContainText("Im TikTok-Postfach");
  await expect(dialog.getByRole("button", { name: "Hochladen", exact: true })).toHaveCount(0);
  expect(sent).toEqual([{ export_id: "eins", account_id: "a" }]);
  await page.screenshot({ path: "/tmp/upload-done.png" });
  await page.keyboard.press("Escape");
  await expect(card.getByTestId("upload-card")).toHaveText("Im TikTok-Postfach");
  await page.screenshot({ path: "/tmp/upload-cards.png" });

  await page.getByTestId("export-card").filter({ hasText: "Video zwei" }).click();
  await dialog.getByRole("button", { name: "Hochladen" }).click();
  await expect(page.getByTestId("upload-account")).toBeVisible();
});
