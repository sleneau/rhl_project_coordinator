"""Domain errors with stable CLI exit codes."""


class PromptFactoryError(Exception):
    """Base class for expected operational failures."""

    exit_code = 1
    error_code = "PF_ERROR"


class ValidationError(PromptFactoryError):
    exit_code = 2
    error_code = "PF_VALIDATION"


class NoWorkError(PromptFactoryError):
    exit_code = 3
    error_code = "PF_NO_WORK"


class ClaimConflictError(PromptFactoryError):
    exit_code = 4
    error_code = "PF_CLAIM_CONFLICT"


class LeaseExpiredError(PromptFactoryError):
    exit_code = 5
    error_code = "PF_LEASE_EXPIRED"


class LeaseMismatchError(PromptFactoryError):
    exit_code = 6
    error_code = "PF_LEASE_MISMATCH"


class GitOperationError(PromptFactoryError):
    exit_code = 7
    error_code = "PF_GIT_OPERATION"


class MergeConflictError(PromptFactoryError):
    exit_code = 8
    error_code = "PF_MERGE_CONFLICT"


class DirtyWorktreeError(PromptFactoryError):
    exit_code = 9
    error_code = "PF_DIRTY_WORKTREE"


class CodeSnapshotMismatchError(PromptFactoryError):
    exit_code = 10
    error_code = "PF_CODE_SNAPSHOT_MISMATCH"


class ReviewPolicyError(PromptFactoryError):
    exit_code = 11
    error_code = "PF_REVIEW_POLICY"


