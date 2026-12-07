#!/usr/bin/env python
"""Export the polygon layers, filtered to the areas that contain model crossings.

Location in repo: scripts/export_gis_tool.py

Reads data/output/results_all.csv to get the crossings used in the model, and
data/gis/SADES_Stream_Crossings_2021.geojson to get their locations. Then writes
each layer below to data/output/gis/ as GeoJSON with the same fields and only the
polygons that intersect at least one of those crossings:

    NH_Watershed_Boundaries_(HUC8).geojson       -> NHSCI_SCPT_HUC8.geojson
    Sub_Watersheds_-_HUC_10.geojson              -> NHSCI_SCPT_HUC10.geojson
    HUC12_NH_Clipped.geojson                     -> NHSCI_SCPT_HUC12.geojson
    New_Hampshire_Political_Boundaries.geojson   -> NHSCI_SCPT_TOWN.geojson
    RPC_s_Regional_Planning_Commissions.geojson  -> NHSCI_SCPT_RPC.geojson

The script stops without writing a file if a results row has no crossing point.

Usage
-----
    python scripts/export_gis_tool.py
"""
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
GIS_DIR = REPO_ROOT / "data" / "gis"
RESULTS_PATH = REPO_ROOT / "data" / "output" / "results_all.csv"
POINTS_PATH = GIS_DIR / "SADES_Stream_Crossings_2021.geojson"
OUTPUT_DIR = REPO_ROOT / "data" / "output" / "gis"

# Each entry is (source file in data/gis/, output file in data/output/gis/).
LAYERS = [
    ("NH_Watershed_Boundaries_(HUC8).geojson", "NHSCI_SCPT_HUC8.geojson"),
    ("Sub_Watersheds_-_HUC_10.geojson", "NHSCI_SCPT_HUC10.geojson"),
    ("HUC12_NH_Clipped.geojson", "NHSCI_SCPT_HUC12.geojson"),
    ("New_Hampshire_Political_Boundaries.geojson", "NHSCI_SCPT_TOWN.geojson"),
    ("RPC_s_Regional_Planning_Commissions.geojson", "NHSCI_SCPT_RPC.geojson"),
]


def main():
    results = pd.read_csv(RESULTS_PATH, usecols=["SADES_ID"])
    points = gpd.read_file(POINTS_PATH)

    crossings = points[points["SADES_ID"].isin(results["SADES_ID"])]

    # A null geometry would not intersect any polygon, so count it as a missing point.
    ids_with_point = set(crossings.loc[crossings.geometry.notna(), "SADES_ID"])
    ids_without_point = sorted(set(results["SADES_ID"]) - ids_with_point)
    if ids_without_point:
        print(f"ERROR: SADES_ID values with no crossing point: {ids_without_point}", file=sys.stderr)
        sys.exit(1)

    print(f"Crossings used in the model: {len(crossings)}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for source_name, output_name in LAYERS:
        polygons = gpd.read_file(GIS_DIR / source_name)

        # sjoin keeps the polygon index and gives one row per matching crossing.
        # Selecting by that index keeps each polygon once, in its original order.
        joined = gpd.sjoin(polygons, crossings.to_crs(polygons.crs), how="inner", predicate="intersects")
        filtered = polygons[polygons.index.isin(joined.index)]

        filtered.to_file(OUTPUT_DIR / output_name, driver="GeoJSON")
        print(f"{output_name}: kept {len(filtered)} of {len(polygons)} polygons")


if __name__ == "__main__":
    main()
