"""Mashov (Israeli school portal) integration: setup, services, scheduling and coordinator.

Each config entry is a "hub" (one Mashov login at one school) that may expose several
students. Data is cached on disk so entities come back immediately after a restart,
and refreshes run on a user-chosen schedule (daily, weekly or fixed interval).
"""

from __future__ import annotations

import asyncio
from collections import Counter
import contextlib
from datetime import datetime, time as dt_time, timedelta
from hashlib import sha256
import json
import logging
import time

from homeassistant.components import persistent_notification  # type: ignore
from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.core import (  # type: ignore
    HassJob,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady, ServiceValidationError  # type: ignore
from homeassistant.helpers import (
    config_validation as cv,  # type: ignore
    device_registry as dr,
    issue_registry as ir,  # type: ignore
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (  # type: ignore
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.service import async_register_admin_service  # type: ignore
from homeassistant.helpers.storage import Store  # type: ignore
from homeassistant.helpers.translation import async_get_translations  # type: ignore
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed  # type: ignore
from homeassistant.loader import async_get_integration  # type: ignore
from homeassistant.util import dt as dt_util  # type: ignore
import voluptuous as vol  # type: ignore

from .additional_data import CONF_ADDITIONAL_DATA, STUDENT_RESOURCES
from .approval_service import ANSWER_SCHEMA, SERVICE_ANSWER_SCHOOL_ACTIVITY, async_handle_answer
from .const import (
    CONF_API_BASE,
    CONF_HOMEWORK_DAYS_BACK,
    CONF_HOMEWORK_DAYS_FORWARD,
    CONF_MAX_ITEMS_IN_ATTRIBUTES,
    CONF_PASSWORD,
    CONF_SCHEDULE_DAY,
    CONF_SCHEDULE_DAYS,
    CONF_SCHEDULE_INTERVAL,
    CONF_SCHEDULE_TIME,
    CONF_SCHEDULE_TYPE,
    CONF_SCHOOL_ID,
    CONF_SCHOOL_NAME,
    CONF_USERNAME,
    CONF_YEAR,
    DEFAULT_API_BASE,
    DEFAULT_HOMEWORK_DAYS_BACK,
    DEFAULT_HOMEWORK_DAYS_FORWARD,
    DEFAULT_SCHEDULE_DAY,
    DEFAULT_SCHEDULE_INTERVAL,
    DEFAULT_SCHEDULE_TIME,
    DEFAULT_SCHEDULE_TYPE,
    DOMAIN,
    PLATFORMS,
)
from .data_schedule import (
    CONF_DATA_SCHEDULES,
    CONF_STUDENT_SCHEDULES,
    DATA_SCHEDULES_SCHEMA,
    SHARED_DATA,
    STUDENT_SCHEDULES_SCHEMA,
    merge_partial_data,
    schedule_groups,
    student_schedule_groups,
)
from .data_selection import (
    APPROVALS_DISPLAY_OPTIONS,
    CONF_ALLOW_APPROVAL_ANSWERS,
    CONF_ENABLED_DATA,
    CONF_MAILBOX_ATTACHMENT_MAX_MB,
    CONF_MAILBOX_ATTACHMENTS,
    CONF_MAILBOX_FULL_CONTENT,
    CONF_MAILBOX_LIMIT,
    DATA_KEYS,
    DEFAULT_MAILBOX_LIMIT,
    MAX_MAILBOX_ATTACHMENT_MAX_MB,
    MIN_MAILBOX_ATTACHMENT_MAX_MB,
    attachment_max_bytes,
    attachments_enabled,
    cached_selection,
    enabled_data,
    filter_cached_data,
    mailbox_option_errors,
    merge_selection_options,
)
from .live_dashboard import DEFAULT_DASHBOARD, STUDENT_ENTITY_KEYS, async_save_live_dashboard
from .mail_attachments import AttachmentStore, async_clear_entry_media, async_clear_legacy_entry_media
from .mashov_client import (
    MashovAuthError,
    MashovClient,
    MashovError,
    MashovPasswordChangeRequiredError,
    configured_school_year,
)
from .notifications import (
    CONF_NOTIFICATION_INTERVAL,
    CONF_NOTIFICATION_REFRESH,
    DEFAULT_NOTIFICATION_REFRESH,
    MAX_NOTIFICATION_INTERVAL,
    MIN_NOTIFICATION_INTERVAL,
    NotificationWatcher,
    notifications_store,
)
from .pending_auth import take_pending_auth
from .reporting import is_internal_error, issue_report_url, technical_log
from .school_permissions import (
    CHECK_MODES,
    CONF_PERMISSION_CHECK,
    CONF_PERMISSION_TIME,
    DEFAULT_CHECK_TIME,
    schedule_permission_check,
)

_LOGGER = logging.getLogger(__name__)

# Notification policy
# -------------------
# Every hub has a single persistent notification slot (same notification_id), so a
# newer problem replaces the older one and a successful refresh dismisses it.
# Bug-report links are only offered for internal (programming) errors, never for
# normal account, network or Mashov API failures (see reporting.is_internal_error).
_ISSUE_NOTIFICATION_KEY = "issue"
# hass.data[DOMAIN] key: entry IDs whose next setup must log in at once (their credentials changed).
_CREDENTIALS_CHANGED = "credentials_changed"
# Coordinator data key: data type (or "<student id>/<data type>") -> when it last completed a refresh.
COMPLETED_AT = "completed_at"


def _issue_notification_id(entry: ConfigEntry) -> str:
    """Return the per-hub notification id shared by all issue notifications."""
    return f"{DOMAIN}_{entry.entry_id}_{_ISSUE_NOTIFICATION_KEY}"


def _async_show_issue_notification(
    hass: HomeAssistant, entry: ConfigEntry, title: str, message: str, *, error=None
) -> None:
    """Create/replace the hub's notification; append report links for internal errors.

    For internal errors a sanitized technical log is recorded (last 20 per hub, kept
    in memory and exported via diagnostics) and embedded in a prefilled GitHub issue
    link. The user must review and submit manually; nothing is sent automatically.
    """
    if is_internal_error(error):
        logs = hass.data.setdefault(DOMAIN, {}).setdefault("report_logs", {}).setdefault(entry.entry_id, [])
        logs.append(technical_log(error, title))
        del logs[:-20]  # bound memory and URL length: keep only the 20 most recent entries
        message += (
            "\n\nAn unexpected internal error was detected."
            f"\n\n[Review a bug report on GitHub]({issue_report_url(title)})"
            f"\n\n[Review a bug report with technical logs]({issue_report_url(title, logs)})"
            "\n\nTechnical logs include error types, timestamps and integration code locations only; "
            "exception text, credentials, student data and raw HA logs are excluded. "
            "For an attachment, open [Mashov settings](/config/integrations/integration/mashov), "
            "choose the affected hub, download diagnostics from its menu and attach the file to GitHub. "
            "Review the report and attachments before submitting. Nothing is submitted automatically."
        )
    persistent_notification.async_create(
        hass,
        message,
        title=title,
        notification_id=_issue_notification_id(entry),
    )


def _async_show_password_change_notification(
    hass: HomeAssistant, entry: ConfigEntry, exc: MashovPasswordChangeRequiredError
) -> None:
    """Tell the user to change the password on the Mashov site (not a bug; no report links)."""
    message = (
        f"Mashov requires a password change before it can log in for **{entry.title}**.\n\n"
        "The integration will keep the last successful data until this is resolved.\n\n"
        f"[Open Mashov login page]({exc.login_url})"
    )
    _async_show_issue_notification(hass, entry, "Mashov password change required", message)


def _async_show_error_notification(hass: HomeAssistant, entry: ConfigEntry, title: str, error: Exception | str) -> None:
    """Show a refresh failure: internal errors get report links, transient ones a retry hint.

    Callers decide *when* to notify (first failure without cache, third consecutive
    failure, or once per internal error); this only chooses the wording.
    """
    if is_internal_error(error):
        message = "Mashov encountered an unexpected internal error while processing data. Cached data is retained when available."
    else:
        message = f"Mashov could not refresh **{entry.title}**. Check connectivity and Mashov availability; a later refresh will retry."
    _async_show_issue_notification(hass, entry, title, message, error=error)


def _async_show_auth_notification(
    hass: HomeAssistant,
    entry: ConfigEntry,
    error: Exception | str,
    login_url: str | None = None,
) -> None:
    """Ask the user to fix the hub credentials; shown on every auth failure (not a bug)."""
    message = (
        f"Mashov could not authenticate for **{entry.title}**.\n\n"
        "The integration will keep the last successful data until this is resolved, if cached data is available.\n\n"
        f"Error: `{error}`\n\n"
        "Update the hub credentials in **Settings -> Devices & Services -> Mashov -> Configure**."
    )
    if login_url:
        message += f"\n\n[Open Mashov login page]({login_url})"
    _async_show_issue_notification(hass, entry, "Mashov authentication failed", message)


def _async_clear_issue_notification(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Dismiss the hub's issue notification (after a successful refresh or hub removal)."""
    persistent_notification.async_dismiss(hass, _issue_notification_id(entry))


def _closed_issue_id(entry_id: str, key: str) -> str:
    """Repairs issue id for one data type that was switched off because the school closed it."""
    return f"closed_feature_{entry_id}_{key}"


async def _async_data_labels(hass: HomeAssistant, keys) -> dict[str, str]:
    """Translated data-type names from the selector strings (current language, then English)."""
    labels: dict[str, str] = {}
    for language in dict.fromkeys((hass.config.language, "en")):
        translations = await async_get_translations(hass, language, "selector", [DOMAIN])
        for key in keys:
            label = translations.get(f"component.{DOMAIN}.selector.enabled_data.options.{key}")
            if label and key not in labels:
                labels[key] = label
    return {key: labels.get(key, key) for key in keys}


async def async_retire_data_types(hass: HomeAssistant, entry: ConfigEntry, keys) -> None:
    """Stop fetching data types the school stopped serving: notify, then persist the opt-out.

    The opt-out is stored in the hub's selected data, so it survives restarts and shows
    as unchecked in Configure. Selecting the data type again clears the notice and fetches.
    """
    if hass.config_entries.async_get_entry(entry.entry_id) is None:
        return
    current = entry.options
    keys = [key for key in keys if key in enabled_data(current)]
    if not keys:
        return
    labels = await _async_data_labels(hass, keys)
    for key in keys:
        ir.async_create_issue(
            hass,
            DOMAIN,
            _closed_issue_id(entry.entry_id, key),
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="closed_feature",
            translation_placeholders={"hub": entry.title, "feature": labels[key]},
        )
    _LOGGER.warning(
        "Mashov stopped fetching %s for %s: the school returned HTTP 5xx on several separate refreshes",
        ", ".join(keys),
        entry.title,
    )
    remaining = [key for key in enabled_data(current) if key not in keys]
    hass.config_entries.async_update_entry(
        entry, options=merge_selection_options(current, {CONF_ENABLED_DATA: remaining})
    )


# Optional YAML block (`mashov:` in configuration.yaml). Values here override the UI
# options for every hub (see _async_setup_scheduler); ALLOW_EXTRA lets HA's full
# config pass through this top-level schema.
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional(CONF_SCHEDULE_TYPE): vol.In(["daily", "weekly", "interval"]),
                vol.Optional(CONF_SCHEDULE_TIME): str,
                vol.Optional(CONF_SCHEDULE_DAY): vol.All(int, vol.Range(min=0, max=6)),
                vol.Optional(CONF_SCHEDULE_DAYS): [vol.All(int, vol.Range(min=0, max=6))],
                vol.Optional(CONF_SCHEDULE_INTERVAL): vol.All(int, vol.Range(min=5, max=1440)),
                vol.Optional(CONF_HOMEWORK_DAYS_BACK): vol.All(int, vol.Range(min=0, max=60)),
                vol.Optional(CONF_HOMEWORK_DAYS_FORWARD): vol.All(int, vol.Range(min=1, max=120)),
                vol.Optional(CONF_API_BASE): str,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Store optional YAML options and register domain-wide services.

    Services are registered here (once per HA start), not per entry, so they exist
    even when no hub has loaded yet.
    """
    hass.data.setdefault(DOMAIN, {})
    yaml_conf = config.get(DOMAIN) or {}
    hass.data[DOMAIN]["yaml_options"] = yaml_conf
    if yaml_conf:
        _LOGGER.info("Loaded YAML options for Mashov: %s", {k: yaml_conf.get(k) for k in yaml_conf})
    else:
        _LOGGER.debug("No YAML options provided for Mashov")
    _async_register_services(hass)
    if {"frontend", "http"}.issubset(hass.config.components):
        from .dashboard_frontend import async_setup_dashboard_frontend

        await async_setup_dashboard_frontend(hass)
    if "http" in hass.config.components and not hass.data[DOMAIN].get("attachment_view"):
        from .mail_attachments import MashovAttachmentView

        hass.http.register_view(MashovAttachmentView())
        hass.data[DOMAIN]["attachment_view"] = True
    if {"frontend", "http", "websocket_api"}.issubset(hass.config.components):
        from .schedule_panel import async_setup_panel

        await async_setup_panel(hass)
    return True


def _int_in(lo: int, hi: int):
    """Validator: coerce to int (service UIs may send strings) and check the range."""
    return vol.All(vol.Coerce(int), vol.Range(min=lo, max=hi))


# --- Service schemas ---
# refresh_now: without entry_id every loaded hub is refreshed.
REFRESH_NOW_SCHEMA = vol.Schema({vol.Optional("entry_id"): cv.string})
# set_options: same ranges as the Configure UI. REMOVE_EXTRA silently drops unknown
# keys (e.g. from older automations) instead of failing the call or storing them.
# schedule_days is deduplicated and sorted; legacy schedule_day is still accepted.
SET_OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
        vol.Optional("automatic_school_year"): cv.boolean,
        vol.Optional("mcp_enabled"): cv.boolean,
        vol.Optional("mcp_manage"): cv.boolean,
        vol.Optional(CONF_MAX_ITEMS_IN_ATTRIBUTES): _int_in(10, 500),
        vol.Optional(CONF_ADDITIONAL_DATA): vol.All(cv.ensure_list, [vol.In(STUDENT_RESOURCES)]),
        vol.Optional(CONF_ENABLED_DATA): vol.All(cv.ensure_list, [vol.In(DATA_KEYS)]),
        vol.Optional(CONF_MAILBOX_FULL_CONTENT): cv.boolean,
        vol.Optional(CONF_MAILBOX_LIMIT): _int_in(1, 50),
        vol.Optional(CONF_MAILBOX_ATTACHMENTS): cv.boolean,
        vol.Optional(CONF_MAILBOX_ATTACHMENT_MAX_MB): _int_in(
            MIN_MAILBOX_ATTACHMENT_MAX_MB, MAX_MAILBOX_ATTACHMENT_MAX_MB
        ),
        vol.Optional(CONF_ALLOW_APPROVAL_ANSWERS): cv.boolean,
        **{vol.Optional(key): cv.boolean for key in APPROVALS_DISPLAY_OPTIONS},
        vol.Optional(CONF_SCHEDULE_TYPE): vol.In(["daily", "weekly", "interval"]),
        vol.Optional(CONF_SCHEDULE_TIME): vol.Match(r"^([01]?[0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$"),
        vol.Optional(CONF_SCHEDULE_DAY): _int_in(0, 6),
        vol.Optional(CONF_SCHEDULE_DAYS): vol.All(
            cv.ensure_list, [_int_in(0, 6)], vol.Length(min=1), lambda days: sorted(set(days))
        ),
        vol.Optional(CONF_SCHEDULE_INTERVAL): _int_in(5, 1440),
        vol.Optional(CONF_DATA_SCHEDULES): DATA_SCHEDULES_SCHEMA,
        vol.Optional(CONF_STUDENT_SCHEDULES): STUDENT_SCHEDULES_SCHEMA,
        vol.Optional(CONF_HOMEWORK_DAYS_BACK): _int_in(0, 60),
        vol.Optional(CONF_HOMEWORK_DAYS_FORWARD): _int_in(1, 120),
        vol.Optional(CONF_API_BASE): vol.Match(r"^https?://"),
        vol.Optional(CONF_NOTIFICATION_REFRESH): cv.boolean,
        vol.Optional(CONF_PERMISSION_CHECK): vol.In(CHECK_MODES),
        vol.Optional(CONF_PERMISSION_TIME): vol.Match(r"^([01]?[0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$"),
        vol.Optional(CONF_NOTIFICATION_INTERVAL): _int_in(MIN_NOTIFICATION_INTERVAL, MAX_NOTIFICATION_INTERVAL),
    },
    extra=vol.REMOVE_EXTRA,
)

# create_live_dashboard: per-student overrides. Empty/None values mean "use the
# auto-detected entity"; unknown keys are dropped. Entity slots come from
# live_dashboard.STUDENT_ENTITY_KEYS so both stay in sync.
_OPTIONAL_ENTITY = vol.Any(None, "", cv.entity_id)
LIVE_STUDENT_SCHEMA = vol.Schema(
    {
        vol.Optional("name"): vol.Any(None, cv.string),
        vol.Optional("emoji"): vol.Any(None, cv.string),
        vol.Optional("label"): vol.Any(None, cv.string),
        vol.Optional("person"): _OPTIONAL_ENTITY,
        vol.Optional("viewers"): vol.Any(None, vol.All(cv.ensure_list, [cv.entity_id])),
        vol.Optional("next_school_day"): cv.boolean,
        # "#RRGGBB" or [r, g, b]; values are fully validated later in live_dashboard._accent.
        vol.Optional("accent"): vol.Any(None, cv.string, vol.All(list, vol.Length(min=3, max=3))),
        **{vol.Optional(key): _OPTIONAL_ENTITY for key in STUDENT_ENTITY_KEYS},
    },
    extra=vol.REMOVE_EXTRA,
)
CREATE_LIVE_DASHBOARD_SCHEMA = vol.Schema(
    {
        vol.Optional("dashboard", default=DEFAULT_DASHBOARD): cv.string,
        vol.Optional("title"): vol.Any(None, cv.string),
        vol.Optional("family"): vol.Any(None, vol.All(cv.ensure_list, [cv.entity_id])),
        vol.Optional("overwrite", default=False): cv.boolean,
        vol.Optional("homework_days", default=3): _int_in(1, 14),
        vol.Optional("students"): vol.Any(None, vol.All(cv.ensure_list, [LIVE_STUDENT_SCHEMA])),
    }
)


_SERVICE_OPTION_ERRORS = {
    "mailbox_required": "Select mailbox before enabling full message content",
    "full_content_required": "Select mailbox and enable full content before enabling attachments",
    "approvals_required": "Select parent approvals before allowing answers",
}


async def _require_admin_user(hass: HomeAssistant, call: ServiceCall, message: str) -> None:
    """Calls without a user (automations, scripts) are refused too."""
    user = await hass.auth.async_get_user(call.context.user_id) if call.context.user_id else None
    if user is None or not user.is_admin:
        raise ServiceValidationError(message)


def _async_register_services(hass: HomeAssistant) -> None:
    """Register domain services once; handlers resolve entries at call time."""

    async def _handle_refresh(call: ServiceCall):
        """Refresh one hub or all loaded hubs; an unknown/unloaded entry_id is a no-op."""
        entry_id = call.data.get("entry_id")
        tasks = []
        if entry_id:
            ce = hass.data[DOMAIN].get(entry_id)
            if isinstance(ce, dict) and "coordinator" in ce:
                tasks.append(ce["coordinator"].async_request_refresh())
        else:
            # hass.data[DOMAIN] also holds non-entry keys (yaml_options, report_logs).
            for maybe_entry in hass.data.get(DOMAIN, {}).values():
                if isinstance(maybe_entry, dict) and "coordinator" in maybe_entry:
                    tasks.append(maybe_entry["coordinator"].async_request_refresh())
        if tasks:
            await asyncio.gather(*tasks)

    # Service: set_options - allows updating options without Configure UI
    async def _handle_set_options(call: ServiceCall):
        """Merge the given options into a hub; the update listener then reloads or reschedules.

        Unlike refresh_now, the entry does not need to be loaded when entry_id is given.
        """
        payload = dict(call.data or {})
        entry_id = payload.pop("entry_id", None)
        if entry_id:
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry is None or entry.domain != DOMAIN:
                raise ServiceValidationError(f"Unknown Mashov entry_id: {entry_id}")
        else:
            entries = hass.config_entries.async_entries(DOMAIN)
            if not entries:
                raise ServiceValidationError("No Mashov hub is configured")
            if len(entries) > 1:
                _LOGGER.warning(
                    "set_options without entry_id targets the first loaded hub; specify entry_id with multiple hubs"
                )
            # Legacy calls target the first loaded hub. Explicit entry_id selects any hub.
            # Iterating hass.data[DOMAIN] keys (insertion order = load order) picks the
            # first *loaded* entry; fall back to the first configured one if none loaded.
            entry = next(
                (candidate for key in hass.data.get(DOMAIN, {}) for candidate in entries if candidate.entry_id == key),
                entries[0],
            )
        _, errors = mailbox_option_errors(payload, entry.options)
        if errors:
            raise ServiceValidationError(_SERVICE_OPTION_ERRORS[next(iter(errors.values()))])
        if "mcp_enabled" in payload or "mcp_manage" in payload:
            await _require_admin_user(hass, call, "Only an authenticated administrator can change Mashov MCP exposure")
        if payload.get(CONF_ALLOW_APPROVAL_ANSWERS):
            # An automation must not grant itself write access to Mashov.
            await _require_admin_user(hass, call, "Only an authenticated administrator can allow answering approvals")
        opts = merge_selection_options(entry.options, payload)
        # Legacy schedule_day is promoted to a one-element schedule_days, and the old
        # key is never stored alongside the list (mirrors the setup-time migration).
        if CONF_SCHEDULE_DAY in payload and CONF_SCHEDULE_DAYS not in payload:
            opts[CONF_SCHEDULE_DAYS] = [payload[CONF_SCHEDULE_DAY]]
        if CONF_SCHEDULE_DAYS in opts:
            opts.pop(CONF_SCHEDULE_DAY, None)
        hass.config_entries.async_update_entry(entry, options=opts)
        _LOGGER.info("Options updated via service for entry %s: %s", entry.title, list(payload.keys()))

    async def _handle_create_live_dashboard(call: ServiceCall) -> ServiceResponse:
        """Write the generated Lovelace dashboard; returns a summary when a response is requested."""
        return await async_save_live_dashboard(hass, dict(call.data))

    async def _handle_answer_school_activity(call: ServiceCall):
        await _require_admin_user(hass, call, "Only an authenticated administrator can submit parent answers")
        await async_handle_answer(hass, call)

    hass.services.async_register(DOMAIN, "refresh_now", _handle_refresh, schema=REFRESH_NOW_SCHEMA)

    async def _handle_check_access(call: ServiceCall) -> ServiceResponse:
        """Run the scheduled check on demand and verify enabled read tools as the caller."""
        await _require_admin_user(hass, call, "Checking access requires a signed-in administrator")
        results = []
        for entry in hass.config_entries.async_entries(DOMAIN):
            if call.data.get("entry_id") not in (None, entry.entry_id):
                continue
            coordinator = hass.data[DOMAIN].get(entry.entry_id, {}).get("coordinator")
            if not coordinator:
                continue
            manage = entry.options.get("mcp_enabled") and entry.options.get("mcp_manage")
            checked = False if manage else await coordinator.async_check_permissions(manual=True)
            result = {
                "checked": checked,
                "school_blocked": sorted(coordinator.client.school_blocked),
                "writes_enabled": bool(entry.options.get(CONF_ALLOW_APPROVAL_ANSWERS)),
                "tools": "disabled",
            }
            if entry.options.get("mcp_enabled"):
                from .llm_api import async_check_tools

                result["tools"] = await async_check_tools(hass, entry.entry_id, call.context, manage=manage)
                if manage:
                    result["checked"] = result["tools"]["permission_check"]
                    result["school_blocked"] = sorted(coordinator.client.school_blocked)
            results.append(result)
        if not results:
            raise ServiceValidationError("No matching Mashov hub is loaded")
        return {"hubs": results}

    async_register_admin_service(
        hass,
        DOMAIN,
        "check_access",
        _handle_check_access,
        schema=REFRESH_NOW_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    # Admin-only: the one service that writes to Mashov (a parent's answer to an activity).
    # It also needs the hub option allow_approval_answers, which is off by default.
    async_register_admin_service(
        hass, DOMAIN, SERVICE_ANSWER_SCHOOL_ACTIVITY, _handle_answer_school_activity, schema=ANSWER_SCHEMA
    )
    # Admin-only: set_options can change api_base (where the stored credentials are sent),
    # enable sources that mark mail read, and widen what is exposed. Calls without a user
    # (automations, scripts) are still allowed by Home Assistant.
    async_register_admin_service(hass, DOMAIN, "set_options", _handle_set_options, schema=SET_OPTIONS_SCHEMA)
    # Admin-only: it creates/overwrites a dashboard in HA's Lovelace storage, which
    # non-admin users must not be able to do. Response is optional so it also works
    # from automations/scripts that do not ask for one.
    async_register_admin_service(
        hass,
        DOMAIN,
        "create_live_dashboard",
        _handle_create_live_dashboard,
        schema=CREATE_LIVE_DASHBOARD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )


async def _async_attachment_store(hass: HomeAssistant, entry: ConfigEntry):
    """Attachment downloads only exist with mailbox, full content and their own opt-in.

    Without them, files stored while the option was on are removed.
    """
    max_bytes = attachment_max_bytes(entry.options)
    if max_bytes:
        await async_clear_legacy_entry_media(hass, entry.entry_id)
        return AttachmentStore(hass, entry.entry_id, max_bytes)
    await async_clear_entry_media(hass, entry.entry_id)
    return None


async def _async_abandon_setup(hass: HomeAssistant, entry: ConfigEntry, client) -> None:
    """Undo a failed setup: HA will not call unload, so services and MCP must not see this hub."""
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    await client.async_close()


def _fetch_settings_changed(cached_data: dict, options) -> bool:
    """True when the cache was fetched with a different selection or mailbox scope."""
    return (
        cached_selection(cached_data) != set(enabled_data(options))
        or bool(cached_data.get(CONF_MAILBOX_FULL_CONTENT, False))
        != bool(options.get(CONF_MAILBOX_FULL_CONTENT, False))
        or cached_data.get(CONF_MAILBOX_LIMIT, DEFAULT_MAILBOX_LIMIT)
        != options.get(CONF_MAILBOX_LIMIT, DEFAULT_MAILBOX_LIMIT)
        or bool(cached_data.get(CONF_MAILBOX_ATTACHMENTS, False)) != attachments_enabled(options)
    )


def _mailbox_client_changed(options, client) -> bool:
    """True when mailbox settings baked into the client differ from the options."""
    return (
        bool(options.get(CONF_MAILBOX_FULL_CONTENT, False)) != client.mailbox_full_content
        or options.get(CONF_MAILBOX_LIMIT, DEFAULT_MAILBOX_LIMIT) != client.mailbox_limit
        or attachment_max_bytes(options) != getattr(client.attachment_store, "max_bytes", None)
    )


def _frozen_school_year(hass: HomeAssistant, entry: ConfigEntry):
    """Keep a turned-off automatic year from following the calendar on hubs that never stored one.

    Returns None while the automatic school year is on (the client then picks the
    current Mashov year). When it is off and no year was stored, today's year is
    persisted once so the hub stays on it after the calendar rolls over.
    """
    data = dict(entry.data)
    year = configured_school_year(data, entry.options)
    if year is not None and not data.get(CONF_YEAR):
        data[CONF_YEAR] = year
        hass.config_entries.async_update_entry(entry, data=data)
    return year


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up one hub: restore cache, build client/coordinator, maybe refresh, schedule.

    Setup error mapping (only when there is no cached data to fall back on):
    - auth / password-change errors raised by the login (client.async_init)
      -> ConfigEntryError (no retry loop; the user must act)
    - anything else, including coordinator UpdateFailed (which HA already turns into
      ConfigEntryNotReady) -> ConfigEntryNotReady (HA retries setup with backoff)
    With cached data, setup always succeeds and entities show the cache marked stale.
    """
    # Use the manifest metadata Home Assistant already loaded; no file I/O in the event loop.
    try:
        version = (await async_get_integration(hass, DOMAIN)).version
    except Exception as e:
        _LOGGER.debug("Version discovery failed: %s", e)
        version = None
    if version:
        _LOGGER.info("Setting up Mashov integration v%s for entry: %s", version, entry.title)
    else:
        _LOGGER.info("Setting up Mashov integration for entry: %s", entry.title)

    hass.data.setdefault(DOMAIN, {})
    _async_sync_llm_api(hass, entry)

    # Preserve exactly what older hubs (including v1.0.7+) fetched. New sources
    # are never added to the frozen historical default during an upgrade.
    if CONF_ENABLED_DATA not in entry.options:
        hass.config_entries.async_update_entry(entry, options=merge_selection_options(entry.options, {}))

    # Extra diagnostics to understand why Configure button may not appear
    try:
        yaml_present = bool(hass.data.get(DOMAIN, {}).get("yaml_options"))
        _LOGGER.debug(
            "ConfigEntry meta: id=%s title='%s' source=%s domain=%s supports_options=%s yaml_present=%s",
            getattr(entry, "entry_id", ""),
            getattr(entry, "title", ""),
            getattr(entry, "source", ""),
            getattr(entry, "domain", ""),
            getattr(entry, "supports_options", None),
            yaml_present,
        )
        import sys  # local import to avoid unused-import when stripped by HA

        has_options_flow = hasattr(sys.modules[__name__], "async_get_options_flow")
        _LOGGER.debug("Module has async_get_options_flow: %s", has_options_flow)
        # Always log a concise INFO so it's visible even without DEBUG
        _LOGGER.info(
            "Mashov entry meta: source=%s, has_options_flow=%s, yaml_present=%s",
            getattr(entry, "source", ""),
            has_options_flow,
            yaml_present,
        )
    except Exception as e:
        _LOGGER.debug("Failed to log ConfigEntry diagnostics: %s", e)

    # Normalize entry title: "<school_name> (<school_id>)"
    data = entry.data
    school_id = data.get(CONF_SCHOOL_ID, "")
    school_name = data.get(CONF_SCHOOL_NAME, "")
    expected_title = f"{school_name} ({school_id})" if school_name else f"{school_id}"
    if entry.title and school_id and entry.title.strip() != expected_title.strip():
        _LOGGER.info("Updating hub title: '%s' -> '%s'", entry.title, expected_title)
        hass.config_entries.async_update_entry(entry, title=expected_title)

    # Set up simple cache store per entry to avoid immediate API calls on startup.
    # Layout: {"last_refresh_ts": epoch seconds, "data": coordinator data,
    #          "auth": client session (cookies/CSRF token/session_year)}.
    # Removed in async_remove_entry since it holds session cookies and student data.
    store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.cache")
    cached: dict | None = None
    try:
        cached = await store.async_load()
        if isinstance(cached, dict) and cached.get("data"):
            _LOGGER.debug("Loaded cached data for entry %s (ts=%s)", entry.entry_id, cached.get("last_refresh_ts"))
    except Exception as e:
        _LOGGER.debug("No cache available for entry %s: %s", entry.entry_id, e)

    # Apply opt-outs on disk before authentication or network requests. A failed
    # refresh must never leave disabled records or message bodies in our cache.
    # Preserve metadata for data still retained, and remove claims about purged
    # records so re-enabling them forces a fetch after a failed attempt/restart.
    if isinstance(cached, dict) and cached.get("data"):
        filtered = filter_cached_data(cached["data"], entry.options)
        # Pictures are memory-only; a status map stored by an earlier build would claim
        # pictures this process does not have.
        filtered.pop("picture", None)
        if filtered != cached["data"]:
            cached = {**cached, "data": filtered}
            try:
                await store.async_save(cached)
            except Exception as err:
                raise ConfigEntryNotReady("Could not remove disabled data from the Mashov cache") from err

    # Restore the saved Mashov session so a restart does not force a new login.
    # The client needs to know which school year a session was opened for, so it
    # does not reuse a session from a different year.
    saved_auth = cached.get("auth") if isinstance(cached, dict) else None
    if (
        isinstance(saved_auth, dict)
        and (saved_auth.get("csrf_token") or saved_auth.get("cookies"))
        and "session_year" not in saved_auth
    ):
        # Back-compat: older caches stored the school year alongside students, not in auth.
        cached_students = (cached.get("data") or {}).get("students") or []
        if cached_students and cached_students[0].get("year"):
            saved_auth = {**saved_auth, "session_year": cached_students[0]["year"]}
    # A new hub reuses the login its credential check just made (as HA's private
    # device), instead of a second password login and "new device" email.
    pending_auth = take_pending_auth(hass, data[CONF_SCHOOL_ID], data[CONF_USERNAME])
    if pending_auth and not (
        isinstance(saved_auth, dict) and any(saved_auth.get(key) for key in ("csrf_token", "cookies", "device_auth"))
    ):
        saved_auth = pending_auth

    async def _save_auth(auth):
        # Save a new/revoked device pass even if the subsequent data fetch fails.
        current = await store.async_load()
        current = dict(current) if isinstance(current, dict) else {}
        current["auth"] = auth
        await store.async_save(current)

    client = MashovClient(
        school_id=data[CONF_SCHOOL_ID],
        year=_frozen_school_year(hass, entry),
        username=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        homework_days_back=entry.options.get(CONF_HOMEWORK_DAYS_BACK, DEFAULT_HOMEWORK_DAYS_BACK),
        homework_days_forward=entry.options.get(CONF_HOMEWORK_DAYS_FORWARD, DEFAULT_HOMEWORK_DAYS_FORWARD),
        api_base=entry.options.get(CONF_API_BASE, DEFAULT_API_BASE),
        saved_auth=saved_auth,
        additional_data=entry.options.get(CONF_ADDITIONAL_DATA, []),
        enabled_data=list(enabled_data(entry.options)),
        mailbox_full_content=entry.options.get(CONF_MAILBOX_FULL_CONTENT, False),
        mailbox_limit=entry.options.get(CONF_MAILBOX_LIMIT, DEFAULT_MAILBOX_LIMIT),
        attachment_store=await _async_attachment_store(hass, entry),
        remember_device=True,
        auth_updated=_save_auth,
    )

    coordinator = MashovCoordinator(hass, client, entry)
    entry.runtime_data = coordinator

    for key in enabled_data(entry.options):
        ir.async_delete_issue(hass, DOMAIN, _closed_issue_id(entry.entry_id, key))

    # Inject cached data into coordinator if available, so platforms create entities
    # from the cache even when no startup refresh runs.
    if isinstance(cached, dict) and cached.get("data"):
        coordinator.data = cached["data"]
        coordinator.last_successful_update = cached.get("last_refresh_ts")
        coordinator.last_refresh_ts = cached.get("last_refresh_ts")

    hass.data[DOMAIN][entry.entry_id] = {
        "client": client,
        "coordinator": coordinator,
        "unsub_daily": None,  # list of time-trigger unsubscribers set by _async_setup_scheduler
    }

    # Decide whether to perform initial refresh now
    # Merge options + YAML to find schedule type
    yaml_opts = hass.data.get(DOMAIN, {}).get("yaml_options", {}) or {}
    merged_opts = dict(entry.options)

    # Migration: normalize schedule_days and drop legacy schedule_day.
    # Runs on UI options only (before YAML is merged) so YAML values are never persisted.
    try:
        migrated = False
        # If only legacy single day exists, promote to list
        if CONF_SCHEDULE_DAYS not in merged_opts and CONF_SCHEDULE_DAY in merged_opts:
            try:
                single = int(merged_opts.get(CONF_SCHEDULE_DAY))
            except Exception:
                single = DEFAULT_SCHEDULE_DAY
            merged_opts[CONF_SCHEDULE_DAYS] = [max(0, min(6, single))]
            migrated = True
        # If schedule_days exists with strings, cast to ints and clamp 0..6
        if CONF_SCHEDULE_DAYS in merged_opts and isinstance(merged_opts.get(CONF_SCHEDULE_DAYS), list):
            casted = []
            for v in merged_opts.get(CONF_SCHEDULE_DAYS) or []:
                with contextlib.suppress(Exception):
                    casted.append(max(0, min(6, int(v))))
            if casted:
                normalized_days = sorted(set(casted))
                if normalized_days != merged_opts[CONF_SCHEDULE_DAYS]:
                    merged_opts[CONF_SCHEDULE_DAYS] = normalized_days
                    migrated = True
        # Remove legacy key if we have schedule_days
        if CONF_SCHEDULE_DAYS in merged_opts and CONF_SCHEDULE_DAY in merged_opts:
            merged_opts.pop(CONF_SCHEDULE_DAY, None)
            migrated = True
        if migrated:
            hass.config_entries.async_update_entry(entry, options=merged_opts)
            _LOGGER.info(
                "Migrated options: normalized schedule_days and dropped legacy schedule_day for entry %s", entry.title
            )
    except Exception as e:
        _LOGGER.debug("Options migration skipped: %s", e)
    if yaml_opts:
        merged_opts.update({k: v for k, v in yaml_opts.items() if v is not None})

    schedule_type = str(merged_opts.get(CONF_SCHEDULE_TYPE, DEFAULT_SCHEDULE_TYPE))
    if schedule_type not in ("daily", "weekly", "interval"):
        schedule_type = DEFAULT_SCHEDULE_TYPE

    # Determine if to perform startup refresh at all:
    # - no cached students (first boot / empty cache): always refresh, any schedule type
    # - daily/weekly with cache: skip; the next timer or refresh_now updates the data,
    #   and the scheduler starts a run whose time passed after the cache was saved
    # - interval with cache: refresh, unless the cache is younger than the cooldown,
    #   so frequent HA restarts do not hammer the Mashov servers
    cooldown_seconds = 6 * 60 * 60  # used only for interval
    last_ts = None
    try:
        last_ts = (
            float(cached.get("last_refresh_ts")) if isinstance(cached, dict) and cached.get("last_refresh_ts") else None
        )
    except Exception:
        last_ts = None

    has_students = bool(getattr(coordinator, "data", None) and len((coordinator.data or {}).get("students", [])) > 0)
    # Refresh on startup if using interval OR if no students cached yet (first boot)
    do_startup_refresh = (schedule_type == "interval") or (not has_students)
    if (
        schedule_type == "interval"
        and last_ts is not None
        and (time.time() - last_ts) < cooldown_seconds
        and has_students
    ):
        do_startup_refresh = False
        _LOGGER.info(
            "Skipping startup refresh in interval mode due to cooldown (last=%s)",
            datetime.fromtimestamp(last_ts).isoformat(timespec="seconds"),
        )
    if schedule_type in ("daily", "weekly"):
        if not has_students:
            _LOGGER.info("Startup refresh enabled to warm up students (no cache present) [type=%s]", schedule_type)
        else:
            _LOGGER.info(
                "Startup refresh disabled for schedule_type=%s (defer to timers or manual service)", schedule_type
            )

    # Newly selected data must be fetched immediately after Configure, even when
    # the daily schedule or restart cooldown would otherwise defer the refresh.
    cached_data = (cached or {}).get("data") or {}
    if cached_data and _fetch_settings_changed(cached_data, entry.options):
        do_startup_refresh = True
    # New credentials are tried right away rather than at the next scheduled refresh.
    changed_credentials = hass.data[DOMAIN].get(_CREDENTIALS_CHANGED, set())
    if entry.entry_id in changed_credentials:
        changed_credentials.discard(entry.entry_id)
        _LOGGER.info("Credentials changed for %s; logging in now", entry.title)
        do_startup_refresh = True

    # Failure handling below: always mark data stale and notify; keep the cache when
    # there is one, otherwise close the client and fail setup (see docstring).
    if do_startup_refresh:
        try:
            async with coordinator._fetch_lock:
                await asyncio.create_task(client.async_init(hass))
            await coordinator.async_config_entry_first_refresh()
        except MashovPasswordChangeRequiredError as e:
            coordinator.data_stale = True
            coordinator.auth_failed = True
            coordinator.failed_datasets = set(enabled_data(entry.options))
            _async_show_password_change_notification(hass, entry, e)
            if coordinator.data:
                _LOGGER.warning(
                    "Mashov requires a password change for %s; keeping cached data until the issue is resolved",
                    entry.title,
                )
            else:
                _LOGGER.error("Failed to perform startup refresh: %s", e)
                await _async_abandon_setup(hass, entry, client)
                raise ConfigEntryError(str(e)) from e
        except MashovAuthError as e:
            coordinator.data_stale = True
            coordinator.auth_failed = True
            coordinator.failed_datasets = set(enabled_data(entry.options))
            _async_show_auth_notification(hass, entry, e, getattr(client, "login_page_url", None))
            if coordinator.data:
                _LOGGER.warning("Mashov authentication failed for %s; keeping cached data", entry.title)
            else:
                # Do not retry bad credentials in a loop; the user must update them.
                _LOGGER.error("Failed to perform startup refresh: %s", e)
                await _async_abandon_setup(hass, entry, client)
                raise ConfigEntryError(str(e)) from e
        except Exception as e:
            coordinator.data_stale = True
            coordinator.failed_datasets = set(enabled_data(entry.options))
            # Notify when setup is about to fail (no cache) or for an internal error, but
            # at most once per internal error streak (the flag is reset on success).
            # Transient failures with a cache stay silent here; the coordinator's
            # third-consecutive-failure rule handles them later.
            if (not coordinator.data or is_internal_error(e)) and not coordinator._internal_error_notified:
                _async_show_error_notification(hass, entry, "Mashov startup refresh failed", e)
                coordinator._internal_error_notified = is_internal_error(e)
            if coordinator.data:
                # The scheduler retries a missed daily/weekly run (catch-up below); interval
                # polling retries on its own. Keep serving the cache meanwhile.
                _LOGGER.warning("Startup refresh failed for %s; keeping cached data: %s", entry.title, e)
            else:
                _LOGGER.error("Failed to perform startup refresh: %s", e)
                await _async_abandon_setup(hass, entry, client)
                if isinstance(e, ConfigEntryNotReady):
                    raise
                # Transient (network/server) failure: let Home Assistant retry the setup.
                raise ConfigEntryNotReady(str(e)) from e

    # Configure scheduler per options/YAML (also ensures timers; interval mode sets polling).
    # A daily/weekly run whose time passed while HA was down, or that failed, runs now.
    caught_up = await _async_setup_scheduler(hass, entry, catch_up=True)

    # Pictures are never cached. After a cached start fetch only them, so a restart
    # does not bypass the schedule for every other dataset.
    if (
        not do_startup_refresh
        and "picture" in enabled_data(entry.options)
        and "picture" not in caught_up
        and not client.pictures
    ):
        entry.async_create_background_task(
            hass, coordinator.async_refresh_datasets({"picture"}), "mashov_startup_pictures"
        )

    # Reconfigure when options change
    mcp_enabled_at_setup = bool(entry.options.get("mcp_enabled", False))

    async def _options_updated(hass: HomeAssistant, updated_entry: ConfigEntry):
        """Reload only when the client must be rebuilt; otherwise just reschedule.

        Anything baked into MashovClient (year, credentials, extra resources,
        homework window, API base) needs a full reload. Schedule-only changes (and
        attribute limits, read live by sensors) are applied without a reload.
        Title/data updates made by this module also trigger the listener; they
        compare equal here and only cause a harmless reschedule.
        """
        data = updated_entry.data
        options = updated_entry.options
        credentials_changed = data.get(CONF_USERNAME) != client.username or data.get(CONF_PASSWORD) != client.password
        client_changed = (
            bool(options.get("mcp_enabled", False)) != mcp_enabled_at_setup
            or str(configured_school_year(data, options)) != str(client._configured_year)
            or data.get(CONF_USERNAME) != client.username
            or data.get(CONF_PASSWORD) != client.password
            or set(enabled_data(options)) != set(client.enabled_data)
            or _mailbox_client_changed(options, client)
            or options.get(CONF_HOMEWORK_DAYS_BACK, DEFAULT_HOMEWORK_DAYS_BACK) != client.homework_days_back
            or options.get(CONF_HOMEWORK_DAYS_FORWARD, DEFAULT_HOMEWORK_DAYS_FORWARD) != client.homework_days_forward
            or (options.get(CONF_API_BASE, DEFAULT_API_BASE).rstrip("/") + "/") != client._api_base
        )
        # Selecting a data type again answers its closure notice; the next refresh tests it.
        for key in set(enabled_data(options)) - set(client.enabled_data):
            ir.async_delete_issue(hass, DOMAIN, _closed_issue_id(updated_entry.entry_id, key))
        if client_changed:
            if credentials_changed or client._api_base != (
                options.get(CONF_API_BASE, DEFAULT_API_BASE).rstrip("/") + "/"
            ):
                # A valid old cookie must not bypass newly supplied credentials.
                # Stop scheduled coordinator refreshes first, then clear the cached
                # session so the reloaded client logs in with the new credentials.
                await coordinator.async_shutdown()
                cached_entry = await store.async_load()
                if isinstance(cached_entry, dict):
                    # Configure already logged in with the new credentials; reuse that
                    # session and remembered device. Without a cache file, setup takes it.
                    cached_entry["auth"] = (
                        take_pending_auth(hass, data.get(CONF_SCHOOL_ID), data.get(CONF_USERNAME)) or {}
                    )
                    await store.async_save(cached_entry)
                # Log in with them as soon as the hub reloads, even in daily/weekly mode,
                # so a fixed password clears the auth notice and stale data right away.
                hass.data.setdefault(DOMAIN, {}).setdefault(_CREDENTIALS_CHANGED, set()).add(updated_entry.entry_id)
            _LOGGER.info("Configuration/options updated for entry %s requiring reload", updated_entry.title)
            await hass.config_entries.async_reload(updated_entry.entry_id)
            return
        _LOGGER.info("Options updated for entry %s; reconfiguring scheduler", updated_entry.title)
        await _async_setup_scheduler(hass, updated_entry)
        # Display options (approval list toggles) are read live; redraw the sensors now.
        coordinator.async_update_listeners()

    entry.async_on_unload(entry.add_update_listener(_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


@callback
def _async_sync_llm_api(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register the opt-in school-data API before any network I/O; unregister when disabled.

    Registration outlives a failed or retrying setup on purpose: agents and MCP servers
    that selected this API fail with "API not found" if it disappears. While the hub is
    not loaded the API offers no tools (see MashovDataAPI.async_get_api_instance).
    """
    registered = hass.data.setdefault(DOMAIN, {}).setdefault("llm_apis", {})
    enabled = bool(entry.options.get("mcp_enabled", False))
    if enabled and entry.entry_id not in registered:
        from homeassistant.helpers import llm

        from .llm_api import MashovDataAPI

        registered[entry.entry_id] = llm.async_register_api(hass, MashovDataAPI(hass, entry))
    elif not enabled and entry.entry_id in registered:
        registered.pop(entry.entry_id)()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload platforms, cancel schedule timers and close the HTTP session.

    The on-disk cache is kept so the next load (or a reload) starts from it.
    """
    _LOGGER.info("Unloading Mashov integration: %s", entry.title)
    # Check if DOMAIN exists in hass.data (it won't if setup failed or was mocked)
    if DOMAIN not in hass.data:
        return True
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    data = hass.data[DOMAIN].pop(entry.entry_id, None)
    if data:
        if data.get("unsub_daily"):
            try:
                # Could be a single fn or list
                unsub = data["unsub_daily"]
                if isinstance(unsub, list):
                    for fn in unsub:
                        if callable(fn):
                            fn()
                elif callable(unsub):
                    unsub()
            except Exception as e:
                _LOGGER.debug("Error while unsubscribing timers: %s", e)
        if data.get("coordinator"):
            await data["coordinator"].async_shutdown()
        if data.get("client"):
            await data["client"].async_close()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Remove credentials and cached school data when a hub is deleted."""
    for key in DATA_KEYS:
        ir.async_delete_issue(hass, DOMAIN, _closed_issue_id(entry.entry_id, key))
    if unregister := hass.data.get(DOMAIN, {}).get("llm_apis", {}).pop(entry.entry_id, None):
        unregister()
    # The cache holds session cookies and student data; the entry itself (with the
    # password) is deleted by HA.
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.cache").async_remove()
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.homework_completion").async_remove()
    await notifications_store(hass, entry.entry_id).async_remove()
    await async_clear_entry_media(hass, entry.entry_id)
    hass.data.get(DOMAIN, {}).get("report_logs", {}).pop(entry.entry_id, None)
    _async_clear_issue_notification(hass, entry)


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow explicit removal of a departed student, including after a cached startup.

    HA detaches only this config entry and its entities. Recorder history is not
    purged. A student still in the roster would be recreated on the next refresh.

    Rules: the per-school holidays device can never be removed; a student device can
    be removed only if none of its identifiers is in the current roster. The roster
    comes from the coordinator, or from the disk cache when the hub is not loaded.
    Without any roster data removal is refused, to avoid deleting active students.
    """
    identifiers = {value for domain, value in device_entry.identifiers if domain == DOMAIN}
    if not identifiers or any(value.startswith(tuple(f"{key}_" for key in SHARED_DATA)) for value in identifiers):
        return False
    coordinator = hass.data.get(DOMAIN, {}).get(config_entry.entry_id, {}).get("coordinator")
    data = coordinator.data if coordinator else None
    if data is None:
        cached = await Store(hass, 1, f"{DOMAIN}.{config_entry.entry_id}.cache").async_load()
        data = (cached or {}).get("data")
    if not isinstance(data, dict) or not isinstance(data.get("students"), list):
        return False
    active = {str(student["id"]) for student in data["students"]}
    return identifiers.isdisjoint(active)


def async_get_options_flow(config_entry: ConfigEntry):
    """Return the options flow (Configure button); imported lazily to keep startup light."""
    with contextlib.suppress(Exception):
        _LOGGER.debug(
            "async_get_options_flow requested (entry_id=%s, title='%s')",
            getattr(config_entry, "entry_id", ""),
            getattr(config_entry, "title", ""),
        )
    from .config_flow import OptionsFlowHandler

    return OptionsFlowHandler(config_entry)


# Retries after a daily/weekly refresh fails for a transient reason (network, server).
SCHEDULED_RETRY_DELAYS = (5 * 60, 15 * 60, 60 * 60)


def _last_slot(schedule: dict, now: datetime) -> datetime | None:
    """The most recent daily/weekly run time at or before ``now``; None for interval schedules."""
    kind = schedule[CONF_SCHEDULE_TYPE]
    if kind not in ("daily", "weekly"):
        return None
    hour, minute, second = (int(part) for part in str(schedule[CONF_SCHEDULE_TIME]).split(":"))
    for days_back in range(8):
        day = now.date() - timedelta(days=days_back)
        if kind == "weekly" and day.weekday() not in schedule[CONF_SCHEDULE_DAYS]:
            continue
        slot = datetime.combine(day, dt_time(hour, minute, second), tzinfo=now.tzinfo)
        if slot <= now:
            return slot
    return None


class _ScheduledJob:
    """One daily/weekly schedule: runs at its time and retries a transient failure.

    A failed run used to leave the data stale until the next run, a day or a week
    later. It is now retried after 5, 15 and 60 minutes while its data is still
    marked failed. Auth problems are not retried: they need the user, and repeated
    failed logins can lock the Mashov account.
    """

    def __init__(self, hass: HomeAssistant, coordinator, schedule: dict, refresh, failure_keys) -> None:
        self._hass = hass
        self._coordinator = coordinator
        self.schedule = schedule
        self._refresh = refresh  # async () -> None
        self._failure_keys = failure_keys  # () -> keys this job marks in coordinator.failed_datasets
        self._retry_unsub = None
        self._cancelled = False

    def unsubscribe_with(self, timer_unsub):
        """One unsubscribe for the slot timer and any pending retry."""

        def _unsubscribe():
            timer_unsub()
            self.cancel()

        return _unsubscribe

    def cancel(self) -> None:
        self._cancelled = True
        if self._retry_unsub is not None:
            self._retry_unsub()
            self._retry_unsub = None

    def _failed(self) -> bool:
        coordinator = self._coordinator
        if getattr(coordinator, "auth_failed", False):
            return False
        return bool(self._failure_keys() & getattr(coordinator, "failed_datasets", set()))

    async def on_time(self, now=None) -> None:
        """Timer callback; weekly schedules only run on their weekdays."""
        days = self.schedule[CONF_SCHEDULE_DAYS]
        if self.schedule[CONF_SCHEDULE_TYPE] == "weekly" and dt_util.now().weekday() not in days:
            _LOGGER.debug("Weekly mode: skipping refresh (today not in %s)", days)
            return
        _LOGGER.debug("Scheduled refresh fired at %s", now)
        await self.run(0)

    async def run(self, attempt: int) -> None:
        if self._retry_unsub is not None:  # a new run replaces a pending retry
            self._retry_unsub()
            self._retry_unsub = None
        await self._refresh()
        if not self._cancelled and self._failed():
            self.retry_later(attempt)

    def retry_later(self, attempt: int) -> None:
        title = getattr(self._coordinator.entry, "title", "")
        if attempt >= len(SCHEDULED_RETRY_DELAYS):
            _LOGGER.warning(
                "Mashov refresh for %s still fails after %d retries; next try at its next scheduled time",
                title,
                attempt,
            )
            return
        delay = SCHEDULED_RETRY_DELAYS[attempt]
        _LOGGER.info("Scheduled Mashov refresh for %s failed; retrying in %d minutes", title, delay // 60)

        @callback
        def _retry(_now) -> None:
            self._retry_unsub = None
            if self._cancelled or getattr(self._coordinator, "_stopped", False) or not self._failed():
                return  # unloaded, rescheduled, or refreshed successfully in the meantime
            self._coordinator.entry.async_create_background_task(
                self._hass, self.run(attempt + 1), "mashov_scheduled_retry"
            )

        self._retry_unsub = async_call_later(self._hass, delay, HassJob(_retry, cancel_on_shutdown=True))

    def catch_up(self) -> bool:
        """At setup, retry a refresh that just failed, or run a slot this job's data missed.

        A slot is missed when it passed after this job's data last completed a refresh
        (HA was off, or the run failed). Returns True when a run is due.
        """
        coordinator = self._coordinator
        if getattr(coordinator, "auth_failed", False):
            return False
        if self._failed():
            # A refresh during setup (new data, new credentials) just failed: retry it in a few
            # minutes, even when today's slot had already run before the reload.
            self.retry_later(0)
            return True
        slot = _last_slot(self.schedule, dt_util.now())
        last = coordinator.last_completed(self._failure_keys())
        if slot is None or last is None or last >= slot.timestamp():
            return False
        _LOGGER.info(
            "Mashov refresh for %s scheduled at %s did not run; refreshing now",
            getattr(coordinator.entry, "title", ""),
            slot.isoformat(timespec="minutes"),
        )
        coordinator.entry.async_create_background_task(self._hass, self.run(0), "mashov_missed_refresh")
        return True


async def _async_setup_scheduler(
    hass: HomeAssistant, entry: ConfigEntry, expected_coordinator=None, catch_up: bool = False
) -> set:
    """Apply merged (YAML-overriding-UI) options and configure polling/timers.

    - interval: coordinator polling only (update_interval), no time triggers
    - daily: polling off, one time trigger per day at schedule_time
    - weekly: polling off, a daily trigger that only refreshes on schedule_days
    Invalid values fall back to defaults instead of failing. Safe to call repeatedly:
    previous triggers are cancelled first. A failed daily/weekly run is retried (see
    _ScheduledJob). With ``catch_up`` (setup only), a run whose time passed after the
    last successful refresh starts now. Returns the data types that catch-up covers.
    With the notification option, a timer also checks Mashov's notification list
    (notifications.NotificationWatcher), whatever the schedule type.
    """
    from .const import (
        CONF_SCHEDULE_DAY,
        CONF_SCHEDULE_DAYS,
        CONF_SCHEDULE_INTERVAL,
        CONF_SCHEDULE_TIME,
        CONF_SCHEDULE_TYPE,
        DEFAULT_SCHEDULE_DAY,
        DEFAULT_SCHEDULE_TYPE,
    )

    data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if (
        not data
        or (expected_coordinator is not None and data.get("coordinator") is not expected_coordinator)
        or getattr(data.get("coordinator"), "_stopped", False)
    ):
        return set()

    # Cancel previous timers
    prev = data.get("unsub_daily")
    if prev:
        try:
            if isinstance(prev, list):
                for fn in prev:
                    if callable(fn):
                        fn()
            elif callable(prev):
                prev()
        except Exception as e:
            _LOGGER.debug("Error cancelling previous schedules: %s", e)

    yaml_opts = hass.data.get(DOMAIN, {}).get("yaml_options", {}) or {}
    merged = dict(entry.options)
    if yaml_opts:
        merged.update({k: v for k, v in yaml_opts.items() if v is not None})

    def _as_int(val, default, lo=None, hi=None):
        """Parse an int within [lo, hi], or return default."""
        try:
            v = int(val)
            if lo is not None and v < lo:
                raise ValueError
            if hi is not None and v > hi:
                raise ValueError
            return v
        except Exception:
            return default

    def _as_hhmm(val, default):
        """Normalize "HH:MM" or "HH:MM:SS" to "HH:MM:SS", or return default."""
        try:
            s = str(val)
            parts = s.split(":")
            if len(parts) not in (2, 3):
                raise ValueError
            hh, mm = parts[:2]
            H = _as_int(hh, None, 0, 23)
            M = _as_int(mm, None, 0, 59)
            S = _as_int(parts[2], None, 0, 59) if len(parts) == 3 else 0
            if H is None or M is None or S is None:
                raise ValueError
            return f"{H:02d}:{M:02d}:{S:02d}"
        except Exception:
            return default

    schedule_type = str(merged.get(CONF_SCHEDULE_TYPE, DEFAULT_SCHEDULE_TYPE))
    if schedule_type not in ("daily", "weekly", "interval"):
        schedule_type = DEFAULT_SCHEDULE_TYPE

    schedule_time = _as_hhmm(merged.get(CONF_SCHEDULE_TIME, DEFAULT_SCHEDULE_TIME), DEFAULT_SCHEDULE_TIME)
    schedule_day_single = _as_int(merged.get(CONF_SCHEDULE_DAY, DEFAULT_SCHEDULE_DAY), DEFAULT_SCHEDULE_DAY, 0, 6)
    days_raw = merged.get(CONF_SCHEDULE_DAYS)
    days = []
    if isinstance(days_raw, list):
        for d in days_raw:
            v = _as_int(d, None, 0, 6)
            if v is not None:
                days.append(v)
    if not days:
        # Fall back to the legacy single-day option (or its default).
        days = [schedule_day_single]
    interval_minutes = _as_int(
        merged.get(CONF_SCHEDULE_INTERVAL, DEFAULT_SCHEDULE_INTERVAL), DEFAULT_SCHEDULE_INTERVAL, 5, 1440
    )

    # Rewire coordinator polling vs. timers
    coordinator: MashovCoordinator = data["coordinator"]
    unsubs = []
    caught_up: set = set()

    mode = merged.get(CONF_PERMISSION_CHECK, "daily")
    if mode in ("daily", "weekly") and enabled_data(merged):
        clock = _as_hhmm(merged.get(CONF_PERMISSION_TIME, DEFAULT_CHECK_TIME), DEFAULT_CHECK_TIME)
        unsubs.append(schedule_permission_check(hass, coordinator, mode, clock))

    # A new Mashov notification refreshes its data types between scheduled runs.
    # The watcher outlives reschedules (it remembers what it has seen); only its timer is replaced.
    if merged.get(CONF_NOTIFICATION_REFRESH, DEFAULT_NOTIFICATION_REFRESH):
        watcher = data.get("notification_watcher")
        if watcher is None:
            watcher = data["notification_watcher"] = NotificationWatcher(hass, entry, coordinator)
        unsubs.append(watcher.async_start(merged))

    if merged.get(CONF_DATA_SCHEDULES) or merged.get(CONF_STUDENT_SCHEDULES):
        # A single serialized coordinator merges selective results. No all-data
        # polling may run alongside these per-resource timers.
        coordinator.set_interval_minutes(None)
        students = getattr(coordinator.client, "_students", None) or (coordinator.data or {}).get("students", [])
        groups = (
            student_schedule_groups(merged, students)
            if merged.get(CONF_STUDENT_SCHEDULES)
            else [(schedule, keys, None) for schedule, keys in schedule_groups(merged)]
        )
        for schedule, keys, student_data in groups:
            keys = tuple(keys)

            async def refresh_keys(keys=keys, student_data=student_data):
                if student_data is None:
                    await coordinator.async_refresh_datasets(keys)
                else:
                    await coordinator.async_refresh_datasets(keys, student_data=student_data)

            if schedule[CONF_SCHEDULE_TYPE] == "interval":

                async def refresh_group(now=None, refresh_keys=refresh_keys):
                    await refresh_keys()

                unsubs.append(
                    async_track_time_interval(hass, refresh_group, timedelta(minutes=schedule[CONF_SCHEDULE_INTERVAL]))
                )
                continue
            job = _ScheduledJob(
                hass,
                coordinator,
                schedule,
                refresh_keys,
                lambda keys=keys, student_data=student_data: coordinator._failure_keys(keys, student_data),
            )
            hour, minute, second = map(int, schedule[CONF_SCHEDULE_TIME].split(":"))
            unsubs.append(
                job.unsubscribe_with(
                    async_track_time_change(hass, job.on_time, hour=hour, minute=minute, second=second)
                )
            )
            if catch_up and job.catch_up():
                caught_up.update(keys)
        data["unsub_daily"] = unsubs
        return caught_up

    if schedule_type == "interval":
        # Use *only* coordinator.update_interval (no extra timer)
        coordinator.set_interval_minutes(interval_minutes)
        _LOGGER.info("Interval mode: coordinator polling every %d minutes", interval_minutes)

    else:
        # Disable periodic polling and schedule time-based jobs
        coordinator.set_interval_minutes(None)
        try:
            parts = [int(x) for x in schedule_time.split(":")]
            hh, mm = parts[:2]
            ss = parts[2] if len(parts) > 2 else 0
        except Exception:
            # Unreachable in practice (_as_hhmm already normalized the value); last-resort fallback.
            hh, mm, ss = 2, 30, 0

        if schedule_type == "daily":
            _LOGGER.info("Daily mode: refresh at %02d:%02d", hh, mm)
        else:
            _LOGGER.info("Weekly mode: days=%s at %02d:%02d", days, hh, mm)
        # Weekly: a daily trigger gated by weekday (HA local time, 0=Monday like schedule_days).
        job = _ScheduledJob(
            hass,
            coordinator,
            {
                CONF_SCHEDULE_TYPE: schedule_type,
                CONF_SCHEDULE_TIME: f"{hh:02d}:{mm:02d}:{ss:02d}",
                CONF_SCHEDULE_DAYS: days,
            },
            coordinator.async_refresh,
            lambda: set(enabled_data(entry.options)),
        )
        unsubs.append(job.unsubscribe_with(async_track_time_change(hass, job.on_time, hour=hh, minute=mm, second=ss)))
        if catch_up and job.catch_up():
            caught_up = set(enabled_data(entry.options))

    hass.data[DOMAIN][entry.entry_id]["unsub_daily"] = unsubs
    return caught_up


class MashovCoordinator(DataUpdateCoordinator):
    """Coordinator for Mashov, supporting dynamic interval changes.

    Stale-data model: on auth / password-change failures the last good data is
    returned (entities stay available, data_stale=True). Other failures raise
    UpdateFailed; HA then keeps the previous data but last_update_success is False,
    which entities also report as stale.
    """

    @property
    def quota_guard_sessions(self):
        """Expose only the client-owned sessions through the public opt-in API."""
        return self.client.quota_guard_sessions

    def __init__(self, hass: HomeAssistant, client: MashovClient, entry: ConfigEntry):
        super().__init__(
            hass,
            _LOGGER,
            name=f"MashovCoordinator:{entry.title}",
            update_interval=timedelta(hours=24),  # safe default; overridden in interval mode
            config_entry=entry,
        )
        self.client = client
        self.entry = entry
        self.data_stale = False
        self.last_successful_update = None  # epoch seconds; restored from the cache on setup
        # The cache's last_refresh_ts: the last refresh of the hub, which picture-only and
        # notification-started refreshes do not advance (the restart cooldown reads it).
        self.last_refresh_ts = None
        # Transient failures notify only on the 3rd in a row (when cached data exists).
        self._consecutive_failures = 0
        # Internal errors notify once per failure streak; reset on the next success.
        self._internal_error_notified = False
        # The last refresh was refused for credentials or a password change. Such a
        # failure is never retried automatically: it needs the user.
        self.auth_failed = False
        # One FIFO refresh queue across all Mashov accounts, including manual,
        # startup and per-dataset jobs. Never overlap two account refreshes.
        self._fetch_lock = hass.data.setdefault(DOMAIN, {}).setdefault("refresh_lock", asyncio.Lock())
        self._stopped = False
        self._active_done = asyncio.Event()
        self._active_done.set()
        self.failed_datasets = set()

    def set_interval_minutes(self, minutes: int | None):
        """Set/clear periodic polling interval.

        The pending refresh is cancelled and only rescheduled when entities already
        listen; otherwise HA schedules it when the first listener subscribes.
        """
        self._async_unsub_refresh()
        if minutes is None:
            self.update_interval = None
            _LOGGER.debug("Coordinator polling disabled; using configured schedule.")
        else:
            self.update_interval = timedelta(minutes=minutes)
            _LOGGER.info("Coordinator update_interval set to %d minutes.", minutes)
            if self._listeners:
                self._schedule_refresh()

    async def _async_update_data(self):
        """Manual/startup/legacy polling refreshes all enabled sources."""
        if not hasattr(self, "_fetch_lock"):
            self._fetch_lock = asyncio.Lock()
        async with self._refresh_slot():
            if getattr(self, "_stopped", False):
                return self.data
            try:
                return await self._async_fetch_data()
            except UpdateFailed:
                self.failed_datasets = set(enabled_data(getattr(self.entry, "options", {})))
                raise

    async def async_check_permissions(self, *, manual=False) -> bool:
        """Serialize the login with data refreshes and publish only changed selections."""
        async with self._refresh_slot():
            if self._stopped or (
                not manual and (self.auth_failed or self.entry.options.get(CONF_PERMISSION_CHECK) == "off")
            ):
                return False
            try:
                changed = await self.client.async_refresh_permissions()
            except MashovPasswordChangeRequiredError as exc:
                self.auth_failed = self.data_stale = True
                _async_show_password_change_notification(self.hass, self.entry, exc)
                return False
            except MashovAuthError as exc:
                self.auth_failed = self.data_stale = True
                _async_show_auth_notification(self.hass, self.entry, exc, self.client.login_page_url)
                return False
            except MashovError:
                _LOGGER.warning("Mashov school permission check failed, retaining previous permissions")
                return False
            self.auth_failed = False
            requested = changed & set(enabled_data(self.entry.options))
            if not requested or self._stopped:
                return not self._stopped
            # Newly blocked keys publish forbidden without a GET. Newly granted
            # keys fetch now without waiting for their next scheduled refresh.
            try:
                data = await self._async_fetch_data(requested, keep_refresh_ts=True)
            except UpdateFailed:
                self.failed_datasets.update(requested)
                return False
            self._async_publish(data)
            return not self.auth_failed

    async def async_refresh_datasets(self, keys, student_data=None, *, notified=False) -> bool:
        """Serialize scheduled groups and publish a merged snapshot atomically.

        Returns False when the refresh did not run or failed, so a caller can retry it.
        ``notified`` marks a refresh started by a new Mashov notification. Like a
        picture-only refresh, it is not a refresh of the hub, so it leaves the
        interval-mode startup cooldown alone.
        """
        async with self._refresh_slot():
            if self._stopped:
                return False
            requested = set(keys) & set(enabled_data(self.entry.options))
            if student_data is not None:
                students = (self.data or {}).get("students", [])
                for key in set(self.failed_datasets) - SHARED_DATA:
                    if isinstance(key, str):
                        self.failed_datasets.remove(key)
                        self.failed_datasets.update((student["id"], key) for student in students)
            if not requested:
                return True
            try:
                data = await self._async_fetch_data(requested, student_data=student_data, keep_refresh_ts=notified)
            except UpdateFailed:
                self.failed_datasets.update(self._failure_keys(requested, student_data))
                if self.data:
                    self._async_publish(self.data)
                return False
            self._async_publish(data)
            return True

    @callback
    def _async_publish(self, data) -> None:
        """Publish a partial refresh without restarting the polling interval.

        async_set_updated_data would move the next full poll a whole interval away, so
        frequent partial refreshes (new notifications) could keep it from ever running.
        """
        self.data = data
        self.last_update_success = True
        self.async_update_listeners()

    @contextlib.asynccontextmanager
    async def _refresh_slot(self):
        async with self._fetch_lock:
            done = getattr(self, "_active_done", None)
            if done is None:
                self._active_done = done = asyncio.Event()
            done.clear()
            try:
                yield
            finally:
                done.set()

    async def async_shutdown(self):
        """Stop accepting queued work and drain an active request before closing its client."""
        self._stopped = True
        await super().async_shutdown()
        if done := getattr(self, "_active_done", None):
            await done.wait()

    def _stamp_changes(self, previous, data):
        """Keep a bounded local change feed for accounts opting into management."""
        changes = {}
        options = self.entry.options
        track = options.get("mcp_enabled") and options.get("mcp_manage")
        cursor = previous.get("change_cursor", 0)
        history = []
        allowed = set()
        names = {str(s["id"]): s.get("name", "") for s in data.get("students", [])}

        def send(key, sid, items):
            if not items:
                return
            assignments = []
            if key == "homework":
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    assignments.append(
                        {k: str(item.get(k) or "") for k in ("lesson_date", "subject_name", "homework", "remark")}
                    )
            async_dispatcher_send(
                self.hass, f"mashov_update_{self.entry.entry_id}_{key}", names.get(sid, ""), len(items), assignments
            )

        old_groups = {
            str(s["id"]): previous.get("by_slug", {}).get(s["slug"], {})
            for s in previous.get("students", [])
            if "slug" in s
        }

        def record(name, old, new, valid):
            nonlocal cursor
            if track and name.split("/", 1)[1] not in getattr(self.client, "school_blocked", set()):
                allowed.add(name)
            if valid and old is not None and old != new:
                changes[name] = self.last_successful_update
                sid, key = name.split("/", 1)

                def rows(value):
                    if isinstance(value, dict):
                        value = [{"student_id": s, "record": r} for s, rs in value.items() for r in rs]
                    return Counter(json.dumps(i, sort_keys=True, ensure_ascii=False, default=str) for i in value or [])

                before, after = rows(old), rows(new)
                added = [json.loads(raw) for raw in (after - before).elements()]
                if key == "parent_approvals":
                    for child in names:
                        send(key, child, [r for r in added if r["student_id"] == child])
                else:
                    send(key, sid, added)
                if not track:
                    return
                for operation, diff in (("removed", before - after), ("added", after - before)):
                    for raw in diff.elements():
                        cursor += 1
                        event = {
                            "cursor": cursor,
                            "time": self.last_successful_update,
                            "dataset": key,
                            "student_id": sid or None,
                            "operation": operation,
                        }
                        if len(raw.encode()) < 48000:
                            event["item"] = json.loads(raw)
                        else:
                            event["oversize"] = True
                        history.append(event)
            elif name in previous.get("source_changes", {}):
                changes[name] = previous["source_changes"][name]

        for key in enabled_data(self.entry.options):
            if key == "picture":
                photos = getattr(self.client, "pictures", {})
                if isinstance(photos, dict):
                    hashes = {str(k): sha256(v[0]).digest() for k, v in photos.items() if str(k) in names}
                    for sid, digest in hashes.items():
                        if getattr(self, "_photo_hashes", {}).get(sid, digest) != digest:
                            send(key, sid, [None])
                    self._photo_hashes = hashes
                continue
            if key == "holidays":
                record("/holidays", previous.get(key), data.get(key), data.get("holidays_status") == "ok")
            elif key in SHARED_DATA:
                old, new = previous.get(key, {}), data.get(key, {})
                field = "by_student" if key == "parent_approvals" else "items"
                record("/" + key, old.get(field), new.get(field), new.get("status") == "ok")
            else:
                for student in data.get("students", []):
                    sid = str(student["id"])
                    old = old_groups.get(sid, {})
                    new = data.get("by_slug", {}).get(student["slug"], {})
                    if key in STUDENT_RESOURCES:
                        old = old.get("additional_data", {}).get(key, {})
                        new = new.get("additional_data", {}).get(key, {})
                        record(f"{sid}/{key}", old.get("items"), new.get("items"), new.get("status") == "ok")
                    else:
                        record(
                            f"{sid}/{key}", old.get(key), new.get(key), new.get("source_status", {}).get(key) == "ok"
                        )
        data["source_changes"] = changes
        if track:
            prior = [
                e for e in previous.get("change_history", []) if f"{e['student_id'] or ''}/{e['dataset']}" in allowed
            ]
            keep = []
            budget = 2_000_000
            for e in reversed((prior + history)[-250:]):
                budget -= len(json.dumps(e, ensure_ascii=False, default=str).encode())
                if budget < 0:
                    break
                keep.append(e)
            data["change_history"] = keep[::-1]
            data["change_cursor"] = cursor
            if history:
                self.hass.bus.async_fire(
                    "mashov_data_changed", {"entry_id": self.entry.entry_id, "cursor": cursor, "changes": len(history)}
                )

    def _stamp_account_resources(self, data, requested):
        """Record when each requested account resource (other than holidays) last succeeded."""
        for key in SHARED_DATA - {"holidays"}:
            if key in requested and data.get(key, {}).get("status") == "ok":
                data[key]["last_update"] = self.last_successful_update

    def _failure_keys(self, requested, student_data=None):
        if student_data is None:
            return set(requested)
        return (set(requested) & SHARED_DATA) | {
            (sid, key) for sid, keys in student_data.items() for key in keys if key in requested
        }

    def last_completed(self, keys) -> float | None:
        """The oldest time any of ``keys`` (as from _failure_keys) last completed a refresh.

        A child's key also accepts a refresh of that data type for every child. Data never
        recorded (older caches, new data) falls back to the hub's last successful refresh.
        None when nothing is known.
        """
        completed = (self.data or {}).get(COMPLETED_AT) or {}
        oldest = None
        for key in keys:
            names = (f"{key[0]}/{key[1]}", key[1]) if isinstance(key, tuple) else (key,)
            known = [completed[name] for name in names if isinstance(completed.get(name), (int, float))]
            when = max(known) if known else self.last_successful_update
            if when is None:
                return None
            oldest = when if oldest is None else min(oldest, when)
        return oldest

    async def _async_fetch_data(self, requested=None, student_data=None, keep_refresh_ts=False):
        """Fetch everything, merge cached holidays if needed, persist the cache, notify on failure."""
        if not hasattr(self, "failed_datasets"):
            self.failed_datasets = set()
        _LOGGER.debug("Coordinator update started: %s", self.name)
        try:
            if requested is None:
                data = await asyncio.create_task(self.client.async_fetch_all())
                requested = set(enabled_data(self.entry.options))
            else:
                kwargs = {"selected_data": requested}
                if student_data is not None:
                    kwargs["student_data"] = student_data
                data = await asyncio.create_task(self.client.async_fetch_all(**kwargs))
            # Not cached: the school-closure check is a per-refresh decision, not stored data.
            closed_features = data.pop("closed_features", [])
            # Merge by student identity even across a changed roster. An older
            # cache without per-source timestamps inherits its last known refresh.
            previous = self.data or {}
            data = merge_partial_data(previous, data, requested, student_data)
            old_slugs = {student["id"]: student.get("slug") for student in previous.get("students", [])}
            for student in data.get("students", []):
                if student["id"] in old_slugs:
                    updates = data["by_slug"][student["slug"]].setdefault("source_last_update", {})
                    old_group = previous.get("by_slug", {}).get(old_slugs[student["id"]], {})
                    for key in enabled_data(self.entry.options):
                        resource = old_group.get("additional_data", {}).get(key)
                        was_fetched = (
                            isinstance(resource, dict) and resource.get("status") == "ok"
                            if key in STUDENT_RESOURCES
                            else key in old_group and old_group.get("source_status", {}).get(key, "ok") == "ok"
                        )
                        if was_fetched:
                            updates.setdefault(key, self.last_successful_update)
            # Options may change while a request is in flight. Never reintroduce
            # opted-out data if that old request completes during the reload.
            data = filter_cached_data(data, self.entry.options)
            self.data_stale = False
            self.auth_failed = False
            previous_update = self.last_successful_update
            self.last_successful_update = time.time()
            # When each requested data type (per child, for child schedules) last completed a
            # refresh, whatever each source answered. Catch-up compares a schedule's own data
            # with its slot, so another schedule's refresh cannot hide a missed run.
            completed = dict(previous.get(COMPLETED_AT) or {})
            for key in self._failure_keys(requested, student_data):
                completed[key if isinstance(key, str) else f"{key[0]}/{key[1]}"] = self.last_successful_update
            data[COMPLETED_AT] = completed
            if not hasattr(self, "failed_datasets"):
                self.failed_datasets = set()
            self.failed_datasets.difference_update(self._failure_keys(requested, student_data))
            if student_data is None:
                self.failed_datasets = {
                    failure
                    for failure in self.failed_datasets
                    if not (isinstance(failure, tuple) and failure[1] in requested)
                }
            # A healthy group's refresh must not suppress another group's
            # ongoing failure notification. Reset only when all failed sources recover.
            if not self.failed_datasets:
                self._consecutive_failures = 0
                self._internal_error_notified = False
            student_ids = {student["slug"]: student["id"] for student in data.get("students", [])}
            for slug, group in data.get("by_slug", {}).items():
                updates = group.setdefault("source_last_update", {})
                for key in requested if student_data is None else student_data.get(student_ids.get(slug), set()):
                    status = (
                        group.get("additional_data", {}).get(key, {}).get("status")
                        if key in STUDENT_RESOURCES
                        else group.get("source_status", {}).get(key)
                    )
                    if status == "ok":
                        updates[key] = self.last_successful_update
            self._stamp_account_resources(data, requested)
            self._stamp_changes(previous, data)
            # Holidays come from a separate endpoint that may fail on its own. If it
            # failed, keep the previous holidays (fresh or already cached) and flag
            # them as cached, preserving when they were last actually fetched.
            if "holidays" in requested and data.get("holidays_status", "ok") == "ok":
                data["holidays_last_update"] = self.last_successful_update
            elif (
                "holidays" in requested
                and self.data
                and data.get("holidays_status") != "disabled"
                and "holidays" in self.data
                and (self.data.get("holidays_status", "ok") == "ok" or self.data.get("holidays_cached"))
            ):
                data["holidays"] = self.data["holidays"]
                data["holidays_cached"] = True
                data["holidays_last_update"] = self.data.get("holidays_last_update", previous_update)
            if not self.failed_datasets:
                _async_clear_issue_notification(self.hass, self.entry)
            _LOGGER.debug("Coordinator update completed; students=%d", len(data.get("students", [])))
            # A picture-only refresh (after a cached start) or one started by a notification is
            # not a refresh of the hub: the interval-mode startup cooldown reads this timestamp.
            if not ((keep_refresh_ts or set(requested) == {"picture"}) and getattr(self, "last_refresh_ts", None)):
                self.last_refresh_ts = self.last_successful_update
            # Persist cache after every successful data update (interval, daily, or manual refresh)
            try:
                store = Store(self.hass, 1, f"{DOMAIN}.{self.entry.entry_id}.cache")
                await store.async_save(
                    {
                        "last_refresh_ts": self.last_refresh_ts,
                        # Profile pictures stay in memory only; their status map would
                        # otherwise claim pictures that a restart no longer has.
                        "data": {key: value for key, value in data.items() if key != "picture"},
                        "auth": getattr(self.client, "auth_data", {}),
                    }
                )
            except Exception as e:
                _LOGGER.debug("Failed saving cache after coordinator update: %s", e)
            if self.entry.options.get(CONF_STUDENT_SCHEDULES) and {
                student["id"] for student in previous.get("students", [])
            } != {student["id"] for student in data.get("students", [])}:
                self.hass.async_create_task(_async_setup_scheduler(self.hass, self.entry, expected_coordinator=self))
            if closed_features:
                self.hass.async_create_task(async_retire_data_types(self.hass, self.entry, closed_features))
            return data
        # Auth problems need user action, so they notify every time and, with cached
        # data, return it instead of failing (entities stay available, marked stale).
        except MashovPasswordChangeRequiredError as exc:
            self.data_stale = True
            self.auth_failed = True
            self.failed_datasets.update(
                self._failure_keys(requested or enabled_data(getattr(self.entry, "options", {})), student_data)
            )
            _async_show_password_change_notification(self.hass, self.entry, exc)
            if self.data:
                _LOGGER.warning(
                    "Mashov requires a password change for %s; keeping the last successful data",
                    self.entry.title,
                )
                return self.data
            _LOGGER.error("Authentication error during data update: %s", exc)
            raise UpdateFailed(f"Password change required: {exc}") from exc
        except MashovAuthError as exc:
            self.data_stale = True
            self.auth_failed = True
            self.failed_datasets.update(
                self._failure_keys(requested or enabled_data(getattr(self.entry, "options", {})), student_data)
            )
            _async_show_auth_notification(
                self.hass,
                self.entry,
                exc,
                getattr(self.client, "login_page_url", None),
            )
            if self.data:
                _LOGGER.warning(
                    "Mashov authentication failed for %s; keeping the last successful data",
                    self.entry.title,
                )
                return self.data
            _LOGGER.error("Authentication error during data update: %s", exc)
            raise UpdateFailed(f"Auth error: {exc}") from exc
        except MashovError as exc:
            # Portal/API errors are usually transient: notify immediately only when
            # there is nothing cached, otherwise on exactly the 3rd consecutive failure
            # (not on every later one) to avoid notification spam.
            self.data_stale = True
            self.auth_failed = False
            self._consecutive_failures += 1
            self.client.note_refresh_failed()
            if not self.data or self._consecutive_failures == 3:
                _async_show_error_notification(self.hass, self.entry, "Mashov refresh failed", exc)
            _LOGGER.error("Mashov error during data update: %s", exc)
            raise UpdateFailed(f"Mashov error: {exc}") from exc
        except Exception as exc:
            self.data_stale = True
            self.auth_failed = False
            self._consecutive_failures += 1
            self.client.note_refresh_failed()
            # Internal (programming) errors: notify once with report links.
            # Other unexpected errors (network, timeouts): same rule as MashovError.
            reportable = is_internal_error(exc)
            if (reportable and not self._internal_error_notified) or (
                not reportable and (not self.data or self._consecutive_failures == 3)
            ):
                _async_show_error_notification(self.hass, self.entry, "Mashov refresh failed", exc)
                self._internal_error_notified |= reportable
            _LOGGER.error("Unexpected error during data update: %s", exc)
            raise UpdateFailed(f"Unexpected error: {exc}") from exc
