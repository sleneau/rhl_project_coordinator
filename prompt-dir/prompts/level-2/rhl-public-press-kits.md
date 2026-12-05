prompt_id: 3449f36f-7682-4f54-b851-a27ceed2e281 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.270836Z
# Public press kits, quotations and EPK downloads

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root sections 2 and 11; media, catalog, events, messaging and shell contracts; Q5/Q6.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own public /press, public kit editing in /admin/press and the quotation source/editor. Advance authorization is a separate feature.

Requirements:
- Store multiple named kits as flexible JSON objects keyed by collision-checked 6-8 hexadecimal kit IDs. Read known expected sections and safely omit missing/empty ones; preserve arbitrary extension properties during editing without exposing unknown private fields automatically.
- Admin tables show kit name, creation date, status and URL. Interpret the source's two identical-sounding tables as a public/advance split for planning, flagged Q5 for confirmation; do not collapse the two audiences.
- Honor Display Publicly for historical-list eligibility, Set as Current Kit for default selection, fallback to the most recent kit, and ?k=<kit id> retrieval of a previous kit. Clarify current uniqueness, timestamp tie-breaks, hidden direct access and no-current behavior before encoding ambiguous policy.
- Kit content covers short/long biography, approved photo and logo URL/description lists, released catalog music, public video stream/file/description lists, booking/press contact entry points, social/streaming links and public downloadable_pdf through paste/select/upload controls.
- Quotations have short unique IDs, timestamp, quote, speaker, publication name/metadata and extensible context. Support table Add Quote, saved selected IDs and unavailable/grayed selected rows. Display all quotes disables manual addition; selected references and all-quotes mode must have defined persistence behavior.
- Include public performance history via events' shared type/past/exclusion projection. Contact destinations/social links come from global options; do not duplicate their configuration.
- Provide a representative-track player, featured YouTube videos, booking information and download-all press-package capability alongside the uploaded basic PDF. A public technical rider requires an explicitly public/approved document; never export sensitive contract/hospitality riders by name similarity.
- Public package generation and downloads use only public authorized assets; private notes, contacts, unreleased media and raw storage documents cannot enter packages or search. Define incomplete/unavailable package behavior and update invalidation.

Interfaces: public kit projection, quote references, media pickers, public catalog resources, event history and messaging entry points. Advance kit selection can reuse safe rendering primitives but must apply separate authorization and exports.
