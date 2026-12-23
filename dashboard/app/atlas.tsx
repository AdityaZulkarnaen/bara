import { useEffect, useLayoutEffect, useRef, useState } from "react";
import L from "leaflet";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import {
  Layers,
  Maximize,
  Minimize,
  Minus,
  Plus,
  LocateFixed,
  Check,
} from "lucide-react";
import { defaultColors, level, ranges } from "./levels";
import type { Region } from "./dashboard";

type Props = {
  rows: Region[];
  province: string;
  current: Region;
  choose: (row: Region) => void;
  hovered: string;
  target: { id: string } | null;
  colors: string[];
  setColors: (palette: string[]) => void;
};
type Scene = {
  map: L.Map;
  districts: Map<string, L.Polygon>;
  terrain: L.ImageOverlay;
  labels: L.LayerGroup;
};
const storageKey = "bara:colors:v1";
const national = L.latLngBounds([
  [-11.4, 94],
  [6.6, 142],
]);
const labelPoints: [number, number, string][] = [
  [-2.8, 98.4, "SUMATERA"],
  [3.35, 111.1, "KALIMANTAN"],
  [-9.55, 109, "JAWA"],
  [-5.8, 121.7, "SULAWESI"],
  [-4.7, 136.6, "PAPUA"],
  [-6.45, 128.8, "MALUKU"],
];

function fit(scene: Scene, rows: Region[], province: string) {
  const bounds = province ? L.latLngBounds([]) : national;
  if (province)
    for (const r of rows) {
      const poly = scene.districts.get(r.id);
      if (poly) bounds.extend(poly.getBounds());
    }
  scene.map.fitBounds(bounds.isValid() ? bounds : national, {
    padding: [12, 18],
    maxZoom: 9,
    animate: false,
  });
}

function loadMap(
  container: HTMLDivElement,
  topology: Topology<{ districts: GeometryCollection }>,
  select: (id: string) => void,
  hover: (id: string) => void,
) {
  const districts = new Map<string, L.Polygon>();
  const features = feature(topology, topology.objects.districts);
  const map = L.map(container, {
    crs: L.CRS.EPSG4326,
    zoomControl: false,
    attributionControl: false,
    minZoom: 1.75,
    maxZoom: 11,
    zoomSnap: 0.05,
    zoomDelta: 0.75,
    maxBounds: [
      [-20, 85],
      [20, 152],
    ],
    maxBoundsViscosity: 1,
    zoomAnimation: false,
    tapHold: false,
  });
  map.fitBounds(national);
  const terrain = L.imageOverlay(
    "/relief.webp",
    [
      [-20, 85],
      [20, 152],
    ],
    { pane: "tilePane" },
  ).addTo(map);
  const labels = L.layerGroup(
    labelPoints.map(([lat, lon, text]) =>
      L.marker([lat, lon], {
        interactive: false,
        keyboard: false,
        icon: L.divIcon({
          className: "island",
          html: text,
          iconSize: [100, 14],
        }),
      }),
    ),
  ).addTo(map);
  L.geoJSON(features, {
    onEachFeature(f, layer) {
      const id = String(f.id);
      const polygon = layer as L.Polygon;
      polygon.options.smoothFactor = 0.45;
      districts.set(id, polygon);
      polygon
        .on("click", () => select(id))
        .on("mouseover", () => hover(id))
        .on("mouseout", () => hover(""));
    },
  }).addTo(map);
  return { map, districts, terrain, labels };
}

