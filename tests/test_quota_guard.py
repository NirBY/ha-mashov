"""The owning integration explicitly offers only its current HTTP session."""

from custom_components.mashov.mashov_client import MashovClient, _normalize_homework_files

from .test_setup_resilience import DATA, _patch_cache, _patch_client


async def test_owned_session_tracks_open_close_and_replacement():
    client = MashovClient("123", 2027, "test", "test")
    assert client.quota_guard_sessions == ()
    try:
        await client.async_open_session()
        first = client.quota_guard_sessions[0]
        await client.async_close()
        assert first.closed
        assert client.quota_guard_sessions == ()
        await client.async_open_session()
        assert client.quota_guard_sessions[0] is not first
    finally:
        await client.async_close()


async def test_cached_setup_and_reload_publish_current_runtime(hass, mock_config_entry):
    mock_config_entry.add_to_hass(hass)
    patcher, client = _patch_client()
    client.quota_guard_sessions = ()
    try:
        with _patch_cache({"data": DATA}):
            assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
            await hass.async_block_till_done()
            first = mock_config_entry.runtime_data
            assert first.client is client
            assert first.quota_guard_sessions == ()
            offered = object()
            client.quota_guard_sessions = (offered,)
            assert first.quota_guard_sessions == (offered,)
            assert await hass.config_entries.async_reload(mock_config_entry.entry_id)
            await hass.async_block_till_done()
            assert mock_config_entry.runtime_data is not first
            assert mock_config_entry.runtime_data.quota_guard_sessions == (offered,)
            assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    finally:
        patcher.stop()


def test_existing_homework_attachment_metadata_survives_upgrade():
    assert _normalize_homework_files(None) == []
    assert _normalize_homework_files(
        [
            None,
            {},
            {"fileId": "", "fileName": "Empty"},
            {"fileId": "synthetic-id", "fileName": "Homework.pdf", "privateExtra": "omit"},
        ]
    ) == [{"file_id": "synthetic-id", "file_name": "Homework.pdf"}]
