# Prompt Factory: architecture and workflow specification

## Purpose

Prompt Factory is a deterministic coordination framework for turning raw feature
prompts into independently actionable tasks. Agents may run asynchronously on
different machines or containers while a single coordination Git repository
preserves task identity, workflow state, dependencies, context, review evidence,
and recovery history. Product code lives in a separate Git repository and is
never tracked, nested, or linked by the coordination repository.

The deterministic Prompt Factory CLI does not itself invoke Codex, Claude, or a
local LLM. Optional serial runners in `loops/` connect the workflow to Codex or
to a local oMLX-served model through Codex CLI. They use the deterministic
selection, claim, lease, context, submission, and review tools; the coordination
protocol remains authoritative for state changes.

Agent context is intentionally minimal. Each workspace has a short shared
`instructions.md` contract and `agent-load-requirements.md`, a runner-side map
of the minimum inputs for each role. The runner uses the map to assemble context
but does not pass the entire map to the model. A run receives its selected role,
target, lease metadata, and only explicitly referenced context. Deterministic
tools—not agent instructions—remain authoritative for selection, status, and
dependency eligibility.

## Directory and repository boundaries

Initialization accepts:

- `working-dir`: the coordination Git repository; create it if needed.
- `prompt-dir`: a directory inside `working-dir` containing prompt inputs,
  ledgers, role definitions, and deterministic tools. It is never a prompt file.
  The default is `working-dir/prompt-dir`.
- `code-dir`: a checkout of the independent product-code repository. The
  default is `working-dir/code`, but it may be elsewhere. When nested beneath
  `working-dir`, it is ignored by that repository. It is not a submodule,
  subtree, or worktree. The two repositories have independent history/remotes.

The default `code-dir` is initialized as a separate Git repository. Existing
product repositories may be bound locally and registered under a credential-
free logical locator. Machine-specific absolute paths and machine IDs live in
the ignored `.prompt-factory.local.json`; the tracked registry contains only
logical IDs, safe locators, default branches, and suggested checkout paths.
Reviewers check out the exact submitted code commit in the designated local
checkout. Product code remains absent from the coordination repository.

The coordination repository contains the authoritative task ledger, prompt
ledger, task files, dependency records, context ledgers, decision and graph
records, environment/code snapshots, agent-run metadata, workflow events,
review manifests/reports, investigation cases, and the local UI assets.

## Architecture planning and decomposition

Prompt Factory separates system architecture from detailed work decomposition.
The intended hierarchy is project (or substantial feature request) → features
→ optional module or epic groupings → executable tasks. The definitions and
constraints for these terms are in `docs/terminology/`. Module and epic are
different grouping choices, not synonyms; neither is a first-class schedulable
record in the current schema.

Only two prompt types exist: `level-1` and `level-2`. A level-1 prompt is the
user's project or substantial feature request. It is first assigned to the
Architecture Planning Agent, which records an architecture plan at
`architecture-plans/<root-prompt-id>.md` and creates level-2 feature prompts.
The architecture pass defines system boundaries, major components,
responsibilities, interfaces, cross-cutting constraints, and architecture-level
technology/design decisions. It does not produce file-level implementation
steps.

A level-2 prompt is a feature under the level-1 parent. It is assigned to the
Decomposition Agent, which reads the parent architecture plan, optionally groups
work by modules (technical boundaries) or epics (capability/deliverable), then
creates independently actionable tasks. The decomposer handles implementation
planning details; it does not revise the system architecture silently. WBS
labels such as `1`, `1.1`, `1.1.1`, and `1.1.1.1` express hierarchy and
deterministic display order, never task dependencies.

Managed prompt files start with exactly two lines:

```text
prompt_id: UUID | version: 1 | type: level-1
ingested_at: RFC3339_TIMESTAMP
```

The prompt ledger stores the prompt ID, file path, level, WBS, parent ID,
version, body digest, status, ingestion environment snapshot ID, and source key
when imported from an external file. The source key and body digest make
repeated file and directory ingestion idempotent. Changing prompt content
requires explicit reprocessing; that increments the version and returns it to
`unprocessed`. Level-2 ingestion requires a valid level-1 parent or explicit WBS.

The architecture pass creates level-2 feature prompts from a level-1 prompt.
The decomposition pass creates each task with a stable ID, WBS, human-readable
header, task body, context-ledger record, and dependency record before coding
agents can claim it. Tasks must have a bounded objective and scope, explicit
non-goals, relevant inputs, concrete outputs, and independently verifiable
acceptance criteria. The task set should cover its feature without unnecessary
overlap. Agents do not author competing ad hoc task lists in place of those
records.

## Statuses and authoritative records

Universal work states are `unprocessed`, `processing`, `failed`, and
`processed`. `processed` means completed. Review records also expose `reviewed`
between active processing and final approval:

```text
unprocessed -> processing -> reviewed -> processed
                         \-> failed
```

