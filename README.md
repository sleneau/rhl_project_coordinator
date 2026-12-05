# Prompt Factory

Prompt Factory creates a Git-backed coordination workspace in which stateless
agents can ingest prompts, decompose work, implement tasks on different
machines, and independently review the result. It uses only the Python standard
library at runtime.

The coordination repository and product-code repository are intentionally
independent. The default product checkout is `WORKING_DIR/code`, but that
directory has its own `.git` and is ignored by the outer coordination repo. It
is not a submodule, subtree, or worktree.

## Guided setup

Have the coordination remote (and either an existing product-code remote or
checkout) available, then run:

```sh
./prompt-factory setup
```

The wizard asks for their URLs and local paths plus the application-description
Markdown file, previews the plan, and asks before setup, coordination commit and
push, and starting the continuous loop. It can clone product code or bind an
existing checkout. It does not create hosted repositories or change product
history. If setup is interrupted, inspect the printed paths and Git status
before rerunning; it never deletes a partial checkout.

## Initialize a workspace

```sh
./prompt-factory init /path/to/working-dir
```

The defaults are:

- prompt directory: `WORKING_DIR/prompt-dir`
- product checkout: `WORKING_DIR/code`
- coordination branch: `main`
- lease duration: six hours
- minimum reviewer capability: `high`

Initialization creates the complete directory schema, local dashboard, role
definitions, a self-contained copy of the runtime under `prompt-dir/tools`, and
the runner-side `agent-load-requirements.md` guide. The runner uses the guide to
load one role and only that role's required context; it should not pass the full
routing guide to every agent. Every `pf-*` executable invokes a narrow
deterministic operation; agents do not need Prompt Factory installed globally.

Before distributed work begins, commit the initialized coordination workspace,
add its remote, and push `main`.

## Register the independent code repository

The tracked registry contains only a credential-free repository locator. Local
paths and machine identities stay in ignored `.prompt-factory.local.json`.

```sh
prompt-dir/tools/pf-code register WORKING_DIR \
  --repository-id primary \
  --clone-url git@github.com:example/product.git \
  --default-branch main

prompt-dir/tools/pf-code bind WORKING_DIR \
  --repository-id primary /local/path/to/product
```

Commit `code-repositories.json` after registration. Never put credentials or
tokens in its locator.

## Architecture planning and prompt ingestion

Prompt Factory separates architecture planning from implementation planning.
A level-1 project (or substantial feature) prompt is assigned to the
Architecture Planning Agent. It records an architecture plan and creates
level-2 feature prompts. Each level-2 feature is then assigned to the
Decomposition Agent, which reads the architecture plan, groups tasks by module
(technical boundary) or epic (capability/deliverable) where useful, and
pre-generates the tasks. See `docs/terminology/` for the deliberately shallow
project → feature → optional grouping → task hierarchy. Module and epic
groupings are not separate schedulable records.

Ingest a file or deterministically scan a directory:

```sh
prompt-dir/tools/pf-ingest WORKING_DIR --file project.md --type level-1
prompt-dir/tools/pf-ingest WORKING_DIR --scan /incoming/prompts --type level-1
prompt-dir/tools/pf-ingest WORKING_DIR --scan /incoming/subfeatures \
  --type level-2 --parent-id LEVEL_1_ID
```

Managed prompts have exactly two header lines, so identity can be read with
`head -2`:

```text
prompt_id: UUID | version: 1 | type: level-1
ingested_at: 2026-10-12T12:00:00Z
```

Level-1 project prompts receive WBS numbers `1`, `2`, and so on. A level-2
feature prompt is a child such as `1.1`; WBS expresses hierarchy and display
order, not execution dependency. Dependencies are recorded separately for
tasks.

Exact re-ingestion is a no-op. Body changes without an explicit reprocessing
operation fail validation. For external scans, source-relative file names and
body hashes identify already-ingested prompts, so rescanning does not create
duplicates. Reprocessing resets the prompt to `unprocessed` and increments its
version:

