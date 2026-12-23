"use client";
import { useState, useMemo } from "react";
import dynamic from "next/dynamic";
import {
  ArrowUpRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Download,
  MapPin,
  Search,
  X,
  Flame,
  Crosshair,
  LandPlot,
  Zap,
  CloudSun,
  Database,
  Map,
  ArrowDownUp,
  Info,
  Satellite,
} from "lucide-react";
import { Pager, usePages } from "./pagination";
import { defaultColors, level } from "./levels";

const Atlas = dynamic(() => import("./atlas").then((m) => m.Atlas), {
  ssr: false,
  loading: () => <div className="atlas mapLoading">Memuat peta…</div>,
});
export type Region = Snapshot["regions"][number] & {
  count: number;
  high: number;
  power: number;
};
import type sample from "../snapshot.json";

export type Snapshot = Omit<typeof sample, "days" | "weather"> & {
  days: Record<string, Record<string, number[]>>;
  weather: typeof sample.weather | null;
};
const dateLabel = (s: string) =>
  new Date(s).toLocaleDateString("id-ID", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
const stamp = (s: string) =>
  new Date(s).toLocaleString("id-ID", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jakarta",
  }) + " WIB";
const number = (n: number) =>
  n.toLocaleString("id-ID", { maximumFractionDigits: 1 });
const names: Record<string, string> = {
  West: "Barat",
  East: "Timur",
  Central: "Tengah",
  North: "Utara",
  South: "Selatan",
  Southeast: "Tenggara",
};
const local = (s: string) =>
  s
    .replace(
      /^(West|East|Central|North|South|Southeast) (.+)$/,
      (_, dir, n) => n + " " + names[dir],
    )
    .replace("Java", "Jawa")
    .replace("Sumatra", "Sumatera")
    .replace("Riau Islands", "Kepulauan Riau")
    .replace("Bangka-Belitung Islands", "Kepulauan Bangka Belitung")
    .replace("Special Region of Yogyakarta", "DI Yogyakarta")
    .replace("Jakarta Special Capital Region", "DKI Jakarta");
