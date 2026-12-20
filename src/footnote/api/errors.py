import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from starlette.exceptions import HTTPException

from footnote.problems import Problem, invalid_request

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"


def problem_response(problem: Problem) -> JSONResponse:
    return JSONResponse(
        problem.body(),
        status_code=problem.status,
        headers=problem.headers,
        media_type=PROBLEM_JSON,
    )


async def problem_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, Problem)
    return problem_response(error)


async def validation_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    errors = [
        {
            "field": ".".join(str(part) for part in item["loc"][1:]) or str(item["loc"][0]),
            "message": str(item["msg"]),
        }
        for item in error.errors()
    ]
    return problem_response(invalid_request(errors))


async def http_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)
    if error.status_code == 404:
        detail = f"No route matches {request.method} {request.url.path}."
        return problem_response(Problem(404, "route_not_found", detail))
    if error.status_code == 405:
        detail = f"{request.url.path} does not accept {request.method}."
        return problem_response(Problem(405, "method_not_allowed", detail))
    return problem_response(Problem(error.status_code, "http_error", str(error.detail)))


async def database_handler(request: Request, error: Exception) -> JSONResponse:
    logger.warning("database unavailable on %s %s", request.method, request.url.path)
    detail = "The database is not reachable. Try again shortly."
    return problem_response(Problem(503, "database_unavailable", detail))


async def unexpected_handler(request: Request, error: Exception) -> JSONResponse:
    logger.exception("unexpected error on %s %s", request.method, request.url.path)
    return problem_response(Problem(500, "internal_error", "Internal server error."))


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(Problem, problem_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(HTTPException, http_handler)
    app.add_exception_handler(OperationalError, database_handler)
    app.add_exception_handler(InterfaceError, database_handler)
    app.add_exception_handler(Exception, unexpected_handler)
