"""Config flow for XCC Heat Pump Controller integration."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_IP_ADDRESS, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_CLEAN_UP_ENTITIES,
    CONF_DISABLED_PAGES,
    CONF_ENABLED_PAGES,
    CONF_ENTITY_TYPE,
    CONF_LANGUAGE,
    CONF_REGENERATE_ENTITY_IDS,
    CONF_SCAN_INTERVAL,
    DEFAULT_LANGUAGE,
    DEFAULT_PASSWORD,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DEFAULT_USERNAME,
    DOMAIN,
    ENTITY_TYPE_INTEGRATION,
    LANGUAGE_CZECH,
    LANGUAGE_ENGLISH,
)

from .entity_helpers import configured_language
from .pages import (
    ALWAYS_PAGES,
    MenuPage,
    parse_menu,
    selected_pages,
    selection_overrides,
)

CONF_PAGES = "pages"

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_IP_ADDRESS): str,
        vol.Optional(CONF_USERNAME, default=DEFAULT_USERNAME): str,
        vol.Optional(CONF_PASSWORD, default=DEFAULT_PASSWORD): str,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            vol.Coerce(int),
            vol.Range(min=10, max=3600),
        ),
        vol.Optional(CONF_LANGUAGE, default=DEFAULT_LANGUAGE): vol.In([
            LANGUAGE_ENGLISH,
            LANGUAGE_CZECH,
        ]),
        # Off by default so a remove+re-add of the integration preserves any
        # entity_ids still held in HA's ``deleted_entities`` registry (and
        # therefore the recorder history attached to those entity_id strings).
        # Tick to rewrite legacy IP-baked ids to the canonical ``xcc_*`` form.
        vol.Optional(CONF_REGENERATE_ENTITY_IDS, default=False): bool,
    },
)


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """
    # Import XCC client from the integration package
    try:
        from .xcc_client import XCCAuthError, XCCClient
    except ImportError as err:
        raise CannotConnect("XCC client library not available") from err

    ip_address = data[CONF_IP_ADDRESS]
    username = data[CONF_USERNAME]
    password = data[CONF_PASSWORD]

    # Test connection to XCC controller
    try:
        async with XCCClient(
            ip=ip_address,
            username=username,
            password=password,
        ) as client:
            # Try to fetch a basic page to validate connection
            await asyncio.wait_for(
                client.fetch_page("stavjed.xml"),
                timeout=DEFAULT_TIMEOUT,
            )
            # The controller's menu, for the page choice. Setup works without
            # it (the coordinator reads the menu again), so a failure here
            # only skips that step.
            try:
                menu = parse_menu(
                    await asyncio.wait_for(
                        client.fetch_page("main.xml"),
                        timeout=DEFAULT_TIMEOUT,
                    )
                )
            except XCCAuthError:
                raise
            except Exception:  # noqa: BLE001 - optional step
                _LOGGER.debug("Could not read main.xml for the page choice")
                menu = []
    except XCCAuthError as err:
        raise InvalidAuth("Controller refused the credentials") from err
    except TimeoutError as err:
        raise CannotConnect("Connection timeout") from err
    except aiohttp.ClientError as err:
        raise CannotConnect("Connection failed") from err
    except Exception as err:
        _LOGGER.exception("Unexpected error connecting to XCC controller")
        raise CannotConnect("Unexpected error") from err

    # Return info that you want to store in the config entry.
    return {
        "title": f"XCC Controller ({ip_address})",
        "ip_address": ip_address,
        "username": username,
        "password": password,
        "scan_interval": data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        "menu": menu,
    }


def _pages_field(
    menu: list[MenuPage], options: dict[str, Any], english: bool
) -> dict[Any, Any]:
    """The multi-select of menu pages, ticked as they are read now."""
    choices = {
        page.url: page.label(english)
        for page in menu
        if page.url not in ALWAYS_PAGES
    }
    ticked = [p.url for p in selected_pages(menu, options) if p.url in choices]
    return {vol.Optional(CONF_PAGES, default=ticked): cv.multi_select(choices)}


class XCCConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for XCC Heat Pump Controller."""

    VERSION = 1
    # 2: registry names written by older versions cleared (async_migrate_entry).
    # 3: undocumented switches disabled once (async_setup_entry: it needs the
    #    first poll to know which they are).
    # 4: entities of pages no longer read removed once (async_setup_entry).
    MINOR_VERSION = 4

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return XCCOptionsFlowHandler()

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                info = await validate_input(self.hass, user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                # Check if already configured
                await self.async_set_unique_id(user_input[CONF_IP_ADDRESS])
                self._abort_if_unique_id_configured()

                # Force entity type to integration (MQTT option removed)
                config_data = user_input.copy()
                config_data[CONF_ENTITY_TYPE] = ENTITY_TYPE_INTEGRATION
                self._title = info["title"]
                self._data = config_data
                self._menu = info["menu"]
                if not self._menu:
                    return self.async_create_entry(title=self._title, data=self._data)
                return await self.async_step_pages()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_pages(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Choose the controller pages to read; the ones in use are ticked."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._title,
                data=self._data,
                options=selection_overrides(self._menu, user_input[CONF_PAGES]),
            )
        english = self._data.get(CONF_LANGUAGE) != LANGUAGE_CZECH
        return self.async_show_form(
            step_id="pages",
            data_schema=vol.Schema(_pages_field(self._menu, {}, english)),
        )

    async def async_step_reauth(
        self,
        entry_data: dict[str, Any],
    ) -> ConfigFlowResult:
        """Start when the controller refuses the stored credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Ask for the credentials again and reload the entry with them."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            data = {**entry.data, **user_input}
            try:
                await validate_input(self.hass, data)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(entry, data=data)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME,
                        default=entry.data.get(CONF_USERNAME, DEFAULT_USERNAME),
                    ): str,
                    vol.Required(CONF_PASSWORD): str,
                },
            ),
            description_placeholders={"ip_address": entry.data[CONF_IP_ADDRESS]},
            errors=errors,
        )


class XCCOptionsFlowHandler(OptionsFlow):
    """Handle options for the XCC integration."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Show the single options step.

        ``regenerate_entity_ids`` is a one-shot: ``async_setup_entry`` sweeps
        the entity registry on the next reload and clears the flag. The page
        choice is stored as the differences from the controller's own verdict
        (``pages.selection_overrides``), so a circuit enabled on the
        controller later is picked up at the next reload without coming back
        here.
        """
        entry = self.config_entry
        coordinator = self.hass.data.get(DOMAIN, {}).get(entry.entry_id)
        menu: list[MenuPage] = list(getattr(coordinator, "menu", None) or [])
        if user_input is not None:
            options = dict(user_input)
            chosen = options.pop(CONF_PAGES, None)
            # CONF_CLEAN_UP_ENTITIES too: a cleanup put off by an incomplete
            # poll must survive an unrelated visit to Configure.
            for key in (CONF_ENABLED_PAGES, CONF_DISABLED_PAGES, CONF_CLEAN_UP_ENTITIES):
                if key in entry.options:
                    options[key] = entry.options[key]
            if chosen is not None:
                before = {p.url for p in selected_pages(menu, entry.options)}
                options.update(selection_overrides(menu, chosen))
                if {p.url for p in selected_pages(menu, options)} != before:
                    # Entities of the pages no longer read go at the reload.
                    options[CONF_CLEAN_UP_ENTITIES] = True
            return self.async_create_entry(title="", data=options)

        current_scan = self.config_entry.options.get(
            CONF_SCAN_INTERVAL,
            self.config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
        schema = vol.Schema(
            {
                vol.Optional(CONF_SCAN_INTERVAL, default=current_scan): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=10, max=3600),
                ),
                vol.Optional(
                    CONF_LANGUAGE,
                    default=configured_language(
                        self.config_entry.data,
                        self.config_entry.options,
                        DEFAULT_LANGUAGE,
                    ),
                ): vol.In([LANGUAGE_ENGLISH, LANGUAGE_CZECH]),
                vol.Optional(CONF_REGENERATE_ENTITY_IDS, default=False): bool,
                **(
                    _pages_field(
                        menu,
                        entry.options,
                        configured_language(entry.data, entry.options, DEFAULT_LANGUAGE)
                        != LANGUAGE_CZECH,
                    )
                    if menu
                    else {}
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""