export default function Dashboard({
  data,
  mode,
}: {
  data: Snapshot;
  mode: string;
}) {
  const dates = Object.keys(data.days).sort();
  const [day, setDay] = useState(dates.at(-1)!);
  const [query, search] = useState("");
  const [selected, pick] = useState("");
  const [province, filter] = useState("");
  const [tab, setTab] = useState("Titik panas");
  const [colors, setColors] = useState(defaultColors);
  const [target, requestZoom] = useState<{ id: string } | null>(null);
  const rows = useMemo(
    () =>
      data.regions
        .map((r) => {
          const [count, high, power] = data.days[day][r.id] ?? [0, 0, 0];
          return { ...r, count, high, power };
        })
        .filter((r) => !province || r.province === province)
        .sort((a, b) => b.count - a.count),
    [data, day, province],
  );
  const active = rows.filter((r) => r.count > 0);
  const visible = rows.filter((r) =>
    r.name.toLowerCase().includes(query.trim().toLowerCase()),
  );
  const current = rows.find((r) => r.id === selected) ?? rows[0];
  const trend = dates.map((d) => data.days[d][current.id]?.[0] ?? 0);
  const total = active.reduce((n, r) => n + r.count, 0);
  const csv = [
    [
      "tanggal_utc",
      "wilayah",
      "provinsi",
      "deteksi",
      "keyakinan_tinggi",
      "frp_mw",
    ],
    ...rows.map((r) => [
      day,
      r.name,
      local(r.province),
      r.count,
      r.high,
      r.power,
    ]),
  ]
    .map((line) => line.map((v) => JSON.stringify(v)).join(","))
    .join("\n");
  const index = dates.indexOf(day);
  const navigate = (value: string) => {
    setTab(value);
    highlight("");
    search("");
  };

  const [hovered, highlight] = useState("");
  const [weatherQuery, setWeatherQuery] = useState("");
  const [sort, setSort] = useState<"temp" | "humidity" | "wind" | null>(null);
  const [reverse, flip] = useState(false);
  const forecast = (data.weather ?? [])
    .filter((w) =>
      (w.village + " " + w.district)
        .toLowerCase()
        .includes(weatherQuery.trim().toLowerCase()),
    )
    .sort((a, b) => (sort ? (a[sort] - b[sort]) * (reverse ? 1 : -1) : 0));
  const ranks = usePages(visible, 5);
  const villages = usePages(forecast, 10);
  function changeDay(next: string) {
    setDay(next);
    highlight("");
    ranks.go(0);
  }
  const metrics = [
    { name: "Titik panas", icon: Flame, value: total },
    {
      name: "Keyakinan tinggi",
      icon: Crosshair,
      value: active.reduce((n, r) => n + r.high, 0),
    },
    { name: "Kabupaten/kota", icon: LandPlot, value: active.length },
    {
      name: "Daya radiasi",
      icon: Zap,
      value: active.reduce((n, r) => n + r.power, 0),
      unit: "MW",
    },
  ];
  function choose(r: Region) {
    pick(r.id);
    requestZoom(null);
    search("");
    highlight("");
    ranks.go(Math.floor(rows.findIndex((row) => row.id === r.id) / ranks.size));
  }
  const isMap = tab === "Titik panas";
  const source = tab === "Cuaca" ? "BMKG" : "NASA FIRMS";
  const lastUpdate = tab === "Cuaca" ? data.fresh.bmkg : data.fresh.firms;
  const arch = mode !== "Supabase";
  return (
    <>
      <header>
        <div className="wrap top">
          <button
            className="brand"
            onClick={() => {
              navigate("Titik panas");
              filter("");
              pick("");
              changeDay(dates.at(-1)!);
              requestZoom(null);
            }}
            aria-label="Bara, beranda"
          >
            <svg
              viewBox="0 0 36 40"
              width="34"
              height="38"
              aria-hidden="true"
              fill="currentColor"
            >
              <path d="M19 0C21 12 3 15 3 26C3 31 6 35 10 37C3 23 27 19 19 0Z" />
              <path d="M24 7C29 20 3 27 14 39C12 30 36 25 24 7Z" />
              <path d="M31 17C33 28 17 30 18 40C28 39 39 29 31 17Z" />
            </svg>
            Bara
          </button>
          <nav aria-label="Halaman utama">
            {["Titik panas", "Cuaca", "Sumber data"].map((v, i) => {
              const Icon = [Map, CloudSun, Database][i];
              return (
                <button
                  key={v}
                  aria-pressed={tab === v}
                  onClick={() => navigate(v)}
                >
                  <Icon size={16} />
                  {v}
                </button>
              );
            })}
          </nav>
          <div className="actions">
            <a
              href="https://github.com/AdityaZulkarnaen/bara"
              target="_blank"
              rel="noreferrer"
            >
              GitHub <ArrowUpRight size={15} />
            </a>
            {isMap && (
              <a
                className="download"
                download={"bara-" + day + ".csv"}
                href={"data:text/csv;charset=utf-8," + encodeURIComponent(csv)}
              >
                <Download size={16} />
                Unduh CSV
              </a>
            )}
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="heading">
          <div>
            <h1>
              {isMap
                ? "Pantauan titik panas"
                : tab === "Cuaca"
                  ? "Prakiraan cuaca"
                  : "Sumber data"}
            </h1>
            <p className="updated">
              <i className={arch ? "archive" : ""} />
              {arch ? mode + " · " : ""}
              {tab === "Sumber data"
                ? "Diekspor " + stamp(data.generated)
                : source + " · Diperbarui " + stamp(lastUpdate)}
            </p>
          </div>
          {isMap && (
            <div className="controls">
              <label className="field">
                <MapPin size={16} />
                <select
                  aria-label="Provinsi"
                  value={province}
                  onChange={(e) => {
                    filter(e.target.value);
                    pick("");
                    search("");
                    highlight("");
                    ranks.go(0);
                    requestZoom(null);
                  }}
                >
                  <option value="">Seluruh Indonesia</option>
                  {[...new Set(data.regions.map((r) => r.province))]
                    .sort((a, b) => local(a).localeCompare(local(b)))
                    .map((n) => (
                      <option key={n} value={n}>
                        {local(n)}
                      </option>
                    ))}
                </select>
                <ChevronDown size={15} />
              </label>
              <div className="date">
                <button
                  aria-label="Hari sebelumnya"
                  disabled={!index}
                  onClick={() => changeDay(dates[index - 1])}
                >
                  <ChevronLeft size={16} />
                </button>
                <label>
                  <CalendarDays size={16} />
                  <select
                    aria-label="Tanggal UTC"
                    value={day}
                    onChange={(e) => changeDay(e.target.value)}
                  >
                    {dates.map((d) => (
                      <option key={d} value={d}>
                        {dateLabel(d)} UTC
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  aria-label="Hari berikutnya"
                  disabled={index === dates.length - 1}
                  onClick={() => changeDay(dates[index + 1])}
                >
                  <ChevronRight size={16} />
                </button>
              </div>
            </div>
          )}
        </div>
        {isMap ? (
          <>
            <div className="board">
              <section className="mainMap">
                <Atlas
                  rows={rows}
                  province={province}
                  current={current}
                  choose={choose}
                  target={target}
                  colors={colors}
                  setColors={setColors}
                  hovered={hovered}
                />
                <div className="stats">
                  {metrics.map(({ name, value, icon: Icon, unit }) => (
                    <div key={name}>
                      <span>
                        <Icon size={16} />
                        {name}
                      </span>
                      <b>{number(value)}</b>
                      {unit && <small>{unit}</small>}
                    </div>
                  ))}
                </div>
              </section>
              <aside>
                <div className="rankTop">
                  <h2>Peringkat wilayah</h2>
                  <span>{active.length} terdeteksi</span>
                </div>
                <div className="search">
                  <Search size={16} />
                  <input
                    placeholder="Cari kabupaten atau kota"
                    aria-label="Cari kabupaten atau kota"
                    value={query}
                    onChange={(e) => {
                      search(e.target.value);
                      ranks.go(0);
                    }}
                  />
                  {query && (
                    <button
                      aria-label="Hapus pencarian"
                      onClick={() => {
                        search("");
                        ranks.go(0);
                      }}
                    >
                      <X size={16} />
                    </button>
                  )}
                </div>
                <div className="list" onMouseLeave={() => highlight("")}>
                  {!visible.length && (
                    <p className="empty">Wilayah tidak ditemukan.</p>
                  )}
                  {ranks.items.map((r) => (
                    <button
                      key={r.id}
                      onMouseEnter={() => highlight(r.id)}
                      onClick={() => {
                        pick(r.id);
                        requestZoom({ id: r.id });
                      }}
                      aria-pressed={current.id === r.id}
                    >
                      <small>
                        {String(rows.indexOf(r) + 1).padStart(2, "0")}
                      </small>
                      <div>
                        <strong>{r.name}</strong>
                        <small>{local(r.province)}</small>
                      </div>
                      <div className="rankValue">
                        <b>{r.count}</b>
                        <span>
                          <i
                            style={{
                              backgroundColor: colors[level(r.count)],
                              transform:
                                "scaleX(" +
                                r.count / Math.max(1, rows[0].count) +
                                ")",
                            }}
                          />
                        </span>
                      </div>
                    </button>
                  ))}
                </div>
                <Pager label="wilayah" pages={ranks} />
              </aside>
            </div>
            <section className="detail">
              <div>
                <span className="sub">Tren wilayah</span>
                <h2>{current.name}</h2>
                <p>{local(current.province)}</p>
              </div>
              <div className="bars">
                {dates.map((d, i) => (
                  <button
                    key={d}
                    onClick={() => {
                      pick(current.id);
                      changeDay(d);
                    }}
                    aria-label={dateLabel(d) + " " + trend[i] + " deteksi"}
                    aria-pressed={day === d}
                  >
                    <b>{trend[i]}</b>
                    <i
                      style={{
                        height: 2 + (44 * trend[i]) / Math.max(1, ...trend),
                      }}
                    />
                    <small>
                      {dates.length > 7
                        ? d.slice(-2)
                        : dateLabel(d).slice(0, -5)}
                    </small>
                  </button>
                ))}
              </div>
              <dl>
                <div>
                  <dt>Titik panas</dt>
                  <dd>{current.count}</dd>
                </div>
                <div>
                  <dt>Keyakinan tinggi</dt>
                  <dd>{current.high}</dd>
                </div>
                <div>
                  <dt>Daya radiasi</dt>
                  <dd>{number(current.power)} MW</dd>
                </div>
              </dl>
            </section>
            <p className="note">
              <Info size={16} />
              Warna menunjukkan jumlah deteksi per kabupaten atau kota pada
              tanggal yang dipilih. Deteksi satelit belum memastikan adanya
              kebakaran.
            </p>
          </>
        ) : tab === "Cuaca" ? (
          <section className="weather">
            <div className="weatherTop">
              <h2>{forecast.length} desa</h2>
              <label className="search">
                <Search size={17} />
                <input
                  type="search"
                  aria-label="Cari desa"
                  placeholder="Cari desa atau kabupaten"
                  value={weatherQuery}
                  onChange={(e) => {
                    setWeatherQuery(e.target.value);
                    villages.go(0);
                  }}
                />
              </label>
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Desa</th>
                    <th>Kabupaten/kota</th>
                    <th>Berlaku</th>
                    {(["temp", "humidity", "wind"] as const).map((id, i) => (
                      <th
                        key={id}
                        aria-sort={
                          sort === id
                            ? reverse
                              ? "ascending"
                              : "descending"
                            : "none"
                        }
                      >
                        <button
                          onClick={() => {
                            flip(id === sort ? !reverse : false);
                            setSort(id);
                            villages.go(0);
                          }}
                        >
                          {["Suhu", "Kelembapan", "Angin"][i]}
                          <ArrowDownUp size={14} />
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {villages.items.map((w) => (
                    <tr key={w.code}>
                      <td>{w.village}</td>
                      <td>{w.district}</td>
                      <td>{stamp(w.valid)}</td>
                      <td>{number(w.temp)} °C</td>
                      <td>{number(w.humidity)}%</td>
                      <td>{number(w.wind)} km/jam</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager label="desa" pages={villages} />
            {!forecast.length && (
              <p className="empty">
                {weatherQuery
                  ? "Desa tidak ditemukan."
                  : "Prakiraan belum tersedia."}
              </p>
            )}
          </section>
        ) : (
          <section className="sources">
            {(
              [
                [
                  Satellite,
                  "NASA FIRMS",
                  "Satelit VIIRS dan MODIS mendeteksi anomali panas. Bara mengambil data setiap tiga jam dan menghitung deteksi per hari UTC. Angka hari ini masih dapat berubah.",
                  stamp(data.fresh.firms),
                ],
                [
                  CloudSun,
                  "BMKG",
                  "Prakiraan terdekat untuk tiap desa saat data diekspor. Bara mengambil prakiraan pukul 11.00 dan 23.00 WIB.",
                  stamp(data.fresh.bmkg),
                ],
                [
                  Map,
                  "Peta Indonesia",
                  "Batas wilayah geoBoundaries menggunakan 34 provinsi sebelum pemekaran Papua. Penyederhanaan garis batas dapat memengaruhi hasil di sekitar perbatasan.",
                  "geoBoundaries · Mapzen",
                ],
                [
                  Database,
                  "Pengolahan data",
                  "Python mengambil data, PostGIS mencocokkan wilayah, dan dbt menghitung agregat harian. Dashboard menampilkan " +
                    dates.length +
                    " hari yang tersedia dalam 30 hari terakhir saat ekspor.",
                  mode,
                ],
              ] as const
            ).map(([Icon, title, body, meta]) => (
              <article key={title}>
                <Icon size={22} />
                <h2>{title}</h2>
                <p>{body}</p>
                <small>{meta}</small>
              </article>
            ))}
          </section>
        )}
        <footer>
          <span>
            NASA FIRMS · BMKG · geoBoundaries · © OpenStreetMap contributors
            (ODbL 1.0) · BPS / OCHA ROAP (CC BY 3.0 IGO)
          </span>
          <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">
            Relief Mapzen · USGS · NOAA · © Geoscience Australia 2017{" "}
            <ArrowUpRight size={13} />
          </a>
        </footer>
      </main>
    </>
  );
}
