# Changelog

## [Unreleased]

## [1.10.0] - 2026-12-25

### School permissions and automatic refresh

The schedule editor now shows **🔒 Blocked by the school** when Mashov reports a restriction at sign-in. Home Assistant skips those requests, keeps your selections and refreshes newly available sources when access returns. An empty list alone never triggers a lock.

The separate check runs daily at **06:00 local time** by default. Choose a different time, Sundays only or Off in the hub options. Run `mashov.check_access` to check access immediately.

![Schedule editor showing a blocked weekly plan and term grades with sample data](https://raw.githubusercontent.com/NirBY/ha-mashov/v1.10.0/docs/images/school-access-110.png)

### Up to nine MCP tools per account

Six read tools let an authenticated Home Assistant administrator browse the catalog, query a data type, search across sources, review recent updates, find missing or disabled data and check connection health.

**Local management is opt-in for each account.** It adds change history, access to available cached files and actions to refresh data, check permissions, select sources and edit schedules or preferences. Grant this access only to trusted clients. MCP cannot change credentials, grant itself access or send answers to the school.

![Example client showing the nine tools returned by MCP with account prefixes removed](https://raw.githubusercontent.com/NirBY/ha-mashov/v1.10.0/docs/images/mcp-tools-110.png)

### Separate updates by type

Each selected source has its own Home Assistant event entity. Use `mashov_school_update` to route additions by student and type, including homework details, to an automation such as Telegram. Configure the destination in Home Assistant and restrict it to trusted recipients. MCP clients can retrieve changes using a history cursor. Notification refresh still checks the Mashov notification list on a schedule.

### Upgrade

Search for **Mashov** in Settings → Marketplace on Home Assistant 2026.11 and later, or in HACS on earlier versions. The catalog now has a dedicated `mashov-hacs.zip` archive. For manual installation, extract `mashov.zip` into `custom_components/`.

Restart Home Assistant after updating. Reconnect MCP clients after changing access so they discover the current tools. The new settings include English, Hebrew, Arabic, Russian and Ukrainian translations.

[Setup and MCP guide](https://github.com/NirBY/ha-mashov/blob/v1.10.0/docs/homework-and-mcp.md) · [מדריך להקמת סוכן בעברית](https://github.com/NirBY/ha-mashov/blob/v1.10.0/docs/mashov-agent-he.md) · [Full changes](https://github.com/NirBY/ha-mashov/compare/v1.9.0...v1.10.0)

## [1.9.0] - 2026-12-24

### Notification-based refresh is now on by default

You no longer have to wait for the next scheduled refresh to see a new grade or homework assignment. Every 15 minutes by default, Home Assistant checks Mashov’s notification list and refreshes the affected data you’ve enabled. You can change the interval (5–60 minutes) or turn it off under **Refresh schedules**. If you already turned it off, your choice is preserved.

This uses read-only polling of the Mashov notification list. It doesn’t mark notifications as read or use Firebase push. Regular refreshes continue for data that may have no notification, including noticeboard posts and holidays.

### Parent approvals and a separate write permission

Thanks to [Ziv Daniel (@ziv-daniel)](https://github.com/ziv-daniel) for contributing parent approval answers and activity list filters in [PR #32](https://github.com/NirBY/ha-mashov/pull/32).

**Writing to Mashov is off by default.** Select **Parent approvals** under **Data to fetch**, then open **🔴 Write permissions in Mashov** and enable **Allow answering parent approvals**. Enabling the switch alone sends nothing.

![Mashov write permissions with Allow answering parent approvals switched off](https://raw.githubusercontent.com/NirBY/ha-mashov/v1.9.0/docs/images/write-permissions-en.jpg)

A signed-in administrator can use [mashov.answer_school_activity](https://github.com/NirBY/ha-mashov/blob/v1.9.0/docs/services.md#mashovanswer_school_activity) to approve, approve with conditions or decline an activity, with an optional remark. The integration checks the deadline and the child’s eligibility before sending. Use Mashov for activities with questions, forms and the annual declaration.

### Activity lists in Home Assistant and MCP

You can show ended activities, hide answered activities and sort newest first. The child’s pending count stays unchanged. The [read-only MCP tool](https://github.com/NirBY/ha-mashov/blob/v1.9.0/docs/homework-and-mcp.md) now supports the same filtered activity list for each child. MCP cannot submit answers, even when write permission is enabled.

## [1.8.2] - 2026-12-22

### Fixed
- The dashboard now sorts lesson numbers numerically, skips incomplete timetable rows and shows lessons even when the subject is missing.
- Homework and behavior lists skip entries with missing or invalid dates. A grade of zero now displays as 0.
- Bag reminders skip unusable lessons and avoid matching weekly plans to lessons when both lack a group ID.

After upgrading, rerun the dashboard blueprint to refresh existing views. Reimport the bag reminder blueprint if you use it. Mashov school data remains read-only.

## [1.8.1] - 2026-12-08

- Ship the explicit integration-owned HTTP-session interface for Cloud Quota Guard. Session creation, replacement, close and entry reload are covered by tests.
- Preserve the locally installed 1.8.0 homework attachment IDs and filenames when upgrading.
- Counters do not change polling schedules, expose payloads or enable automatic cutoff.

## [1.7.1] - 2026-11-25

### Fixed
- The dashboard pop-up no longer fails with "Error while processing template" when a lesson has no room or another listed field is missing (#34). Markdown cards render templates strictly; missing fields now show as empty. Re-run the dashboard blueprint to update an existing view.
- A refresh started by a new notification that fails is retried after the next successful check, also after a restart, instead of waiting for the next scheduled refresh.
- A restart no longer skips an overdue full refresh in interval mode after several notification refreshes in a row.
- On upcoming days, a cancelled every-week lesson no longer shows that its slot takes place. When only a lesson that runs in some weeks is left at the start or end of the day, the weekly card leaves that time open and the cancellations sensor reports the shift as unknown.

## [1.7.0] - 2026-11-25

### Added
- Opt-in, read-only **Lesson cancellations** (`lesson_cancellations`, `timetable/changes`). Each child gets a sensor whose state is the number of cancellations from today on, with upcoming and recent rows (date, lesson, subject, teacher, reason) within the attribute budget. Subjects and teachers come from the timetable or study groups. Upcoming rows say whether they move the day's start or end.
- The weekly timetable marks cancelled lessons. On upcoming days, a cancelled first or last lesson moves the start or end time; past days keep the published hours.
- A school that does not publish cancellations (`isEnabled: false`) shows `not_offered` without a warning, retry delay or stale flag.
- Optional refresh when Mashov shows a new notification (off by default, in **Refresh schedules**). Every 15 minutes (5–60), the hub reads Mashov's notification list without marking anything read and refreshes only the data a new notification is about, between scheduled refreshes. Notification text is never logged or stored. It will be on by default from the next version.

### Changed
- The weekly card shows a day's start or end time when any lesson in its first or last slot runs every week. Before, a lesson that runs only in some weeks, listed first in that slot, hid the time.

### Fixed
- No more "new device" email every time the saved Mashov session expires (#33). Home Assistant now logs in as a private device in the Mashov app and renews expired sessions with that remembered device instead of the password. Adding a hub or changing its credentials logs in once instead of twice. If Mashov rejects the remembered device, the hub logs in with the password once and registers again.

### Privacy
- Cancellation reasons are staff-written text. They appear only in the sensor's attributes, are kept out of Recorder history, and are never logged, exported in diagnostics or returned by the Assist/MCP tool. Substitutions (`changes`) are counted only, until a real example is verified.
- Debug logs no longer include children's names when sensors are created.

## [1.6.0] - 2026-11-22

### Added
- Bundled, automatically loaded homework and weekly timetable cards with readable RTL layout and steady neon accents.
- Collapsible homework for the last three distinct reporting dates by default, an older-days toggle, and persistent checkboxes that strike through completed tasks without removing them. The dashboard blueprint accepts 1–14 recent homework dates.
- Weekly subjects and each child's daily start/end time, joined to their school's bells. A compact full-week sensor attribute preserves all weekdays despite raw-item limits. Holidays, missing times, partial data and week-specific lessons are labeled.
- Updated reusable dashboard blueprint, English/Hebrew documentation and recordings of the actual cards using fictional data only.

### Fixed
- The weekly table omits days without lessons, including holidays, while retaining any Friday with scheduled lessons. The README GIFs start with the product overview as their default preview (updated in the existing 1.6.0 release).
- Child and counter buttons open readable topic dialogs instead of raw sensor history.
- Attendance totals, justified/unjustified breakdowns, subject/teacher details, lesson counts and profile pictures are included when selected.

### Limitations
- Hours recalculate when the published Mashov timetable changes. Lesson cancellations published in Mashov are applied only with the opt-in Lesson cancellations source added in 1.7.0. Cancellations available only in messages or Shahaf/iScool are not interpreted automatically; no Shahaf connector is included.
- Bell times must be published by the school. Missing times are never inferred from another school's schedule.

## [1.4.0] - 2026-11-21

### Added
- Opt-in, read-only data (Data to fetch): lessons held and weekly hours per group (`lessonsCount`, #20), study groups and teachers (`groups`, #21), the school bell schedule as one hub sensor (#18), and student profile pictures as image entities kept in memory (#19). Pictures are never written to the cache or the recorder, and they are not exposed to the AI text tool.

### Fixed
- Registering a new hub from the schedules page (`/mashov-schedules?new=1`) failed form validation when the inline schedule editor was active.
- New hubs created from an autocomplete label or a bare school number no longer get the school number twice in their title.
- The schedule editor script is read outside the event loop at startup.
- A hub whose first setup fails without a cache is no longer visible to `refresh_now`, `set_options` or the MCP tools.
- The daily homework announcement blueprint and the Mashov Live holiday header skip malformed dates instead of failing to render.
- Profile pictures are read to the end; a picture that arrived in several network reads was stored cut off and reported as `ok`.
- After the Mashov password changes, a refresh makes one failed login instead of one per request (about six per child), which could lock the account. Requests still running are cancelled once the refresh fails.
- A daily or weekly refresh that fails for a network or server reason is retried after 5, 15 and 60 minutes instead of waiting for the next day or week. Rejected logins are not retried. Because the retries count as consecutive failures, the "could not refresh" notice now appears about 20 minutes after the scheduled time instead of three days later.
- After a restart, a daily or weekly refresh that was missed while Home Assistant was off, or that failed, runs right away. Each schedule is checked against when its own data last refreshed, so another schedule's refresh does not hide a missed run. A refresh that fails during a reload (newly selected data or new credentials) is retried like a scheduled one. Before, the restart cleared the stale flag and the old data was shown as current until the next scheduled time.
- Logging in again after a restored session expires starts from an empty cookie jar. The expired restored cookie could otherwise be sent instead of the new one, so every refresh failed with "Authentication failed after one retry" until Home Assistant restarted.
- A Mashov outage no longer switches off a data type that has its own refresh schedule. A server error only counts toward "turned off by the school" while Mashov answers another data type, in the same refresh or within the hour before; before, three hourly 503s on a type refreshed alone removed it from the selection.
- **Configure** tries a new username or password before saving it and shows "Authentication failed" or "Cannot reach Mashov" instead of saving credentials that do not work. After a credential change the hub logs in right away, also in daily and weekly mode, instead of at its next scheduled refresh (up to a week later).

## [1.3.1] - 2026-11-20

### Added
- The README and dashboard guide show a short Mashov Live usage GIF with fictional names, classes, subjects and messages. The earlier screenshots that contained real school content are no longer referenced.

### Changed
- `scripts/release.py` refuses to release unless the current branch is `main`, and it reads untracked file names line by line.

### Fixed
- Mailbox and parent-approval data survive consecutive transient failures (HTTP 5xx or a failed fetch). The first failed refresh no longer clears them. The retained snapshot is marked `retained` and its sensors show `data_stale` until a refresh succeeds. A forbidden response still replaces the data.

## [1.3.0] - 2026-11-20

Thanks to [@ziv-daniel](https://github.com/ziv-daniel) for proposing parent approvals (#23), mailbox attachments (#24) and the sanitized portal API reference (#25). #25 is included as submitted. #23 and #24 were not merged as submitted; the bugs are listed on those pull requests. The behavior below is what shipped.

### Added
- Opt-in, read-only parent approvals (`parent_approvals`, off by default). Each child gets a pending-approvals sensor for trips and school activities, sorted by answer deadline, with `next_deadline`. The hub gets one sensor for open consent questionnaires, open online forms, and open activities not assigned to any child. Assist/MCP returns title, child name, deadline and status, never IDs. Nothing is answered or submitted.
- Opt-in mailbox attachment downloads. Requires Mailbox and full message content. Full content is fetched only for conversations already read in Mashov. Each file is saved once under `<config>/mashov_files/<entry_id>/<conversation>/<message>/<fileId>-<name>`, with a per-file cap (25 MB by default, 1–100) and a 500 MB cap per hub. Each file has a status and a `download_url` that only a signed-in Home Assistant user can use, and the response is always a download. SVG files are stored as `<name>.svg.txt` and served as plain text. Conversations outside the fetched window are deleted; turning the option off or deleting the hub deletes that hub's folder.
- A data type is turned off when every request for it returns HTTP 5xx on three refreshes at least an hour apart, and only when at least one other source succeeded in those refreshes. A translated Repairs notice explains it. Selecting the type again under Configure fetches it again. A success, a refusal, a network error, a failed refresh, a refresh that did not cover every child, or a refresh where nothing succeeded resets or skips the count.
- Sanitized Mashov parent-portal API reference at `docs/mashov-api-reference.md`.

### Changed
- Mailbox full content does not open unread conversations. They stay unread in Mashov, and their bodies appear after they are opened there. An unread conversation is not a content failure and does not mark the mailbox sensor stale.
- `mashov.set_options` is limited to administrators. Automations with no user still run.
- The LLM read tool returns at most 64 KB per call, cuts a long text field at 8,000 characters, and sets `untrusted_school_text`. A failed form list or a failed mailbox body is reported as `partial_failure`.
- The timetable sensor exposes `school_days` from the full timetable, before the attribute list is trimmed.
- Homework checklist completion is kept for assignments still in the fetched window. Markers for a child who left, and for assignments no longer fetched, are removed. A failed homework fetch does not remove markers.

### Fixed
- Approval titles, descriptions and form titles are excluded from Recorder history.
- A core HTTP 5xx affects only that resource. The last good items stay through later 5xx refreshes, and the sensor reports `data_stale`.
- Restored Mashov cookies are limited to the API host. An attachment redirect to another host is fetched without session headers, and a redirect from HTTPS to HTTP is refused.
- The attachment download checks that the hub exists, is enabled, and still has attachment downloads turned on.
- Conversation, message and file IDs that are not plain path components are refused.

## [1.2.1] - 2026-11-13

### Fixed
- MCP tool namespaces remain short and unique across hubs with long or identical account titles. API IDs and existing exposure settings remain unchanged; the catalog includes the account's display name.
- MCP reads report the actual update timestamp for optional student resources and preserve per-child refresh failure indicators after another source recovers.
- Verified roster departures remove the child's homework checklist, and a returning child gets a working checklist again. Cached or failed roster updates do not remove entities.

## [1.2.0] - 2026-10-23

### Added
- Native per-child homework checklists with persistent local completion, isolated by account and school year. Generated live dashboards include a checklist in each student pop-up.
- Opt-in read-only HA LLM APIs, available through HA's MCP Server, covering all selected school datasets with administrator authentication, source status and pagination.

### Changed
- Bag reminders optionally use a modern TTS engine entity with `tts.speak`; existing legacy choices remain supported.

## [1.1.1] - 2026-10-23

### Added
- Optional next-school-day mode for each child in the live dashboard and bag reminder. Off by default; existing configurations keep tomorrow mode. Skip Saturdays, days without scheduled lessons and complete school-reported vacation ranges, including adjacent holidays, and show the actual return date. Holiday eves outside vacation ranges remain school days.
- Bag announcements explicitly name the target weekday and date when later than tomorrow, for example preparing on Friday for the coming Sunday.

### Credits
- Thanks to [Aviad Levy (@aviadlevy)](https://github.com/aviadlevy) for [PR #15](https://github.com/NirBY/ha-mashov/pull/15): the original Friday-to-Sunday dashboard improvement, Markdown timetable rendering fix, safe table cells and empty-timetable message. The school-day feature was extended to an optional per-child setting and multi-day school vacations.


### Changed
- Reorganized both READMEs: Installation followed by Configuration; schedules, data selection, mailbox and entities grouped under Options. Verified feature coverage against the integration code.
- Moved services, automation blueprints and dashboard instructions to dedicated linked guides with visual examples; added a fictional-data preview rendered from the paged timetable template.
- Removed unrelated notification forwarding guidance and linked the actual MIT license.
- Removed the duplicate Data to fetch subsection under Configuration; consolidated selection instructions under the main section and moved the YAML example to Services.
- Combined Available data and its table caption under one Data to fetch section in both READMEs.
- Release screenshots now show only the current native inline schedule form; removed outdated standalone and multi-step editor previews.
- Shortened Available data in both READMEs to six groups covering all 18 data types, labeled Data to fetch — v1.1.0.
- Removed README screenshots and inline release history; linked the standalone Changelog instead.
- Restored English screenshots in the v1.1.0 release description with verified absolute image URLs.

### Fixed
- Incorporate PR #15's timetable row/newline repair, escaped pipes and line breaks in timetable/homework cells, and a message instead of an empty timetable table.
- Correct holiday detection in daily and bag announcements; support legacy Google Translate inputs without requiring a new TTS engine selection.
- Cache metadata no longer claims that purged datasets, message bodies or trimmed mailbox conversations remain complete. Re-enabling them triggers a fresh fetch after failed reloads.
- Student pop-ups read teacher names from both supported timetable layouts.
- Tag-triggered release automation preserves an existing release description, preventing manually added screenshots from being overwritten. Explicit workflow dispatch can still update release notes.

## [1.1.0] - 2026-10-08

### Added
- Student-specific General and per-resource schedules, keyed by stable student ID. The editor retains drafts across students and saves all student schedules together. Due timers request only the appropriate student/resource pairs, preserving sibling data, timestamps and failure flags. Existing account schedules remain inherited; holidays and mailbox retain school/account scope.
- Hub registration uses the same interactive General/per-data editor, with one Submit creating the hub and all schedules together. Registration and editing share native labels and validation messages in all five supported languages; language changes preserve drafts and Hebrew/Arabic use RTL layout.
- Interactive admin schedule editor with General and all data types in one screen. Controls update on selection, drafts survive switching types, and one Submit atomically saves the whole schedule map. Setup and Configure embed the editor directly in Refresh schedules; stale drafts are rejected if settings changed elsewhere.
- Compact native sections for data, refresh schedules, account and advanced options. The schedule table and accessible ⓘ instructions start collapsed; validation opens the affected section.
- Optional per-data daily, weekly or interval schedules, with all 18 categories visible in setup/options overviews and a reusable editor. No overrides means the previous shared schedule remains in effect.
- The editor first asks for the schedule mode, then shows only its relevant controls. Overview labels follow the signed-in HA user's language, and calendars expose their effective schedule too.
- Selective, serialized refreshes retain other datasets and their last-successful timestamps, batch identical schedules and never fetch disabled categories. Manual and initial warm-up refreshes still fetch all selected data.
- A single FIFO queue serializes refresh jobs across every hub, including manual and scheduled refreshes. Unload drains active work and prevents queued jobs from reopening a closed client.
- `mashov.set_options` accepts a validated `data_schedules` map; `{}` resets shared inheritance. Schedule-only changes reschedule without re-authentication or changing entity IDs.

### Fixed
- Discard draft reloads current server settings and revision after a restored draft conflicts with changed settings, without requiring a page reload.
- Declare panel_custom as an optional dependency and omit account option values from debug schema logs.
- Standalone schedule drafts survive navigation within Home Assistant and reconnect their leave warning on return.
- Hub shutdown waits only for its own active request. Background roster timer rebuilds ignore removed or replaced hubs.
- Cached startup data remains marked stale after login, password-change or network failures. Successful groups do not reset the notification counter while other groups are failing, and never-fetched sources do not inherit a misleading last-update timestamp.
- Mailbox `items` (subjects, senders and message bodies) are excluded from new Recorder history automatically. Live sensor attributes, the integration cache and existing history remain available.
- Closed sessions during account mailbox fetches are operational fetch failures; unrelated runtime errors remain reportable.
- Noticeboard announcements allow the configured timeout for slow playback startup before waiting for playback to finish and restoring volume.

### Documentation
- Separate English and Hebrew READMEs with language navigation, setup guidance and mailbox access/retention warnings.
- Setup and options forms warn in all five supported languages that an empty selection creates no school-data sensors.
- Noticeboard blueprint description uses Data to fetch and explains the actual new-hub and v1.0.15 defaults.

## [1.0.17] - 2026-10-06

### Fixed
- Opting out removes disabled datasets and message bodies from the disk cache before login, even when refresh/authentication fails. Reducing the inbox limit also trims the restored cache.
- Removing Mailbox in Configure resets a previously checked full-content option without blocking the submission. Re-enabling Mailbox starts with headers only.
- Validation errors retain submitted data selections. Holidays has a meaningful category label in all five languages.

### Documentation
- Front-page table lists every dataset, initial and upgrade defaults, with a red full-content read-status warning.
- Step-by-step setup and upgrade instructions include actual Home Assistant screenshots. Documents opt-out behavior, cache retention, Recorder history and backup boundaries.

## [1.0.16] - 2026-10-06

### Added
- Opt-in account mailbox sensor with unread count, bounded recent inbox headers and a separate full-content option, off by default. Full-content fetching marks conversations read in Mashov; both setup and Configure explain this side effect.
- Individual lessons (`specialHoursLessons`) as an optional student source. The live endpoint was reachable but empty in the tested account.

### Changed
- Every dataset, including core sensors and holidays/calendar, can be selected independently. New hubs start with no datasets selected.
- Existing installations (including v1.0.7 onward) retain their core data, optional choices, entity IDs and user customizations. Deselecting data disables its entities without deleting their registry entries/history. Legacy `additional_data` service calls remain supported.
- Selection changes refresh immediately, filter disabled data from restored caches, and never probe an unselected timetable for session validation.
- Mailbox bodies are plain text, attribute storage is bounded with visible truncation flags, and diagnostics export only technical statuses. Attachments are not downloaded.

## [1.0.15] - 2026-10-06

### Added
- Blueprint `mashov_noticeboard_announce.yaml`: notifies about new noticeboard notices and can read them aloud in Hebrew. Quiet hours (22:00–07:00) are built in; notices are never re-announced after a restart or outage.
- New hubs start with the Noticeboard enabled. Existing hubs keep their current selection.

### Fixed
- Noticeboard speech restores the speaker volume even when TTS fails, and rechecks quiet hours immediately before starting speech after speaker preparation.
- A re-login during a refresh could pair one child's data with another child (when the order of children changed) or fail the refresh with `IndexError` (when a child was added). Each refresh now uses one fixed student list; a changed list applies on the next refresh.

### Documentation
- README explains exactly how to enable additional student data, what each type contains, and in which version each change arrived.
- Device-removal regression tests support Home Assistant's newer single-owner device registry without accessing its deprecated multi-entry property.

## [1.0.14] - 2026-09-26

Changes since v1.0.13, reviewed against the implementation.

### Added: Mashov Live dashboard
- New admin-only `mashov.create_live_dashboard` action, with an optional response reporting the dashboard path, student count and Bubble Card detection.
- New script blueprint at `blueprints/script/mashov/mashov_live_dashboard.yaml`. It discovers students across all loaded hubs using registry IDs, including renamed entities. The four blueprint customization slots do not limit the number of discovered children; direct service calls accept more customizations.
- Hebrew/RTL dashboard with greeting, holiday countdown, refresh button, student photos, tomorrow's timetable summary, homework/behavior/grades/notice indicators and per-student popups with school calendars.
- Optional person/family/viewer selection, labels, emoji, accent colors and sensor overrides. Card visibility uses HA users linked to persons; it is a presentation filter, not entity access control.
- Requires Bubble Card 3.4+ and an existing UI-managed dashboard. The service writes the dashboard configuration; it does not create the dashboard container or install Bubble Card. New students appear after running the service again.
- Empty or previously Mashov-generated dashboards can be regenerated. Other content and built-in dashboards require explicit `overwrite: true`. Regenerating a Mashov-generated dashboard replaces its configuration, including later manual edits.

### Integration fixes
- Turning off Automatic school year now saves the selected/current year for hubs that never stored one, preventing an unintended rollover on the next school year.
- Authentication and password-change errors from holiday fetching propagate to the existing recovery notifications instead of being reduced to a generic holiday-fetch failure.
- A closed HTTP session is treated as an operational request failure; other RuntimeErrors still remain internal errors eligible for a reviewed bug report.
- Optional-resource sensor registrations are removed when their resources are deselected, after a successful fresh-roster refresh. Cached, stale or failed refreshes do not trigger this cleanup.
- Core and holiday `last_update` timestamps now use HA's configured timezone with a UTC offset and second precision. Optional-resource sensors also expose `last_update`.

### Fixes made during release review
- Scope student popup links to both hub and student, preventing collisions when two hubs include the same student ID.
- Reject a requested family visibility selection when none of its persons resolves to a HA user, instead of saving unrestricted manual cards.
- Add regression coverage for both cases, existing-dashboard preservation and school-year persistence across rollover.
- Declare Lovelace as an optional startup-order dependency, as required by hassfest for the new dashboard service.

### Examples, translations and maintenance
- Homework/behavior cards consume structured `items`, retain a legacy fallback, escape HTML and handle hyphens in subject names.
- Correct Lovelace install paths and UI-dashboard instructions, refresh-button `perform-action` syntax and weekly-plan examples.
- Add new-service translations in English, Hebrew, Arabic, Russian and Ukrainian, plus desktop/mobile dashboard illustrations.
- Release helper synchronizes `reporting.py` with VERSION/manifest and uses UTF-8 on Windows.
- Expand code/test documentation; comments alone do not change runtime behavior.

### Upgrade and compatibility
Update through HACS and restart HA. Existing entity IDs, settings, holiday school names and notification destinations are preserved. Dashboard creation is opt-in; installing this version does not overwrite dashboards. Templates that compare `last_update` as a raw UTC string should parse it as a timezone-aware timestamp instead.

Validation: full regression suite, Ruff, CI on Python 3.13/3.14, hassfest and HACS checks before release. Existing dashboard screenshots are examples; card visibility is not a security boundary.

## [1.0.13] - 2026-09-26

Holiday devices and their sensor/calendar display names now include the school hub title, so holidays from different schools can be distinguished in Home Assistant.

- Apply the school label consistently to both holiday platforms, including existing installations after restart.
- Preserve device identifiers, entity IDs, unique IDs, history and user-defined names.
- Update through HACS and restart Home Assistant.

Validation: existing regression suite, Ruff, Python 3.13/3.14 CI, hassfest and HACS validation.

## [1.0.12] - 2026-09-26

Fix departed-student device removal and document old-data retention.

### Fixed
- Enable the Home Assistant device-page Delete action for a student absent from that hub's latest known roster, including after startup from cache.
- Complete automatic departed-student cleanup by removing empty device cards after a successful refresh with a roster obtained through a fresh login. Cached sessions, empty rosters and failed/stale refreshes do not trigger automatic deletion.
- Support both legacy shared devices and newer HA devices scoped to one hub. Detach only the affected hub; active students and holiday devices remain protected.

### Data retention and compatibility
- Device removal does not purge HA Recorder history or delete anything from Mashov's servers.
- Successful refreshes replace the local data snapshot; failed refreshes retain the last successful snapshot. Deleting a hub removes its local cache and saved authentication.
- Students still returned by a pinned previous school year cannot be removed individually through this action. Enable Automatic school year first, or delete the obsolete school hub when it is no longer needed.
- README now explains the scope of date windows, attribute limits, cache cleanup and Recorder retention.
- Existing active entity IDs, settings, notification routing and history remain unchanged. Update through HACS and restart Home Assistant.

### Validation
- 146 local regression tests pass, including manual removal, missing-cache safety, automatic cleanup guards and shared-device preservation.
- Ruff and the CI Python 3.13/3.14, hassfest and HACS checks are required before release.

## [1.0.11] - 2026-09-26

Restrict bug-report links to internal errors and add optional sanitized technical logs.

### Fixed
- Remove bug-report links from password-change requests, authentication failures, school permissions, timeouts, network errors, HTTP/server failures and invalid API responses.
- Offer reporting for detected internal programming exceptions, including when HA wraps the original exception during startup. Classification does not establish the root cause; the user still reviews and submits the report.
- Preserve programming exceptions from the core API request path instead of disguising them as network failures.
- Notify once on the first internal failure, even when cached data exists; reset suppression after recovery. Operational-error thresholds and cache behavior remain unchanged.

### Added
- Two choices in internal-error notifications: report without logs, or pre-fill the latest sanitized technical event.
- Technical logs include timestamps, standard exception types and integration source filenames/line numbers. Exception text, absolute paths, locals, credentials and student records are excluded.
- Downloadable HA diagnostics includes up to 20 technical events per hub from the current HA session. Removing the hub deletes this history; restarting HA clears it.
- Optional log-file attachment field in the GitHub issue form, with instructions for attaching diagnostics or manually reviewed/redacted HA logs. No automatic GitHub submission or raw-log upload.
- Compact report URLs fit within the existing Telegram/GreenAPI notification forwarding limit.

### Upgrade and validation
- Update through HACS and restart HA. Existing entity IDs, settings, data attributes and notification recipients are preserved.
- README and issue-report instructions updated.
- Regression coverage checks operational-versus-internal classification, wrapped startup errors, notification suppression/recovery, log privacy, per-hub isolation, bounded history and report-link size. Existing regression tests, Ruff, hassfest and HACS validation also run before release.

## [1.0.10] - 2026-09-26

Arabic, Russian and Ukrainian UI support, fixes from the live-installation review,
and cleanup of accidentally tracked working files.

### Added
- Arabic (`ar`), Russian (`ru`) and Ukrainian (`uk`) translations for setup/options, entity names, weekdays, schedule selectors and service labels, alongside English and Hebrew.
- An **Automatic school year** option for legacy hubs with a pinned year. Enable it explicitly to switch to September 1 rollover.
- Core-resource and holiday status diagnostics, plus visible `data_stale` and actual last successful refresh timestamps.

### Fixed
- Use each entity's registered device ID for compatibility with current Home Assistant device registries.
- Remove repeated student/device names without renaming existing entity IDs or user-defined names; update device/student names after class changes.
- Keep cached sensor/calendar data visible after startup and periodic refresh failures. Mark it stale instead of claiming a new successful refresh.
- Isolate holiday fetch failures from student data; retry holiday authentication once and retain previous holidays when available.
- Expose failed/blocked core and optional resources as `unknown` with `source_status`, rather than misleading zero counts or hidden error attributes. Optional 403/404 responses now log a warning while retaining the 24-hour cooldown.
- Remove departed-student sensor registrations only after a real login and successful refresh with a nonempty roster; never delete from cached, empty or failed rosters. Add newly returned students dynamically.
- Accept `HH:MM:SS`, optional-resource selections and item limits in `mashov.set_options`; ignore obsolete unknown fields while validating known settings.
- Avoid unique-ID collisions when changing a password on duplicate legacy hubs; reject username changes that would duplicate an account.
- Do not restore empty auth caches or year-only session metadata. Delete the hub's cache and issue notification when the hub is removed.
- Render dated weekly plans as date-labelled HTML tables, preserving multiple weeks; use safe date parsing and escape table content.
- Reduce transient-network alert noise: with cached data, create one persistent notification on the third consecutive failed refresh. Authentication/no-cache errors remain immediate; recovery resets the counter.

### Compatibility and upgrade
- Upgrade in HACS and restart Home Assistant. Existing accounts, active entity IDs, raw item schemas, selected options and dashboard references are retained.
- Failed resource states intentionally change to `unknown`; successful empty results remain `0`. Automations that test only for `unavailable` should also check `unknown` or `source_status`.
- Existing explicitly configured years remain pinned until **Automatic school year** is enabled. Per-hub holiday entities remain separate to preserve dashboard references and independent hub removal.
- Legacy `set_options` calls without `entry_id` still target the first loaded hub and now warn when ambiguous. `refresh_now` without `entry_id` still refreshes every hub.
- Portal content and existing Hebrew formatted summaries/cards/speech blueprints are unchanged; the new UI translations do not translate school-provided text.
- Recorder history is not purged when an obsolete registry entry is removed. Rollback before the v1.0.9 unique-ID migration requires a matching HA backup.
- Minimum Home Assistant version remains 2025.3.

### Repository cleanup
- Removed accidental Git output (`tatus`), the working brands ZIP, a duplicate icon outside the integration, and the unused coordinator placeholder.
- Expanded `.gitignore` for scratch scripts, packaging artifacts and local HA access/diagnostic files. Kept the actual integration icon and coordinator implementation.

### Validation
- 111 Home Assistant regression tests, Ruff lint/format, and GitHub CI (Python 3.13/3.14, hassfest and HACS).
- Real HA test entities cover translated names, visible blocked-source attributes, cache fallback, name updates, conservative orphan cleanup and upgrade/reload ID preservation.
- [All 17 review findings and decisions](https://github.com/NirBY/ha-mashov/blob/v1.0.10/docs/review-v1.0.10.md).

## [1.0.9] - 2026-09-26

Reliability fixes and compatibility improvements for existing installations.

### Fixed
- Remove blocking version-file reads during setup by using Home Assistant's loaded integration metadata (issue #8).
- Back off core endpoints returning a school-disabled HTTP 403 for 1 hour, then 6 hours, then 24 hours. Cooldowns are isolated per student/resource, reset on success, and do not suppress password-change errors (issue #8).
- Retry transient startup failures automatically; retain cached data when available. Close validation sessions on failed authentication and preserve a loaded entry if platform unloading fails.
- Keep the selected school during account setup, prevent duplicate accounts including legacy entries, and apply credential/options changes with a single reload.
- Scope core sensor unique IDs to each hub to prevent collisions when both parents see the same student. Migrate registered entities in place, preserving entity IDs and their history references.
- Follow students by stable ID after a class/slug change. Automatically log in for the new school year when the year is not explicitly pinned; reject known previous-year cached sessions and clear old cooldowns.
- Resolve weekly-plan subject/teacher labels from timetable groups and include plan text in grouped views. Avoid rendering an empty grid for dated plans.
- Parse holiday timestamps with timezone offsets and use Home Assistant's timezone for displayed update/schedule times.
- Target set_options explicitly with entry_id, validate service inputs, and correctly apply the legacy schedule_day field after migration to schedule_days.

### Upgrade compatibility
- Existing accounts, options, caches, entity IDs, dashboards, and automations are retained; no remove/re-add or manual migration is required.
- Calls to refresh_now without entry_id still refresh all hubs. Legacy set_options calls without entry_id continue to target the first loaded hub; specify entry_id to select another hub.
- Existing attribute keys and item structures are retained. Weekly-plan subject/teacher fields are additive, display text is improved, and timestamps now include the configured timezone offset.
- An explicitly configured school year remains pinned. The minimum Home Assistant version remains 2025.3.
- Restart Home Assistant after installation. Entity-registry unique IDs are migrated forward; rolling back does not automatically reverse that migration.

### Validation
- Regression coverage includes 403 backoff/recovery/isolation, password-change handling, setup retries/cache fallback, account flows, school-year rollover, holiday parsing, complete attribute budgets, and upgrade/reload entity-ID preservation.
- Release checks include Ruff, the full test suite, and GitHub CI on Python 3.13 and 3.14.

## [1.0.8] - 2026-09-25

### Fixed
- Enforce the recorder size budget on the complete sensor attribute payload, including formatted HTML and duplicated groups. Preserve raw items before duplicate presentation data; expose truncation flags.
- Permit zero stored items when a single record exceeds the budget, while preserving total counts and coordinator data.
- Restore cached sessions using the authenticated timetable endpoint instead of the obsolete /me route. Consume cached auth once and invalidate it when credentials change.

### Verified
- v1.0.7 live checks confirmed both school hubs, current holidays and all nine optional endpoints; periodic grades are denied by school permissions.
- Added regression coverage for oversized Hebrew records, formatted fields and authenticated session restoration.

## [1.0.7] - 2026-09-25

### Added
- Nine opt-in read-only portal resources with per-school permissions, bounded attributes and backoff.
- GitHub report links in HA issue notifications, prefilled with a privacy-safe technical event summary and versions.
- Allowlisted diagnostics and regression tests for privacy and failed refreshes.
- Updated per-school holiday card examples and local HTML capture guidance.

### Fixed
- Explicit coordinator config entry, async scheduled callbacks, local weekdays, option reloads and cache persistence.
- Disable coordinator polling for daily/weekly schedules instead of retaining a 24-hour fallback.
- Bound 401 retries and propagate core server/network and holiday-fetch failures without erasing data.
- Remove deliberate logging of authentication headers, tokens, full responses and usernames.
- Correct stable release notes and replace the retired asset-upload action with GitHub CLI.

### Changed
- Minimum HA 2025.3; required CI coverage for Python 3.13 and 3.14.
- Use synthetic test identities and ignore private local captures; preserve redacted screenshots.
- Existing timetable entity IDs remain stable; dashboards must select their own school's holiday sensor.

## [1.0.6] - 2026-05-01

### Added
- Added persistent Home Assistant issue notifications for Mashov authentication and refresh failures
- Added a dedicated password-change-required flow with a direct Mashov login link in the notification
- Added a privacy disclaimer to the README and GitHub bug-report template reminding reporters to redact personal and sensitive data before sharing logs, screenshots, or diagnostics
- Added regression coverage for password-change handling, credential updates, cached-data fallback, and generic authentication failures

### Changed
- Updated the GitHub Actions workflow to newer action versions and expanded CI coverage to Python 3.11, 3.12, 3.13, and 3.14
- Clarified in the README that updating credentials from the Configure flow only updates the specific Mashov hub entry you opened and does not automatically sync other hubs

### Fixed
- Added support for updating Mashov username and password directly from the integration Configure flow after a password-change-required error
- Keep the last successful Mashov data available when authentication fails and cached data is already available
- Added a clearer authentication notification with a Configure hint and Mashov login link for credential-related failures

## [1.0.6-beta.3] - 2026-04-18 (Pre-release)

### Changed
- Clarified in the README that updating credentials from the Configure flow only updates the specific Mashov hub entry you opened and does not automatically sync other hubs

### Fixed
- Keep the last successful Mashov data when a generic authentication failure occurs and cached data is already available
- Added a clearer authentication notification with a Configure hint and Mashov login link for credential-related failures
- Added regression coverage for generic authentication failures that should keep cached data

## [1.0.6-beta.2] - 2026-04-18 (Pre-release)

### Added
- Added a privacy disclaimer to the README and GitHub bug-report template reminding reporters to redact personal and sensitive data before sharing logs, screenshots, or diagnostics

### Changed
- Updated the GitHub Actions workflow to newer action versions and expanded CI coverage to Python 3.11, 3.12, 3.13, and 3.14

### Fixed
- Added support for updating Mashov username and password directly from the integration Configure flow after a password-change-required error
- Added regression coverage for updating credentials through the options flow

## [1.0.6-beta.1] - 2026-04-18 (Pre-release)

### Fixed
- Added persistent Home Assistant issue notifications for Mashov authentication and refresh failures
- Added a dedicated password-change-required flow with a direct Mashov login link in the notification
- Keep the last successful Mashov data available when the service requires a password change before login

### Added
- Regression tests covering password-change detection, notification content, and cached-data fallback

## [1.0.5] - 2026-01-20

### Fixed
- **Authentication Race Condition**: Fixed a critical issue where concurrent requests (e.g., initial load) would trigger multiple parallel login attempts. (Fixes #4, #5)
- **Login Stabilization**: Added `asyncio.Lock` to ensure only one re-login attempt occurs at a time.
- **Session Validation**: Implemented smart session validation to prevent redundant re-logins if a valid session was established recently (debounce).
- **Log Spam**: Eliminated excessive "401 on ... attempting re-login..." warnings in logs.
- **Performance**: Improved update speed by ~4x (from ~13s to ~3s) by eliminating wasted requests and redundant re-authentications.

## [1.0.4] - 2025-10-27

### Fixed
- **Critical bug** in calendar.py - Fixed operator precedence that could cause crash when finding next holiday
- **Grades sensor** formatting - Added proper display formatting (by_date, by_subject, with average calculation)
- **Grades data cleaning** - Now removes redundant technical fields (gradingEventId, gradeTypeId, etc.)

### Changed
- Updated README with @aviadlevy credit for calendar contribution

## [1.0.3] - 2025-10-24

### Added
- **Grades sensor** - New sensor for student grades (`sensor.mashov_<student_id>_grades`)
  - Displays grade, grading event, teacher name, subject, grade type
  - Includes event date, grading period, and textual grades
  - Full integration with size-based limiting (14KB target)
- **Calendar entity** - Holidays calendar integration for Home Assistant calendar view
  - Contributed by @aviadlevy

## [1.0.2] - 2025-10-24

### Fixed
- **[Bug #2]** Fixed state attributes exceeding maximum size of 16384 bytes
  - Removed redundant technical fields (GUIDs, codes, IDs) from stored items, saving 15-45% space
  - Intelligent size-based limiting (14KB target with 2KB safety margin)
  - Binary search algorithm to find optimal item count that fits within size limit
  - User-configurable max items (10-500, default: 100) as starting point before size verification
  - All data remains available via `coordinator.data` for automations and templates
  - Added `total_items` and `stored_items` attributes to show full count vs. stored count
  - Added configuration option `max_items_in_attributes` in integration options

### Changed
- Optimized sensor attribute storage: removed technical fields (studentGuid, reporterGuid, eventCode, etc.)
- `items` attribute contains cleaned, size-optimized recent items (2x more items can fit now)
- Improved storage efficiency: Behavior 45%, Timetable 26%, Lessons 14% size reduction
- Logs info when size limit triggers automatic item count adjustment

## [1.0.1] - 2025-10-18

### Added
- Full test suite with pytest and pytest-homeassistant-custom-component
- GitHub Actions CI/CD pipeline for automated testing and linting
- HACS validation in CI/CD workflow
- Ruff linting and formatting configuration
- Pre-commit hooks configuration
- Dev container configuration for consistent development environment
- Contributing guidelines (CONTRIBUTING.md)
- Test fixtures and comprehensive test coverage for config_flow, sensors, and init

### Changed
- Improved test infrastructure and coverage (52% overall, 72% for sensors)
- Enhanced code quality with automated linting and formatting

### Fixed
- Fixed `async_unload_entry` to handle cases where setup was mocked or failed
- Fixed config_flow tests to prevent network calls and thread lingering issues
- Fixed sensor tests entity_id format (using student name instead of childGuid)

## [1.0.0] - 2025-10-18

### Changed
- Blueprints: שיפור תזמון TTS - ממתין שהרמקול יתחיל לנגן ואז שיהפוך ל-idle לפני שמחזיר את העוצמה
- Blueprints: הוספת אפשרות להגדרת timeout להתחלת וסיום TTS בדף ההגדרות
- `bag_reminder_tomorrow.yaml`: עודכן לגרסה v1.0.32 עם בקרת timeout מתקדמת
- `mashov_daily_homework_announce.yaml`: עודכן לגרסה v1.0.6 עם בקרת timeout מתקדמת

### Fixed
- Blueprints: תיקון בעיית שינוי עוצמה תוך כדי הקראת TTS

## [0.1.61-beta.12] - 2025-10-11 (Pre-release)

### Added
- TBD

### Changed
- Blueprints: הדפסת טקסט TTS גם במסלולי Skip עבור `bag_reminder_tomorrow.yaml` ו-`mashov_daily_homework_announce.yaml`.

### Fixed
- TBD

## [0.1.61-beta.11] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.10] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.9] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.8] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.7] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.6] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.5] - 2025-10-04 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.4] - 2025-10-03 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.3] - 2025-10-03 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.2] - 2025-10-03 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.61-beta.1] - 2025-10-03

### Added
- Translations: Added Options (schedule) UI strings in `translations/he.json` and `translations/en.json`.

### Changed
- Config labels: switched config field label from `school_id` to `school_name` in translations to match the form.

## [0.1.60] - 2025-10-03

### Fixed
- Holidays sensor unique_id made per-entry (`mashov_{entry_id}_holidays`) to avoid duplicates
- Minor debug log for options flow in `__init__.py`

## [0.1.59] - 2025-10-03

### Changed
- הוספת לוג ב-`async_get_options_flow` לזיהוי קריאת ה-Options Flow ב-UI

## [0.1.58] - 2025-10-03

### Changed
- Release workflow: מצרף עכשיו `README.md` ו-`examples/screenshots/**` כרכיבי ריליס אוטומטיים

### Fixed
- README וצילומי מסך הועלו לריפו ונכללים מריליסים חדשים

## [0.1.57] - 2025-10-03

### Added
- הוספת תלות `voluptuous` ל-`manifest.json` כדי לפתור שגיאת ייבוא בסביבת HA

### Fixed
- `config_flow.py`: השתקת type hints עבור ייבואי Home Assistant ו-`voluptuous` כדי לנקות אזהרות IDE
- `__init__.py`: אימות ויישור לינט, ללא שגיאות
- דוגמת Lovelace `weekly_plan_table_advanced.yaml` עודכנה

## [0.1.56] - 2025-10-02

### Added
- Re-introduced Timetable sensor using `/students/{student_id}/timetable` with unified weekly table formatting
- Global Holidays support using `/holidays` endpoint with `sensor.mashov_holidays`
- Lessons History per-student using `/students/{student_id}/lessons/history`
- Exposed `formatted_table_html` attribute for weekly plan/timetable rendering in Markdown cards

### Changed
- README updated to reflect new sensors and to list only existing Lovelace example cards
- `mashov.refresh_now`: calling without `entry_id` now refreshes all hubs (clarified in docs)

### Fixed
- `mashov.refresh_now` no longer raises KeyError when non-entry values (e.g., `yaml_options`) are present in integration data

## [0.1.55] - 2025-10-01

### Added
- Weekly Plan HTML table rendering (`table_html`) + advanced Lovelace Markdown example
- Example Lovelace cards for Homework and Behavior (list-by-date and tables)

### Changed
- README: link to CHANGELOG instead of embedding; clarified Lovelace include paths (`/config/lovelace/cards/examples/`)
- Options UI: replaced advanced selectors with basic types; added YAML overrides support
- Logging and sanitization: clearer scheduler logs and defaults for invalid values

### Removed
- Deprecated `daily_refresh_time` option (use `schedule_time`)

## [0.1.46] - 2025-09-29

## [0.1.47] - 2025-09-29

## [0.1.48] - 2025-09-29

## [0.1.49] - 2025-09-29

## [0.1.50] - 2025-09-29

## [0.1.51] - 2025-09-29

## [0.1.52] - 2025-09-29

## [0.1.53] - 2025-09-29

## [0.1.54] - 2025-09-29

### Fixed
- Options flow compatibility: replaced advanced selectors with basic types so Configure always shows
- Scheduler fallback: honors schedule_time or daily_refresh_time (backward compat)
- Added detailed logs to trace scheduler resolution and options loading

### Changed
- Options UI refined: TimeSelector, multi-day weekly, interval in minutes
- Version bump for HACS update and distribution

### Added
- Options flow wired to Hub (per-entry) via async_get_options_flow

### Fixed
- Scheduler now cancels previous jobs and supports multiple weekly days
- Hub title format updated to "<school name> (<semel>)"

### Fixed
- Removed custom TRACE logger usage to avoid attribute errors in some environments
- Replaced TRACE calls with DEBUG-compatible helper

### Fixed
- Resolved IndentationError in mashov_client.async_open_session causing config flow load failure
- Flow can now be loaded without handler/import errors

### Changed
- Removed city/name splitting heuristic; use `name` from API as-is
- UI labels show only: "<name> (<semel>)"
- Multi-match logic (pick list) preserved when searching by name

### Fixed
- Derive city from school name when API does not include a separate city field
- Labels now show "Name – City (semel)" or "Name (semel)" accordingly

### Added
- Introduced TRACE log level (below DEBUG) across integration
- Converted verbose init/catalog logs to TRACE

### Changed
- Safer label building for schools when city is missing

### Fixed
- Import CONF_SCHEDULE_DAYS in sensor to compute schedule info correctly
- Schedule attributes now populate without errors

## [0.1.45] - 2025-09-29

### Added
- Per-hub (per-entry) scheduling controls in Options
- Weekly mode now supports selecting multiple days + time
- Automatic reschedule on options change (no restart needed)

### Changed
- Default refresh time set to 14:00 daily

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.44] - 2025-09-29

### Fixed
- **Automatic hub title update** - integration now automatically updates hub title on reload
- **School name preservation** - school name is now saved in config data for reliable title updates
- Hub title will automatically fix itself from "413955 413955" to "נעמי שמר פתח תקוה 413955"
- No need to manually reconfigure or reinstall the integration

### Added
- Sensors now expose refresh schedule details in attributes:
  - `schedule_type`, `schedule_time`, `schedule_day`, `schedule_interval_minutes`
  - `schedule_friendly` and `next_scheduled_refresh`

## [0.1.43] - 2025-09-29

### Fixed
- Fixed hub title display issue - now properly shows school name and semel
- Improved title creation logic to preserve school name from cache
- Added debug logging for title creation process

## [0.1.42] - 2025-09-29

### Fixed
- Enhanced homework data formatting to include subject name
- Homework entries now show: "שיעור X - מקצוע: תיאור השיעורים"
- Improved readability by including subject information in formatted output

## [0.1.41] - 2025-09-29

### Fixed
- Changed integration type back to "hub" to display as "school" in Home Assistant
- Fixed hub title format to show school name and semel properly
- Hub title now displays as "נעמי שמר פתח תקוה 413955" instead of "413955 413955"

## [0.1.40] - 2025-09-29

### Added
- Advanced scheduling options for data collection
- Daily, weekly, and interval scheduling modes
- Configurable refresh times and intervals
- Hebrew interface for schedule configuration

### Changed
- Enhanced options flow with new scheduling parameters
- Schedule Type: Daily, Weekly, or Interval-based refresh
- Schedule Time: Specific time for daily/weekly refresh (HH:MM format)
- Schedule Day: Day of week for weekly refresh (Monday-Sunday)
- Schedule Interval: Minutes between refreshes (5-1440 minutes range)

## [0.1.39] - 2025-09-29

### Added
- Enhanced sensor data presentation with formatted summaries
- Added organized data grouping by date and subject
- Improved readability for text-to-speech applications
- Added formatted_summary, formatted_by_date, and formatted_by_subject attributes

### Changed
- Homework data now shows: "שיעור X: תיאור השיעורים"
- Behavior data now shows: "שיעור X - מקצוע: סוג התנהגות (מ-מורה)"
- Weekly plan data now shows: "שיעור X: תיאור התוכנית"
- Dates formatted as DD/MM/YYYY for better readability

## [0.1.38] - 2025-09-29

### Fixed
- Changed integration type from "hub" to "service" for better categorization
- Fixed hub title format to show school name and semel properly
- Hub title now displays as "נעמי שמר פתח תקוה\n413955" instead of "Mashov (413955 - 413955)"

## [0.1.37] - 2025-09-29

### Changed
- Updated behavior data structure to match actual Mashov API response
- Behavior now includes comprehensive event details: event codes, timestamps, lesson info, reporter details, and achievement data
- Improved behavior data accuracy with proper field mapping

## [0.1.36] - 2025-09-29

### Changed
- Updated homework data structure to match actual Mashov API response
- Homework now includes lesson_id, lesson_date, lesson number, group_id, remark, and subject_name
- Improved homework data accuracy and completeness

## [0.1.35] - 2025-09-29

### Added
- Re-added weekly plan sensor with correct endpoint URL
- Weekly plan now uses `/students/{student_id}/lessons/plans` endpoint
- Weekly plan data includes group_id, lesson_date, lesson number, and plan description

### Fixed
- Fixed weekly plan endpoint URL to match Mashov API structure
- Weekly plan now provides actual lesson plans data instead of 404 errors

## [0.1.34] - 2025-09-29

### Removed
- Removed timetable and weekly plan sensors as they don't provide data
- Removed timetable endpoints and related code
- Simplified integration to focus on homework and behavior data only

### Fixed
- Fixed behavior endpoint URL from `/behaviour` to `/behave` to match Mashov API
- Resolved 404 errors for behavior data by using correct endpoint path

## [0.1.33] - 2025-09-29

### Fixed
- Fixed behavior endpoint URL from `/behaviour` to `/behave` to match Mashov API
- Resolved 404 errors for behavior data by using correct endpoint path

## [0.1.32] - 2025-09-29

### Fixed
- Fixed "Failed to load services.yaml for integration: mashov" error
- Added missing services.yaml file with Hebrew service definitions
- Resolved NoneType: None error during integration startup
- Service "רענן נתונים" (refresh_now) now properly defined with Hebrew interface

## [0.1.31] - 2025-09-28

### Fixed
- Fixed authentication logic to properly handle accessToken as dictionary
- Improved version detection with fallback to manifest.json
- Enhanced error handling for authentication flow
- Resolved 'dict' object has no attribute 'startswith' error

## [0.1.30] - 2025-09-28

### Changed
- Enhanced hub display to show both school name and semel number
- Entry title format now shows: "Mashov (נעמי שמר פתח תקוה - 413955)"
- Improved identification by combining school name with semel for better clarity

## [0.1.29] - 2025-09-28

### Fixed
- Fixed hub display to show school name instead of semel number
- Improved school name extraction from school choices during configuration
- Enhanced entry title to display proper school name in Home Assistant

### Changed
- School selection now properly stores and displays school name instead of semel
- Entry title format changed from "Mashov (413955)" to "Mashov (נעמי שמר פתח תקוה)"

## [0.1.28] - 2025-09-28

### Added
- Enhanced debugging logs for authentication token type checking
- Added detailed logging for accessToken structure analysis
- Improved error logging with full response data for troubleshooting

### Fixed
- Enhanced version file path resolution with alternative path fallback
- Added comprehensive debugging information for authentication flow

## [0.1.27] - 2025-09-28

### Fixed
- Fixed asyncio.create_task usage in config_flow that was causing authentication errors
- Enhanced version file debugging to help troubleshoot version logging issues
- Improved error handling in configuration flow

### Changed
- Simplified async task handling in config_flow for better compatibility
- Added more detailed debug logging for version file resolution

## [0.1.26] - 2025-09-28

### Fixed
- Fixed version file path resolution for proper version logging
- Added debug logging to help troubleshoot version file location

## [0.1.25] - 2025-09-28

### Fixed
- Fixed student ID usage - now using childGuid directly instead of converted hash
- Fixed version logging issue in integration setup
- Improved error handling for 404 and 400 HTTP responses
- Better handling of missing data endpoints

### Changed
- Student IDs now use the actual childGuid from Mashov API
- Enhanced error recovery for individual data fetch failures
- Improved logging for better debugging

## [0.1.24] - 2025-01-28

### Fixed
- Fixed students data extraction by using children data from authentication response
- Removed dependency on /api/me and /api/students endpoints that were returning errors
- Students are now extracted directly from login response children data
- Resolved 404/403 errors when fetching student information

### Added
- Better student data parsing from authentication response
- Enhanced logging for student extraction process
- Support for child GUID-based student identification

## [0.1.23] - 2025-01-28

### Fixed
- Fixed version logging path to correctly read VERSION file
- Changed students endpoint from /api/students to /api/me
- Resolved 403 "Internal error" when fetching student data
- Improved version detection for debugging purposes

### Added
- Better error handling for version file reading
- More robust path resolution for VERSION file

## [0.1.22] - 2025-01-28

### Fixed
- Fixed CSRF token handling for student data fetching
- Added proper X-Csrf-Token header extraction from login response
- Enhanced logging for CSRF token detection and usage
- Resolved "Failed to query students: HTTP 400: X-Csrf-Token" error

### Added
- CSRF token validation and logging
- Better error handling for missing CSRF tokens
- Enhanced debugging for authentication flow

## [0.1.21] - 2025-01-28

### Added
- Enhanced debug logging throughout authentication process
- Version information logging on integration startup
- Detailed step-by-step authentication flow logging
- Comprehensive error reporting with full response data
- Better visibility into login attempts and responses

### Changed
- Upgraded logging levels from DEBUG to INFO for critical authentication steps
- Enhanced error messages with more context and data
- Improved authentication flow visibility for troubleshooting

### Fixed
- Better debugging capabilities for authentication issues
- More detailed logging for failed login attempts

## [0.1.20] - 2025-01-28

### Fixed
- Fixed remaining "'dict' object has no attribute 'startswith'" error in authentication
- Removed problematic token string parsing that was causing authentication failures
- Simplified authentication flow to rely on accessToken/credential data presence
- Improved authentication success detection for Mashov API responses

### Changed
- Streamlined token handling logic to avoid string conversion errors
- Enhanced authentication flow to work with dict-based API responses

## [0.1.19] - 2025-01-28

### Fixed
- Fixed "'dict' object has no attribute 'startswith'" error in token parsing
- Improved token handling to support both string and dict token formats
- Fixed school names displaying "None" instead of proper city names
- Enhanced authentication flow to handle complex token responses from Mashov API
- Better error handling for different token formats and authentication responses

### Changed
- School names now display "לא צוין" instead of "None" when city is not available
- Improved token parsing logic to handle dict-based authentication responses
- Enhanced authentication data storage for better session management

## [0.1.18] - 2025-01-28

### Fixed
- Fixed "cannot access local variable 'asyncio'" error in config flow
- Added proper asyncio import at module level to prevent variable scope issues
- Resolved authentication flow crash during school selection process

## [0.1.17] - 2025-01-28

### Fixed
- Fixed "Cannot reach Mashov" authentication error
- Updated API version from 3.20210425 to 4.20250101 for compatibility with latest Mashov API
- Enhanced authentication token detection with multiple fallback methods
- Added comprehensive retry mechanism (3 attempts with 2-second delays) for login failures
- Improved error handling and logging throughout authentication process
- Enhanced session timeout settings (60 seconds total, 30 seconds connect)
- Better handling of network timeouts and connection issues
- Improved error messages in Hebrew translations for better user experience

### Changed
- Enhanced device identification parameters for better API compatibility
- Improved authorization header handling with multiple token formats
- Better session management with proper connection limits

## [0.1.16] - 2025-09-28

### Fixed
- Fixed SelectSelector value type error - values must be strings
- Corrected school selection dropdown data type handling
- Improved school choice processing with proper type conversion

## [0.1.15] - 2025-09-28

### Fixed
- Fixed integration failure during school search
- Removed premature authentication attempt during school name resolution
- Improved school search flow to only authenticate after school selection
- Enhanced error handling for school search operations

## [0.1.14] - 2025-09-28

### Fixed
- Fixed school selection display when multiple schools match
- Added proper school names with city and semel in selection dropdown
- Improved school choice presentation with SelectSelector
- Enhanced user experience for multiple school matches

## [0.1.13] - 2025-09-27

### Fixed
- Fixed Config Flow 400 Bad Request error by switching back to TextSelector
- Reduced school catalog from 200 to 50 items for better performance
- Improved autocomplete functionality with proper semel extraction
- Enhanced school selection user experience

## [0.1.12] - 2025-09-27

### Improved
- Properly implemented asyncio.create_task for all MainThread operations
- Fixed MainThread blocking in Config Flow, authentication, and data fetching
- Enhanced performance by running all network operations in background tasks
- Improved UI responsiveness during integration setup and data updates

## [0.1.11] - 2025-09-27

### Fixed
- Fixed Config Flow 400 Bad Request error
- Reverted to SelectSelector for better compatibility
- Fixed dropdown selection handling
- Improved school selection user experience

## [0.1.10] - 2025-09-27

### Fixed
- Fixed autocomplete error: 'NoneType' object has no attribute 'lower'
- Fixed session management - keep session open for future use
- Improved error handling for None values in school catalog
- Fixed "Unclosed client session" error during authentication
- Enhanced school catalog sorting with proper None handling

## [0.1.9] - 2025-09-27

### Improved
- Optimized MainThread usage to prevent UI blocking
- Added asyncio.create_task for parallel execution
- Improved performance by running operations in separate tasks
- Enhanced responsiveness during data fetching and school catalog loading

## [0.1.8] - 2025-09-27

### Fixed
- Fixed "Unclosed client session" error during authentication
- Improved session management with proper cleanup
- Added timeout handling for student data fetching
- Enhanced error handling for network issues
- Fixed session closure timing issues

## [0.1.7] - 2025-09-27

### Fixed
- Fixed ValueError in school selection dropdown
- Replaced SelectSelector with TextSelector for better autocomplete support
- Added proper semel extraction from autocomplete format
- Improved school selection user experience with working autocomplete
- Added debug logging for school ID selection process

## [0.1.6] - 2025-09-27

### Improved
- Enhanced school selection autocomplete performance
- Reduced school list from 500 to 200 items for better UI responsiveness
- Added sorting by school name for improved user experience
- Optimized dropdown performance with sort=True option
- Updated documentation with autocomplete improvements

### Fixed
- Improved autocomplete functionality in school selection dropdown
- Better handling of large school catalogs

## [0.1.5] - 2025-09-27

### Fixed
- Fixed Config Flow schema definition causing 400 Bad Request error
- Improved school selection dropdown handling with proper error handling
- Limited school catalog to 200 items for better autocomplete performance
- Added fallback to text input if dropdown creation fails
- Enhanced error logging for better troubleshooting of Config Flow issues
- Improved autocomplete functionality with sorted school list
- Optimized dropdown performance with sort=True option

## [0.1.4] - 2025-09-27

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.4] - 2025-09-27

### Added
- Comprehensive debug logging throughout the integration
- Enhanced error handling with detailed error messages
- Improved session management with proper cleanup
- Better timeout and connection error handling
- Custom icon.png and logo.png for better visuals in Home Assistant

### Changed
- Multiple students support - integration now fetches all children automatically
- School selection via dropdown with autocomplete (fallback to text input)
- Automatic school year detection (no manual year input needed)
- Enhanced authentication flow with better error reporting
- Updated translations for new UI flow (Hebrew and English)

### Fixed
- Fixed "Unclosed client session" errors during integration unload
- Improved authentication error messages
- Better handling of network timeouts and connection issues
- Fixed session cleanup on integration reload/restart
- Fixed syntax error in config flow schema

## [0.1.3] - 2025-09-27

### Added
- Comprehensive debug logging throughout the integration
- Enhanced error handling with detailed error messages
- Improved session management with proper cleanup
- Better timeout and connection error handling

### Changed
- Multiple students support - integration now fetches all children automatically
- School selection via dropdown with autocomplete (fallback to text input)
- Automatic school year detection (no manual year input needed)
- Enhanced authentication flow with better error reporting

### Fixed
- Fixed "Unclosed client session" errors during integration unload
- Improved authentication error messages
- Better handling of network timeouts and connection issues
- Fixed session cleanup on integration reload/restart

## [0.1.2] - 2025-09-27

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.1] - 2025-09-27

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1-beta.1] - 2025-09-27 (Pre-release)

### Added
- TBD

### Changed
- TBD

### Fixed
- TBD

## [0.1.0] - 2025-01-XX

### Added
- Initial release of Mashov integration for Home Assistant
- Support for authentication with Mashov API
- Four sensors: Timetable, Weekly Plan, Homework, Behavior
- Configurable homework days range (back/forward)
- Daily automatic refresh
- Manual refresh service
- Hebrew and English translations
- Options flow for configuration
- Diagnostics support

### Features
- Student selection support
- Automatic re-authentication on token expiry
- Comprehensive error handling
- Device information for each student
