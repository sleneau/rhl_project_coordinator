# Prompt Factory Agent Instructions

This repository coordinates prompt decomposition and task processing. Product code
lives in the independent repository returned by `prompt-factory code-dir`.

1. Run `prompt-factory claim <working-dir> --agent-id <uuid>` before doing work.
2. The runner uses `agent-load-requirements.md` to assemble only the selected
   role's context. Load the returned role and target; follow only explicitly
   referenced context IDs and paths. Do not load all project instructions,
   ledgers, decisions, or source files by default.
3. Preserve the returned `lease_id`, `generation`, and `work_branch`.
4. Renew the lease before `expires_at` with `prompt-factory renew`.
5. Use `prompt-factory commit-work` for coordination-repository changes.
6. Push product code on its independent repository branch.
7. Finish production with `prompt-factory submit`. A different agent must then
   claim and submit a review before an approval can mark the item processed.
   Report production failures with `prompt-factory fail`.

Never publish work after a lease expires. Expired leases cannot be renewed,
submitted, or failed, even when no replacement agent has claimed the item.
