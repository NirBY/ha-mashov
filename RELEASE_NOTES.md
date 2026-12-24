# v1.9.0 — Notification-based refresh and parent approvals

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
