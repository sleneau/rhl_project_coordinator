prompt_id: df420d7f-f6f0-4bde-8e23-edfe40509872 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:12.983157Z
# Music domain, publication and artist catalog editor

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1 with explicitly deferred schema extensions.
Relevant source/contracts: Root section 3 in full; Q1-Q4; all architecture decisions.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own music data contracts and /admin/music, including songs.json, recordings.json, recordingAudioFile.json, albums.json and tracks.json in private storage. Public music rendering is a separate consumer.

Requirements:
- Retain the distinctions Song (composition), Recording (performance/version), RecordingAudioFile (derivative/format), Release (album/EP/etc.) and Track (one recording's position on a release). Tracks must not duplicate composition/recording content. Preserve the complete source schema as the reference rather than silently replacing it with only legacy album/song records.
- Reconcile explicit source conflicts before coding affected contracts: UUID IDs versus 6-8 hexadecimal keys; normalized track references versus album song lists and song-level MP3s; status/access/scheduling fields versus is_public/is_publishable/is_new_upload; embedded audioFiles versus recordingAudioFile.json. Define compatibility or a user-approved canonical model; do not silently migrate or duplicate competing sources of truth.
- Respect each annotated field's required, initially-visible and default flags, types, labels, reference existence, nullable omission and generated metadata. Explicit initially-hidden fields AND their underlying behavior belong to future-implementations, not current tasks. System IDs/timestamps/softwareVersion remain generated as required, not editable forms. Missing/malformed activation flags need a field-activation inventory and clarification; they do not authorize implementing the entire expanded schema.
- Core editor workflows remain: searchable Albums table before Songs table; counts for new/unfinished/completed songs; create/load actions; required row columns and No Albums/Songs found states from section 3; album name, description, ordered songs and cover editing.
- Support single/multiple MP3 uploads and drag/drop bulk creation. A single upload opens its editor; multiple uploads create actual saved unfinished objects and show the new-songs title/audio-preview table. Save Song requires a title, marks saved rows green, permits resaving, and Complete is disabled until all titles are saved. Dismiss/reload/Finish Songs Later retains unfinished objects in the songs table.
- Core song editing includes title and MP3, optional FLAC/WAV, lyrics, WebVTT transcript, description, write/release dates and cinematic background graphics using shared media pickers. Preserve source placeholders/intent while resolving path and schema mismatches explicitly.
- is_public defaults false; is_publishable defaults false until required fields are satisfied; is_new_upload defaults true. Define when the last flag clears as an open workflow policy. Public projection/public copying requires validated eligibility; unreleased-kit selectors alone may access nonpublishable private songs as the source allows. Clarify overlapping table counts rather than treating them as mutually exclusive.
- Coordinate private uploads and validated public copying with media. Deny unauthenticated access to unpublished audio even if the editor's picker prose calls for a public URL. Resolve this source contradiction before enabling that flow. Reconcile status/access/timing controls so the most restrictive applicable audience wins while product precedence is clarified.
- Supply a schema-based migration artifact/specification available for future use, with no automatic execution and no database selection or tables. The source sentence authorizing its use is truncated; execution requires explicit migration approval.

Interfaces: revisioned validated catalog reads, audience eligibility, publication changes and media references for /music, player, EPK, search and commerce. Reference validation, conflict-safe writes and publication recovery use the platform contract. Future schemas may refer to contributors/tags/organizations not yet defined; identify those dependencies without inventing extra active subsystems.

Acceptance boundary: the required current workflow and an explicit resolved/unresolved field inventory are reviewable; no hidden fields, member commerce access or migration become active through this prompt alone.