export function Atlas({
  rows,
  province,
  current,
  choose,
  hovered,
  target,
  colors,
  setColors,
}: Props) {
  const el = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const expandButton = useRef<HTMLButtonElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [attempt, retry] = useState(0);
  const [failed, fail] = useState(false);
  const [over, hover] = useState("");
  const [expanded, expand] = useState(false);
  const [menu, toggle] = useState(false);
  const [terrain, relief] = useState(true);
  const [borders, outline] = useState(true);
  const [dots, showDots] = useState(true);
  const handlers = useRef({ choose, rows });
  useLayoutEffect(() => {
    handlers.current = { choose, rows };
  }, [choose, rows]);

  useEffect(() => {
    try {
      const palette = JSON.parse(localStorage.getItem(storageKey) ?? "null");
      if (
        Array.isArray(palette) &&
        palette.length === 4 &&
        palette.every((c) => /^#[0-9a-f]{6}$/i.test(c))
      )
        setColors(palette);
    } catch {
      /* Browser storage can be disabled. */
    }
  }, [setColors]);
  function save(palette: string[]) {
    setColors(palette);
    try {
      localStorage.setItem(storageKey, JSON.stringify(palette));
    } catch {
      /* Keep session colors. */
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    let instance: Scene | undefined;
    const node = el.current!;
    fetch("/districts.topo.json", { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw Error("District boundaries");
        return res.json();
      })
      .then((topo) => {
        if (controller.signal.aborted) return;
        instance = loadMap(
          node,
          topo,
          (id) => {
            const row = handlers.current.rows.find((r) => r.id === id);
            if (row) handlers.current.choose(row);
          },
          hover,
        );
        instance.map.on("click dragstart", () => {
          toggle(false);
          hover("");
        });
        setScene(instance);
      })
      .catch(() => {
        if (!controller.signal.aborted) fail(true);
      });
    return () => {
      controller.abort();
      instance?.map.remove();
    };
  }, [attempt]);

  useLayoutEffect(() => {
    if (!scene) return;
    const node = el.current!;
    function resize() {
      if (!scene) return;
      scene.map.invalidateSize({ animate: false, pan: false });
      const layer = target && scene.districts.get(target.id);
      if (layer)
        scene.map.fitBounds(layer.getBounds(), {
          padding: [44, 52],
          maxZoom: 9,
          animate: false,
        });
      else fit(scene, handlers.current.rows, province);
    }
    resize();
    const observer = new ResizeObserver(() => {
      const size = scene.map.getSize();
      if (size.x !== node.clientWidth || size.y !== node.clientHeight) resize();
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [scene, province, target, expanded]);
  useEffect(() => {
    if (!scene) return;
    const { map, terrain: base } = scene;
    if (terrain) base.addTo(map);
    else base.remove();
  }, [scene, terrain]);

  useEffect(() => {
    if (!scene) return;
    const { map, districts } = scene;
    const byId = new Map(rows.map((row) => [row.id, row]));
    const points = L.layerGroup().addTo(map);
    for (const [id, poly] of districts) {
      const row = byId.get(id);
      const path = poly.getElement();
      if (!row) {
        poly.setStyle({
          fillColor: "#0c1115",
          fillOpacity: 0.78,
          stroke: false,
        });
        if (path instanceof SVGElement) path.style.pointerEvents = "none";
        path?.removeAttribute("data-district");
        path?.removeAttribute("data-level");
        continue;
      }
      if (path instanceof SVGElement) path.style.pointerEvents = "";
      const color = colors[level(row.count)];
      poly.setStyle({
        className: "district",
        stroke: borders,
        weight: 0.55,
        color: "#acbec9",
        opacity: 0.35,
        fillColor: color,
        fillOpacity: row.count ? 0.79 : terrain ? 0.36 : 0.92,
      });
      path?.setAttribute("data-district", id);
      path?.setAttribute("data-level", String(level(row.count)));
      if (dots && row.count) {
        L.circleMarker([row.lat, row.lon], {
          className: "marker",
          radius:
            Math.min(9, 2 + Math.sqrt(row.count)) *
            (map.getSize().x < 500 ? 0.7 : 1),
          weight: 1,
          color: "#fff0ce",
          fillColor: color,
          fillOpacity: 1,
          interactive: false,
        }).addTo(points);
      }
    }
    return () => {
      points.remove();
    };
  }, [scene, rows, colors, borders, dots, terrain]);
  const focus = rows.find((r) => r.id === (over || hovered)) ?? current;
  useEffect(() => {
    if (!scene) return;
    const { map, districts } = scene;
    const poly = districts.get(focus.id);
    if (!poly) return;
    const highlight = L.polygon(poly.getLatLngs(), {
      color: "#fff",
      weight: 1.6,
      fill: false,
      interactive: false,
    }).addTo(map);
    const content = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = focus.name;
    const count = document.createElement("b");
    count.textContent = String(focus.count);
    content.append(name, count);
    const tip = L.tooltip({
      permanent: true,
      direction: "top",
      className: "districtTip",
      opacity: 1,
      offset: [0, -9],
    })
      .setContent(content)
      .setLatLng([focus.lat, focus.lon])
      .addTo(map);
    const positionLabels = () => {
      const tipBox = tip.getElement()?.getBoundingClientRect();
      scene.labels.eachLayer((layer) => {
        const label = (layer as L.Marker).getElement();
        if (!label || !tipBox) return;
        const bounds = label.getBoundingClientRect();
        label.style.visibility =
          bounds.left < tipBox.right &&
          bounds.right > tipBox.left &&
          bounds.top < tipBox.bottom &&
          bounds.bottom > tipBox.top
            ? "hidden"
            : "visible";
      });
    };
    positionLabels();
    map.on("moveend", positionLabels);
    return () => {
      map.off("moveend", positionLabels);
      tip.remove();
      highlight.remove();
    };
  }, [scene, focus]);

  function collapse() {
    expand(false);
    expandButton.current?.focus({ preventScroll: true });
  }
  useEffect(() => {
    if (!expanded && !menu) return;
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") {
        if (menu) toggle(false);
        else collapse();
      }
      if (expanded && e.key === "Tab") {
        const actions = panel.current?.querySelectorAll<HTMLElement>(
          "[tabindex='0'],button:enabled,input",
        );
        if (!actions?.length) return;
        const first = actions[0],
          last = actions[actions.length - 1];
        if (document.activeElement === (e.shiftKey ? first : last)) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        }
      }
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [menu, expanded]);

  return (
    <div
      ref={panel}
      className={"atlas" + (expanded ? " expanded" : "")}
      role={expanded ? "dialog" : "region"}
      aria-modal={expanded || undefined}
      aria-label="Peta titik panas per kabupaten dan kota"
    >
      <div ref={el} className="geo" aria-label="Peta interaktif Indonesia" />
      {!scene ? (
        <div className="mapLoading">
          {failed ? (
            <button
              onClick={() => {
                fail(false);
                retry(attempt + 1);
              }}
            >
              Peta gagal dimuat. Coba lagi
            </button>
          ) : (
            "Memuat peta…"
          )}
        </div>
      ) : (
        <>
          <div className="layers">
            <button
              className="tool"
              aria-label="Lapisan peta"
              aria-expanded={menu}
              onClick={() => toggle(!menu)}
            >
              <Layers size={17} />
              <span>Lapisan</span>
            </button>
            {menu && (
              <div className="options">
                <button aria-pressed={terrain} onClick={() => relief(!terrain)}>
                  Relief medan {terrain && <Check size={15} />}
                </button>
                <button
                  aria-pressed={borders}
                  onClick={() => outline(!borders)}
                >
                  Batas wilayah {borders && <Check size={15} />}
                </button>
                <button aria-pressed={dots} onClick={() => showDots(!dots)}>
                  Penanda {dots && <Check size={15} />}
                </button>
                <fieldset>
                  <legend>Warna per tingkat</legend>
                  {ranges.map((range, i) => (
                    <label key={range}>
                      {range} deteksi
                      <input
                        type="color"
                        value={colors[i]}
                        onChange={(e) =>
                          save(
                            colors.map((c, j) =>
                              i === j ? e.target.value : c,
                            ),
                          )
                        }
                      />
                    </label>
                  ))}
                </fieldset>
                <button onClick={() => save(defaultColors)}>
                  Pulihkan warna
                </button>
              </div>
            )}
          </div>
          <button
            ref={expandButton}
            className="tool expand"
            aria-label={expanded ? "Tutup peta penuh" : "Perbesar peta"}
            onClick={() => {
              toggle(false);
              if (expanded) collapse();
              else expand(true);
            }}
          >
            {expanded ? <Minimize size={17} /> : <Maximize size={17} />}
          </button>
          <div className="zoom">
            <button aria-label="Perbesar" onClick={() => scene.map.zoomIn()}>
              <Plus size={18} />
            </button>
            <button aria-label="Perkecil" onClick={() => scene.map.zoomOut()}>
              <Minus size={18} />
            </button>
            <button
              aria-label="Atur ulang peta"
              onClick={() => fit(scene, rows, province)}
            >
              <LocateFixed size={17} />
            </button>
          </div>
          <div className="legend" aria-label="Jumlah deteksi per wilayah">
            <span>Deteksi per wilayah</span>
            {ranges.map((n, i) => (
              <span key={n}>
                <i style={{ background: colors[i] }} />
                {n}
              </span>
            ))}
          </div>
          {!rows.some((r) => r.count > 0) && (
            <div className="no-points">Tidak ada deteksi di wilayah ini</div>
          )}
        </>
      )}
    </div>
  );
}