```sh
prompt-dir/tools/pf-ingest WORKING_DIR --file MANAGED_PROMPT --reprocess
prompt-dir/tools/pf-ingest WORKING_DIR --scan /incoming/prompts \
  --type level-1 --reprocess
```

Prompt ledgers reference a content-addressed environment snapshot. Level-2
prompts can also be created by decomposition agents:

```sh
prompt-dir/tools/pf-add-prompt WORKING_DIR \
  --name authentication \
  --parent-id LEVEL_1_ID \
  --body "Decompose the authentication feature."
```

## Producer lifecycle

Selection priority is recovery work, reprocessing requests, level-1 prompts
(architecture planning), level-2 prompts (decomposition), and then eligible
tasks in WBS order. `select` does not mutate;
`claim` acquires work only after an atomic Git push updates coordination `main`
and creates the work branch.

```sh
prompt-dir/tools/pf-claim WORKING_DIR --agent-id PRODUCER_ID
prompt-dir/tools/pf-lease renew WORKING_DIR \
  --item-id ITEM_ID --lease-id LEASE_ID --agent-id PRODUCER_ID
```

Each lease has a random ID and monotonically increasing generation. At or after
`expires_at`, it is permanently fenced. A process that wakes after six hours
cannot renew, submit, fail, or otherwise publish its stale work—even if nobody
has reclaimed the item yet.

## Running agents

The optional serial runners are in `loops/`. Each operation starts a fresh
Codex CLI process with ephemeral session state; it claims at most one item at a
time, renews the lease while the model runs, and triggers selection every five
minutes. The loop runs continuously by default, including while no work is
eligible; use `--iterations N` to bound it. Live output and per-step timestamps
are saved in ignored, machine-local `WORKING_DIR/processing_records/*.txt`
files. Use `loops/kill_agents.sh WORKING_DIR` to stop gracefully after the
active operation. The preference map
routes decomposition to the configured Codex CLI model and architecture,
coding, refactoring, and review to local oMLX Mistral Small 24B. These defaults
do not silently fall back across providers. Explicit `--model` and repeatable
`--model-for ROLE=MODEL` arguments override those defaults.

```sh
loops/run_agents.py WORKING_DIR                         # role-based routing
loops/kill_agents.sh WORKING_DIR                       # graceful stop request
loops/run_agents.py WORKING_DIR --stage review --backend omlx
```

The oMLX server must be running at `http://127.0.0.1:8000/v1` by default;
`OMLX_BASE_URL` and `OMLX_API_KEY` configure other local endpoints. See
[`loops/README.md`](loops/README.md) for routing, lease, timeout, and recovery
details. The investigation role remains human-led and is not run unattended.

Coding agents commit and push product changes on a dedicated branch in the
independent code repository. Coordination artifacts are committed only on the
leased coordination branch:

```sh
prompt-factory commit-work WORKING_DIR \
  --item-id ITEM_ID --lease-id LEASE_ID --agent-id PRODUCER_ID \
  --message "Record task context" --file context-ledger/ITEM_ID.json
```

## Submission and immutable code evidence

Submission is an explicit boundary. It validates the coordination workspace,
requires a clean product checkout, verifies that the product branch is already
pushed, freezes evidence, releases the producer lease, and writes a
pending-review manifest on coordination `main`. Candidate coordination
artifacts and product code both remain isolated on their frozen branches.

```sh
prompt-dir/tools/pf-submit WORKING_DIR \
  --item-id ITEM_ID --lease-id LEASE_ID --agent-id PRODUCER_ID \
  --repository-id primary \
  --approval-policy agent-may-approve \
  --validation "unit and integration tests passed"
```

The review manifest references:

- logical repository ID and credential-free locator
- candidate branch and immutable candidate commit
- base commit and Git tree
- a deterministic SHA-256 digest over every tracked path, mode, object, and file content
- before/after SHA-256 evidence for changed files
- producer, lease generation, environment snapshot, and coordination candidate commit

