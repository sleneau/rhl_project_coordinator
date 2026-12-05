prompt_id: b2964b47-d0f0-4b48-8bcb-2f15ce4c9902 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:14.041026Z
# Future implementations and commissioned theme work

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: deferred; planning record only.
Relevant source/contracts: Root sections 3 and 6-12; release-boundaries decision.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

This is the requested future-implementations prompt/backlog. Do not generate implementation tasks or enable features from this record until the artist explicitly activates a named scope/version. Preserve the v0.0.2 storefront priority in rhl-support-and-commerce ahead of these later features.

Deferred requirements to retain:
- Community alternatives (Discord, hosted Discourse/phpBB or native) require a selection, not three simultaneous implementations. Retain artist/general/song/album discussion, fan art/covers, musician collaboration, meetups, polls, listening parties, profiles/badges and moderation/reporting.
- Membership: free, paid-supporting and VIP/founding tiers; community access, exclusive downloads/demos/alternate mixes/lossless audio/tabs/songbooks, early releases, private posts/videos, livestreams, discounts, ticket presales and member merchandise. Member login is later even though administrator authentication is core.
- Messaging: member-to-artist, member-to-member, real-time group chat, community artist announcements, customer-support messaging and on-site notifications. The core announcement editor required by EPK is owned by messaging, not a reason to activate this broader suite.
- Mobile/installable web app; paid membership on Support; active analytics and provider evaluation after measurement needs are supplied.
- Every explicitly initially-hidden catalog field and its underlying feature from root section 3. Preserve a field-activation inventory with source names/flags in the catalog feature before any future activation; do not lose omitted fields or generate current tasks for taxonomy, rights splits, registrations, musical metadata, chord/transposition/tab/sheet-music systems, related songs, visibility extensions and other explicitly hidden schema items.
- Unannotated catalog fields are unresolved, not automatically future or active. Catalog owns their clarification. System-generated IDs/timestamps/softwareVersion are not optional simply because they have no editable control.

Separate theme-work prompt specification (template only; activation requires artist brief):
“Create a new RHL Project theme for [album/release and theme ID]. Use the artist-approved brief [mood, colors, imagery, type and logo assets], the existing theme contract and public media library. Deliver an admin-selectable theme with release association, accessible light/dark and reduced-motion behavior, responsive layouts and photographic-logo positioning where requested. Preserve content, navigation and audience permissions. Supply preview/acceptance material for artist review. Do not replace the global theme or publish without the specified artist approval.”
Missing artist inputs are explicit gates; do not commission/generate arbitrary assets or album themes during architecture production.

Activation interface: a named artist-approved feature/brief, clarified content/data/permission contracts and applicable policy/provider choices produce a subsequent independently scoped prompt. This record is not permission to implement later access levels, migrate the content store or collect analytics.
