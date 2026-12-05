prompt_id: 13579ee5-cabe-4646-a00d-2ea5ca8467ff | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.848569Z
# Support destinations and vendor-neutral storefront

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: core support v0.0.1; store v0.0.2.
Relevant source/contracts: Root sections 3, 6, 10 and 12; release-boundaries decision.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own Support content and the commerce adapter seam; keep core support links distinct from the explicitly next-version store deliverable.

Core requirements:
- Display configured Bandcamp music support, Patreon, music/merchandise purchase destinations and mailing-list signup. Reuse the mailing-list feature.
- PayPal and Venmo remain clearly configured/unavailable placeholders until real accounts exist; never simulate charging, successful payment or made-up recipients. Paid membership stays later.
- Supply a vendor-neutral catalog-product/purchase-link adapter used by music Buy links and Support. No unconfigured store is implied by a Shopify-shaped source field.

v0.0.2 store requirements (gated; do not create core coding tasks):
- Before later community/membership features, offer a custom storefront for apparel/accessories (Printful), on-demand CDs (Discmasters), on-demand vinyl (Elastic Stage) and digital music support (Bandcamp).
- Shopify is a proposed provider, not selected product policy. Keep product references, storefront availability and purchase/checkout destinations behind an adapter so another vendor can be chosen. Provider capability validation, account configuration and final selection precede active integration.
- Define which provider owns checkout, fulfilment, pricing/inventory and transaction data. Do not invent direct integrations or collect card data as a default. Store policy text must be supplied/approved via governance before public commercial flows.
- Handle absent/unavailable providers and safe outbound purchase destinations. Preserve optional release/track/physical-format product references without prematurely implementing deferred schema fields.

Interfaces: optional product/purchase destinations to catalog and shell, configurable support destinations, provider-neutral commerce contract. Activation of the store is a separate release gate; no payment or third-party account operation is authorized during architecture production.
