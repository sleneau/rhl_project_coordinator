# Architecture plan

An architecture plan is the durable result of the architecture planning pass
for a level-1 prompt. It describes system boundaries, major components and
responsibilities, important interfaces and data flows, cross-cutting
constraints, technology/design decisions (or references to their records),
risks, assumptions, and unresolved questions. It also maps the project scope
to the level-2 feature prompts created from it.

The architecture plan guides feature decomposition but does not prescribe
file-level implementation steps. Decomposition agents may make bounded
implementation decisions for their feature and must record relevant decisions
using Prompt Factory's decision records. The plan is stored at
`architecture-plans/<root-prompt-id>.md` and referenced by the child feature's
parent prompt ID.
