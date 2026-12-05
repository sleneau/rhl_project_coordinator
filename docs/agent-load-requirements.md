# Agent Load Requirements

This is a runner-side routing guide. The runner reads the selected profile and
loads only the listed inputs; do not pass this entire file to an agent unless it
is being asked to design or audit context routing.

## Shared minimum for every role

- The small root `instructions.md` contract.
- The selected role file from `role_path`.
- The selected target from `path` (or the target identified by a review or
  investigation packet).
- Claim/lease metadata returned by the deterministic tool. This is execution
  metadata, not a reason to load other records.
- Only records explicitly referenced by the target or the role profile below.

Do not load the full `todo.md`, all prompts/tasks, all decision or graph records,
the full terminology directory, or the full codebase as routine context. Use
deterministic selection and context tools for status/dependency facts. Expand
context only when a referenced input or a correctness issue requires it.

## Role profiles

### architecture

- The claimed level-1 prompt and its prompt-ledger record.
- For a revision only: its linked prior prompt, architecture plan, failure/review
  summary, and referenced decisions.
- Existing-system/code context only when the prompt requires compatibility or
  integration analysis: repository identity and targeted manifests/interfaces,
  not a broad source checkout.
- Do not load child feature prompts; the architecture agent is creating them.

### decomposition

- The claimed level-2 feature prompt and its prompt-ledger record.
- The parent level-1 prompt and `architecture-plans/<parent-prompt-id>.md`.
- Only decision, graph, or prior-task records explicitly referenced by the
  feature or architecture plan, plus exact prerequisite outputs if needed.
- Existing task/WBS entries only for the same feature when continuing or
  revising its decomposition; do not load unrelated tasks.

### coding

- The claimed task file; use claim/context-tool state rather than loading the
  whole `todo.md` (retrieve only that task's block if a discrepancy needs
  investigation).
- Hard-prerequisite completion summaries and the task's context-ledger record.
- Only technology/design decision IDs and graph-record IDs referenced by that
  context ledger; only code files, interfaces, and configs implicated by those
  references and the task objective.
- Do not load sibling task bodies or the entire graph/codebase by default.

### review

- The pending review manifest, review policy, original requirement/prompt chain,
  submitted task, and the task's referenced context/decision evidence.
- The exact frozen code snapshot/commit, changed-file diff, and targeted tests or
  validation evidence. Verify the frozen revision; do not substitute a newer
  branch or working tree.
- Related prior review/failure evidence only when linked from the manifest.

### investigation

- The prepared investigation packet for exactly one failed item. It already
  contains the applicable role, requirements, context references, decisions,
  failures, review evidence, events, and environment snapshots.
- Open additional source only to verify a specific claim in that packet, using
  the referenced code commit. Do not load unrelated failed items.

### refactor

- The claimed reprocessing request or recovery marker, its source item, and the
  linked failure/review instructions.
- Only the affected task/prompt ancestry and context, decisions, graph records,
  and product files explicitly implicated by that request.
- Preserve historical records; do not load unrelated work or perform cleanup.

## Roles not currently routed

There are no separate test-agent or documentation-agent profiles in the current
workflow. Coding tasks own relevant implementation checks, and independent
review is a separate approval stage. Add profiles only if those become distinct
first-class task types.
