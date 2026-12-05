# Decomposition hierarchy

Prompt Factory uses a deliberately shallow, flexible hierarchy:

```text
Project (or substantial feature request)
└── Feature(s)
    └── Module or epic grouping(s), when useful
        └── Executable task(s)
```

The architecture planning pass owns the system-level architecture and turns a
level-1 prompt into an architecture plan plus level-2 feature prompts. The
decomposition pass owns the detailed work plan for one feature: it may group
work by technical modules, capability epics, or both when there is a clear
reason, and then creates the tasks. A grouping level may be omitted when it
would add ceremony rather than clarify ownership or scope.

This is a conceptual hierarchy, not a requirement to create a separate prompt,
ledger entry, status, or agent run for every node. In the current schema, root
and feature prompts and executable tasks are first-class work records. Module
and epic groupings are recorded through task WBS ancestry and task descriptions
(including the grouping name); they are not independently schedulable. WBS
expresses hierarchy and display order, never execution dependency. Dependencies
are recorded separately.

Each decomposition should cover its parent scope without material gaps or
unnecessary overlap. Tasks must be independently claimable and have a bounded
objective, explicit scope/non-goals, relevant inputs, concrete outputs, and
verifiable acceptance criteria. Only prerequisites that genuinely must finish
first belong in the hard-dependency list; other relationships are context.
