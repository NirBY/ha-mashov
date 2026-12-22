"""Mashov Live dashboard: student normalization, dashboard building, discovery and the service.

Protects per-student visibility (family plus the student's own viewers), rejection of
empty/ambiguous input, automatic discovery of every registered child, and saving into an
existing storage-mode Lovelace dashboard.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.components.lovelace.const import ConfigNotFound
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
import pytest

from custom_components.mashov.const import DOMAIN
from custom_components.mashov.live_dashboard import (
    _popup_markdown,
    _tomorrow_line,
    build_live_dashboard,
    normalize_students,
    resolve_students,
)

KID = {
    "name": "Noa",
    "emoji": "🚀",
    "label": "4A",
    "person": "person.noa",
    "accent": [255, 0, 16],
    "homework": "sensor.noa_homework",
    "behavior": "sensor.noa_behavior",
    "timetable": "sensor.noa_timetable",
    "holidays": "sensor.holidays",
    "calendar": "calendar.school",
}


def _sections(config):
    """Return the sections of the first (only) view of a generated dashboard config."""
    return config["views"][0]["sections"]


def test_normalize_skips_empty_slots_and_converts_accent():
    """Blank/None slots are skipped and an RGB accent list becomes a hex colour with a stable hash."""
    students = normalize_students([KID, {"name": ""}, {"name": "  "}, None])

    assert len(students) == 1
    assert students[0]["accent"] == "#ff0010"
    assert students[0]["hash"] == "#mashov-student-1"
    assert students[0]["grades"] is None


def test_generated_blueprint_view_contains_recent_checklist_and_full_week():
    students = normalize_students([{**KID, "homework_checklist": "todo.noa_homework", "bells": "sensor.bells"}])
    config = build_live_dashboard(
        students, title="School", family_user_ids=["parent"], viewer_user_ids={}, homework_days=5
    )
    cards = _sections(config)[1]["cards"]
    checklist = next(card for card in cards if card["type"] == "custom:mashov-homework-card")
    assert checklist["days"] == 5 and checklist["collapsed"] is True
    assert checklist["source_entity"] == KID["homework"]
    week = next(card for card in cards if card["type"] == "custom:mashov-weekly-card")
    assert week["bells_entity"] == "sensor.bells"
    popup = next(card for card in cards if card.get("hash") == students[0]["hash"] + "-homework")
    assert popup["cards"][0]["days"] == 5 and popup["cards"][0]["collapsed"] is False


def test_normalize_requires_a_student_and_core_sensor():
    """Input without any named student, or a student without homework/timetable, is rejected."""
    with pytest.raises(ServiceValidationError):
        normalize_students([{"name": ""}])
    with pytest.raises(ServiceValidationError):
        normalize_students([{"name": "Noa", "behavior": "sensor.noa_behavior"}])


def test_build_restricts_only_students_with_viewers():
    """Each student section is visible to the family plus that student's viewers, if any."""
    noa, dan = normalize_students([KID, {"name": "Dan", "homework": "sensor.dan_homework"}])

    config = build_live_dashboard(
        [noa, dan],
        title="Live",
        family_user_ids=["parent"],
        viewer_user_ids={noa["hash"]: ["noa-user"], dan["hash"]: []},
    )
    hero, noa_section, dan_section = _sections(config)

    assert hero["column_span"] == 3
    assert noa_section["visibility"] == [{"condition": "user", "users": ["parent", "noa-user"]}]
    assert dan_section["visibility"] == [{"condition": "user", "users": ["parent"]}]

    noa_card = noa_section["cards"][0]
    noa_popup = next(card for card in noa_section["cards"] if card.get("hash") == noa["hash"])
    assert noa_card["entity"] == "person.noa"
    assert noa_card["force_icon"] is False
    assert "#ff0010" in noa_card["styles"]
    assert noa_popup["hash"] == noa["hash"]
    assert noa_popup["cards"][-1]["card_type"] == "calendar"

    dan_card = dan_section["cards"][0]
    dan_popup = next(card for card in dan_section["cards"] if card.get("hash") == dan["hash"])
    assert dan_card["icon"] == "mdi:account-school"
    assert [group["group"][0]["entity"] for group in dan_card["sub_button"]["bottom"]] == ["sensor.dan_homework"]
    assert len(dan_popup["cards"]) == 1


