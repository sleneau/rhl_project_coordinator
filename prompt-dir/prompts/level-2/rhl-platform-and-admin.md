prompt_id: 4ed7dc45-2c0a-4cb3-a68d-4eb7e47fc951 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:12.598042Z
# Platform, private document storage and administrator access

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root sections 1-3 and 12; decisions file-platform, domain-boundaries, access-boundaries.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own the shared Flask application boundary, Lambda deployment assumptions, public/private S3 configuration, private JSON repository and administrator session/access boundary. Product code belongs in the independent code repository; this prompt specifies a feature, not coding tasks.

Requirements:
- Load global options plus the relevant domain/page document for public rendering. Supply authenticated /admin navigation and a reusable shadow-page editing contract, including /admin/options. All admin reads, writes and upload grants require server-side admin authorization; member login is later.
- Keep JSON in private server storage, not database tables. Validate expected fields/types and references, omit absent nullable properties, preserve ordered arrays and arbitrary supported extension fields. Preserve unknown existing content during edits.
- Provide version/revision-aware conditional writes so simultaneous Lambda requests cannot overwrite each other silently. A stale editor receives a recoverable conflict. Cross-document changes have a recoverable consistency boundary, and failed validation or writes cannot make partial content public.
- Domain owners retain their source documents. Expose revisioned, audience-filtered reads and content/publication-change notifications for search and dependent projections. Specify invalidation and recovery behavior without designing an implementation sequence.
- Configure storage locations, site URL, identity/session integration, mail integration and signing secrets outside public content. Use secure sessions, logout, CSRF protection, input validation, least-privilege storage permissions and redacted operational logging. Identity/bootstrap/recovery provider choice remains open; never invent production credentials.
- Shared ID generation checks uniqueness within each required domain; do not impose UUID or short-ID policy on the conflicted catalog before Q1 is answered. System metadata includes created/updated timestamps and softwareVersion from noneditable options.software_version where the source requests it.
- Supply backup/version recovery and observable failures for document persistence, asset publication and dependent refreshes. Missing/malformed private data must produce a controlled response without leaking it.

Interfaces: domain repositories supply validated revisions; public routes receive permitted projections; admin editors use authorized mutation and conflict results. Domain features own their forms and content. Media owns uploads, shell owns site-option values, and messaging owns mail use cases.

Unresolved gates: choose administrator identity/session bootstrap and deployment integration before enabling production admin access. Define cross-document consistency and recovery semantics before catalog/kit writes depend on them. Do not substitute a database to solve these questions.
