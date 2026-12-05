prompt_id: b4b1d6bb-1373-4553-bf85-8b7edab9107d | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.367659Z
# Signed advance kits and restricted media delivery

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root section 2; access-boundaries decision; public EPK rendering and private media contracts; Q5/Q6.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own /press/advance and /admin/press/advance, press_keys.json, signed-link issuance/verification and restricted kit projections/downloads.

Requirements:
- Support multiple flexible private kits, short collision-checked kit IDs, current/default/history properties and ?k=<kit id> selection using the clarified kit contract. An admin table action copies the signed advance link.
- Every private-kit request checks its key in private press_keys.json, checks future expiry when set, and verifies a cryptographic signature binding kit, key and expiry. Retain 6-8 hex key IDs as identifiers; they cannot by themselves grant access. Support a deliberately issued non-expiring default key with revocation; never interpret absent/invalid expiry as authorization accidentally.
- Enforce the same authorization for page refresh, media streaming, PDF/package generation and downloads; use bounded private media grants. A signed link for one kit must not access other kits by replacing k. Link revocation/expiry behavior, cached responses and media TTLs must be explicit.
- Unreleased audio selects only songs with is_public=false, including the source-permitted unfinished exceptions. Private preview videos, embargoed announcements, private phone numbers, travel/technical/production documents, campaign-limited assets and reviewer downloads must remain private.
- Announcements come from messaging-owned announcements.json with release/end/context data; define pre-release press visibility and post-release/end behavior explicitly rather than silently exposing every announcement. Only name and phone project from contacts.json into selected kit contacts.
- Contracts and sensitive hospitality riders remain administrator-only through secure-document interfaces despite appearing in the source's private-kit bullet list. Do not display or include them in advance packages. Resolve Q6 for any separately shareable technical/public rider.
- Define campaign licence/audience selection rules before serving restricted campaign assets; kit membership is not a blanket grant to all private storage.
- Suppress indexing, public search inclusion and shared caching of private kits/assets; keep link secrets and private contact data out of logs and public projections. Apply rate limits to key verification and administration.

Interfaces: signed capability issuance/verification, safe kit content projection, scoped private media/package grants and reference-only catalog/announcement/contact reads. Administrator access remains independent of press bearer capabilities.
