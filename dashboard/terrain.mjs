// Build the local relief texture once. No map tile requests in the browser.
// Sources and credits in README.md. Run with Node 22+ from dashboard/.
import sharp from "sharp";
import { mkdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

const cache = join(tmpdir(), "bara-z6");
await mkdir(cache, { recursive: true });
const side = 256,
  cols = 12,
  rows = 8,
  width = cols * side,
  height = rows * side;
const tiles = [];
const download = promisify(execFile);
let next = 0;
async function fetchTiles() {
  while (next < cols * rows) {
    const i = next++,
      x = 47 + (i % cols),
      y = 28 + Math.floor(i / cols);
    const input = join(cache, x + "-" + y + ".png");
    try {
      await sharp(input).metadata();
    } catch {
      await download("curl", [
        "--retry",
        "3",
        "-fsSL",
        "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/6/" +
          x +
          "/" +
          y +
          ".png",
        "-o",
        input,
      ]);
    }
    tiles.push({ input, left: (x - 47) * side, top: (y - 28) * side });
  }
}
await Promise.all(Array.from({ length: 6 }, fetchTiles));
const pixels = await sharp({
  create: { width, height, channels: 3, background: "black" },
})
  .composite(tiles)
  .raw()
  .toBuffer();
const elevation = new Float32Array(width * height);
for (let i = 0; i < elevation.length; i++)
  elevation[i] =
    pixels[4 * i] * 256 + pixels[4 * i + 1] + pixels[4 * i + 2] / 256 - 32768;
const paths = JSON.parse(await readFile("provinces.json", "utf8"));
const mask = await sharp(
  Buffer.from(
    '<svg xmlns="http://www.w3.org/2000/svg" width="2680" height="1600" viewBox="-180 -260 1340 800">' +
      paths
        .map((p) => '<path d="' + p.path + '" fill-rule="evenodd"/>')
        .join("") +
      "</svg>",
  ),
)
  .ensureAlpha()
  .extractChannel("alpha")
  .raw()
  .toBuffer();
const out = Buffer.alloc(2680 * 1600 * 3);
for (let y = 0; y < 1600; y++) {
  const lat = 20 - y / 40;
  const v = Math.round(
    1024 - (8192 / Math.PI) * Math.asinh(Math.tan((lat * Math.PI) / 180)),
  );
  for (let x = 0; x < 2680; x++) {
    const lon = 85 + x / 40;
    const u = Math.round((lon / 360 + 0.5) * 16384) - 47 * side;
    const p = v * width + u,
      h = elevation[p],
      j = y * 2680 + x;
    const slope =
      elevation[p - 1] +
      elevation[p - width] -
      elevation[p + 1] -
      elevation[p + width];
    const light = Math.tanh(slope / 495);
    let c;
    if (mask[j] > 100 || h > 0) {
      const f = mask[j] > 100 ? 1 : 0.34;
      const z = Math.min(1, Math.max(0, h) / 2100);
      const s = (38 + 23 * z + light * 39) * f;
      c = [12 + s * 0.88, 17 + s * 1.08, 21 + s * 1.09];
    } else {
      const s = Math.max(-4, h / 1150) + light * 2;
      c = [15 + s, 21 + s, 26 + s];
    }
    for (let ch = 0; ch < 3; ch++) out[j * 3 + ch] = Math.round(c[ch]);
  }
}
await mkdir("public", { recursive: true });
await sharp(out, { raw: { width: 2680, height: 1600, channels: 3 } })
  .webp({ quality: 93 })
  .toFile("public/relief.webp");
