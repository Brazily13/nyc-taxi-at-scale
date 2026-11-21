#!/usr/bin/env python3
"""Hadoop Streaming mapper: 'year,month,pu_zone' -> 'YYYY-MM,zone<TAB>1'."""
import sys

for line in sys.stdin:
    parts = line.strip().split(",")
    if len(parts) != 3 or not parts[0].isdigit():
        continue  # skip blank/header lines
    year, month, zone = parts
    print(f"{year}-{int(month):02d},{zone}\t1")
