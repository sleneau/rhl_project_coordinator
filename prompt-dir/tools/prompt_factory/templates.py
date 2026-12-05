"""Files installed into each coordination workspace."""

from __future__ import annotations


INSTRUCTIONS = """# Prompt Factory Agent Instructions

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
"""


AGENT_LOAD_REQUIREMENTS = """# Agent Load Requirements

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
"""


PROMPT_INSTRUCTIONS = """# Prompt Processing Instructions

Use `prompt-factory select` or `prompt-factory claim` to obtain exactly one item.
The command returns the target path and the role definition to load. Root level-1
prompts go to the Architecture Planning Agent; level-2 feature prompts go to the
Decomposition Agent. Reprocessing has priority over new planning. Failed work is
returned only when `--return-only-failed` is requested.
"""


ROLE_FILES = {
    "architecture.md": """# Architecture Planning Agent

Turn one claimed level-1 project or feature prompt into a concise architecture
plan and a set of level-2 feature prompts. Focus on the system's purpose,
constraints, major boundaries, responsibilities, interfaces, important data
flows, security/reliability needs, and architecture-level technology or design
decisions. Record technology and design decisions through the deterministic
decision tools; make assumptions and unresolved questions visible instead of
silently deciding product policy.

Save the plan as `architecture-plans/<root-prompt-id>.md`. Give it the source
prompt ID/version, a short system overview, architecture and cross-cutting
constraints, important decisions/references, risks/open questions, and a
feature map. Create a level-2 prompt for each independently understandable
feature using `pf-add-prompt`; each child must retain the parent link and explain
its scope, requirements, and relevant architecture constraints. Keep the
features collectively sufficient to cover the requested system without
unnecessary overlap.

Do not design implementation task sequences, invent detailed algorithms or
file-level changes, write product code, or create coding tasks. Those are the
Decomposition Agent's responsibility. Preserve the original prompt as the
source of product intent. Renew the lease before it expires.
""",
    "coding.md": """# Coding Agent

Implement exactly one claimed task in the independent code repository. Treat the
task's objective, scope, non-goals, and acceptance criteria as authoritative.
Read its hard prerequisites and the context, decision, and graph records it
references; inspect only additional code needed to implement it safely. Keep the
change atomic, idempotent, and narrowly scoped. Do not bundle unrelated cleanup
or silently expand requirements. Run relevant existing checks and record their
results; report blockers or unmet criteria instead of claiming completion.

Use Prompt Factory tools for coordination records and commit product code only
in the independent code repository. Never let an expired lease publish or
submit work. Renew the lease before it expires.
""",
    "decomposition.md": """# Decomposition Agent

Decompose exactly one claimed level-2 feature prompt into manageable
implementation groupings and independently actionable tasks. First read its
prompt-ledger record to identify its `parent_prompt_id`, then read the parent
architecture plan at `architecture-plans/<parent-prompt-id>.md`, the feature
prompt, and the context/decision records they reference.

Use modules when grouping work by a technical boundary or subsystem; use epics
when grouping work by a coherent capability or deliverable. These are planning
groupings, not additional scheduler states. Use the WBS hierarchy and task
descriptions to make each grouping and parent-child relationship understandable;
include the grouping name in task descriptions because groupings do not have
their own ledger records. Do not force both grouping styles or add layers
without making the work clearer.

Use `prompt-factory add-task` to pre-generate each stable task record, task file,
context ledger, and dependency record. Tasks must have one clear objective,
bounded scope and non-goals, necessary inputs, concrete outputs, and independently
verifiable acceptance criteria. The task set must cover the feature without
unnecessary overlap. Put only prerequisites that must finish first in hard
dependencies; keep useful but non-blocking context in references. Record new
implementation-level decisions using the decision tools. Do not write product
code. Renew the lease before it expires.
""",
    "investigation.md": """# Investigation Agent

Start with `pf-investigate list` and prepare exactly one failed item with
`pf-investigate prepare`. Read the supplied task or prompt, original prompt
ancestors, prerequisite context, decisions, graph records, failure history,
review reports, events, and environment snapshots. Keep the conversation focused
on the failed item. Explain the evidence plainly, ask the human targeted
questions, and agree on retry, revise, or keep-failed. Do not edit product code
or change the task yourself. After the human confirms the outcome, record a
concise discussion summary with `pf-investigate resolve`; `revise` also requires
actionable instructions. Never delete failure history.
""",
    "refactor.md": """# Refactor Agent

Apply the claimed reprocessing instructions. Preserve prior branches and records.
You may revise decomposed prompts, tasks, dependency records, and coordination
metadata as directed, but may not delete historical branches. Renew the lease
before it expires.
""",
    "review.md": """# Independent Review Agent

Review a frozen candidate against its original requirements. You must not be the
producer. Before claiming, use `pf-code prepare` so the independent product
repository is checked out at the exact submitted commit and tree. Inspect tests,
errors, omissions, risks, and requirement coverage. Read coordination artifacts
from the manifest's frozen `coordination_candidate_commit`; they are deliberately
not merged into coordination `main` before approval. Submit a human-readable
report with stable `code://` file-and-line references. Do not edit candidate
code or move either candidate branch. An approving report may be finalized by this agent only when policy is
`agent-may-approve`; rejection or uncertainty always requires a human decision.
""",
}


TOOL_WRAPPER = """#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prompt_factory.cli import main

if __name__ == "__main__":
    main()
"""


DEDICATED_TOOLS = {
    "pf-id": "id",
    "pf-environment": "environment",
    "pf-ingest": "ingest",
    "pf-add-prompt": "add-prompt",
    "pf-select": "select",
    "pf-claim": "claim",
    "pf-lease": "lease",
    "pf-context": "context",
    "pf-submit": "submit",
    "pf-review": "review",
    "pf-approve": "approve",
    "pf-reject": "reject",
    "pf-validate": "validate",
    "pf-events": "events",
    "pf-repair": "repair",
    "pf-serve": "serve",
    "pf-ui-update": "ui-update",
    "pf-code": "code",
    "pf-decision": "decision",
    "pf-investigate": "investigate",
    "pf-add-task": "add-task",
    "pf-dependencies": "set-dependencies",
    "pf-commit-work": "commit-work",
    "pf-fail": "fail",
    "pf-configure": "configure",
}


def dedicated_tool_wrapper(command: str) -> str:
    return f'''#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prompt_factory.cli import main

if __name__ == "__main__":
    main([{command!r}, *sys.argv[1:]])
'''

