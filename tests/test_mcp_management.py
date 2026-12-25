"""Exercise opt-in admin tools with an HA user context and synthetic student data."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
import pytest
import voluptuous as vol

from custom_components.mashov import MashovCoordinator
from custom_components.mashov.llm_api import MashovDataAPI

from .test_llm_api import setup_api, unwrap


async def test_events_separated_no_initial_or_repeated_alerts(hass, mock_config_entry):
    from .test_setup_resilience import _patch_cache, _patch_client

    mock_config_entry.add_to_hass(hass)
    patcher, _client = _patch_client()
    events = []
    hass.bus.async_listen("mashov_school_update", lambda e: events.append(e.data))
    try:
        with _patch_cache(None):
            assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
            await hass.async_block_till_done()
            c = hass.data["mashov"][mock_config_entry.entry_id]["coordinator"]
            assert not events
            data = deepcopy(c.data)
            group = next(iter(data["by_slug"].values()))
            group.setdefault("source_status", {}).update(homework="ok", grades="ok")
            group["homework"] = [{"homework": "task", "subject_name": "Math"}]
            group["grades"] = [{"grade": 95}]
            old = deepcopy(data)
            old_group = next(iter(old["by_slug"].values()))
            old_group.update(homework=[], grades=[])
            c._stamp_changes(old, data)
            c._stamp_changes(data, deepcopy(data))
            await hass.async_block_till_done()
            assert sorted(e["dataset"] for e in events) == ["grades", "homework"]
            assert next(e for e in events if e["dataset"] == "homework")["assignments"][0]["homework"] == "task"
            assert "95" not in str(next(e for e in events if e["dataset"] == "grades")["assignments"])
            await hass.config_entries.async_unload(mock_config_entry.entry_id)
    finally:
        patcher.stop()


async def tools_for(hass):
    entry, c, ctx = setup_api(hass)
    entry.options["mcp_manage"] = True
    c.client = SimpleNamespace(school_blocked={"grades"}, pictures={})
    c.auth_failed = False
    c.async_check_permissions = AsyncMock(return_value=True)
    c.async_refresh_datasets = AsyncMock(return_value=True)
    instance = await MashovDataAPI(hass, entry).async_get_api_instance(ctx)
    tools = {t.name: t for t in instance.tools}
    assert len(tools) == 9

    async def call(tool, **args):
        t = tools["mashov__" + tool]
        return unwrap(await t.async_call(hass, llm.ToolInput(tool_name=t.name, tool_args=args), ctx))

    return entry, c, call


async def test_safe_actions_and_revocation(hass):
    entry, c, call = await tools_for(hass)
    assert (await call("manage", action="check_permissions"))["success"]
    await call("manage", action="refresh", student_id="child", dataset="homework")
    c.async_refresh_datasets.assert_awaited_once_with({"homework"}, student_data={"child": {"homework"}}, notified=True)
    for args in [
        {"action": "select", "dataset": "grades", "enabled": False},
        {"action": "refresh", "dataset": "grades"},
        {"action": "refresh", "student_id": "other"},
        {"action": "preferences", "confirm": True, "allow_approval_answers": True},
        {"action": "preferences", "confirm": True, "mcp_manage": True},
        {"action": "answer"},
    ]:
        with pytest.raises((HomeAssistantError, vol.Invalid)):
            await call("manage", **args)
    with patch.object(hass.config_entries, "async_update_entry") as update:
        await call(
            "manage",
            action="schedule",
            student_id="child",
            dataset="homework",
            schedule_type="daily",
            schedule_time="14:30",
            confirm=True,
        )
        assert (
            update.call_args.kwargs["options"]["student_schedules"]["child"]["overrides"]["homework"]["schedule_time"]
            == "14:30"
        )
        await call("manage", action="preferences", permission_time="11:12", notification_interval=9, confirm=True)
        assert update.call_args.kwargs["options"]["notification_interval"] == 9
        await call("manage", action="select", dataset="behavior", enabled=False, confirm=True)
        assert "behavior" not in update.call_args.kwargs["options"]["enabled_data"]
    entry.options["mcp_manage"] = False
    for name in ("manage", "files", "history"):
        with pytest.raises(HomeAssistantError):
            await call(name, action="check_permissions")
    hass.auth.async_get_user.return_value = SimpleNamespace(is_admin=False)
    with pytest.raises(HomeAssistantError):
        await call("health")


async def test_coverage_and_search(hass):
    entry, c, call = await tools_for(hass)
    entry.options["enabled_data"] = ["grades", "homework", "weekly_plan"]
    group = c.data["by_slug"]["child"]
    group["weekly_plan"] = []
    group["homework"] = [{"lesson_date": "2026-12-01", "text": "Math"}, {"lesson_date": "2026-12-02", "text": "Math"}]
    group["source_last_update"] = {"homework": 123}
    assert len((await call("catalog"))["all_types"]) == 25
    rows = {r["dataset"]: r["state"] for r in (await call("availability"))["sources"]}
    assert rows["grades"] == "blocked" and rows["weekly_plan"] == "empty" and rows["mailbox"] == "disabled"
    assert (await call("health"))["status"] == "ok"
    assert (await call("updates"))["sources"][0]["last_update"] == 123
    pages = (await call("all", query="math", date_from="2026-12-02"))["pages"]
    assert sum(p["total"] for p in pages) == 1
    assert next(p for p in pages if p["dataset"] == "grades")["items"] == []
    c.auth_failed = True
    assert (await call("health"))["status"] == "authentication_failed"


async def test_change_history_and_file_scope(hass):
    entry, c, call = await tools_for(hass)
    c.hass = hass
    c.last_successful_update = 123
    prev = deepcopy(c.data)
    c.data["by_slug"]["child"]["homework"] = [{"lesson_date": "2026-12-02", "text": "Math"}]
    MashovCoordinator._stamp_changes(c, prev, c.data)
    first = await call("history", limit=1)
    assert first["has_more"]
    second = await call("history", after=first["cursor"])
    assert second["changes"][0]["item"]["text"] == "Math"
    c.client.school_blocked.add("homework")
    assert (await call("history"))["changes"] == []
    c.client.pictures = {"child": (b"abc", "image/png", 123)}
    c.data["picture"] = {"by_student": {"child": "ok"}}
    assert (await call("files", file_ref="picture:child"))["base64"] == "YWJj"
    entry.options["enabled_data"].remove("picture")
    with pytest.raises(HomeAssistantError):
        await call("files", file_ref="picture:child")
