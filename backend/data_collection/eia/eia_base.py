from anyio import Path
import requests
import pandas
import os
import logging
import json

logger = logging.getLogger(__name__)
EIA_API_KEY = os.getenv("EIA_API_KEY")
BASE_URL = "https://api.eia.gov/v2/"
DATA_TYPES_PATH = Path(__file__).parent / "api_data_types.json"

def load_metadata():
    with open(DATA_TYPES_PATH) as f:
        return json.load(f)

def get_endpoint_meta(endpoint : str) -> dict:
    metadata = load_metadata()
    if endpoint not in metadata:
        raise ValueError(f"Unknown endpoint: {endpoint}")
    return metadata[endpoint]

def get_data_keys(endpoint_data: dict) -> list[str]:
    return [key for key in endpoint_data["data"]]

def parameter_dict(endpoint: str, state : str ="VT", frequency : str = "monthly", start : str = "2009-01", end : str | None = None) -> dict:
    """
    Build EIA API parameters for an endpoint, defaulting to a date range starting at 2009-01 and ending at the latest available date.
    """
    meta = get_endpoint_meta(endpoint)
    if end is None:
        end = meta["end"] # Use the endpoint's latest available date by default.
    parameters = {
        "api_key": EIA_API_KEY,
        "frequency": frequency,
        "data[]": get_data_keys(meta),
        "facets[stateid][]": state,
        "start": start,
        "end": end,
    }
    return parameters