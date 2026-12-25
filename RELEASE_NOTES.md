# v1.10.0 — School permissions, update events and MCP management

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
