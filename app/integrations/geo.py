# app/integrations/geo.py
"""Geocoding and routing behind one interface, chosen by GEO_PROVIDER.

"none" (default) disables external calls entirely — coordinates and distances
stay manual. "nominatim-osrm" uses the public Nominatim + OSRM instances.
Tests inject a provider with set_geo_provider().
"""
import logging
import math
from typing import Protocol

import httpx

from app.core.config import settings

logger = logging.getLogger("truck_crm.geo")

# straight-line distance underestimates road distance; standard correction
ROAD_FACTOR = 1.3


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


class GeoProvider(Protocol):
    def geocode(self, text: str) -> tuple[float, float] | None: ...

    def route_distance_km(
        self, o_lat: float, o_lng: float, d_lat: float, d_lng: float
    ) -> float | None: ...


class NoneProvider:
    """External geo calls disabled."""

    def geocode(self, text: str) -> tuple[float, float] | None:
        return None

    def route_distance_km(self, o_lat, o_lng, d_lat, d_lng) -> float | None:
        return None


class NominatimOsrmProvider:
    """Public Nominatim for geocoding + public OSRM for road distances."""

    NOMINATIM = "https://nominatim.openstreetmap.org/search"
    OSRM = "https://router.project-osrm.org/route/v1/driving"

    def geocode(self, text: str) -> tuple[float, float] | None:
        try:
            r = httpx.get(
                self.NOMINATIM,
                params={"q": text, "format": "json", "limit": 1},
                headers={"User-Agent": "truck-crm-api"},
                timeout=10,
            )
            r.raise_for_status()
            results = r.json()
            if not results:
                return None
            return float(results[0]["lat"]), float(results[0]["lon"])
        except Exception:
            logger.warning("geocoding failed for %r", text, exc_info=True)
            return None

    def route_distance_km(self, o_lat, o_lng, d_lat, d_lng) -> float | None:
        try:
            r = httpx.get(
                f"{self.OSRM}/{o_lng},{o_lat};{d_lng},{d_lat}",
                params={"overview": "false"},
                timeout=10,
            )
            r.raise_for_status()
            routes = r.json().get("routes") or []
            if not routes:
                return None
            return round(routes[0]["distance"] / 1000, 1)
        except Exception:
            logger.warning("routing failed", exc_info=True)
            return None


_override: GeoProvider | None = None


def set_geo_provider(provider: GeoProvider | None) -> None:
    """Test/dev hook: force a specific provider (None clears the override)."""
    global _override
    _override = provider


def get_geo_provider() -> GeoProvider:
    if _override is not None:
        return _override
    if settings.GEO_PROVIDER == "nominatim-osrm":
        return NominatimOsrmProvider()
    return NoneProvider()


def enrich_segment_geo(segment) -> None:
    """Fill missing coordinates and distance on a segment. Manual values win —
    only blanks are populated."""
    provider = get_geo_provider()
    if segment.origin_lat is None or segment.origin_lng is None:
        coords = provider.geocode(segment.origin)
        if coords:
            segment.origin_lat, segment.origin_lng = coords
    if segment.destination_lat is None or segment.destination_lng is None:
        coords = provider.geocode(segment.destination)
        if coords:
            segment.destination_lat, segment.destination_lng = coords
    if segment.distance_km is None and None not in (
        segment.origin_lat,
        segment.origin_lng,
        segment.destination_lat,
        segment.destination_lng,
    ):
        distance = provider.route_distance_km(
            segment.origin_lat,
            segment.origin_lng,
            segment.destination_lat,
            segment.destination_lng,
        )
        if distance is None:
            distance = round(
                haversine_km(
                    segment.origin_lat,
                    segment.origin_lng,
                    segment.destination_lat,
                    segment.destination_lng,
                )
                * ROAD_FACTOR,
                1,
            )
        segment.distance_km = distance
