from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None


class ErrorResponse(BaseModel):
    """Bentuk tunggal semua error domain: {"error": {"code", "message", "request_id"}}."""

    error: ErrorBody
    # TODO(phase-07): hapus. Hanya ada karena frontend baseline membaca
    # `error.response.data.detail` (frontend/src/services/api.ts).
    detail: str


# PaginatedResponse dari dokumen sengaja belum dibuat: belum ada endpoint yang
# mem-paginasi, jadi belum ada masalah yang dipecahkannya.
