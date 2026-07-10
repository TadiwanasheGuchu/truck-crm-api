# app/integrations/telematics.py
"""Telematics/ELD provider integrations behind one interface.

SamsaraProvider talks to the real Samsara REST API with a company's token.
MockProvider returns canned data — used in tests and as a wiring reference.
"""
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

import httpx

logger = logging.getLogger("truck_crm.telematics")


@dataclass
class VehicleState:
    external_id: str
    lat: float
    lng: float
    odometer_km: float | None
    speed_kph: float | None
    recorded_at: datetime


@dataclass
class DutySpan:
    driver_external_id: str
    status: str  # driving / on_duty / off_duty / sleeper
    started_at: datetime
    ended_at: datetime


class TelematicsProvider(Protocol):
    def fetch_vehicle_states(self, api_token: str) -> list[VehicleState]: ...

    def fetch_duty_logs(self, api_token: str, since: datetime) -> list[DutySpan]: ...


class SamsaraProvider:
    BASE = "https://api.samsara.com"

    def _client(self, api_token: str) -> httpx.Client:
        return httpx.Client(
            base_url=self.BASE,
            headers={"Authorization": f"Bearer {api_token}"},
            timeout=30,
        )

    def fetch_vehicle_states(self, api_token: str) -> list[VehicleState]:
        states: list[VehicleState] = []
        with self._client(api_token) as client:
            r = client.get(
                "/fleet/vehicles/stats",
                params={"types": "gps,obdOdometerMeters"},
            )
            r.raise_for_status()
            for vehicle in r.json().get("data", []):
                gps = vehicle.get("gps") or {}
                odometer = vehicle.get("obdOdometerMeters") or {}
                if "latitude" not in gps:
                    continue
                states.append(
                    VehicleState(
                        external_id=str(vehicle["id"]),
                        lat=gps["latitude"],
                        lng=gps["longitude"],
                        odometer_km=(
                            odometer.get("value") / 1000
                            if odometer.get("value") is not None
                            else None
                        ),
                        speed_kph=gps.get("speedMilesPerHour", 0) * 1.60934
                        if gps.get("speedMilesPerHour") is not None
                        else None,
                        recorded_at=datetime.fromisoformat(
                            gps["time"].replace("Z", "+00:00")
                        ),
                    )
                )
        return states

    def fetch_duty_logs(self, api_token: str, since: datetime) -> list[DutySpan]:
        spans: list[DutySpan] = []
        status_map = {
            "driving": "driving",
            "onDuty": "on_duty",
            "offDuty": "off_duty",
            "sleeperBerth": "sleeper",
        }
        with self._client(api_token) as client:
            r = client.get(
                "/fleet/hos/logs",
                params={
                    "startTime": since.isoformat(),
                    "endTime": datetime.now(UTC).isoformat(),
                },
            )
            r.raise_for_status()
            for entry in r.json().get("data", []):
                driver = entry.get("driver") or {}
                for log in entry.get("hosLogs", []):
                    status = status_map.get(log.get("hosStatusType"))
                    if not status or not log.get("logEndTime"):
                        continue
                    spans.append(
                        DutySpan(
                            driver_external_id=str(driver.get("id")),
                            status=status,
                            started_at=datetime.fromisoformat(
                                log["logStartTime"].replace("Z", "+00:00")
                            ),
                            ended_at=datetime.fromisoformat(
                                log["logEndTime"].replace("Z", "+00:00")
                            ),
                        )
                    )
        return spans


class MockProvider:
    """Deterministic canned data keyed off the token — for tests and demos.

    Token format: "mock:<vehicle_ext_id>:<driver_ext_id>". Timestamps are
    truncated to the hour so repeated syncs are idempotent."""

    def _ids(self, api_token: str) -> tuple[str, str]:
        parts = api_token.split(":")
        return parts[1] if len(parts) > 1 else "V1", parts[2] if len(parts) > 2 else "D1"

    @staticmethod
    def _hour() -> datetime:
        return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    def fetch_vehicle_states(self, api_token: str) -> list[VehicleState]:
        vehicle_id, _ = self._ids(api_token)
        return [
            VehicleState(
                external_id=vehicle_id,
                lat=-17.8292,
                lng=31.0522,
                odometer_km=120500.0,
                speed_kph=72.0,
                recorded_at=self._hour(),
            )
        ]

    def fetch_duty_logs(self, api_token: str, since: datetime) -> list[DutySpan]:
        _, driver_id = self._ids(api_token)
        end = self._hour()
        return [
            DutySpan(
                driver_external_id=driver_id,
                status="driving",
                started_at=end - timedelta(hours=3),
                ended_at=end,
            )
        ]


PROVIDERS: dict[str, type] = {
    "samsara": SamsaraProvider,
    "mock": MockProvider,
}


def get_telematics_provider(name: str) -> TelematicsProvider:
    if name not in PROVIDERS:
        raise ValueError(f"Unknown telematics provider '{name}'")
    return PROVIDERS[name]()
