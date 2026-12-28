"""Config flow for Simple Energy Management."""

from typing import Any

import probatio

from homeassistant import config_entries
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback, split_entity_id
from homeassistant.helpers import selector

from .const import (
    CONF_CAR_SOC_ENTITY,
    CONF_CHARGER_CHARGING_ENTITY,
    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
    CONF_CHARGER_ENERGY_ENTITY,
    CONF_CHARGER_POWER_ENTITY,
    CONF_GRID_POWER_ENTITY,
    CONF_INVERTER_POWER_ENTITY,
    CONF_P1_POWER_ENTITY,
    CONF_PHASES,
    DEFAULT_PHASES,
    DOMAIN,
)

SOURCE_DOMAINS: dict[str, Platform] = {
    CONF_P1_POWER_ENTITY: Platform.SENSOR,
    CONF_CHARGER_ENERGY_ENTITY: Platform.SENSOR,
    CONF_CHARGER_CURRENT_LIMIT_ENTITY: Platform.NUMBER,
    CONF_INVERTER_POWER_ENTITY: Platform.SENSOR,
    CONF_CHARGER_POWER_ENTITY: Platform.SENSOR,
    CONF_CHARGER_CHARGING_ENTITY: Platform.BINARY_SENSOR,
    CONF_CAR_SOC_ENTITY: Platform.SENSOR,
    CONF_GRID_POWER_ENTITY: Platform.SENSOR,
}

CAR_SOC_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(
        domain=[Platform.SENSOR], device_class=SensorDeviceClass.BATTERY
    )
)

GRID_POWER_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(
        domain=[Platform.SENSOR], device_class=SensorDeviceClass.POWER
    )
)


def _is_valid_source(hass: HomeAssistant, entity_id: str, domain: Platform) -> bool:
    """Return whether an entity exists and belongs to the expected domain."""
    return hass.states.get(entity_id) is not None and (
        split_entity_id(entity_id)[0] == domain
    )


def _source_schema() -> probatio.Schema:
    """Return the source selector schema shared by user and reconfigure steps."""
    power_selector = selector.EntitySelector(
        selector.EntitySelectorConfig(domain=[Platform.SENSOR], device_class="power")
    )
    energy_selector = selector.EntitySelector(
        selector.EntitySelectorConfig(domain=[Platform.SENSOR], device_class="energy")
    )
    return probatio.Schema(
        {
            probatio.Required(CONF_P1_POWER_ENTITY): power_selector,
            probatio.Required(CONF_CHARGER_ENERGY_ENTITY): energy_selector,
            probatio.Required(
                CONF_CHARGER_CURRENT_LIMIT_ENTITY
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=[Platform.NUMBER])
            ),
            probatio.Required(
                CONF_PHASES, default=str(DEFAULT_PHASES)
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value="1", label="1 phase (single-phase charger)"
                        ),
                        selector.SelectOptionDict(value="3", label="3 phases"),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            probatio.Optional(CONF_INVERTER_POWER_ENTITY): power_selector,
            probatio.Optional(CONF_CHARGER_POWER_ENTITY): power_selector,
            probatio.Optional(CONF_CHARGER_CHARGING_ENTITY): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=[Platform.BINARY_SENSOR])
            ),
            probatio.Optional(CONF_CAR_SOC_ENTITY): CAR_SOC_SELECTOR,
            probatio.Optional(CONF_GRID_POWER_ENTITY): GRID_POWER_SELECTOR,
        }
    )


class SimpleEnergyManagementConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Simple Energy Management."""

    VERSION = 1

    def _validate_sources(self, user_input: dict[str, Any]) -> dict[str, str]:
        """Validate that the selected source entities exist and fit their selectors."""
        errors: dict[str, str] = {}
        seen: set[str] = set()
        for key, domain in SOURCE_DOMAINS.items():
            entity_id: str = user_input.get(key, "")
            if not entity_id:
                continue
            if not _is_valid_source(self.hass, entity_id, domain):
                errors[key] = "invalid_source_entity"
                continue
            if entity_id in seen:
                errors["base"] = "duplicate_source_entity"
            seen.add(entity_id)
        return errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the source entities of the three source integrations."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_sources(user_input)
            if not errors:
                await self.async_set_unique_id(
                    ":".join(
                        user_input[key]
                        for key in (
                            CONF_P1_POWER_ENTITY,
                            CONF_CHARGER_ENERGY_ENTITY,
                            CONF_CHARGER_CURRENT_LIMIT_ENTITY,
                        )
                    )
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Simple Energy Management", data=user_input
                )

        return self.async_show_form(
            step_id="user", data_schema=_source_schema(), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of the source entities and charger phases."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = self._validate_sources(user_input)
            new_unique_id = ":".join(
                user_input[key]
                for key in (
                    CONF_P1_POWER_ENTITY,
                    CONF_CHARGER_ENERGY_ENTITY,
                    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
                )
            )
            existing = self.hass.config_entries.async_entry_for_domain_unique_id(
                DOMAIN, new_unique_id
            )
            if existing is not None and existing.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            if not errors:
                options = {
                    **entry.options,
                    CONF_CAR_SOC_ENTITY: user_input.get(CONF_CAR_SOC_ENTITY) or "",
                    CONF_GRID_POWER_ENTITY: user_input.get(CONF_GRID_POWER_ENTITY)
                    or "",
                }
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=new_unique_id,
                    data=dict(user_input),
                    options=options,
                    reload_even_if_entry_is_unchanged=False,
                )

        suggested_source: dict[str, Any]
        if user_input is None:
            suggested_source = dict(entry.data)
            for key in (CONF_CAR_SOC_ENTITY, CONF_GRID_POWER_ENTITY):
                if key in entry.options:
                    suggested_source[key] = entry.options[key]
        else:
            suggested_source = user_input
        suggested: dict[str, Any] = {
            key: value for key, value in suggested_source.items() if value
        }
        raw_phases = str(suggested_source.get(CONF_PHASES, DEFAULT_PHASES))
        suggested[CONF_PHASES] = (
            raw_phases if raw_phases in ("1", "3") else str(DEFAULT_PHASES)
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _source_schema(), suggested
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        _config_entry: config_entries.ConfigEntry,
    ) -> SimpleEnergyManagementOptionsFlow:
        """Return the options flow."""
        return SimpleEnergyManagementOptionsFlow()


class SimpleEnergyManagementOptionsFlow(OptionsFlowWithReload):
    """Change the optional EV battery SOC and grid power sensors."""

    OPTIONAL_SOURCES = (
        (CONF_CAR_SOC_ENTITY, CAR_SOC_SELECTOR),
        (CONF_GRID_POWER_ENTITY, GRID_POWER_SELECTOR),
    )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and store the optional source sensors."""
        errors: dict[str, str] = {}
        current = {
            key: self.config_entry.options.get(key, self.config_entry.data.get(key))
            for key, _ in self.OPTIONAL_SOURCES
        }
        if user_input is not None:
            for key, _ in self.OPTIONAL_SOURCES:
                entity_id: str = user_input.get(key, "")
                if entity_id and not _is_valid_source(
                    self.hass, entity_id, Platform.SENSOR
                ):
                    errors[key] = "invalid_source_entity"
            if not errors:
                data = {**self.config_entry.options}
                data.update(
                    {key: user_input.get(key, "") for key, _ in self.OPTIONAL_SOURCES}
                )
                return self.async_create_entry(title="", data=data)
        schema = probatio.Schema(
            {probatio.Optional(key): field for key, field in self.OPTIONAL_SOURCES}
        )
        suggested = {key: value for key, value in current.items() if value}
        if suggested:
            schema = self.add_suggested_values_to_schema(schema, suggested)
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
