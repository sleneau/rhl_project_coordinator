prompt_id: 92bcf1ff-71d3-4e88-84d2-5e32f13a2e12 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.656334Z
# Static public content search and index maintenance

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root section 12; domain-boundaries decision; public domain projections.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own the public search interface and static file index. Preserve the source's requested file-based approach; selecting a different search service requires discussion and confirmation.

Requirements:
- Index public website content with associated terms/phrases and links; return relevance-ordered results for entered terms and phrases. Choose detailed relevance mechanics during decomposition, not architecture.
- Extend/regenerate the static index when administrators add or change public content. Removal, unpublication, eligibility changes and time-sensitive release/event changes must invalidate stale results as well as additions.
- Build from explicitly public domain projections of pages, catalog, events and kits, never from raw private JSON files or a bucket-wide crawl. Exclude admin pages, advance kits, keys, contracts, contacts, private/unreleased assets, and deferred inactive features.
- Describe the consistency contract for mutation-to-index refresh: revision-aware publication, observable failure, retry/rebuild and a safe response while the index is stale. Never leave sensitive content searchable after an access restriction because only additions trigger refresh.
- Include accessible query/results/empty/error states and safe excerpts; search output cannot bypass the target route's own authorization.

Interfaces: public domain revision/change signals, scheduled eligibility refresh and a public static index snapshot consumed by search. Domains own content/eligibility; search owns derived terms/results. A stronger external engine remains a separately approved future decision.
