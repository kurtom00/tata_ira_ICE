"""Refresh button for Tata iRA."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TataIraEntity

# Command buttons (Lock/Unlock/Horn/Approach/Hazard/Position/Engine start-stop) were
# removed: Tata's pv/vehicle-command endpoint (petrol/diesel command execution)
# consistently rejects every request with HTTP 403 "Invalid key=value pair
# (missing equal-sign) in Authorization header", regardless of header set, body shape,
# token freshness, or TLS fingerprint - all exhaustively tested and ruled out. The two
# public EV reference implementations never hit this since they use a different
# host/path (evcx.api.tatamotors /ev/) that doesn't have this restriction. This
# integration is read-only (sensors + Refresh) until the real command-signing
# mechanism for the pv product line is found. See api.py's send_command() for the
# still-working-but-unreachable groundwork, kept in case a fix is found later.


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TataIraRefreshButton(coordinator)])


class TataIraRefreshButton(TataIraEntity, ButtonEntity):
    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "Refresh"
        self._attr_icon = "mdi:refresh"
        self._attr_unique_id = f"{self._vid}_refresh"

    async def async_press(self) -> None:
        await self.hass.config_entries.async_reload(self.coordinator.entry.entry_id)
