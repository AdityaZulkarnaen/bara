import { readFile, writeFile } from "node:fs/promises";
import { topology } from "topojson-server";
import { feature } from "topojson-client";
import { createInterface } from "node:readline";
import assert from "node:assert/strict";

const features = [];
for await (const line of createInterface({ input: process.stdin })) {
  if (line.trim()) features.push(JSON.parse(line));
}
const snapshot = JSON.parse(await readFile("snapshot.json", "utf8"));
const topo = topology(
  { districts: { type: "FeatureCollection", features } },
  100000,
);
const decoded = feature(topo, topo.objects.districts).features;
const ids = new Set(decoded.map((f) => f.id));
assert.equal(ids.size, decoded.length);
assert.deepEqual(ids, new Set(snapshot.regions.map((r) => r.id)));
for (const f of decoded)
  assert.ok(["Polygon", "MultiPolygon"].includes(f.geometry.type));
await writeFile("public/districts.topo.json", JSON.stringify(topo) + "\n");
console.log(decoded.length, "districts verified");