async def test_service_saves_into_existing_storage_dashboard(hass: HomeAssistant):
    """The service resolves person entities to user IDs and saves into the target dashboard."""
    # Fake Lovelace storage dashboard (no saved config yet) and a resource list containing Bubble Card.
    target = SimpleNamespace(mode="storage", async_save=AsyncMock(), async_load=AsyncMock(side_effect=ConfigNotFound))
    resources = SimpleNamespace(async_items=lambda: [{"url": "/hacsfiles/Bubble-Card/bubble-card.js"}])
    hass.data["lovelace"] = SimpleNamespace(dashboards={"mashov-live": target}, resources=resources)
    hass.states.async_set("person.noa", "home", {"user_id": "noa-user"})
    hass.states.async_set("person.parent", "home", {"user_id": "parent-user"})
    # A person without a linked user contributes no user ID to the visibility list.
    hass.states.async_set("person.guest", "home", {})
    assert await async_setup_component(hass, DOMAIN, {})

    response = await hass.services.async_call(
        DOMAIN,
        "create_live_dashboard",
        {
            "family": ["person.parent"],
            "students": [{**KID, "viewers": ["person.guest"]}, {"name": "", "homework": ""}],
        },
        blocking=True,
        return_response=True,
    )

    assert response == {"dashboard": "mashov-live", "students": 1, "bubble_card_found": True}
    saved = target.async_save.await_args.args[0]
    assert _sections(saved)[1]["visibility"] == [{"condition": "user", "users": ["parent-user", "noa-user"]}]


async def test_service_explains_missing_dashboard(hass: HomeAssistant):
    """An unknown target dashboard raises a validation error saying it was not found."""
    hass.data["lovelace"] = SimpleNamespace(dashboards={}, resources=None)
    assert await async_setup_component(hass, DOMAIN, {})

    with pytest.raises(ServiceValidationError, match="was not found"):
        await hass.services.async_call(
            DOMAIN,
            "create_live_dashboard",
            {"dashboard": "missing", "students": [KID]},
            blocking=True,
            return_response=True,
        )


def _register_child(registry, entry_id: str, student_id: str) -> None:
    """Register the sensor and calendar entities a Mashov hub creates for one student."""
    for key in (
        "homework",
        "timetable",
        "behavior",
        "grades",
        "message_board",
        "attendance_counts",
        "study_groups",
        "lessons_count",
    ):
        registry.async_get_or_create("sensor", DOMAIN, f"mashov_{entry_id}_{student_id}_{key}")
    registry.async_get_or_create("image", DOMAIN, f"mashov_{entry_id}_{student_id}_picture")
    registry.async_get_or_create("todo", DOMAIN, f"mashov_{entry_id}_{student_id}_checklist_homework")
    registry.async_get_or_create("sensor", DOMAIN, f"mashov_{entry_id}_bells")
    registry.async_get_or_create("sensor", DOMAIN, f"mashov_{entry_id}_holidays")
    registry.async_get_or_create("calendar", DOMAIN, f"mashov_{entry_id}_holidays_calendar")


def test_manual_list_has_no_student_cap():
    """A manually supplied student list is not truncated to a fixed maximum."""
    raw = [{"name": f"Child {index}", "homework": f"sensor.child_{index}_homework"} for index in range(10)]

    assert len(normalize_students(raw)) == 10


async def test_discovers_every_child_and_keeps_unlisted_ones_private(hass: HomeAssistant):
    """All children across hubs are discovered; customized ones gain viewers, the rest stay family-only."""
    registry = er.async_get(hass)
    hubs = {}
    # Two hubs with 10 children in total; names carry the class label in parentheses.
    for hub, count in (("one", 6), ("two", 4)):
        children = []
        for index in range(count):
            student_id = f"{hub}-{index}"
            _register_child(registry, hub, student_id)
            children.append({"id": student_id, "name": f"Child {hub} {index} (A{index})"})
        hubs[hub] = {"coordinator": SimpleNamespace(data={"students": children})}
    hass.data[DOMAIN] = hubs

    resolved = resolve_students(
        hass, [{"name": "Child one 0", "emoji": "🌟", "person": "person.kid", "next_school_day": True}]
    )

    assert len(resolved) == 10
    first = next(student for student in resolved if student["id"] == "one-0")
    assert first["emoji"] == "🌟"
    assert first["label"] == "A0"
    assert first["person"] == "person.kid"
    assert first["next_school_day"] is True
    assert first["homework"].startswith("sensor.")
    assert first["calendar"].startswith("calendar.")
    for key in ("attendance_counts", "study_groups", "lessons_count", "picture"):
        assert registry.async_get(first[key]).unique_id == f"mashov_one_one-0_{key}"
    assert registry.async_get(first["bells"]).unique_id == "mashov_one_bells"
    untouched = next(student for student in resolved if student["id"] == "two-3")
    assert untouched["emoji"] == ""
    assert untouched["family_only"] is True
    assert untouched["next_school_day"] is False
    assert registry.async_get(untouched["bells"]).unique_id == "mashov_two_bells"

    with pytest.raises(ServiceValidationError, match="Choose the family"):
        build_live_dashboard(resolved, title="Live", family_user_ids=[], viewer_user_ids={})

    config = build_live_dashboard(
        resolved,
        title="Live",
        family_user_ids=["parent"],
        viewer_user_ids={first["hash"]: ["kid-user"]},
    )
    limited = [section for section in _sections(config) if "visibility" in section]

    assert len(limited) == 10
    assert all(section["visibility"][0]["users"][0] == "parent" for section in limited)
    matched = next(
        section for section in limited if any(card.get("hash") == first["hash"] for card in section["cards"])
    )
    assert matched["visibility"] == [{"condition": "user", "users": ["parent", "kid-user"]}]


