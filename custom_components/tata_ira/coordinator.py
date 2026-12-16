"""DataUpdateCoordinator for Tata iRA."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.location import distance

from .api import TataIraAuthError, TataIraClient, parse_overview
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_DEVICE_ID,
    CONF_REFRESH_TOKEN,
    CONF_API_KEY,
    CONF_CLIENT_SECRET,
    CONF_VIRTUAL_ID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# How often the background keep-alive pings the car's command link, mirroring
# pranavjindal999/home-assistant-tata-ira-ev's RECONNECT_INTERVAL (15s). See
# TataIraClient.keep_connected's docstring for why this exists: an on-demand-only
# wake (just before sending a command) got commands accepted but never actually
# executed by the car (confirmed via a live L4_TIMEOUT from Tata's backend,
# 2026-12-16) - keeping the link continuously warm in the background is what the
# only known-working reference implementation does differently.
KEEP_ALIVE_INTERVAL = timedelta(seconds=15)


class TataIraCoordinator(DataUpdateCoordinator[dict]):
    """Polls the overview endpoint and exposes parsed vehicle data."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )
        self.entry = entry
        self.virtual_id: str = entry.data[CONF_VIRTUAL_ID]
        self.client = TataIraClient(
            session=async_get_clientsession(hass),
            device_id=entry.data.get(CONF_DEVICE_ID),
            access_token=entry.data.get(CONF_ACCESS_TOKEN),
            refresh_token=entry.data.get(CONF_REFRESH_TOKEN),
            api_key=entry.data.get(CONF_API_KEY),
            client_secret=entry.data.get(CONF_CLIENT_SECRET),
        )
        self._keep_alive_task: asyncio.Task | None = None
        self._keep_alive_stop = asyncio.Event()

    def async_start_keep_alive(self) -> None:
        """Start the background task that keeps the car's command link awake."""
        if self._keep_alive_task is not None:
            return
        self._keep_alive_stop.clear()
        self._keep_alive_task = self.hass.async_create_background_task(
            self._async_keep_alive_loop(),
            name=f"{DOMAIN}_keep_alive_{self.virtual_id}",
        )

    def async_stop_keep_alive(self) -> None:
        """Stop the background keep-alive task."""
        self._keep_alive_stop.set()
        if self._keep_alive_task is not None:
            self._keep_alive_task.cancel()
            self._keep_alive_task = None

    async def _async_keep_alive_loop(self) -> None:
        """Ping the car's command link every KEEP_ALIVE_INTERVAL so it stays warm.

        Never raises out of the loop: a failed ping is logged and retried on the
        next tick rather than taking down the integration. See
        TataIraClient.keep_connected for why this loop exists.
        """
        while not self._keep_alive_stop.is_set():
            try:
                await self.client.keep_connected(self.virtual_id)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - best-effort background task
                _LOGGER.debug("keep-alive ping failed: %s", err)
            try:
                await asyncio.wait_for(
                    self._keep_alive_stop.wait(), timeout=KEEP_ALIVE_INTERVAL.total_seconds()
                )
            except asyncio.TimeoutError:
                pass

    async def _async_update_data(self) -> dict:
        try:
            raw = await self.client.get_overview(self.virtual_id)
        except TataIraAuthError as err:
            # refresh happens inside the client; a bubble-up here means re-auth needed
            raise ConfigEntryAuthFailed(f"Auth failed, please reauthenticate: {err}") from err
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Error fetching iRA data: {err}") from err

        # persist any rotated tokens back to the config entry
        self._save_tokens()
        parsed = parse_overview(raw)
        return parsed

    def _update_polling_interval(self, parsed: dict) -> None:
        lat = parsed.get("latitude")
        lon = parsed.get("longitude")
        home = self.hass.states.get("zone.home")
        if lat is not None and lon is not None and home is not None:
            h_lat = home.attributes.get("latitude")
            h_lon = home.attributes.get("longitude")
            radius = home.attributes.get("radius", 100)
            if h_lat is not None and h_lon is not None:
                dist = distance(lat, lon, h_lat, h_lon)
                if dist is not None and dist <= radius:
                    self.update_interval = timedelta(minutes=5)
                    return
        self.update_interval = timedelta(minutes=5)

    def _save_tokens(self) -> None:
        data = dict(self.entry.data)
        changed = False
        if self.client.access_token and self.client.access_token != data.get(CONF_ACCESS_TOKEN):
            data[CONF_ACCESS_TOKEN] = self.client.access_token
            changed = True
        if self.client.refresh_token and self.client.refresh_token != data.get(CONF_REFRESH_TOKEN):
            data[CONF_REFRESH_TOKEN] = self.client.refresh_token
            changed = True
        if changed:
            self.hass.config_entries.async_update_entry(self.entry, data=data)
