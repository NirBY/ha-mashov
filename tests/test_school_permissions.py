"""School-wide permissions are independent from local selections and empty results."""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from custom_components.mashov import MashovCoordinator, _async_setup_scheduler
from custom_components.mashov.config_flow import OptionsFlowHandler
from custom_components.mashov.mashov_client import MashovClient, MashovError
from custom_components.mashov.schedule_panel import websocket_get
from custom_components.mashov.school_permissions import school_blocks

from .test_roster_change import _response


async def test_options_check_schedule_independent_of_data_and_writes(hass, mock_config_entry):
    mock_config_entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    fields = form["data_schema"].schema["school_permissions"].schema.schema
    assert {str(k): k.default() for k in fields} == {"permission_check": "daily", "permission_time": "06:00:00"}
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"school_permissions": {"permission_check": "weekly", "permission_time": "07:35:00"}}
    )
    assert result["type"] == "create_entry"
    assert mock_config_entry.options["permission_check"] == "weekly"
    assert mock_config_entry.options["permission_time"] == "07:35:00"
    assert not mock_config_entry.options.get("allow_approval_answers")


async def test_permission_timer_weekly_and_unsubscribe(hass, mock_config_entry):
    entry = mock_config_entry
    entry.add_to_hass(hass)
    opts = {"permission_check": "weekly", "permission_time": "07:35", "notification_refresh": False}
    hass.config_entries.async_update_entry(entry, options=opts)
    coordinator = MashovCoordinator(hass, MagicMock(), entry)
    coordinator.async_check_permissions = AsyncMock()
    hass.data["mashov"][entry.entry_id] = {"coordinator": coordinator}
    with patch("custom_components.mashov.school_permissions.async_track_time_change") as timer:
        await _async_setup_scheduler(hass, entry)
        assert timer.call_args.kwargs == {"hour": 7, "minute": 35, "second": 0}
        check = timer.call_args.args[1]
        await check(datetime(2026, 12, 19))
        coordinator.async_check_permissions.assert_not_awaited()
        await check(datetime(2026, 12, 20))
        coordinator.async_check_permissions.assert_awaited_once()
        hass.config_entries.async_update_entry(entry, options={**opts, "permission_check": "off"})
        await _async_setup_scheduler(hass, entry)
        timer.return_value.assert_called_once()
        timer.assert_called_once()
        await check(datetime(2026, 12, 27))
        coordinator.async_check_permissions.assert_awaited_once()
    for cancel in hass.data["mashov"][entry.entry_id]["unsub_daily"]:
        cancel()
    await coordinator.async_shutdown()


async def test_check_reopens_only_selected_and_publishes_revocation(hass, mock_config_entry):
    selected = ["periodic_grades", "grades", "homework"]
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_config_entry, options={"enabled_data": selected})
    client = _client(
        selected, {"hasParentsPeriodicGrades": False, "hasParentsRegularGrades": True, "hasParentsMaakav": False}
    )
    coordinator = MashovCoordinator(hass, client, mock_config_entry)
    coordinator.data = await client.async_fetch_all()
    client._session.get.reset_mock()
    client._resource_retry_after[("student", "periodic_grades")] = (float("inf"), "forbidden")

    async def login(_):
        client._auth_data = {
            "accessToken": {
                "schoolOptions": {
                    "hasParentsPeriodicGrades": True,
                    "hasParentsRegularGrades": False,
                    "hasParentsMaakav": True,
                }
            }
        }

    client.async_init = login
    await coordinator.async_check_permissions()
    client._session.get.assert_called_once()
    assert client._session.get.call_args.args[0].endswith("/periodic")
    group = coordinator.data["by_slug"]["student"]
    assert group["source_status"]["grades"] == "forbidden"
    assert group["additional_data"]["periodic_grades"]["status"] == "ok"
    assert "follow_up" not in group["additional_data"]
    await coordinator.async_check_permissions()
    client._session.get.assert_called_once()
    await coordinator.async_shutdown()


async def test_check_failed_login_keeps_previous_permissions():
    client = _client(["grades"], {"hasParentsRegularGrades": False})
    client.async_init = AsyncMock(side_effect=MashovError("unavailable"))
    with pytest.raises(MashovError):
        await client.async_refresh_permissions()
    assert client.school_blocked == {"grades"}
    client._session.get.assert_not_called()


