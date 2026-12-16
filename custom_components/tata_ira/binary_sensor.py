"""Binary sensors for Tata iRA (lock state, connectivity)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TataIraEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            TataLockSensor(coordinator),
            TataConnectivitySensor(coordinator),
            TataIgnitionSensor(coordinator),
            TataFlagSensor(coordinator, "door_fl", "Door Front Left", BinarySensorDeviceClass.DOOR),
            TataFlagSensor(coordinator, "door_fr", "Door Front Right", BinarySensorDeviceClass.DOOR),
            TataFlagSensor(coordinator, "door_rl", "Door Rear Left", BinarySensorDeviceClass.DOOR),
            TataFlagSensor(coordinator, "door_rr", "Door Rear Right", BinarySensorDeviceClass.DOOR),
            TataFlagSensor(coordinator, "boot_open", "Boot", BinarySensorDeviceClass.DOOR),
            TataFlagSensor(coordinator, "bonnet_open", "Bonnet", BinarySensorDeviceClass.DOOR),
        ]
    )


class TataLockSensor(TataIraEntity, BinarySensorEntity):
    """on = unlocked (door device_class: True means 'open/unlocked')."""

    _attr_name = "Lock"
    _attr_device_class = BinarySensorDeviceClass.LOCK

    @property
    def unique_id(self) -> str:
        return f"{self._vid}_lock"

    @property
    def is_on(self) -> bool | None:
        val = self.coordinator.data.get("lock_status")
        if val is None:
            return None
        s = str(val).strip().lower()
        # device_class LOCK: on == unlocked
        if s in ("unlocked", "unlock", "open", "true", "1"):
            return True
        if s in ("locked", "lock", "closed", "false", "0"):
            return False
        return None


class TataConnectivitySensor(TataIraEntity, BinarySensorEntity):
    _attr_name = "Connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def unique_id(self) -> str:
        return f"{self._vid}_connected"

    @property
    def is_on(self) -> bool | None:
        val = self.coordinator.data.get("connected")
        if val is None:
            return None
        return str(val).strip().lower() in ("true", "1", "connected", "online", "yes")


class TataIgnitionSensor(TataIraEntity, BinarySensorEntity):
    _attr_name = "Ignition"

    @property
    def unique_id(self) -> str:
        return f"{self._vid}_ignition"

    @property
    def is_on(self) -> bool | None:
        val = self.coordinator.data.get("ignition")
        if val is None:
            return None
        return str(val).strip().lower() in ("true", "1", "on")


class TataFlagSensor(TataIraEntity, BinarySensorEntity):
    def __init__(self, coordinator, key: str, name: str, device_class: BinarySensorDeviceClass) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_device_class = device_class

    @property
    def unique_id(self) -> str:
        return f"{self._vid}_{self._key}"

    @property
    def is_on(self) -> bool | None:
        val = self.coordinator.data.get(self._key)
        if val is None:
            return None
        return str(val).strip().lower() in ("true", "1", "on", "open")