The repositories cannot be pushed atomically together. Prompt Factory therefore
uses a recoverable two-phase protocol: first push the product candidate, then
publish its coordination review record. Retrying the second phase is
idempotent; an unreferenced code commit is harmless.

Direct `complete` is disabled. Work reaches `processed` only through review and
approval.

## Independent review and approval

The reviewer provisions the product checkout at the submitted revision:

```sh
prompt-dir/tools/pf-code prepare WORKING_DIR REVIEW_ID
```

This fetches and checks out the exact commit, verifies the remote branch still
advertises it, and compares the Git tree and full-tree SHA-256. A mismatch fails
with `PF_CODE_SNAPSHOT_MISMATCH`.

Then a different, sufficiently capable agent acquires a separate review lease:

```sh
prompt-dir/tools/pf-review claim WORKING_DIR \
  --review-id REVIEW_ID --agent-id REVIEWER_ID \
  --provider openai --model REVIEW_MODEL --capability-tier high
```

The review report records requirements, implemented and missing behavior,
errors, tests, risks, and hash-checked source references:

```sh
prompt-dir/tools/pf-review submit WORKING_DIR \
  --review-id REVIEW_ID --lease-id REVIEW_LEASE --agent-id REVIEWER_ID \
  --verdict approve \
  --summary "The candidate satisfies the original requirement." \
  --requirement "Sessions expire as specified" \
  --implemented "Added expiry validation" \
  --test "All session tests pass" \
  --reference src/session.py:42-68
```

Submitting a report changes the item from `processing` to `reviewed`. Under
`agent-may-approve`, an approving reviewer can make the final decision:

```sh
prompt-dir/tools/pf-approve WORKING_DIR \
  --review-id REVIEW_ID --actor-type agent --actor-id REVIEWER_ID \
  --summary "Approved after independent verification."
```

Approval first stages the frozen coordination candidate in a temporary worktree
and integrates the exact reviewed product commit into the registered product
default branch. It then publishes the resolved coordination state. Each phase
is retry-safe: if one remote push succeeds while the other operation is
interrupted, the next approval recognizes the already-integrated commit and
resumes without duplicating work. Integration conflicts move the review to the
mandatory ledger instead of ingesting candidate artifacts. If the product
default branch advanced after the candidate's base, Prompt Factory also requires
a rebased, retested revision; it never auto-approves a synthesized merge tree
that the reviewer did not inspect.

Under `human-required`, a human must approve. A reviewer verdict of `reject` or
`needs-human` always enters `reviews/mandatory` and can never be finalized by an
agent. A human may approve it or reject it. Rejection marks the source item
failed; recovery then goes through an investigation discussion instead of
creating a revision request directly:

```sh
prompt-dir/tools/pf-reject WORKING_DIR \
  --review-id REVIEW_ID --actor-id OPERATOR_ID \
  --resolution request-investigation \
  --summary "The report identified an omission; send it to investigation."
```

Mandatory records remain visible until the human decision is committed. The
investigation agent receives the failed item's task/prompt, original prompt
ancestors, prerequisite context, referenced decisions, failure history, review
reports, environment snapshots, and related events:

```sh
prompt-dir/tools/pf-investigate list WORKING_DIR
prompt-dir/tools/pf-investigate prepare WORKING_DIR --item-id ITEM_ID
```

Load the JSON packet and investigation role into the configured LLM/chat
runner. After the focused discussion, persist the human-approved outcome:

```sh
prompt-dir/tools/pf-investigate resolve WORKING_DIR \
  --item-id ITEM_ID --agent-id INVESTIGATOR_ID --human-id OPERATOR_ID \
  --resolution revise \
  --summary "The human confirmed the missing compatibility requirement." \
  --instructions "Update the decomposition to include the compatibility requirement."
```

