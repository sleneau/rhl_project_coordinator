# Prompt Processing Instructions

Use `prompt-factory select` or `prompt-factory claim` to obtain exactly one item.
The command returns the target path and the role definition to load. Root level-1
prompts go to the Architecture Planning Agent; level-2 feature prompts go to the
Decomposition Agent. Reprocessing has priority over new planning. Failed work is
returned only when `--return-only-failed` is requested.
