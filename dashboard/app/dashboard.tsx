"use client";
import { useState } from "react";
import {
  Flame,
  CalendarDays,
  Search,
  ChevronLeft,
  ChevronRight,
  Download,
  Database,
  Code2,
  X,
  CloudSun,
  MapPinned,
} from "lucide-react";
import land from "../provinces.json";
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
const labels = [
  [130, 197, "SUMATERA"],
  [395, 93, "KALIMANTAN"],
  [309, 335, "JAWA"],
  [578, 235, "SULAWESI"],
  [866, 189, "PAPUA"],
  [673, 80, "Laut Maluku"],
  [190, 281, "Samudra Hindia"],
];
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
  const rows = data.regions
    .map((r) => {
      const [count, high, power] = data.days[day][r.id] ?? [0, 0, 0];
      return { ...r, count, high, power };
    })
    .filter((r) => !province || r.province === province)
    .sort((a, b) => b.count - a.count);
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
    search("");
  };
  return (
    <>
      <header>
        <div className="wrap top">
          <strong>
            <Flame fill="currentColor" size={30} />
            Bara
          </strong>
          <nav>
            {["Titik panas", "Cuaca", "Sumber data"].map((v, i) => {
              const Icon = [MapPinned, CloudSun, Database][i];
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
          <a
            href="https://github.com/AdityaZulkarnaen/bara"
            aria-label="GitHub Bara"
          >
            <Code2 size={20} />
            GitHub
          </a>
        </div>
      </header>
      <main className="wrap">
        <div className="heading">
          <div>
            <h1>
              {tab === "Titik panas"
                ? "Pantauan titik panas"
                : tab === "Cuaca"
                  ? "Prakiraan cuaca desa"
                  : "Sumber dan pembaruan data"}
            </h1>
            <p>
              {mode} · {tab === "Cuaca" ? "BMKG" : "NASA FIRMS"} diperbarui{" "}
              {stamp(tab === "Cuaca" ? data.fresh.bmkg : data.fresh.firms)}
            </p>
          </div>
          {tab === "Titik panas" && (
            <div className="controls">
              <select
                aria-label="Provinsi"
                value={province}
                onChange={(e) => {
                  filter(e.target.value);
                  pick("");
                  search("");
                }}
              >
                <option value="">Seluruh Indonesia</option>
                {[...new Set(data.regions.map((r) => r.province))]
                  .sort()
                  .map((n) => (
                    <option key={n} value={n}>
                      {local(n)}
                    </option>
                  ))}
              </select>
              <div className="date">
                <button
                  aria-label="Hari sebelumnya"
                  disabled={!index}
                  onClick={() => setDay(dates[index - 1])}
                >
                  <ChevronLeft size={17} />
                </button>
                <CalendarDays size={16} />
                <select
                  aria-label="Tanggal UTC"
                  value={day}
                  onChange={(e) => setDay(e.target.value)}
                >
                  {dates.map((d) => (
                    <option key={d} value={d}>
                      {dateLabel(d)} UTC
                    </option>
                  ))}
                </select>
                <button
                  aria-label="Hari berikutnya"
                  disabled={index === dates.length - 1}
                  onClick={() => setDay(dates[index + 1])}
                >
                  <ChevronRight size={17} />
                </button>
              </div>
            </div>
          )}
        </div>
        {tab === "Titik panas" ? (
          <>
            <div className="stats">
              {[
                ["Titik panas", total],
                ["Keyakinan tinggi", active.reduce((n, r) => n + r.high, 0)],
                ["Kabupaten/kota terdeteksi", active.length],
                [
                  "Total daya radiasi (MW)",
                  active.reduce((n, r) => n + r.power, 0),
                ],
              ].map(([k, v]) => (
                <div key={k}>
                  <span>{k}</span>
                  <b>{number(+v)}</b>
                </div>
              ))}
            </div>
            <section className="board">
              <div className="map">
                <div className="row">
                  <h2>Sebaran titik panas</h2>
                  <a
                    download={"bara-" + day + ".csv"}
                    href={
                      "data:text/csv;charset=utf-8," + encodeURIComponent(csv)
                    }
                  >
                    <Download size={15} />
                    Unduh CSV
                  </a>
                </div>
                <div className="scroll">
                  <svg
                    className="atlas"
                    viewBox="-4 -12 960 400"
                    aria-label="Peta titik panas per kabupaten dan kota"
                  >
                    {land.map((p) => (
                      <path
                        key={p.name}
                        d={p.path}
                        fill={
                          province && province !== p.name
                            ? "#212e36"
                            : "#405663"
                        }
                        stroke="#69808a"
                        strokeWidth=".7"
                        fillRule="evenodd"
                      />
                    ))}
                    {labels.map(([x, y, name]) => (
                      <text key={name} x={x} y={y} textAnchor="middle">
                        {name}
                      </text>
                    ))}
                    {active.map((r) => (
                      <circle
                        key={r.id}
                        cx={(r.lon - 94) * 20}
                        cy={(7 - r.lat) * 20}
                        r={3 + Math.sqrt(r.count) * 2.2}
                        fill={
                          r.count >= 10
                            ? "#ff552b"
                            : r.count >= 4
                              ? "#ff9337"
                              : "#ffcc66"
                        }
                        stroke={r.id === current.id ? "white" : "#231811"}
                        strokeWidth={r.id === current.id ? 2 : 1}
                        onClick={() => pick(r.id)}
                      >
                        <title>{r.name + " · " + r.count}</title>
                      </circle>
                    ))}
                  </svg>
                </div>
                <div className="legend">
                  <span>Deteksi per wilayah</span>
                  {["1–3", "4–9", "10+"].map((s, i) => (
                    <span key={s}>
                      <i
                        style={{
                          background: ["#ffcc66", "#ff9337", "#ff552b"][i],
                        }}
                      />
                      {s}
                    </span>
                  ))}
                </div>
              </div>
              <aside>
                <h2>Peringkat wilayah</h2>
                <label>
                  <Search size={16} />
                  <input
                    placeholder="Cari kabupaten/kota"
                    aria-label="Cari kabupaten atau kota"
                    value={query}
                    onChange={(e) => search(e.target.value)}
                  />
                  {query && (
                    <button
                      aria-label="Hapus pencarian"
                      onClick={() => search("")}
                    >
                      <X size={15} />
                    </button>
                  )}
                </label>
                <div className="list">
                  {visible.length === 0 && <p>Wilayah tidak ditemukan.</p>}
                  {visible.map((r) => (
                    <button
                      key={r.id}
                      onClick={() => pick(r.id)}
                      aria-pressed={current.id === r.id}
                    >
                      <small>{rows.indexOf(r) + 1}</small>
                      <div>
                        {r.name}
                        <small>{local(r.province)}</small>
                      </div>
                      <b>{r.count}</b>
                    </button>
                  ))}
                </div>
              </aside>
            </section>
            <section className="trend">
              <div>
                <h2>Tren {current.name}</h2>
                <p>
                  {local(current.province)} · {dates.length} hari tersedia
                </p>
                <p>
                  {current.count} deteksi pada {dateLabel(day)} UTC
                </p>
              </div>
              <div className="bars">
                {dates.map((d, i) => (
                  <button
                    key={d}
                    onClick={() => setDay(d)}
                    aria-label={dateLabel(d) + " " + trend[i] + " deteksi"}
                    aria-pressed={day === d}
                  >
                    <b>{trend[i]}</b>
                    <i
                      style={{
                        height: 3 + (54 * trend[i]) / Math.max(1, ...trend),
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
            </section>
            <p>
              Penanda menunjukkan jumlah deteksi di wilayah administratif.
              Lokasi penanda mewakili wilayah, bukan lokasi api. Deteksi satelit
              belum memastikan adanya kebakaran.
            </p>
          </>
        ) : tab === "Cuaca" ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Desa",
                    "Kabupaten/kota",
                    "Berlaku",
                    "Suhu",
                    "Kelembapan",
                    "Angin",
                  ].map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.weather?.map((w) => (
                  <tr key={w.code}>
                    <td>{w.village}</td>
                    <td>{w.district}</td>
                    <td>{stamp(w.valid)}</td>
                    <td>{w.temp} °C</td>
                    <td>{w.humidity}%</td>
                    <td>{w.wind} km/jam</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!data.weather?.length && <p>Prakiraan belum tersedia.</p>}
          </div>
        ) : (
          <section className="sources">
            <h2>NASA FIRMS</h2>
            <p>
              Data baru terakhir dimuat {stamp(data.fresh.firms)}. Deteksi VIIRS
              dan MODIS dikelompokkan per tanggal UTC. Pengambilan setiap tiga
              jam. Data hari berjalan masih dapat berubah.
            </p>
            <h2>BMKG</h2>
            <p>
              Data baru terakhir dimuat {stamp(data.fresh.bmkg)}. Prakiraan
              terdekat saat ekspor untuk desa yang dipantau. Pengambilan pukul
              11.00 dan 23.00 WIB.
            </p>
            <h2>Batas wilayah</h2>
            <p>
              geoBoundaries gbOpen, 34 provinsi sebelum pemekaran Papua.
              Geometri disederhanakan sehingga hasil di dekat perbatasan dapat
              berbeda.
            </p>
            <h2>Alur data</h2>
            <p>Python → PostgreSQL dan PostGIS → dbt → {mode} → Next.js</p>
            <p>
              Ekspor {stamp(data.generated)} · {dates.length} tanggal tersedia
              dalam 30 hari terakhir saat ekspor.
            </p>
          </section>
        )}
        <footer>
          NASA FIRMS · BMKG · geoBoundaries · © OpenStreetMap contributors (ODbL
          1.0) · BPS / OCHA ROAP (CC BY 3.0 IGO)
        </footer>
      </main>
    </>
  );
}
