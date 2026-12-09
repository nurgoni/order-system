"""
Hierarki exception domain.

Service melempar ini, BUKAN HTTPException. Penerjemahan ke respons HTTP terjadi
sekali, di exception handler (app/main.py). Akibatnya service yang sama bisa
dipanggil dari job scheduler atau CLI tanpa membawa konsep HTTP.
"""


class DomainError(Exception):
    """Akar semua error bisnis."""

    status_code = 400
    code = "domain_error"


class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class InsufficientStockError(ConflictError):
    code = "insufficient_stock"


class InvalidStateTransitionError(ConflictError):
    code = "invalid_state_transition"
