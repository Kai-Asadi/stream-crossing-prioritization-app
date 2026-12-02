#!/usr/bin/env python
"""Add coordinates, HUC12, town, and RPC for each crossing to the model results.

Location in repo: scripts/augment_results.py

Reads data/output/results_all.csv, data/input/crossings_ec.csv, and the GeoJSON
layers in data/gis/, and writes data/output/results_all_tool.csv.

The output has the same rows, row order, and columns as results_all.csv, plus
these columns at the end:

    latitude, longitude    from data/gis/SADES_Stream_Crossings_2021.geojson
    huc12                  "{id} - {name}" of the HUC12 polygon that contains the crossing
    town_boundary          name of the town polygon that contains the crossing
    rpc                    name of the RPC polygon that contains the crossing
    EC_01, EC_02, ...      all other columns from data/input/crossings_ec.csv,
                           with "-" in the names changed to "_"

A polygon column is blank if the crossing is outside all polygons in that layer.
The script stops without writing a file if SADES_ID is missing or duplicated in
an input, if a results row has no crossing point or no row in crossings_ec.csv,
or if a crossing is in more than one polygon of a layer.

Usage
-----
    python scripts/augment_results.py
"""
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
GIS_DIR = REPO_ROOT / "data" / "gis"
RESULTS_PATH = REPO_ROOT / "data" / "output" / "results_all.csv"
POINTS_PATH = GIS_DIR / "SADES_Stream_Crossings_2021.geojson"
EC_PATH = REPO_ROOT / "data" / "input" / "crossings_ec.csv"
OUTPUT_PATH = REPO_ROOT / "data" / "output" / "results_all_tool.csv"

HUC12_PATH = GIS_DIR / "HUC12_NH_Clipped.geojson"
TOWN_PATH = GIS_DIR / "New_Hampshire_Political_Boundaries.geojson"
RPC_PATH = GIS_DIR / "RPC_s_Regional_Planning_Commissions.geojson"


def find_id_problems(results, points, ec):
    """Return a list of messages that describe SADES_ID problems in the inputs."""
    problems = []

    for name, table in [("results", results), ("points", points), ("ec", ec)]:
        missing_count = table["SADES_ID"].isna().sum()
        if missing_count > 0:
            problems.append(f"{name}: {missing_count} rows have no SADES_ID")

        duplicate_ids = table.loc[table["SADES_ID"].duplicated(), "SADES_ID"].unique().tolist()
        if duplicate_ids:
            problems.append(f"{name}: duplicated SADES_ID values: {duplicate_ids}")

    ids_without_point = sorted(set(results["SADES_ID"]) - set(points["SADES_ID"]))
    if ids_without_point:
        problems.append(f"results: SADES_ID values not in points: {ids_without_point}")

    ids_without_ec = sorted(set(results["SADES_ID"]) - set(ec["SADES_ID"]))
    if ids_without_ec:
        problems.append(f"results: SADES_ID values not in ec: {ids_without_ec}")

    # A shared column name other than SADES_ID would make pandas rename both
    # columns with _x and _y suffixes in the merge.
    shared_columns = sorted((set(results.columns) & set(ec.columns)) - {"SADES_ID"})
    if shared_columns:
        problems.append(f"ec: columns already in results: {shared_columns}")

    # A crossing can exist in the points file with a null geometry, which would
    # pass the ID check above but give a row with no coordinates.
    points_without_geometry = points.loc[points.geometry.isna(), "SADES_ID"]
    scored_without_geometry = sorted(set(results["SADES_ID"]) & set(points_without_geometry))
    if scored_without_geometry:
        problems.append(f"results: SADES_ID values with no geometry: {scored_without_geometry}")

    return problems


def find_polygon_values(crossings, polygons, column):
    """Return a table of SADES_ID and the column value of the polygon that contains each crossing."""
    polygons = polygons[[column, "geometry"]].to_crs(crossings.crs)
    joined = gpd.sjoin(crossings, polygons, how="left", predicate="intersects")

    # A crossing on a shared boundary, or in overlapping polygons, gives more
    # than one match. Stop, because there is no correct polygon to select.
    duplicate_ids = joined.loc[joined["SADES_ID"].duplicated(), "SADES_ID"].unique().tolist()
    if duplicate_ids:
        print(f"ERROR: {column}: SADES_ID values in more than one polygon: {duplicate_ids}", file=sys.stderr)
        sys.exit(1)

    unmatched_ids = joined.loc[joined["index_right"].isna(), "SADES_ID"].tolist()
    print(f"{column}: {len(unmatched_ids)} crossings outside all polygons: {unmatched_ids}")

    return joined[["SADES_ID", column]]


def main():
    results = pd.read_csv(RESULTS_PATH, low_memory=False)
    points = gpd.read_file(POINTS_PATH)
    # crossings_ec.csv starts with a byte order mark. "utf-8-sig" removes it so
    # that the first column name is "SADES_ID" and not "\ufeffSADES_ID".
    ec = pd.read_csv(EC_PATH, encoding="utf-8-sig")
    # Change "EC-01" to "EC_01" so that the names are valid identifiers in other tools.
    ec.columns = ec.columns.str.replace("-", "_")

    problems = find_id_problems(results, points, ec)
    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        sys.exit(1)

    points_only_count = len(set(points["SADES_ID"]) - set(results["SADES_ID"]))
    print(f"Results rows: {len(results)}")
    print(f"Point features: {len(points)}")
    print(f"All {len(results)} results rows match a point feature.")
    print(f"Point features with no results row (not in output): {points_only_count}")

    crossings = points[points["SADES_ID"].isin(results["SADES_ID"])]
    coordinates = pd.DataFrame({
        "SADES_ID": crossings["SADES_ID"],
        "latitude": crossings.geometry.y,
        "longitude": crossings.geometry.x,
    })
    # A left join keeps the row order of results_all.csv.
    merged = results.merge(coordinates, on="SADES_ID", how="left", validate="one_to_one")

    huc12_polygons = gpd.read_file(HUC12_PATH)
    huc12_polygons["huc12"] = huc12_polygons["HUC_12"] + " - " + huc12_polygons["HU_12_NAME"]

    # The town column is not called "town" because results_all.csv already has a
    # "Town" column from the assessment data, and some tools ignore case in names.
    town_polygons = gpd.read_file(TOWN_PATH).rename(columns={"name": "town_boundary"})
    rpc_polygons = gpd.read_file(RPC_PATH).rename(columns={"NAME": "rpc"})

    for column, polygons in [("huc12", huc12_polygons), ("town_boundary", town_polygons), ("rpc", rpc_polygons)]:
        polygon_values = find_polygon_values(crossings, polygons, column)
        merged = merged.merge(polygon_values, on="SADES_ID", how="left", validate="one_to_one")

    # EC rows for crossings that are not in results_all.csv are dropped by the left join.
    merged = merged.merge(ec, on="SADES_ID", how="left", validate="one_to_one")

    merged.to_csv(OUTPUT_PATH, index=False)
    print(f"Wrote {len(merged)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
