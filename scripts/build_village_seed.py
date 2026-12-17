"""Build transform/seeds/seed_villages.csv: the villages BMKG is polled for.

Selection (deterministic): for each target regency, take the lowest-coded *desa* (adm4 code
`PP.KK.CC.2xxx`) in each district, in district-code order, keeping the first ones that BMKG
actually serves (HTTP 200), until `PER_REGENCY` villages are found. Coordinates come from the
BMKG response.

Input: `wilayah.sql` from https://github.com/cahyadsn/wilayah (MIT; codes per Kepmendagri
No 300.2.2-2138 Tahun 2025).

    curl -sSfLo wilayah.sql https://raw.githubusercontent.com/cahyadsn/wilayah/master/db/wilayah.sql
    uv run python scripts/build_village_seed.py wilayah.sql
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

from bara.config import get_settings
from bara.ingest.bmkg import build_url
from bara.ingest.http import HttpClient

# Peat-heavy regencies with large burned areas in past fire seasons (2015, 2019, 2023).
TARGET_REGENCIES = [
    "14.05",  # Pelalawan, Riau
    "14.03",  # Bengkalis, Riau
    "15.05",  # Muaro Jambi, Jambi
    "15.07",  # Tanjung Jabung Timur, Jambi
    "16.02",  # Ogan Komering Ilir, Sumatera Selatan
    "16.07",  # Banyuasin, Sumatera Selatan
    "61.04",  # Ketapang, Kalimantan Barat
    "61.12",  # Kubu Raya, Kalimantan Barat
    "62.11",  # Pulang Pisau, Kalimantan Tengah
    "62.03",  # Kapuas, Kalimantan Tengah
]
PER_REGENCY = 5
OUT = Path("transform/seeds/seed_villages.csv")
CODE_RE = re.compile(r"\('(\d{2}(?:\.\d{2}(?:\.\d{2}(?:\.\d{4})?)?)?)','([^']*)'\)")


def main(wilayah_sql: str) -> None:
    names = dict(CODE_RE.findall(Path(wilayah_sql).read_text(encoding="utf-8")))
    settings = get_settings()
    rows: list[dict[str, object]] = []
    with HttpClient(
        source="bmkg", requests_per_minute=settings.bmkg_max_requests_per_minute
    ) as client:
        for regency in TARGET_REGENCIES:
            districts = sorted(k for k in names if len(k) == 8 and k.startswith(regency + "."))
            found = 0
            for district in districts:
                desa = sorted(k for k in names if len(k) == 13 and k.startswith(district + ".2"))
                if not desa:
                    continue
                code = desa[0]
                result = client.get(build_url(settings.bmkg_url_template, code))
                if result.status != 200:
                    print(f"skip {code} {names[code]}: HTTP {result.status}")
                    continue
                loc = json.loads(result.content)["lokasi"]
                rows.append(
                    {
                        "adm4_code": code,
                        "village": names[code],
                        "district": names[district],
                        "regency_code": regency,
                        "regency": names[regency],
                        "province_code": regency[:2],
                        "province": names[regency[:2]],
                        "latitude": round(float(loc["lat"]), 6),
                        "longitude": round(float(loc["lon"]), 6),
                    }
                )
                found += 1
                print(f"ok   {code} {names[code]}, {names[regency]}")
                if found == PER_REGENCY:
                    break
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} villages to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