`retry` returns source work to `unprocessed`; `revise` creates a linked
reprocessing request and keeps the source failed until the revised request is
reviewed and approved; `keep-failed` records the discussion and leaves it
visible for later action. Investigation cases and original failure records are
preserved in the coordination repo.

## Local review dashboard

Run the loopback-only interface from a current checkout of coordination `main`:

```sh
prompt-dir/tools/pf-serve WORKING_DIR --port 8765
```

The command prints a session-token URL. The tracked files are `ui/index.html`,
`ui/app.js`, and `ui/styles.css`; the server uses only the Python standard
library and binds to loopback. The GUI displays prompts, task status, mandatory
reviews, every report section (coverage, implementation, omissions, errors,
tests, risks), failures, investigation cases, and events. Code-reference
snippets are fetched from the exact frozen product commit. From a failed item,
the GUI can prepare/copy its investigation packet and record the outcome of the
human discussion. Human decisions, notes, policy changes, and investigation
resolutions go through deterministic APIs and are committed to the coordination
repo; the browser never edits repository files directly.

The Prompts view accepts a Markdown upload or pasted prompt, supports both
prompt levels, and can explicitly revise an existing prompt as a new version.
The Work Ledger view creates tasks and edits unprocessed task names, WBS labels,
requirements, and dependency lists; it does not permit direct status changes or
editing a task after it enters workflow processing. GUI writes require a clean
coordination worktree on the coordination branch, create scoped commits, and
push when a coordination remote is configured. If a push is rejected, the UI
reports the local commit so it can be synchronized before distributed workers
consume the change.

The Validation view checks source records and derived indexes without editing
them, and lists error locations with suggested corrections. “Repair generated
indexes” rebuilds only derived aggregates; it cannot infer corrections to
authoritative records. To refresh the dashboard files in an existing workspace
after upgrading Prompt Factory, run `prompt-dir/tools/pf-ui-update WORKING_DIR`,
then review and commit the `ui/` changes.

## Environment evidence

Prompt ingestion, producer claim, candidate submission, reviewer claim, review
submission, and final decisions reference content-addressed records under
`environment-snapshots/`. They capture the persistent machine ID, hostname,
operating system and release, architecture, Python/Prompt Factory/Git versions,
locale, timezone, container indicators, timestamp, phase, and coordination
commit. They deliberately exclude environment-variable values, usernames,
credentials, repository URLs, and absolute source paths. These records provide
forensic context; exact runtime reproduction still depends on the product
repository's lockfiles or container definitions, which are covered by the code
snapshot.

## Ledgers, statuses, and concurrency

Universal work statuses are:

```text
unprocessed -> processing -> reviewed -> processed
                       \-> failed
```

`todo.md` is authoritative for tasks; task headers mirror it. Each pre-generated
task occupies an independent marked block, allowing Git's union merge driver to
combine asynchronous edits to different tasks. Dependency, decision, graph,
environment, event, and review records are sharded into per-ID files. Generated
aggregate files are rebuilt deterministically with `pf-repair`.

Hard dependencies must be `processed`. Coordination and integration
dependencies may be `processing`, `reviewed`, or `processed`. Hard cycles are
invalid; parallel coordination/integration cycles receive a deterministic
bootstrap member.

Technology and design decisions use the requested shape and are grouped by
agent in their generated JSON lists:

```sh
prompt-dir/tools/pf-decision add WORKING_DIR \
  --kind technology --agent-id AGENT_ID \
  --rule "Use PostgreSQL for durable state" \
  --explanation "It provides the required transaction semantics."
```

Task context is assembled from the task and all prerequisite context-ledger
references:

```sh
prompt-dir/tools/pf-context WORKING_DIR --task-id TASK_ID
```

## Validation and tests

```sh
prompt-dir/tools/pf-validate WORKING_DIR
PYTHONPATH=src python3 -m unittest discover -v
```

Successful commands emit JSON. Expected failures emit a stable `PF_*` error
code, error type, message, suggested action, and nonzero exit status.
