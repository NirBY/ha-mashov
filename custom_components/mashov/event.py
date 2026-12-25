"""Separate update events for each selected source. No school content in entity state."""

from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN
from .data_selection import enabled_data

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    labels = await async_get_translations(hass, hass.config.language, "selector", {DOMAIN})
    async_add_entities(
        [
            MashovChange(entry, key, labels.get(f"component.mashov.selector.enabled_data.options.{key}", key))
            for key in enabled_data(entry.options)
        ]
    )


class MashovChange(EventEntity):
    _attr_should_poll = False
    _attr_event_types = ["updated"]
    _attr_icon = "mdi:bell-outline"

    def __init__(self, entry, key, label):
        self._entry = entry
        self._key = key
        self._attr_unique_id = f"mashov_{entry.entry_id}_updates_{key}"
        self._attr_name = f"Mashov · {entry.title} · {label}"
        self._attr_suggested_object_id = f"mashov_{entry.entry_id[-6:].lower()}_updates_{key}"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, f"mashov_update_{self._entry.entry_id}_{self._key}", self._updated)
        )

    @callback
    def _updated(self, student, count, assignments):
        if self._key not in enabled_data(self._entry.options):
            return
        attrs = {"dataset": self._key, "count": count}
        self._trigger_event("updated", attrs)
        self.async_write_ha_state()
        self.hass.bus.async_fire(
            "mashov_school_update",
            {
                **attrs,
                "entity_id": self.entity_id,
                "entry_id": self._entry.entry_id,
                "student": student,
                "assignments": assignments,
            },
        )
