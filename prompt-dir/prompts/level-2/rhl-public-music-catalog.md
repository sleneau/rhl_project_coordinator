prompt_id: 268db5bd-17f8-4177-9cdc-736a49582653 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.080755Z
# Public release catalog and track resources

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root section 3; music domain/editor, media, player and commerce contracts.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own /music and associated public track resource views. Consume music projections instead of independently interpreting private JSON or publishing assets.

Requirements:
- The music page contains album modules only: cover at left, release information/links at right and track listing within each module.
- Per track provide eligible Listen (external location and site-player entry), Videos (available YouTube links), Lyrics & tab resource view, About (liner notes/backstory), Buy and MP3 Download actions. Do not show unavailable actions or expose private resources through their URLs.
- Consume the catalog's selected canonical release/track/song/recording relationships after Q1/Q2 clarification. Preserve ordered release tracks and release-specific display metadata without duplicating song data.
- Lyrics, descriptions, notes and any existing tab assets must be safely rendered; do not activate deferred tablature editors, transposition, membership or other initially-hidden functionality merely because the link label mentions tab.
- Downloads and playback obey publication, audience and any applicable availability restrictions; all audio sources come from permitted media delivery. EPK-only tracks cannot become public through /music.
- Integrate Add to Playlist with the shared player, commerce-neutral Buy destinations with the support/store adapter, and public revisions with search. A missing store configuration can omit/disable purchase without inventing a product or payment.
- Keep responsive album/track navigation, media controls and popup content accessible. Handle empty catalog, missing optional resources and stale/deleted references without revealing private metadata.

Interfaces: public catalog projection, authorized resource/download links, playlist entries and optional commerce links. This feature owns display only; editor workflows and publication live in music data/editor.
