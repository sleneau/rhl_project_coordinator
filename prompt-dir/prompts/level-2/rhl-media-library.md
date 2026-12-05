prompt_id: 6882273d-6202-44ff-a99e-447d8b3b8a57 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:12.693541Z
# Shared public and private media library

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root sections 1-3 and 12; decisions file-platform and access-boundaries; Q3.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own /admin/media and reusable asset selection/upload services, separate from domain-specific editor forms.

Requirements:
- Pickers combine a pasted URL, a browse/preview modal and an upload control. Filter eligible formats and configured directories for images (JPG/PNG/SVG/GIF/WebP), audio (MP3/FLAC/WAV), video (MP4), WebVTT transcripts and PDFs/documents. Support externally hosted video links as well as server files.
- Store a canonical asset identity/location, type, visibility and image-thumbnail relationship; domain fields may still store URLs where required by the source. Public projections must never contain private storage paths or credentials.
- Generate image thumbnails at upload; delete an image and its linked thumbnail together through /admin/media. Handle generation/deletion failure and existing references explicitly so pages do not silently acquire broken links.
- Unreleased audio and restricted documents upload privately. Only an authorized publication operation may promote eligible media to the public bucket; copying assets must not bypass domain publication checks. Private preview/play/download requests use scoped, short-lived authorized delivery rather than public URLs.
- Validate file types/content and size, filenames/paths, pasted URL schemes and safe rendering of SVG/rich media. Limit bucket browsing/upload authority by audience and media type. Avoid fetching arbitrary pasted URLs without a defined safe policy.
- Support multi-audio upload results for catalog creation and image order/description pairs for About/EPK. Editors own saved list order and domain metadata; the library owns storage and thumbnails.
- Define publication/unpublication failure, cleanup and cache behavior with catalog owners. Do not promise revocation of files visitors have already downloaded.

Interfaces: authorized browse/upload/preview/delete, canonical URL/asset lookup, image-thumbnail pairing and publication/delivery capabilities. These serve shell, artist pages, catalog, EPK and legal editors without duplicating file handling.

Unresolved gate Q3: the source uses media/image/thumbnail, media/images/thumbnails, audio/MP3 and media/audio prefixes. Agree a canonical configurable mapping (including legacy aliases if needed) before fixing storage paths; do not create multiple independent copies merely to satisfy spelling variants.
