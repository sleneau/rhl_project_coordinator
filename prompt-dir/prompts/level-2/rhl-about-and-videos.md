prompt_id: 568c02ed-60ad-4512-bd9f-e7a2ee5f34f5 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:12.887320Z
# About biography, photo layouts and public videos

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root sections 2 and 5; shell options and media contracts.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own /about, /admin/about, the public Videos page and its authenticated shadow editor. Press-kit content is owned by the EPK features.

Requirements:
- Store the full biography once in the About private document; display its first options.Preview length characters (default 150) and a More expansion to the full text. Embed Biography Video above it with controls; support safe external hosting embeds or direct video playback as appropriate to the URL.
- Keep an ordered list of public artist image URL/description pairs with admin drag/drop arrangement and enlarge-to-full-size interaction.
- Layout selection offers Photo Stack, Photo Stack with Text, Grid (description modal) and Flip Grid (first click description on back, subsequent action enlargement). Order offers Sequential or Random; random display must preserve the saved source order.
- Video selection follows shared paste/browse/preview/upload controls. Preserve ordered video lists in the owning page document; use the root's reusable ordered-list pattern.
- Link to public press kits near the top of About, plus booking/press and contact entry points through their owning features.
- Videos displays YouTube channel links/embeds in an appealing grid and can be disabled by an administrator. Specify disable behavior independently of merely hiding its navigation link.
- Give media descriptions/alt text, keyboard-operable reordering alternatives, accessible modals and a reduced-motion alternative for flips. Escape or sanitize authored content and external embeds.

Interfaces: global preview setting, media pickers, public EPK link and contact entry points. Decide exact Videos route naming and disable behavior during feature clarification without widening audience permissions.
