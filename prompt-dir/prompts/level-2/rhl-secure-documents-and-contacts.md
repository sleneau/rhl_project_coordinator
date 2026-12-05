prompt_id: 5c313b49-bf3e-4047-93e3-960f73d64743 | version: 1 | type: level-2
ingested_at: 2026-12-05T22:07:13.463967Z
# Admin-only contracts, riders and private contacts

Source: root prompt `95d039a9-fe87-47b4-a23d-9fc0429e10ba`, version 1, `prompt-dir/prompts/level-1/rhl_project_design_v0.1.md`.
Parent prompt ID: `95d039a9-fe87-47b4-a23d-9fc0429e10ba`.
Architecture: `architecture-plans/95d039a9-fe87-47b4-a23d-9fc0429e10ba.md` (including Q1-Q9 and decisions).
Release scope: v0.0.1.
Relevant source/contracts: Root section 2; access-boundaries decision; Q6.

Shared constraints: private JSON source documents, provisional Flask/Lambda with public/private S3, admin-only mutations, audience-filtered reads, conflict-safe persistence and no database migration without explicit authorization. Read only the source sections and architecture references needed for this feature. Decision suffixes above refer to the full `rhl-architecture-*` IDs in the plan.

Own the secure document/contact records and authenticated /admin/contract and /admin/legal surfaces. These paths overlap in the source; define one coherent ownership/alias contract before implementation.

Requirements:
- Contracts metadata holds references to private files in contracts.json; uploads are managed in the legal interface, viewing requests in the contract interface. The source also says contract.json for rider records: resolve the singular/plural naming while preserving linked records.
- Contracts may have separately stored sensitive hospitality riders, with type:rider and textarea editing in /admin/contract. They are only accessible for authorized admin editing; they are never rendered in public or advance press kits.
- An authorized admin can request a document viewing link emailed to that admin's trusted address. It grants browser viewing with a five-minute TTL; enforce scope/expiry and do not let an arbitrary form recipient receive another admin's private document. Use private media signing and the mail-delivery interface.
- contacts.json is a private list of objects with name, phone, email and sufficient structured fields for vCard download. Generate collision-checked 6-8 hexadecimal contact reference IDs. Resolve the source's contacts.json/contact.json naming before storage contracts are fixed.
- Provide authenticated editing and authorized vCard download; private-kit consumers receive only selected names/phone numbers, never full contact objects, private email addresses or vCards by implication.
- Document uploads, views, edits and deletion require admin authorization and auditable but redacted failure/access records. References and private storage objects must remain consistent on mutation.

Interfaces: private document references and viewing grants, rider links/edits, full admin contacts and limited press contact projection. Messaging supplies delivery; media supplies private upload/storage. Public technical rider handling is a separate explicit classification question, not permission to expose these records.
