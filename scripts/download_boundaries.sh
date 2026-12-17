#!/usr/bin/env bash
# Download Indonesian admin boundaries from geoBoundaries (gbOpen) into data/reference/.
# Saves the API metadata next to each GeoJSON so the licence and build date are on record.
# Licences (checked 2026-12-17): ADM1 = ODbL 1.0 (OpenStreetMap), ADM2 = CC BY 3.0 IGO (BPS/OCHA).
set -euo pipefail

OUT_DIR="${1:-data/reference/geoboundaries}"
API="https://www.geoboundaries.org/api/current/gbOpen/IDN"

for level in ADM1 ADM2; do
  dir="$OUT_DIR/$level"
  mkdir -p "$dir"
  curl -sSfL --retry 3 --max-time 60 "$API/$level/" -o "$dir/metadata.json"
  # SIMPLIFIED=1 → geoBoundaries' simplified geometry (3 + 11 MB instead of 15 + 159 MB), for CI.
  field=gjDownloadURL
  if [ "${SIMPLIFIED:-0}" = "1" ]; then field=simplifiedGeometryGeoJSON; fi
  url=$(python -c "import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]].strip())" "$dir/metadata.json" "$field")
  echo "Downloading $level from $url"
  curl -sSfL --retry 3 --max-time 600 "$url" -o "$dir/geoBoundaries-IDN-$level.geojson"
  sha256sum "$dir/geoBoundaries-IDN-$level.geojson" > "$dir/SHA256SUMS"
done
echo "Done: $OUT_DIR"
