class LedgerError(Exception):
    """Base for all expected application errors (CLI maps these to exit code 1)."""


class ValidationError(LedgerError):
    """A field value or cross-field invariant is invalid."""


class NotFoundError(LedgerError):
    """A referenced record does not exist."""


class InvalidTransitionError(LedgerError):
    """A lifecycle change is not allowed from the current state."""
