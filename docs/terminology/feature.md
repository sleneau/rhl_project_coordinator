# Feature

A feature is a coherent, independently understandable capability or slice of
the requested system. In Prompt Factory it is represented by a level-2 prompt
whose parent is the level-1 prompt. A feature prompt states its purpose,
requirements, boundaries, and relevant architecture constraints; it is the
input to one decomposition pass. A feature need not be independently
deployable, and feature ordering does not itself create task dependencies.