def _client(selected, options):
    client = MashovClient("123", 2027, "test", "test", enabled_data=selected)
    client._students = [{"id": "student", "slug": "student", "name": "Student"}]
    client._headers = {"X-Csrf-Token": "synthetic"}
    client._session = MagicMock(closed=False)
    client._session.get.return_value = _response(200, [])
    client._auth_data = {"accessToken": {"schoolOptions": options}}
    return client


async def test_no_blocked_requests_including_attendance_dependencies():
    options = {
        "hasParents": True,
        "hasStudentsTimeTable": False,
        "hasParentsHistory": False,
        "hasParentsRegularGrades": False,
        "hasParentsPeriodicGrades": False,
        "hasParentsBehave": False,
        "hasParentsMaakav": False,
        "denyStudentsJustificationRequests": True,
        "deniedRepCards": True,
    }
    selected = [
        "timetable",
        "weekly_plan",
        "lessons_history",
        "grades",
        "periodic_grades",
        "behavior",
        "attendance_counts",
        "outside_behavior",
        "follow_up",
        "justification_requests",
        "report_cards",
        "student_files",
    ]
    client = _client(selected, options)
    client._auth_data["accessToken"]["schoolSettings"] = {"allowStudentsFiles": False}
    assert client.school_blocked == set(selected)
    result = (await client.async_fetch_all())["by_slug"]["student"]
    client._session.get.assert_not_called()
    for key in selected:
        if key in result["source_status"]:
            assert result["source_status"][key] == "forbidden"
        else:
            assert result["additional_data"][key] == {"items": [], "status": "forbidden"}


async def test_empty_report_cards_separate_from_periodic_grades_and_grant_on_next_login():
    client = _client(
        ["weekly_plan", "periodic_grades", "report_cards"],
        {"allowStudentsGroupPlans": True, "hasParentsPeriodicGrades": False},
    )
    result = (await client.async_fetch_all())["by_slug"]["student"]
    assert result["source_status"]["weekly_plan"] == "ok"
    assert result["additional_data"]["report_cards"] == {"items": [], "status": "ok"}
    assert result["additional_data"]["periodic_grades"]["status"] == "forbidden"
    assert client._session.get.call_count == 2
    client._auth_data = {"accessToken": {"schoolOptions": {"hasParentsPeriodicGrades": True}}}
    result = (await client.async_fetch_all())["by_slug"]["student"]
    assert result["additional_data"]["periodic_grades"]["status"] == "ok"
    assert client._session.get.call_count == 5


def test_partial_metadata_is_not_a_denial():
    for options in [None, {}, {"hasParents": True}, {"hasParentsPeriodicGrades": "false"}]:
        assert not school_blocks({"accessToken": {"schoolOptions": options}})


async def test_unknown_school_permission_backs_off_after_http_denial():
    client = _client(["holidays"], {})
    client._session.get.return_value = _response(403, [])
    for _ in range(2):
        assert (await client.async_fetch_all())["holidays_status"] == "http_403"
    client._session.get.assert_called_once()
    assert not client.school_blocked


async def test_restore_and_both_settings_views_respect_school(hass, mock_config_entry):
    auth = {"accessToken": {"children": [{"childGuid": "student"}], "schoolOptions": {"hasStudentsTimeTable": False}}}
    client = MashovClient(
        "123",
        2027,
        "test",
        "test",
        enabled_data=["timetable"],
        saved_auth={"csrf_token": "synthetic", "local_auth": auth},
    )
    assert client.school_blocked == {"timetable"}
    client._session = MagicMock(closed=False)
    await client.async_init(None)
    client._session.get.assert_not_called()
    mock_config_entry.add_to_hass(hass)
    hass.data.setdefault("mashov", {})[mock_config_entry.entry_id] = {"client": client}
    flow = OptionsFlowHandler(mock_config_entry)
    flow.hass = hass
    hass.config.language = "en"
    summary = await flow._schedule_summary({})
    assert "Blocked by the school" in summary.split("<details>")[0]
    connection = Mock()
    await websocket_get.__wrapped__.__wrapped__(hass, connection, {"id": 1, "language": "he"})
    payload = connection.send_result.call_args.args[1]
    assert payload["entries"][0]["school_blocked"] == ["timetable"]
    assert payload["ui"]["school_blocked"] == "חסום על ידי בית הספר"
