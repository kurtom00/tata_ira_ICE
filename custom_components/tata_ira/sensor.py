"""Sensors for Tata iRA."""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfElectricPotential, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import TataIraEntity


@dataclass(frozen=True, kw_only=True)
class TataSensorDesc(SensorEntityDescription):
    value: Callable[[dict], object]


SENSORS: tuple[TataSensorDesc, ...] = (
    TataSensorDesc(
        key="fuel_percent",
        name="Fuel",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:gas-station",
        value=lambda d: d.get("fuel_percent"),
    ),
    TataSensorDesc(
        key="fuel_range",
        name="Range",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        icon="mdi:map-marker-distance",
        value=lambda d: d.get("fuel_range_km"),
    ),
    TataSensorDesc(
        key="odometer",
        name="Odometer",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:counter",
        value=lambda d: d.get("odometer"),
    ),
    TataSensorDesc(
        key="address",
        name="Location address",
        icon="mdi:map-marker",
        value=lambda d: (d.get("address") or "")[:255] or None,
    ),
    TataSensorDesc(
        key="next_service_days",
        name="Next service due (days)",
        native_unit_of_measurement="d",
        icon="mdi:wrench-clock",
        value=lambda d: d.get("next_service_days"),
    ),
    TataSensorDesc(
        key="next_service_km",
        name="Next service due (km)",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        icon="mdi:wrench",
        value=lambda d: d.get("next_service_km"),
    ),
    TataSensorDesc(
        key="battery_level",
        name="12V Battery",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:car-battery",
        value=lambda d: round(d["battery_level"] / 10.0, 1) if d.get("battery_level") is not None else None,
    ),
    TataSensorDesc(
        key="tpms_fl",
        name="Tire pressure FL",
        native_unit_of_measurement="psi",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:car-tire-alert",
        value=lambda d: d.get("tpms_fl"),
    ),
    TataSensorDesc(
        key="tpms_fr",
        name="Tire pressure FR",
        native_unit_of_measurement="psi",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:car-tire-alert",
        value=lambda d: d.get("tpms_fr"),
    ),
    TataSensorDesc(
        key="tpms_rl",
        name="Tire pressure RL",
        native_unit_of_measurement="psi",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:car-tire-alert",
        value=lambda d: d.get("tpms_rl"),
    ),
    TataSensorDesc(
        key="tpms_rr",
        name="Tire pressure RR",
        native_unit_of_measurement="psi",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:car-tire-alert",
        value=lambda d: d.get("tpms_rr"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(TataIraSensor(coordinator, desc) for desc in SENSORS)


class TataIraSensor(TataIraEntity, SensorEntity):
    entity_description: TataSensorDesc

    def __init__(self, coordinator, description: TataSensorDesc) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{self._vid}_{description.key}"

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator.data)