async def test_discovery_omits_deselected_entities(hass: HomeAssistant):
    registry = er.async_get(hass)
    _register_child(registry, "hub", "student")
    grade_id = registry.async_get_entity_id("sensor", DOMAIN, "mashov_hub_student_grades")
    registry.async_update_entity(grade_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
    hass.data[DOMAIN] = {
        "hub": {"coordinator": SimpleNamespace(data={"students": [{"id": "student", "name": "Example"}]})}
    }
    assert resolve_students(hass, [])[0]["grades"] is None


async def test_unknown_or_ambiguous_customization_is_rejected(hass: HomeAssistant):
    """A customization matching no student or several students is rejected; an exact match applies."""
    registry = er.async_get(hass)
    children = []
    for student_id, name in (("a", "Noa One (1A)"), ("b", "Noa Two (1B)")):
        _register_child(registry, "hub", student_id)
        children.append({"id": student_id, "name": name})
    hass.data[DOMAIN] = {"hub": {"coordinator": SimpleNamespace(data={"students": children})}}

    with pytest.raises(ServiceValidationError, match="more than one"):
        resolve_students(hass, [{"name": "Noa", "emoji": "🌟"}])
    with pytest.raises(ServiceValidationError, match="No Mashov student matches"):
        resolve_students(hass, [{"name": "Someone else"}])

    resolved = resolve_students(hass, [{"name": "Noa One", "emoji": "🌟"}])
    assert next(student for student in resolved if student["id"] == "a")["emoji"] == "🌟"
    assert next(student for student in resolved if student["id"] == "b")["emoji"] == ""


@pytest.mark.parametrize("url_path", ["lovelace", "map"])
async def test_built_in_dashboard_requires_explicit_overwrite(hass: HomeAssistant, url_path: str):
    """An uncustomized Overview/Map has no stored config; it is replaced only with overwrite: true."""
    target = SimpleNamespace(mode="storage", async_save=AsyncMock(), async_load=AsyncMock(side_effect=ConfigNotFound))
    hass.data["lovelace"] = SimpleNamespace(dashboards={url_path: target}, resources=None)
    assert await async_setup_component(hass, DOMAIN, {})
    # No linked person, so the card needs no user mapping; only the dashboard guard is exercised.
    call = {"dashboard": url_path, "students": [{**KID, "person": None}]}

    with pytest.raises(ServiceValidationError, match="built-in"):
        await hass.services.async_call(DOMAIN, "create_live_dashboard", call, blocking=True, return_response=True)
    target.async_save.assert_not_awaited()

    await hass.services.async_call(
        DOMAIN, "create_live_dashboard", {**call, "overwrite": True}, blocking=True, return_response=True
    )
    target.async_save.assert_awaited_once()


async def test_family_without_user_never_saves_public_manual_cards(hass):
    target = SimpleNamespace(mode="storage", async_save=AsyncMock(), async_load=AsyncMock(return_value={}))
    hass.data["lovelace"] = SimpleNamespace(dashboards={"mashov-live": target}, resources=None)
    hass.states.async_set("person.parent", "home", {})
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError, match="selected family"):
        await hass.services.async_call(
            DOMAIN,
            "create_live_dashboard",
            {"family": ["person.parent"], "students": [{**KID, "person": None}]},
            blocking=True,
        )
    target.async_save.assert_not_awaited()


