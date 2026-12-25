"""Read permission signals from the current Mashov login, without probing data."""

from homeassistant.helpers.event import async_track_time_change

from .const import DOMAIN

CONF_PERMISSION_CHECK = "permission_check"
CONF_PERMISSION_TIME = "permission_time"
CHECK_MODES = ("daily", "weekly", "off")
DEFAULT_CHECK_TIME = "06:00:00"


def schedule_permission_check(hass, coordinator, mode, clock):
    """One local-time timer per hub, replaced with the other scheduler jobs."""
    hour, minute, second = map(int, clock.split(":"))
    active = True

    async def check(now):
        if active and (mode == "daily" or (mode == "weekly" and now.weekday() == 6)):
            await coordinator.async_check_permissions()

    cancel = async_track_time_change(hass, check, hour=hour, minute=minute, second=second)

    def unsubscribe():
        nonlocal active
        active = False
        cancel()

    return unsubscribe


# Match the parent portal's gates. Do not infer access to an unrelated route
# (e.g. report cards from periodic grades, or incoming mail from outgoing mail).
_REQUIRED = {
    "weekly_plan": "allowStudentsGroupPlans",
    "timetable": "hasStudentsTimeTable",
    "lessons_history": "hasParentsHistory",
    "grades": "hasParentsRegularGrades",
    "periodic_grades": "hasParentsPeriodicGrades",
    "follow_up": "hasParentsMaakav",
    "behavior": "hasParentsBehave",
    "outside_behavior": "hasParentsBehave",
    "attendance_counts": "hasParentsBehave",
}
_DENIED = {
    "justification_requests": "denyStudentsJustificationRequests",
    "report_cards": "deniedRepCards",
}


def school_blocks(auth: dict) -> set[str]:
    """Unknown permissions retain normal HTTP handling and per-route backoff."""
    token = auth.get("accessToken")
    if not isinstance(token, dict):
        return set()
    options = token.get("schoolOptions")
    if not isinstance(options, dict):
        options = {}
    blocked = {key for key, flag in _REQUIRED.items() if options.get(flag) is False}
    blocked.update(key for key, flag in _DENIED.items() if options.get(flag) is True)
    # Weekly plans are opt-in. Mashov omits the switch entirely at schools
    # without plans. Don't mistake a legacy/partial login for a school policy.
    if (
        "allowStudentsGroupPlans" not in options
        and options.get("hasParents") is True
        and isinstance(options.get("hasParentsPeriodicGrades"), bool)
        and isinstance(options.get("hasStudentsTimeTable"), bool)
    ):
        blocked.add("weekly_plan")
    settings = token.get("schoolSettings")
    if isinstance(settings, dict) and settings.get("allowStudentsFiles") is False:
        blocked.add("student_files")
    return blocked


def entry_blocks(hass, entry) -> set[str]:
    """Only expose dataset names to the options flow and schedule editor."""
    if entry is None:
        return set()
    client = hass.data.get(DOMAIN, {}).get(entry.entry_id, {}).get("client")
    return getattr(client, "school_blocked", set())
