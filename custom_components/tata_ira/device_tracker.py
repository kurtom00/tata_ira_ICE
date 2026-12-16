"""Device tracker (GPS) for Tata iRA."""
from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TataIraEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TataIraDeviceTracker(coordinator)])


class TataIraDeviceTracker(TataIraEntity, TrackerEntity):
    """Represents the car's GPS position."""

    _attr_name = None  # use the device name
    _attr_icon = "mdi:car"

    @property
    def unique_id(self) -> str:
        return f"{self._vid}_tracker"

    @property
    def source_type(self) -> SourceType:
        return SourceType.GPS

    @property
    def latitude(self) -> float | None:
        return self.coordinator.data.get("latitude")

    @property
    def longitude(self) -> float | None:
        return self.coordinator.data.get("longitude")

    @property
    def extra_state_attributes(self) -> dict:
        d = self.coordinator.data
        return {
            "address": d.get("address"),
            "last_synced": d.get("last_synced"),
        }