async def test_same_student_on_two_hubs_has_distinct_popups(hass):
    registry = er.async_get(hass)
    for hub in ("parent-one", "parent-two"):
        _register_child(registry, hub, "same-child")
    hass.data[DOMAIN] = {
        hub: {"coordinator": SimpleNamespace(data={"students": [{"id": "same-child", "name": "Noa"}]})}
        for hub in ("parent-one", "parent-two")
    }
    students = resolve_students(hass, [])
    assert len(students) == 2
    assert len({student["hash"] for student in students}) == 2


async def test_unrelated_dashboard_requires_overwrite(hass):
    target = SimpleNamespace(
        mode="storage",
        async_save=AsyncMock(),
        async_load=AsyncMock(return_value={"views": [{"cards": [{"type": "markdown", "content": "Keep me"}]}]}),
    )
    hass.data["lovelace"] = SimpleNamespace(dashboards={"mashov-live": target}, resources=None)
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError, match="already has content"):
        await hass.services.async_call(
            DOMAIN, "create_live_dashboard", {"students": [{**KID, "person": None}]}, blocking=True
        )
    target.async_save.assert_not_awaited()


async def test_popup_renders_strictly_without_optional_fields(hass: HomeAssistant, freezer):
    """Issue #34: Markdown cards render strictly, so a missing room or subject must not raise."""
    freezer.move_to("2026-11-24T10:00:00+00:00")
    student = normalize_students([{**KID, "grades": "sensor.noa_grades", "noticeboard": "sensor.board"}])[0]
    lessons = [{"timeTable": {"day": day, "lesson": 1}, "groupDetails": {"subjectName": "Math"}} for day in range(1, 8)]
    lessons += [{"timeTable": {"day": day, "lesson": 2}, "groupDetails": None} for day in range(1, 8)]
    hass.states.async_set("sensor.noa_timetable", "14", {"items": lessons, "school_days": list(range(1, 8))})
    homework = [{"lesson_date": "2026-11-24T00:00:00"}, {"lesson_date": "2026-11-23T00:00:00", "homework": "p. 4"}]
    hass.states.async_set("sensor.noa_homework", "2", {"items": homework})
    hass.states.async_set("sensor.noa_behavior", "1", {"items": [{"lesson_date": "2026-11-24T00:00:00"}]})
    hass.states.async_set("sensor.noa_grades", "1", {"items": [{"subjectName": "Bible"}]})
    hass.states.async_set("sensor.board", "2", {"items": [{"id": 1}, {"eventtext": "Trip on Sunday"}]})

    text = Template(_popup_markdown(student), hass).async_render(strict=True)
    assert "| 1 | Math |  |  |" in text
    assert "| 2 |  |  |  |" in text
    assert "p. 4" in text
    assert "**Bible** ·  · <b></b>" in text
    assert "Trip on Sunday" in text


async def test_schedule_handles_partial_rows_and_numeric_strings(hass, freezer):
    freezer.move_to("2026-11-24T10:00:00+00:00")
    student = normalize_students([KID])[0]
    rows = [
        {"timeTable": {"day": "4", "lesson": "10"}, "groupDetails": {"subjectName": "Art"}},
        {"timeTable": {"day": 4, "lesson": 2}},
        {"timeTable": {"day": 4}},
        {"timeTable": None},
    ]
    hass.states.async_set(KID["timetable"], "4", {"items": rows})
    summary = Template(_tomorrow_line(student), hass).async_render(strict=True)
    assert "2 שיעורים · Art" in summary
    popup = Template(_popup_markdown(student), hass).async_render(strict=True)
    assert popup.index("| 2 |") < popup.index("| 10 | Art")


async def test_popup_skips_invalid_dates_and_preserves_zero_grades(hass):
    student = normalize_students([{**KID, "grades": "sensor.noa_grades"}])[0]
    for key, field in (("homework", "homework"), ("behavior", "achva_name")):
        rows = [{}, {"lesson_date": "invalid"}, {"lesson_date": "2026-11-23", field: key}]
        hass.states.async_set(KID[key], "3", {"items": rows})
    hass.states.async_set(student["grades"], "1", {"items": [{"grade": 0}]})
    popup = Template(_popup_markdown(student), hass).async_render(strict=True)
    assert "homework" in popup
    assert "behavior" in popup
    assert "<b>0</b>" in popup
