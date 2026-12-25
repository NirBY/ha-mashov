# Homework checklists and MCP

Each child gets a native Home Assistant `todo` entity when homework fetching is enabled.
The list belongs to the child's existing device. Check or uncheck assignments in HA's
To-do panel or a `todo-list` dashboard card. Generated Mashov Live dashboards include
the child's checklist in their pop-up after the dashboard is regenerated.

Completion is stored locally, separately for each account, child, school year and
assignment. It survives refreshes, reloads and restarts. Changing assignment text
creates an open task. Empty homework is ignored and identical duplicate records are
collapsed. Lesson dates appear in descriptions: they are not assumed to be deadlines.
Assignments cannot be renamed, created or deleted through this list. No completion
or edit is sent to Mashov. Lists cover the configured homework date window; completed
markers are retained while the assignment remains in the fetched window, and are
preserved through failed refreshes. Deleting a hub removes its completion store as well
as its portal cache.

## MCP through Home Assistant

The integration registers a separate LLM API for each account **only after
enabling “Expose this account to MCP / Assist”** in that hub's Configure form. The
default is off for both existing and new installations.

Add Home Assistant's built-in **Model Context Protocol Server** integration. In its
options, disable **Expose all LLM APIs**, select only the intended
`Mashov <config-entry ID>` APIs and retain **Require admin**. APIs are labeled with their stable HA
config-entry ID; the catalog returns `account_name` to identify the school/account.
After upgrading, refresh or reconnect the MCP client so it rediscovers the shorter
tool names. Existing API selections and permissions are retained.
Connect your MCP client to the HA server's
`/api/mcp` endpoint using its supported OAuth flow. Never embed passwords or tokens in
dashboard YAML. Client authentication is separate from enabling this server API.

### Tools available to a signed-in administrator

The six default tools use cached data. The catalog also describes disabled sources.
Use `query`, `date_from` and `date_to` on read and all. Date filters are inclusive
and use YYYY-MM-DD. Records without a recognized date are excluded from date filters.

- `mashov__all` searches across children or datasets. Follow `next_cursor` for the next group of sources and `next_offset` with the read tool for additional rows in a source.
- `mashov__availability` lists unavailable sources. Set `state` to `all`, `disabled`, `empty`, `blocked`, `failed`, `unsupported`, `not_checked` or `available` to narrow the request.
- `mashov__updates` orders successful refreshes by time. Use `changes_only` for observed data changes.
- `mashov__health` reports login failures, stale data, notification retries, restrictions and failed sources.

- `mashov__catalog` lists children and enabled datasets. Its `school_blocked` list identifies selected datasets restricted by the school. Reading one returns `forbidden` with `metadata.school_blocked` set to true and no cached rows.
- `mashov__read`: full cached selected dataset, optionally paginated with `offset`
  and `limit` (1–100, default 25). Use the catalog's `student_id` for student data.
  Holidays, mailbox, parent approvals and the school bell schedule belong to the account rather than an
  individual child. Student profile pictures are images kept in memory and are not available through this tool.

For the account’s pending items, use `dataset="parent_approvals"` as before.
For one child’s activities, add `approvals_view="activities"` and the catalog’s `student_id`.
The hub’s show-ended, hide-answered and newest-first settings apply before pagination.
The response includes the active filters in `metadata` and lists titles, activity types,
dates, answer deadlines and statuses. Activity IDs, descriptions and remarks are excluded.
MCP cannot send answers, even when the hub allows a signed-in administrator to do so.

All supported data categories are accessible when selected for fetching: homework,
behavior, weekly plans, timetables, lesson history, grades, holidays, optional student
resources, mailbox and pending parent approvals (title, child name, deadline and status;
no IDs). Source status and staleness accompany each response. Follow
`next_offset` until null for complete results. A failed source does not imply an empty
successful result. Read calls do not refresh the portal, change homework, mark messages
read or control devices. Mailbox bodies require the existing full-content opt-in and
are fetched only for conversations already read in Mashov, so the integration never
marks unread conversations read. Tool results are flagged `untrusted_school_text`, and
each page is bounded in size.

### Optional local management

Enable local management in Advanced for each account separately. This also permits access to cached files and change history.

- `mashov__manage` supports `check_permissions`, `refresh`, `select`, `schedule` and `preferences`. Persistent changes require `confirm=true`. A model can supply this flag, so only grant this capability to trusted clients. Refresh skips full-content mail. No tool can grant itself access, replace credentials or send school answers.
- `mashov__history` returns added and removed records. Pass the last cursor as `after`. The account cache retains up to 250 changes or 2 MB. Records larger than 48,000 bytes have metadata only. A change means a difference between snapshots, including records entering or leaving a date window.
- `mashov__files` lists in-memory pictures and saved mail attachments when separately enabled. Pass a returned `file_ref` and follow `next_offset` to read base64 chunks.

Each enabled source has an event entity. The `mashov_school_update` event separates additions by source and child. Its payload can include a student name and homework details. The `mashov_data_changed` event carries a cursor for local automations. These are Home Assistant events. MCP clients can poll history.

Run `mashov.check_access` from Developer tools → Actions to renew school permissions and exercise registered tools under the current administrator. This does not test the client's OAuth connection.

The API checks that the caller is an authenticated HA administrator and that the hub
still permits MCP on every call, including calls from a previously created session.
Disabling a source immediately prevents API reads of that source. Credentials,
session cookies and raw authentication caches are never returned. HA's own MCP
transport controls which client can reach these APIs. Visibility on a dashboard is
not an access-control mechanism for school data.

## Other bots and MCP clients

Use the same server URL, `https://YOUR_HA_HOST/api/mcp`, for compatible clients.
Select **Streamable HTTP** (sometimes called HTTP) and **OAuth**, then sign in with
an HA administrator account. Home Assistant supports PKCE and OAuth Client ID
Metadata Documents (CIMD); clients that only support Dynamic Client Registration
(DCR) may not connect. A cloud-hosted client must be able to reach the HA URL over
HTTPS. Client availability and setup screens depend on the client and account.

- **Claude:** Settings → Connectors → Add custom connector. Enter the server URL,
  use Claude's published OAuth identity when offered, and select Connect.
- **Codex:** run `codex mcp add mashov --url https://YOUR_HA_HOST/api/mcp`, then
  `codex mcp login mashov` if authentication is still required.
- **A custom bot:** attach an MCP client to the bot backend, authenticate with HA,
  discover tools using `tools/list`, and invoke the selected tool using `tools/call`.
  Preserve the discovered tool names: HA may namespace them when several APIs are
  selected. Use the catalog first to identify the child, then read the requested
  dataset and follow pagination. Present source status and freshness to the user.
- **Telegram / WhatsApp bots:** connect the messaging bot's backend to MCP through
  such an adapter. Verify the sender before returning school data, restrict access
  to the intended family, and keep authorization tokens in backend secret storage.
  Connecting HA to MCP does not automatically connect a messaging bot or grant its
  users access.

Suggested first request: “List the children, then summarize homework for each child
using the Mashov tools.” Only information already selected for collection is exposed;
the connection does not enable additional datasets or mailbox-body fetching.

Official references: [MCP Server and client examples](https://www.home-assistant.io/integrations/mcp_server/),
[To-do lists](https://www.home-assistant.io/integrations/todo/).
