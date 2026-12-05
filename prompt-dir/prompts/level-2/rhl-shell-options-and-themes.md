prompt_id: 433ae8e0-5aab-48a2-9c69-812205c6260b | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:12.788376Z
# Home, navigation, global options and presentation

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root sections 1, 2, 10 and 12; release-boundaries.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own the shared public/admin presentation shell, /, /admin/home and /admin/options; other features own page content and actions.

Requirements:
- Spartan home: prominently centered logo, top menu, black default background editable as a site option. Use the root-described Pearl Jam reference as visual direction. Subtle gray navigation becomes white/emphasized on hover, with equally usable keyboard focus and touch interaction.
- /admin/home uploads/selects the public logo and reorders menu entries by drag/drop with an inactive area. Inactive entries disappear from navigation while the underlying public routes remain accessible. Separate feature-disable and access controls from this navigation-only setting.
- Private options include background/logo, Preview length (integer, default 150), autoplay, contact destinations (booking/press/support), ordered validated social/streaming links, theme selection and configured support destinations. software_version is system-controlled and not editable in the UI.
- Provide shared footer social/streaming links and mailing-list signup placement using the messaging feature. Support light/dark visitor presentation and responsive layouts with clear content focus.
- Provide an admin-selectable theme contract and release-theme association without generating arbitrary album themes. Album-specific themes require a separate artist-informed commission captured by the future prompt.
- Support the alternate SVG-mask photographic logo, selecting and positioning a public image in admin and using it in place of the ordinary logo when enabled. Coordinate safe SVG and thumbnails with media.
- Basic keyboard interaction, semantic navigation, visible focus, accessible contrast, responsive text and reduced-motion support apply to the shell and its reusable controls. Governance supplies additional control suggestions; individual features implement accessible interactions in their own scope.

Interfaces: validated public options projection, ordered navigation, theme/logo presentation and shared footer slots; media supplies assets and messaging supplies signup. Do not duplicate About, catalog, search or player domain content.