`todo.md` is authoritative for task identity, WBS, file, name, and status. The
task file's short header mirrors that state and is validated against the ledger.
Each task occupies an independent marked block in `todo.md`; Git's union merge
driver combines non-overlapping updates, and deterministic canonicalization
rebuilds ordering. Task and task-context records are created before work is
distributed, so concurrent agents update separate records wherever possible.

Dependencies are sharded per task and rendered to `prerequisites.json`.
Hard dependencies must be `processed` before selection. Coordination and
integration dependencies may be `processing`, `reviewed`, or `processed`.
Hard-dependency cycles are rejected; a parallel coordination/integration cycle
uses a deterministic bootstrap member.

## Claims, branches, and leases

Selection priority is recovery markers, active reprocessing requests, level-1
prompts (architecture planning), level-2 prompts (decomposition), then eligible
tasks in WBS order. Failed work is not selected for production; it is surfaced
to the investigation workflow. `select` is read-only. `claim` atomically
publishes a lease and work branch by updating
coordination `main` and creating the branch in the same Git push.

Each lease stores a random lease ID, monotonically increasing generation,
agent/runtime metadata, environment snapshot ID, branch, base commit, and
timestamps. Lock-file presence represents the active claim; the file stores the
lease facts. The default lease duration is six hours. At `expires_at` the lease
is permanently fenced: even if no replacement worker has claimed the item, the
old process may not renew, submit, fail, or publish its result. Reclaim creates
a new generation and archives the previous lock. Renewal and claim operations
use compare-and-push retries against coordination `main`.

## Agent runner loops

The scripts in `loops/` run one operation at a time and trigger a new selection
immediately, then on a monotonic five-minute cadence. The default is continuous
operation, including while no eligible work exists; `--iterations` optionally
bounds the number of operations. If an agent is still active at a cadence tick,
the trigger is logged and skipped instead of launching an overlapping operation
from that runner. Multiple machines may run independently; Git-backed item
leases prevent duplicate claims while allowing distinct eligible tasks to run
on separate machines. Each operation launches a new ephemeral Codex CLI process,
so model conversation state does not carry across tasks. `run_codex.sh` pins the
Codex provider; `run_omlx.sh` pins a local oMLX endpoint; `run_agents.py` follows
the ordered per-role preferences in `loops/agent_preferences.json`. The current
policy sends decomposition to the configured Codex CLI model and architecture,
coding, refactoring, and review to local oMLX Mistral Small 24B. These
provider-specific defaults do not silently fall back across providers. A
global `--model` or repeatable `--model-for ROLE=MODEL` argument overrides that
policy. There is not yet a direct Claude Code CLI backend; Codex CLI is the
process runner for both Codex and oMLX.

Runner and agent output is streamed to the terminal and mirrored into a
timestamped `working-dir/processing_records/*.txt` file. Each claimed step
records its start/end timestamps, outcome, elapsed time, and a short summary.
The processing-record directory and `STOP_AGENT_LOOP` marker are ignored by
Git. `loops/kill_agents.sh WORKING_DIR` creates that marker for a graceful stop
after the current operation. An agent CLI error, recognized token/context
limit, lease-renewal failure, or hard runtime limit halts the runner; an empty
queue and claim races do not.

The runner passes only the shared instructions, selected role, target, lease
record, and extracted shared-plus-role load profile. It renews the active lease
while the model runs, terminates the child if renewal fails, and enforces a hard
per-operation timeout below the lease duration. It returns to the coordination
branch before claiming another item. Review is a separate selectable stage and
continues to obey the configured approval policy. Investigation remains a
human-led discussion and is deliberately not unattended.

Agents commit coordination artifacts on the assigned coordination work branch.
Product changes are committed and pushed on a separate product-code branch.
Agents must never commit product files to the coordination repository or
coordination records to the product repository.

## Submission, review, and integration

Submission is a distinct workflow stage. It validates coordination invariants,
requires a clean code checkout and a pushed product branch, freezes both
candidate commits, releases the producer lease, and publishes a pending-review
manifest to coordination `main`. Candidate coordination artifacts and product
code remain isolated until approval.

Code evidence records a credential-free repository locator, candidate branch
and commit, base commit, Git tree, deterministic full-tree SHA-256 over tracked
paths/modes/objects/content, changed-file hashes, file count, and environment
snapshot reference. The repositories cannot be pushed atomically together;
submission publishes product evidence first, then the coordination manifest.
Retrying after a partial publish is safe.

A different agent, at or above the configured capability tier (default `high`),
reviews the exact frozen candidate. Review claims have independent leases.
Reviewers inspect the original requirement at its frozen coordination commit,
the code snapshot, tests, missing behavior, errors, and risks. A report records
requirement coverage, implemented and missing features, errors, tests, risks,
and hash-checked `code://` path-and-line references. Review changes the item to
`reviewed`.

With `agent-may-approve`, only the assigned reviewer may finalize its own
approving verdict. Under `human-required`, a human finalizes. Rejection,
uncertainty, or integration conflict creates a mandatory review visible in the
coordination repository until resolved by a human. Approval integrates the
reviewed product commit into its registered default branch and merges the exact
coordination candidate. If the product default branch has advanced beyond the
candidate base, the work must be rebased, retested, and reviewed again; an
unreviewed synthesized merge is never approved. Rejection merges neither
candidate. Direct completion is disabled.

