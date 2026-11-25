#!/usr/bin/env bash
# Download NYC TLC monthly trip files to a local folder OR an s3:// bucket.
#
#   ingest/download_tlc.sh <dest> <service> <years> [months]
#
#   Local sample : ingest/download_tlc.sh data/raw yellow 2023 1-2
#   To S3        : ingest/download_tlc.sh s3://MY_BUCKET/raw fhvhv "2023 2024 2025"   (or the Ingest workflow)
#
# Files land at <dest>/<service>/<service>_tripdata_YYYY-MM.parquet.
# Already-present files are skipped, and months not published yet (HTTP 404) are skipped.
set -euo pipefail

BASE_URL="https://d37ci6vzurychx.cloudfront.net"
DEST="${1:?dest (local dir or s3://bucket/raw)}"
SERVICE="${2:?service: yellow | green | fhvhv}"
YEARS="${3:?years, e.g. \"2023 2024\"}"
MONTHS_SPEC="${4:-1-12}"

case "$SERVICE" in yellow|green|fhvhv) ;; *) echo "unknown service $SERVICE" >&2; exit 1;; esac
MFROM="${MONTHS_SPEC%-*}"; MTO="${MONTHS_SPEC#*-}"

TMP_DIR="$(mktemp -d)"; trap 'rm -rf "$TMP_DIR"' EXIT

exists() {
  if [[ "$1" == s3://* ]]; then aws s3 ls "$1" >/dev/null 2>&1; else [[ -s "$1" ]]; fi
}

# zone lookup table (once per destination)
ZONES="$DEST/taxi_zone_lookup.csv"
if ! exists "$ZONES"; then
  curl -sfL -o "$TMP_DIR/zones.csv" "$BASE_URL/misc/taxi_zone_lookup.csv"
  if [[ "$DEST" == s3://* ]]; then aws s3 cp --only-show-errors "$TMP_DIR/zones.csv" "$ZONES"
  else mkdir -p "$DEST" && cp "$TMP_DIR/zones.csv" "$ZONES"; fi
  echo "zones   -> $ZONES"
fi

for Y in $YEARS; do
  for M in $(seq "$MFROM" "$MTO"); do
    MM=$(printf "%02d" "$M")
    NAME="${SERVICE}_tripdata_${Y}-${MM}.parquet"
    TARGET="$DEST/$SERVICE/$NAME"
    if exists "$TARGET"; then echo "skip    $NAME (already there)"; continue; fi

    CODE=$(curl -s -o "$TMP_DIR/$NAME" -w "%{http_code}" "$BASE_URL/trip-data/$NAME" || true)
    if [[ "$CODE" == "403" || "$CODE" == "404" ]]; then echo "missing $NAME (HTTP $CODE, probably not published yet)"; rm -f "$TMP_DIR/$NAME"; continue; fi
    # A dropped connection can leave a truncated file even after HTTP 200: retry until the
    # Parquet footer magic ('PAR1' in the last 4 bytes) is present.
    TRY=1
    until [[ "$CODE" == "200" && "$(tail -c 4 "$TMP_DIR/$NAME" 2>/dev/null)" == "PAR1" ]]; do
      if (( TRY >= 4 )); then echo "FAILED  $NAME (HTTP $CODE, incomplete after $TRY tries)" >&2; rm -f "$TMP_DIR/$NAME"; continue 2; fi
      echo "retry   $NAME (attempt $((TRY + 1)): incomplete or HTTP $CODE)"
      sleep $((TRY * 5)); TRY=$((TRY + 1))
      CODE=$(curl -s -o "$TMP_DIR/$NAME" -w "%{http_code}" "$BASE_URL/trip-data/$NAME" || true)
    done

    SIZE=$(du -h "$TMP_DIR/$NAME" | cut -f1)
    if [[ "$DEST" == s3://* ]]; then aws s3 cp --only-show-errors "$TMP_DIR/$NAME" "$TARGET"
    else mkdir -p "$DEST/$SERVICE" && mv "$TMP_DIR/$NAME" "$TARGET"; fi
    rm -f "$TMP_DIR/$NAME"
    echo "ok      $NAME ($SIZE)"
  done
done
