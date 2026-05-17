"""ArcGIS REST helpers.

Arizona counties publish parcel/assessor data as public ArcGIS Feature
layers. That is the most stable public path (stable JSON, attribute
queries, no anti-bot), so the county scrapers query those layers rather
than scraping HTML. Endpoint URLs and field names differ per county and
DO drift -- `uv run python -m src.cli verify` re-confirms them, and they can be
overridden via env vars (see each county module).
"""
from __future__ import annotations

import httpx

from src.scrapers.base import USER_AGENT, Blocked, looks_blocked

_PAGE = 1000


def query_features(layer_url: str, where: str, *, out_fields: str = "*"):
    """Yield ArcGIS feature attribute dicts, paginating via resultOffset.

    `layer_url` is a layer endpoint ending in the layer index, e.g.
    https://host/arcgis/rest/services/Parcels/MapServer/0
    """
    offset = 0
    with httpx.Client(timeout=40, follow_redirects=True,
                       headers={"User-Agent": USER_AGENT}) as client:
        while True:
            resp = client.get(
                f"{layer_url}/query",
                params={
                    "where": where,
                    "outFields": out_fields,
                    "returnGeometry": "true",
                    "outSR": 4326,
                    "f": "json",
                    "resultOffset": offset,
                    "resultRecordCount": _PAGE,
                },
            )
            if looks_blocked(resp.text, resp.status_code):
                raise Blocked(f"{layer_url} -> {resp.status_code}")
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise RuntimeError(f"ArcGIS error: {data['error']}")
            feats = data.get("features", [])
            if not feats:
                return
            for f in feats:
                attrs = dict(f.get("attributes", {}))
                geom = f.get("geometry") or {}
                if "x" in geom and "y" in geom:
                    attrs["_lon"], attrs["_lat"] = geom["x"], geom["y"]
                elif "rings" in geom and geom["rings"]:
                    ring = geom["rings"][0]
                    n = len(ring)
                    attrs["_lon"] = sum(p[0] for p in ring) / n
                    attrs["_lat"] = sum(p[1] for p in ring) / n
                yield attrs
            if not data.get("exceededTransferLimit"):
                return
            offset += _PAGE


def discover_parcel_layer(rest_roots: list[str]) -> str | None:
    """Walk public ArcGIS REST service directories and return the first
    layer whose name looks like a parcel/assessor layer. Used on first
    run / by `verify` so endpoints don't have to be hardcoded forever.
    """
    keys = ("parcel", "assessor", "ownership")
    with httpx.Client(timeout=30, follow_redirects=True,
                       headers={"User-Agent": USER_AGENT}) as client:
        for root in rest_roots:
            try:
                idx = client.get(root, params={"f": "json"}).json()
            except Exception:
                continue
            services = list(idx.get("services", []))
            for folder in idx.get("folders", []):
                try:
                    sub = client.get(f"{root}/{folder}",
                                     params={"f": "json"}).json()
                    services += sub.get("services", [])
                except Exception:
                    continue
            for svc in services:
                name = svc.get("name", "")
                if not any(k in name.lower() for k in keys):
                    continue
                svc_url = f"{root.split('/services')[0]}/services/{name}/{svc['type']}"
                try:
                    meta = client.get(svc_url, params={"f": "json"}).json()
                except Exception:
                    continue
                for layer in meta.get("layers", []):
                    if any(k in layer.get("name", "").lower() for k in keys):
                        return f"{svc_url}/{layer['id']}"
    return None


def pick(attrs: dict, *names, cast=None):
    """First non-empty value among candidate field names (case-insensitive)."""
    lowered = {k.lower(): v for k, v in attrs.items()}
    for n in names:
        v = lowered.get(n.lower())
        if v not in (None, "", " "):
            if cast:
                try:
                    return cast(v)
                except (TypeError, ValueError):
                    return None
            return v
    return None
