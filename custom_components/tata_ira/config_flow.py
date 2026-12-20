"""Config flow for Tata iRA.

Initial setup asks for the one-time x-api-key/client_secret (see METHODOLOGY.md)
plus your phone number (India only - the +91 country code is hardcoded), then
drives a phone+OTP login against the Tata iRA backend. Reauth - triggered
automatically if the stored refresh token ever stops working - only asks for a
fresh OTP: it reuses the x-api-key/client_secret already stored in the config
entry, since those never change for a given app version.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TataIraClient, TataIraError
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_OTP,
    CONF_PHONE,
    CONF_REFRESH_TOKEN,
    CONF_REG,
    CONF_VEHICLE_NAME,
    CONF_API_KEY,
    CONF_CLIENT_SECRET,
    CONF_VIRTUAL_ID,
    DEFAULT_COUNTRY_CODE,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class TataIraConfigFlow(ConfigFlow, domain=DOMAIN):
    """Phone + OTP login -> pick vehicle (api-key/client-secret only on first setup)."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: TataIraClient | None = None
        self._device_id: str = str(uuid.uuid4())
        self._data: dict[str, Any] = {}
        self._ref_id: str | None = None
        self._user_type: str = "B2C"
        self._vins: list[str] = []

    # ------------------------------------------------------------------ #
    # initial setup
    # ------------------------------------------------------------------ #
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = {
                CONF_API_KEY: user_input[CONF_API_KEY].strip(),
                CONF_CLIENT_SECRET: user_input[CONF_CLIENT_SECRET].strip(),
                CONF_COUNTRY_CODE: DEFAULT_COUNTRY_CODE,
                CONF_PHONE: user_input[CONF_PHONE].strip(),
            }
            self._client = TataIraClient(
                async_get_clientsession(self.hass),
                device_id=self._device_id,
                api_key=self._data[CONF_API_KEY],
                client_secret=self._data[CONF_CLIENT_SECRET],
            )
            try:
                self._ref_id, self._user_type = await self._client.request_otp(
                    self._data[CONF_COUNTRY_CODE], self._data[CONF_PHONE]
                )
            except TataIraError as err:
                _LOGGER.warning("Tata iRA OTP request failed: %s", err)
                errors["base"] = "otp_request_failed"
            else:
                return await self.async_step_otp()

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): str,
                vol.Required(CONF_CLIENT_SECRET): str,
                vol.Required(CONF_PHONE): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_otp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._client is not None:
            try:
                await self._client.verify_otp(
                    self._data[CONF_COUNTRY_CODE],
                    self._data[CONF_PHONE],
                    user_input[CONF_OTP].strip(),
                    self._ref_id,
                    self._user_type,
                )
                self._vins = await self._client.discover_vins()
            except TataIraError as err:
                _LOGGER.warning("Tata iRA OTP verify failed: %s", err)
                errors["base"] = "invalid_otp"
            else:
                if not self._vins:
                    errors["base"] = "no_vehicles"
                elif len(self._vins) == 1:
                    return await self._create_entry(self._vins[0])
                else:
                    return await self.async_step_vehicle()

        return self.async_show_form(
            step_id="otp",
            data_schema=vol.Schema({vol.Required(CONF_OTP): str}),
            errors=errors,
        )

    async def async_step_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._create_entry(user_input[CONF_VIRTUAL_ID])
        return self.async_show_form(
            step_id="vehicle",
            data_schema=vol.Schema(
                {vol.Required(CONF_VIRTUAL_ID): vol.In(self._vins)}
            ),
        )

    async def _create_entry(self, vid: str) -> ConfigFlowResult:
        await self.async_set_unique_id(str(vid))
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"Tata iRA ({vid})",
            data={
                **self._data,
                CONF_DEVICE_ID: self._device_id,
                CONF_ACCESS_TOKEN: self._client.access_token,
                CONF_REFRESH_TOKEN: self._client.refresh_token,
                CONF_VIRTUAL_ID: str(vid),
                CONF_VEHICLE_NAME: "Tata vehicle",
                CONF_REG: vid,
            },
        )

    # ------------------------------------------------------------------ #
    # reauth (triggered automatically when the stored refresh token stops
    # working - the only fields shown are a fresh OTP; x-api-key/client_secret
    # are reused from the existing config entry, not asked for again)
    # ------------------------------------------------------------------ #
    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._reauth_entry
        if user_input is not None and entry is not None:
            self._client = TataIraClient(
                async_get_clientsession(self.hass),
                device_id=entry.data.get(CONF_DEVICE_ID, self._device_id),
                api_key=entry.data[CONF_API_KEY],
                client_secret=entry.data[CONF_CLIENT_SECRET],
            )
            try:
                self._ref_id, self._user_type = await self._client.request_otp(
                    entry.data[CONF_COUNTRY_CODE], entry.data[CONF_PHONE]
                )
            except TataIraError as err:
                _LOGGER.warning("Tata iRA reauth OTP request failed: %s", err)
                errors["base"] = "otp_request_failed"
            else:
                return await self.async_step_reauth_otp()

        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema({}), errors=errors
        )

    async def async_step_reauth_otp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._reauth_entry
        if user_input is not None and entry is not None and self._client is not None:
            try:
                await self._client.verify_otp(
                    entry.data[CONF_COUNTRY_CODE],
                    entry.data[CONF_PHONE],
                    user_input[CONF_OTP].strip(),
                    self._ref_id,
                    self._user_type,
                )
            except TataIraError as err:
                _LOGGER.warning("Tata iRA reauth OTP verify failed: %s", err)
                errors["base"] = "invalid_otp"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data={
                        **entry.data,
                        CONF_ACCESS_TOKEN: self._client.access_token,
                        CONF_REFRESH_TOKEN: self._client.refresh_token,
                    },
                )

        return self.async_show_form(
            step_id="reauth_otp",
            data_schema=vol.Schema({vol.Required(CONF_OTP): str}),
            errors=errors,
        )
