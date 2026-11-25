"""Independent raw row counts, read from Parquet file METADATA (no Spark involved).

  python validation/raw_counts.py data/raw  > report/raw_counts.csv
  python validation/raw_counts.py s3://MY_BUCKET/raw > report/raw_counts.csv    (needs AWS credentials)

check_results.py compares these numbers with Spark's dq_summary.total_rows: they must match exactly.
"""
import re
import sys

import pyarrow.fs as pafs
import pyarrow.parquet as pq

FILE_RE = re.compile(r"(yellow|green|fhvhv)_tripdata_(\d{4})-(\d{2})\.parquet$")


def main(base: str) -> None:
    if "://" in base:
        fs, root = pafs.FileSystem.from_uri(base)
    else:  # local path (may contain spaces, which URIs can't)
        fs, root = pafs.LocalFileSystem(), __import__("os").path.abspath(base)
    infos = fs.get_file_info(pafs.FileSelector(root, recursive=True))
    print("service,year,month,raw_rows")
    rows = []
    for info in infos:
        m = FILE_RE.search(info.path)
        if not m or info.type != pafs.FileType.File:
            continue
        with fs.open_input_file(info.path) as f:
            n = pq.ParquetFile(f).metadata.num_rows
        rows.append((m.group(1), int(m.group(2)), int(m.group(3)), n))
    for r in sorted(rows):
        print(",".join(map(str, r)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/raw")
