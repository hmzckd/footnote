from collections.abc import Mapping
from http import HTTPStatus
from typing import Any


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        headers: Mapping[str, str] | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = dict(headers or {})
        self.extra = dict(extra or {})

    def body(self) -> dict[str, Any]:
        return {
            "type": "about:blank",
            "title": HTTPStatus(self.status).phrase,
            "status": self.status,
            "detail": self.detail,
            "code": self.code,
            **self.extra,
        }


def invalid_api_key(detail: str) -> Problem:
    return Problem(401, "invalid_api_key", detail, headers={"www-authenticate": "Bearer"})


def admin_api_disabled() -> Problem:
    return Problem(503, "admin_api_disabled", "Set FOOTNOTE_ADMIN_KEY to use the admin API.")


def conflict(code: str, detail: str) -> Problem:
    return Problem(409, code, detail)


def invalid_request(errors: list[dict[str, str]]) -> Problem:
    return Problem(422, "invalid_request", "The request is not valid.", extra={"errors": errors})


def not_found(code: str, detail: str) -> Problem:
    return Problem(404, code, detail)


def too_large(limit: int) -> Problem:
    return Problem(413, "document_too_large", f"Files may be at most {limit} bytes.")


def unsupported_type(detail: str) -> Problem:
    return Problem(415, "unsupported_type", detail)


def unprocessable(code: str, detail: str) -> Problem:
    return Problem(422, code, detail)
