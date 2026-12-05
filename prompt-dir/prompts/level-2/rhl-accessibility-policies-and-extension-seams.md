prompt_id: 9ae64dcd-3728-4592-ab8c-903d67c31530 | version: 2 | type: level-2
ingested_at: 2026-12-05T22:09:43.578368Z
# Accessibility suggestions, policy content and inactive analytics seam

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1 baseline and inert seams; later analytics activation.
Relevant source/contracts: Root section 12; release-boundaries decision; Q8.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own sitewide accessibility-control suggestions, policy-content lifecycle and an inactive analytics adapter contract. Each product feature remains responsible for accessible behavior in its own UI.

Requirements:
- Produce an artist-reviewable suggestion list: text-size controls, high-contrast presentation, reduced-motion preference, persistent visible focus, skip navigation, keyboard-friendly alternatives to drag/drop, captions/transcripts and media autoplay preferences. Explain scope and tradeoffs; custom controls remain proposals until selected.
- Carry baseline semantic markup, labels, keyboard access, contrast, focus management, responsive reflow and motion preferences into shared component acceptance criteria. Do not postpone baseline access while controls are being selected.
- Supply editable policy-page content/placement for privacy, store and community policies with clear draft/approved status. Actual legal/corporate text is supplied by a representative. The final source sentence requesting boilerplate is truncated; record a clarification rather than inventing agreement terms or publishing unapproved legal copy.
- Define an extensible analytics interface/adapters only: no active collection, tracking scripts, selected vendor, new database tables or storage. Future evaluation must start from the artist's measurement needs and compare candidate platforms before selection/activation.
- Identify any future consent/data-handling requirements as questions for provider/legal selection, not invented current policy.

Interfaces: shared accessibility acceptance guidance and optional control selections, policy drafts/approval/public rendering, inactive analytics configuration contract. The shell renders approved policy links; commerce/community activation depends on supplied applicable policies. Active analytics evaluation and activation remain outside this phase; future activation still requires the requested needs assessment and provider evaluation.
