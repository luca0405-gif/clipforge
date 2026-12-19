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
