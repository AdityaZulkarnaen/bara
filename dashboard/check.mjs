import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome" });
try {
  for (const width of [1360, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = [];
    page.on("pageerror", (err) => errors.push(err.message));
    await page.goto("http://127.0.0.1:3100", { waitUntil: "networkidle" });
    assert.equal(await page.evaluate(() => document.body.scrollWidth), width);
    await page.screenshot({ path: "preview-" + width + ".png" });
    assert.equal(await page.locator(".stats b").first().innerText(), "91");
    await page.getByLabel("Hari sebelumnya").click();
    await page
      .locator(".stats")
      .getByText("252", { exact: true })
      .waitFor({ timeout: 3000 });
    await page.getByLabel("Provinsi").selectOption("Papua");
    await page.locator(".list button").nth(1).click();
    await page.getByText("Cuaca", { exact: true }).click();
    assert.equal(await page.locator("tbody tr").count(), 50);
    await page.getByText("Sumber data", { exact: true }).click();
    assert.equal(errors.length, 0, errors.join("\n"));
    assert.ok((await page.locator("body").boundingBox()).height < 2400);
    console.log(width, "OK");
  }
} finally {
  await browser.close();
}
