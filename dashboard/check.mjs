import { chromium } from "playwright";
import assert from "node:assert/strict";
const deployed = process.argv.includes("--production");
const origin = deployed ? "https://bara-dun.vercel.app" : "http://127.0.0.1:3100";
const browser = await chromium.launch({ channel: "chrome" });
try {
  for (const width of [1360, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = [];
    page.on("pageerror", (err) => errors.push(err.message));
    await page.goto(origin, { waitUntil: "networkidle" });
    assert.equal(await page.evaluate(() => document.body.scrollWidth), width);
    page.setDefaultTimeout(5000);
    const checkTotal = async () => {
      const csv = await page.locator(".download").getAttribute("href");
      const entries = decodeURIComponent(csv.slice(csv.indexOf(",") + 1))
        .split("\n")
        .slice(1);
      const total = entries.reduce(
        (n, line) => n + JSON.parse("[" + line + "]")[3],
        0,
      );
      assert.equal(
        await page.locator(".stats b").first().innerText(),
        total.toLocaleString("id-ID"),
      );
      assert.equal(
        await page.locator(".geo .marker").count(),
        entries.filter((line) => JSON.parse("[" + line + "]")[3] > 0).length,
      );
    };
    await page
      .locator(".geo [data-district]")
      .first()
      .waitFor({ state: "attached" });
    assert.ok((await page.locator(".atlas").boundingBox()).height < 700);
    if (!deployed) await page.screenshot({ path: "preview-" + width + ".png" });
    await checkTotal();
    const action = (name) => page.getByRole("button", { name, exact: true });
    assert.equal(await page.locator(".geo [data-district]").count(), 517);
    assert.equal(await page.locator(".list button").count(), 5);
    await action("Halaman wilayah berikutnya").click();
    assert.equal(
      await page.locator(".list button>small").first().innerText(),
      "06",
    );
    await page.getByLabel("Pilih halaman wilayah").selectOption("103");
    assert.equal(await page.locator(".list button").count(), 2);
    await page.getByLabel("Cari kabupaten atau kota").fill("Kutai Timur");
    assert.equal(await page.locator(".list button").count(), 1);
    await action("Hapus pencarian").click();
    assert.equal(
      await page.getByLabel("Pilih halaman wilayah").inputValue(),
      "0",
    );
    await action("Lapisan peta").click();
    const color = page.locator(".options input[type=color]").first();
    await color.fill("#41d986");
    await page.waitForFunction(
      () =>
        document.querySelector('[data-level="0"]')?.getAttribute("fill") ===
        "#41d986",
    );
    await page.reload({ waitUntil: "networkidle" });
    await action("Lapisan peta").click();
    assert.equal(await color.inputValue(), "#41d986");
    await action("Pulihkan warna").click();
    await action("Relief medan").click();
    assert.equal(await page.locator(".geo .leaflet-image-layer").count(), 0);
    await action("Relief medan").click();
    await page.keyboard.press("Escape");
    await action("Perbesar peta").click();
    await page.getByRole("dialog").waitFor();
    await action("Perbesar").click();
    await action("Atur ulang peta").click();
    await page.keyboard.press("Escape");
    assert.equal(await page.getByRole("dialog").count(), 0);
    // Use a real point inside a zero-count polygon, away from overlaid controls.
    const point = await page.locator(".geo").evaluate((node) => {
      const rect = node.getBoundingClientRect();
      for (let x = Math.ceil(rect.left) + 20; x < rect.right - 20; x += 3) {
        for (let y = Math.ceil(rect.top) + 60; y < rect.bottom - 60; y += 3) {
          if (
            document.elementFromPoint(x, y)?.getAttribute("data-level") === "0"
          )
            return { x, y };
        }
      }
    });
    assert.ok(point);
    await page.mouse.click(point.x, point.y);
    await page.waitForFunction(
      () => document.querySelector(".pager select")?.value !== "0",
    );
    assert.equal(
      await page.locator(".list [aria-pressed=true] strong").innerText(),
      await page.locator(".detail h2").innerText(),
    );
    const date = await page.getByLabel("Tanggal UTC").inputValue();
    await page.getByLabel("Hari sebelumnya").click();
    assert.notEqual(await page.getByLabel("Tanggal UTC").inputValue(), date);
    await checkTotal();
    await page.getByLabel("Provinsi").selectOption("Papua");
    await checkTotal();
    const mapWidth = () =>
      page.locator(".leaflet-image-layer").evaluate((n) => n.clientWidth);
    const original = await mapWidth();
    await page.locator(".list button").nth(1).click();
    assert.ok((await mapWidth()) > original);
    assert.equal(
      await page.locator(".detail h2").innerText(),
      await page.locator(".list button").nth(1).locator("strong").innerText(),
    );
    await page.getByText("Cuaca", { exact: true }).click();
    assert.equal(await page.locator("tbody tr").count(), 10);
    const firstVillage = await page.locator("tbody td").first().innerText();
    await action("Halaman desa berikutnya").click();
    assert.notEqual(
      await page.locator("tbody td").first().innerText(),
      firstVillage,
    );
    await action("Suhu").click();
    assert.equal(await page.getByLabel("Pilih halaman desa").inputValue(), "0");
    assert.equal(
      await page.locator("th").nth(3).getAttribute("aria-sort"),
      "descending",
    );
    await page.getByLabel("Cari desa").fill("zzzzzzzz");
    assert.equal(await page.locator("tbody tr").count(), 0);
    await page.getByText("Sumber data", { exact: true }).click();
    if (deployed) await page.getByText("Supabase", { exact: true }).waitFor();
    assert.equal(errors.length, 0, errors.join("\n"));
    assert.ok((await page.locator("body").boundingBox()).height < 2400);
    console.log(width, "OK");
  }
} finally {
  await browser.close();
}
