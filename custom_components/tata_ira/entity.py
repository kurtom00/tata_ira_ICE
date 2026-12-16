"""Shared base entity for Tata iRA."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_REG, CONF_VEHICLE_NAME, DOMAIN
from .coordinator import TataIraCoordinator


class TataIraEntity(CoordinatorEntity[TataIraCoordinator]):
    """Base entity that binds everything to one 'car' device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TataIraCoordinator) -> None:
        super().__init__(coordinator)
        self._vid = coordinator.virtual_id
        name = coordinator.entry.data.get(CONF_VEHICLE_NAME, "Tata vehicle")
        reg = coordinator.entry.data.get(CONF_REG)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._vid)},
            manufacturer="Tata Motors",
            name=name,
            model=reg or "iRA connected car",
        )
