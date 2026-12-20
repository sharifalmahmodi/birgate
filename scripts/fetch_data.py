"""Fetch real well tape readings from the USGS Water Data OGC API.

Parameter 72019 = depth to water below land surface (ft), field
measurements (steel-tape / electric-tape visits) in the arid US
Southwest bounding box — the closest large open analogue to manual
well-monitoring programmes in arid regions.  Writes wells_good.json:
{monitoring_location_id: [[iso_date, depth_m], ...]} for wells with
>=40 readings over >=10 years.  USGS data are public domain.

Usage: python3 scripts/fetch_data.py --workdir ../birgate-work
"""
import argparse
import collections
import datetime
import json
import os
import statistics
import urllib.request

BASE = ("https://api.waterdata.usgs.gov/ogcapi/v0/collections/"
        "field-measurements/items?limit=10000&parameter_code=72019"
        "&bbox=-117,31,-103,38&datetime=1995-01-01/2026-12-31&f=json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    args = ap.parse_args()
    os.makedirs(os.path.join(args.workdir, "data"), exist_ok=True)
    rows, url = [], BASE
    while url:
        with urllib.request.urlopen(url, timeout=120) as fh:
            page = json.load(fh)
        rows += page.get("features", [])
        nxt = [l["href"] for l in page.get("links", []) if l.get("rel") == "next"]
        url = nxt[0] if nxt else None
        print("fetched", len(rows))
    wells = collections.defaultdict(list)
    coords = {}
    for f in rows:
        p = f["properties"]
        try:
            v = float(p["value"]) * 0.3048
        except (TypeError, ValueError):
            continue
        if 0 <= v <= 915:
            wells[p["monitoring_location_id"]].append((p["time"][:10], v))
            if f.get("geometry"):
                coords[p["monitoring_location_id"]] = f["geometry"]["coordinates"]
    good = {}
    for k, v in wells.items():
        by = {}
        for t, x in v:
            by.setdefault(t, []).append(x)
        series = sorted((t, statistics.median(xs)) for t, xs in by.items())
        if len(series) >= 40:
            span = (datetime.date.fromisoformat(series[-1][0])
                    - datetime.date.fromisoformat(series[0][0])).days / 365.25
            if span >= 10:
                good[k] = series
    out = os.path.join(args.workdir, "data", "wells_good.json")
    json.dump(good, open(out, "w"))
    json.dump(coords, open(os.path.join(args.workdir, "data", "coords.json"), "w"))
    print(f"{len(good)} wells, {sum(len(v) for v in good.values())} readings -> {out}")


if __name__ == "__main__":
    main()
