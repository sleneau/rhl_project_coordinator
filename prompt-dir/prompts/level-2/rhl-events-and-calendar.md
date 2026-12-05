prompt_id: 73af7edc-b326-4d12-8ef1-b53c25689e4b | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.175212Z
# Live events, calendar and performance history

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root sections 2 and 4; private-document and public-projection contracts.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own events.json, /admin/calendar and public upcoming/calendar/past-show views.

Requirements:
- Store all past and future events in private events.json; authenticated admins edit the event data. Define the minimal event interface needed for type, dates/time zone, display/venue details, links and exclude_from_press_kits (default false), without inventing unrelated ticketing or scheduling services.
- Provide an upcoming-show list on the front page, a traditional calendar view and a Past Shows performance archive in list form. Book links use the booking inquiry feature.
- Public EPK performance history derives from events whose type is performance, whose occurrence is in the past, and whose exclude_from_press_kits is not true. Reuse this derivation; do not maintain independent kit copies of event history.
- Define time-zone and date-boundary semantics for past/upcoming classification. Time passage can change a public projection without an admin write; search/history consumers need an agreed refresh/read contract.
- Supply authenticated shadow editors for public views through the calendar domain. Apply safe public projection and accessible list alternatives to the calendar.

Interfaces: upcoming and past public event views, press-eligible history and revision/time-sensitive change signals for shell, EPK and search. Exact public calendar/archive route names and cancellation/time-zone display policy remain feature questions.
