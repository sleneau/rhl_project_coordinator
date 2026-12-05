prompt_id: b7def587-bd7e-4457-9f29-3ff0cd5cb5a0 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.560103Z
# Contact, booking, announcements and mailing-list signup

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1 subset; later messaging excluded.
Relevant source/contracts: Root sections 2, 4, 8, 10 and 12; release-boundaries decision.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own public contact/business/booking forms, mailing-list signup and /admin/messaging with announcements.json. Shell and EPK provide entry points/placement.

Requirements:
- Supply email links, a business contact form and a booking inquiry form. Route messages to the configured booking/press/support destinations from /admin/options; never accept an arbitrary recipient from a public request. Public pages have authenticated shadow editing for their explanatory content where applicable.
- Footer signup and Support Join the emailing list use one subscription interface. Define signup consent, duplicate/unsubscribe behavior and mail/list provider configuration before sending production subscriptions; provider choice is not predetermined.
- Validate inputs, limit abusive submissions, show success/failure states and keep contact information private. Mail and subscription credentials stay outside content documents. Specify retry/duplicate protection so failed delivery does not misleadingly appear successful.
- /admin/messaging edits announcement objects containing content, release/end timestamps (optional end for indefinite duration) and context metadata identifying site/press type and target page. Resolve duplicate top-level/context content semantics; share scheduled, audience-filtered reads with advance EPK. This required editor is core even though broad artist messaging/announcement community features are later.
- Provide the delivery boundary used by admin-only five-minute contract emails, keeping authorization decisions with secure documents. This operation does not send messages during architecture production.
- Do not implement member-to-artist or member-to-member messages, group chat, customer-support conversations or on-site notifications. These belong to future-implementations and require activation.

Interfaces: validated contact/booking submission, configured mail delivery, mailing-list subscription and audience/time-filtered announcements. Exact routes, mail/list provider and retention policies are unresolved product/deployment questions, not permission for an unrequested database or messaging system.
