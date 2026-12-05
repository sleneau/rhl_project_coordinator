prompt_id: 843bd26b-a89d-4aa4-a116-26d48b2991eb | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.752209Z
# Persistent MP3 player and visitor playlist

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root section 12; catalog/media eligibility and shell options contracts.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own the shared site player and visitor-managed playlist across pages.

Requirements:
- Add to Playlist buttons on displayed eligible audio tracks append entries to a visitor playlist. Provide play/pause, previous/next, track selection and accessible progress controls.
- Save the current track/file and current progress every second in cookies and restore on each page load. Save the current song as its own cookie; retain progress only for that song. Restore the playlist order as required for cross-page navigation.
- options.autoplay controls desired automatic resume; handle browser blocking by retaining state and offering a user-initiated play action. A page reload must not lose the saved current track position.
- Treat cookies as untrusted, size-bounded client state. Do not persist private bearer links, key IDs/signatures or long-lived private URLs; restore private tracks by revalidating the current audience and requesting fresh bounded delivery grants. Define handling when an authorized track becomes unavailable or access expires.
- Cookie size limits may constrain playlist length. Establish a visible bounded policy with the owner; do not silently change the explicit cookie persistence requirement to a different storage system.
- Consume catalog/media identity and eligibility, not raw songs.json. Integrate public catalog/EPK tracks and permitted advance previews without turning a private playlist into a public asset list.
- Sanitize restored values, keep mutation/session cookies separate and expose useful empty/unavailable/error states. Respect reduced motion and avoid playing multiple conflicting players on the same page.

Interfaces: playlist entries by permitted track/asset reference, current-track restore, authorized audio URL resolution and autoplay setting. Catalog owns track metadata/availability; media owns delivery; player owns visitor state.
