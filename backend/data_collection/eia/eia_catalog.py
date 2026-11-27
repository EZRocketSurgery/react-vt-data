"""
Refresh the EIA Open Data API v2 catalog files.

Crawls the whole API route tree and rewrites two files next to this script:
    api_tree.json        parent path -> list of child paths ("root" is the top)
    api_data_types.json  per data endpoint: columns + units, facets,
                         frequencies, date range

Each route is requested once, so a full run makes about 260 calls (~3 minutes).

Usage:
    just eia-catalog                     # write next to this script
    just eia-catalog --out some/dir

Needs EIA_API_KEY in the environment. `just` loads it from the repo's .env;
for a direct `uv run python data_collection/eia/eia_catalog.py`, export it
in your shell first.
"""

import argparse
import json
import logging
import os
import time
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://api.eia.gov/v2/"
REQUEST_DELAY = 0.5  # seconds between calls, to stay under the rate limit
MAX_RETRIES = 5  # retries on 429 (rate limited) before giving up
TIMEOUT = 30


def fetch_metadata(session: requests.Session, route: str, api_key: str) -> dict:
    """Return the "response" section of the metadata for `route` ("" is the top)."""
    for attempt in range(MAX_RETRIES + 1):
        time.sleep(REQUEST_DELAY)
        resp = session.get(
            BASE_URL + route, params={"api_key": api_key}, timeout=TIMEOUT
        )
        if resp.status_code != 429 or attempt == MAX_RETRIES:
            break
        # Honor Retry-After if sent, otherwise back off 5s, 10s, 20s...
        retry_after = resp.headers.get("Retry-After", "")
        wait = int(retry_after) if retry_after.isdigit() else 5 * 2**attempt
        logger.warning("Rate limited on '%s', waiting %ss", route, wait)
        time.sleep(wait)
    resp.raise_for_status()
    return resp.json()["response"]


def describe_leaf(meta: dict) -> dict:
    """Summarize a data endpoint: columns, facets, frequencies and date range."""
    return {
        "name": meta.get("name"),
        "description": meta.get("description"),
        "data": {
            # descriptive columns (e.g. latitude) come back as [] instead of a dict
            column: (
                {"alias": info.get("alias"), "units": info.get("units")}
                if isinstance(info, dict)
                else {}
            )
            for column, info in meta.get("data", {}).items()
        },
        "facets": [facet["id"] for facet in meta.get("facets", [])],
        "frequencies": [freq["id"] for freq in meta.get("frequency", [])],
        "start": meta.get("startPeriod"),
        "end": meta.get("endPeriod"),
    }


def crawl(api_key: str) -> tuple[dict[str, list[str]], dict[str, dict]]:
    """
    Walk the API from the top. Returns (tree, data_types).

    A route with child routes goes in the tree; a route without them is a
    data endpoint and goes in data_types. Either way it is fetched only once.
    """
    tree: dict[str, list[str]] = {}
    data_types: dict[str, dict] = {}
    pending = [""]  # depth-first; "" is the top level
    with requests.Session() as session:
        while pending:
            route = pending.pop()
            logger.info("Fetching '%s'", route or "root")
            meta = fetch_metadata(session, route, api_key)
            routes = meta.get("routes")
            if not routes:
                data_types[route] = describe_leaf(meta)
                continue
            # top-level ids are already full paths; deeper ones are relative
            children = [r["id"] if not route else f"{route}/{r['id']}" for r in routes]
            tree[route or "root"] = children
            pending.extend(reversed(children))  # keep the API's order
    # list data endpoints in tree order, so reruns give small, readable diffs
    ordered = {
        child: data_types[child]
        for children in tree.values()
        for child in children
        if child in data_types
    }
    return tree, ordered


def write_json(obj: dict, path: Path) -> None:
    logger.info("Writing %s", path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the EIA API v2 catalog.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).parent,
        help="folder for api_tree.json and api_data_types.json "
        "(default: this script's folder)",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    api_key = os.environ.get("EIA_API_KEY")
    if not api_key:
        raise SystemExit(
            "EIA_API_KEY is not set. Add it to the repo's .env and run via "
            "`just eia-catalog`, or export it in your shell."
        )

    tree, data_types = crawl(api_key)
    args.out.mkdir(parents=True, exist_ok=True)
    write_json(tree, args.out / "api_tree.json")
    write_json(data_types, args.out / "api_data_types.json")
    logger.info("Done: %d branches, %d data endpoints.", len(tree), len(data_types))


if __name__ == "__main__":
    main()