## Investigation and recovery

Production failures, review rejections, and failed revisions remain visible in
failure history; investigators never delete those records. `pf-investigate list`
finds failed tasks/prompts. `pf-investigate prepare --item-id ID` returns a
focused packet containing the investigation role, failed task/prompt content,
prompt ancestors, prerequisite context, referenced decisions and graph records,
failure records, related review reports, relevant environment snapshots, and
item events.

The investigation agent discusses that failed item with a human. It explains
failure evidence, asks focused questions, and proposes an outcome. It does not
change product code or silently alter task state. After the human confirms,
`pf-investigate resolve` records the investigation agent and human IDs, summary,
decision, and (for revision) instructions as a durable case on coordination
`main`. Outcomes are:

- `retry`: preserve requirements and history, then return the failed item to
  `unprocessed` for a new producer lease.
- `revise`: create a reprocessing request linked to the failed task/prompt and
  leave the original item failed while a refactor agent handles the request.
  Once that revised request is reviewed and approved, the source item returns to
  `unprocessed`.
- `keep-failed`: record the discussion while leaving the failure visible and
  unresolved for later human action.

Review rejection routes the source item into this same investigation workflow;
it does not directly create a revision request that bypasses the discussion.
Reprocessing requests rejected in review are marked failed and do not loop back
into the automatic selection queue. An unresolved failed item is visible in the
GUI and can be investigated again.

The investigation packet is deterministic and can be loaded by an external
model runner. The local GUI can prepare/copy the packet and record the
human-approved resolution. Prompt Factory does not persist a verbatim human/LLM
chat transcript; it persists the investigation summary and decision. (If a
future runner integration is added, its provider and transcript-retention
policy must be decided separately.)

## Context, decisions, and graph records

Each task context ledger stores summaries, agent/timestamp/commit metadata, and
IDs referencing technology decisions, design decisions, and graph records.
`context` loads those referenced records plus prerequisite context. Technology
and design decisions are independent append-only JSON records with
`decision_id`, `agent_id`, `rule`, and `explanation`; generated aggregate JSON
files are rebuilt by `repair`. Graph records are likewise sharded by ID and
rendered to `graph-database.json`. Agents should update records relevant to
their code changes and link needed context from dependent tasks.

Environment snapshots are content-addressed and contain referenced IDs from
prompt ingestion, claims, submissions, reviews, decisions, and investigations.
They record machine ID, hostname, operating system, architecture, Python,
Prompt Factory and Git versions, locale, timezone, container indicators,
timestamp, phase, and coordination commit. Secret environment-variable values,
credentials, usernames, and absolute source paths are excluded. These snapshots
provide forensic context, not a complete reproducible environment; actual
reconstruction also depends on product lockfiles or container definitions.

## GUI and deterministic tools

The local HTML UI lives under `working-dir/ui` and is served on loopback only.
It displays prompt/task statuses, pending and mandatory reviews, complete
review-report sections, failures, investigation packets/cases, workflow events,
and code snippets fetched from the frozen code commit. The Prompts view ingests
Markdown uploads or pasted text and explicitly reprocesses an existing prompt as
a new version. The Work Ledger view creates tasks and edits name, WBS, task
requirements, and prerequisite lists; it cannot directly set workflow status,
change task identity/file paths, or edit tasks outside `unprocessed`. All GUI
mutations require a clean coordination worktree on the coordination branch,
write an audit event, create a scoped coordination commit, and push it when a
remote is configured. A failed push is reported with its local commit ID so the
operator can synchronize it before other machines consume the change.

The Validation view is read-only and reports actionable diagnostics with
locations and suggested corrections, including stale generated aggregates.
Repair rebuilds only generated indexes; it never guesses how to correct source
records. Human review decisions, ledger edits, policy changes, prompt
ingestion/reprocessing, and investigation resolutions use deterministic server
APIs; the browser never writes Git files directly. A session token protects API
routes. Existing workspaces can refresh the generated dashboard with
`pf-ui-update WORKING_DIR`; review and commit the resulting `ui/` changes.

Initialization copies the Prompt Factory runtime and dedicated executable
wrappers under `prompt-dir/tools`. Tools cover ingestion, selection/claim,
leases, context assembly, task/dependency creation, code repository
registration/binding/preparation/verification, submission, review, approval,
failure, investigation, validation, event inspection, repair, and serving the
GUI. The interactive `prompt-factory setup` wizard gathers paths, repository
locators, and a level-1 prompt, previews its actions, then initializes,
registers/binds code, and ingests the prompt. Commit/push and loop launch each
require explicit confirmation; the wizard does not create hosted remotes or
rewrite product-code history. Successful commands emit JSON; expected errors
use stable `PF_*` codes.

The separate model-triggering/orchestration program is outside this repository.
It is responsible for invoking a selected provider and loading the returned
role/context. Deterministic tools remain ordinary local files in the initialized
workspace so each worker can use the same implementation.
