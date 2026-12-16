"""Config flow for Tata iRA — refresh token + API key/secret login.

The app's own phone+OTP login was dropped from this flow (2026-12-16): get_tata_token.py
already performs it once to produce a refresh token, API key and client secret, and this
flow (both initial setup and reauth) just takes those values directly — one path, not two.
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
    """Refresh token + API key/secret -> pick vehicle."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: TataIraClient | None = None
        self._device_id: str = str(uuid.uuid4())

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_token(user_input)

    async def async_step_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            vid = user_input[CONF_VIRTUAL_ID].strip()
            self._client = TataIraClient(
                async_get_clientsession(self.hass),
                device_id=self._device_id,
                refresh_token=user_input[CONF_REFRESH_TOKEN].strip(),
                api_key=user_input[CONF_API_KEY].strip(),
                client_secret=user_input[CONF_CLIENT_SECRET].strip(),
            )
            try:
                await self._client.refresh()
                await self._client.get_overview(vid)
            except TataIraError as err:
                # Logged (not just a generic UI error) so the actual backend response
                # body is visible in Home Assistant's logs even without debug logging
                # turned on - previously a failed login attempt here left nothing to
                # go on besides "Authentication failed", with no way to tell an expired
                # token apart from a key/secret mismatch without extra steps.
                _LOGGER.warning("Tata iRA setup failed: %s", err)
                errors["base"] = "invalid_auth"
            else:
                await self.async_set_unique_id(str(vid))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Tata iRA ({vid})",
                    data={
                        CONF_PHONE: "",
                        CONF_COUNTRY_CODE: DEFAULT_COUNTRY_CODE,
                        CONF_DEVICE_ID: self._device_id,
                        CONF_ACCESS_TOKEN: self._client.access_token,
                        CONF_REFRESH_TOKEN: self._client.refresh_token,
                        CONF_VIRTUAL_ID: str(vid),
                        CONF_API_KEY: user_input[CONF_API_KEY].strip(),
                        CONF_CLIENT_SECRET: user_input[CONF_CLIENT_SECRET].strip(),
                        CONF_VEHICLE_NAME: "Tata vehicle",
                        CONF_REG: vid,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_REFRESH_TOKEN): str,
                vol.Required(CONF_VIRTUAL_ID): str,
                vol.Required(CONF_API_KEY): str,
                vol.Required(CONF_CLIENT_SECRET): str,
            }
        )
        return self.async_show_form(step_id="token", data_schema=schema, errors=errors)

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
        if user_input is not None and self._reauth_entry is not None:
            vid = self._reauth_entry.data[CONF_VIRTUAL_ID]
            client = TataIraClient(
                async_get_clientsession(self.hass),
                device_id=self._reauth_entry.data.get(CONF_DEVICE_ID, self._device_id),
                refresh_token=user_input[CONF_REFRESH_TOKEN].strip(),
                api_key=user_input[CONF_API_KEY].strip(),
                client_secret=user_input[CONF_CLIENT_SECRET].strip(),
            )
            try:
                await client.refresh()
                await client.get_overview(vid)
            except TataIraError as err:
                _LOGGER.warning("Tata iRA reauth failed: %s", err)
                errors["base"] = "invalid_auth"
            else:
                return self.async_update_reload_and_abort(
                    self._reauth_entry,
                    data={
                        **self._reauth_entry.data,
                        CONF_ACCESS_TOKEN: client.access_token,
                        CONF_REFRESH_TOKEN: client.refresh_token,
                        CONF_API_KEY: user_input[CONF_API_KEY].strip(),
                        CONF_CLIENT_SECRET: user_input[CONF_CLIENT_SECRET].strip(),
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_REFRESH_TOKEN): str,
                vol.Required(CONF_API_KEY): str,
                vol.Required(CONF_CLIENT_SECRET): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
        )
