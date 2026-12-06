#!/usr/bin/env bash
# Build the AWS Lambda package for the API: Linux (x86_64, Python 3.12) wheels + api/ + web/public -> build/api.zip.
# Works on macOS too (pip downloads the Linux wheels). Used by CI and the Deploy workflow.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
rm -rf build/lambda build/api.zip
mkdir -p build/lambda
"$PY" -m pip install --quiet --target build/lambda \
  --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 \
  --implementation cp --python-version 3.12 --only-binary=:all: -r api/requirements.txt
rsync -a --exclude __pycache__ api build/lambda/
# Plan B (no CloudFront) serves the site from the Lambda: ship the front end too (4 MB).
mkdir -p build/lambda/web && rsync -a web/public build/lambda/web/
# Drop files Lambda never needs (keeps the package small and cold starts quick).
find build/lambda -type d \( -name "__pycache__" -o -name "tests" -o -name "*.dist-info" \) -prune -exec rm -rf {} +
(cd build/lambda && zip -q -r -9 ../api.zip .)
echo "build/api.zip: $(du -h build/api.zip | cut -f1) zipped, $(du -sh build/lambda | cut -f1) unzipped (Lambda limit 250 MB)"
