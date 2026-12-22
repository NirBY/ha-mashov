# v1.8.2 — Dashboard and bag reminder fixes

- The dashboard now sorts lesson numbers numerically, skips incomplete timetable rows and shows lessons even when the subject is missing.
- Homework and behavior lists skip entries with missing or invalid dates. A grade of zero now displays as 0.
- Bag reminders skip unusable lessons and avoid matching weekly plans to lessons when both lack a group ID.

After upgrading, rerun the dashboard blueprint to refresh existing views. Reimport the bag reminder blueprint if you use it. Mashov school data remains read-only.
