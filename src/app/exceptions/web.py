from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class WebAppError(Exception):
    def __init__(self, *, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _response_headers(request: Request) -> dict[str, str]:
    if request.method == "GET" and request.url.path in {
        "/api/v1/realtime/index-rt-min",
        "/api/v1/wealth/market/index-detail/debug/daily-waves",
        "/api/v1/wealth/market/etf-activity",
        "/api/v1/wealth/market/major-etf-monitor",
        "/api/v1/wealth/market/major-etf-monitor/minute-volume",
        "/api/v1/wealth/market/major-etf-monitor/cost",
        "/api/v1/wealth/market/market-margin",
        "/api/v1/wealth/market/sector-margin",
        "/api/v1/wealth/market/weekly-review/major-index-trend",
    }:
        return {"Cache-Control": "no-store"}
    return {}


def _error_payload(request: Request, *, code: str, message: str) -> dict[str, str | None]:
    return {
        "code": code,
        "message": message,
        "request_id": _request_id(request),
    }


def _operator_forbidden_validation_error(exc: RequestValidationError) -> tuple[str, str] | None:
    """Keep explicitly registered operator-owned field errors observable to API clients."""
    for error in exc.errors():
        code = str(error.get("type") or "")
        if code.endswith(".operator_forbidden"):
            return code, str(error.get("msg") or "运营端不能提交该字段")
    return None


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(WebAppError)
    async def handle_web_app_error(request: Request, exc: WebAppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(request, code=exc.code, message=exc.message),
            headers=_response_headers(request),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        if request.method == "POST" and getattr(request.scope.get("route"), "path", None) == "/api/v1/auth/login":
            # Validation details can contain credentials, including malformed JSON input.
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content=_error_payload(
                    request,
                    code="validation_error",
                    message="登录参数校验失败，请检查用户名和密码",
                ),
                headers=_response_headers(request),
            )
        if request.url.path.startswith('/api/v1/wealth/data-center/'):
            return JSONResponse(status_code=422,content=_error_payload(
                request,code='DC_REQUEST_INVALID',message='公告查询参数不合法，请检查日期、筛选条件或页码'),
                headers=_response_headers(request))
        operator_error = _operator_forbidden_validation_error(exc)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_payload(
                request,
                code=operator_error[0] if operator_error else "validation_error",
                message=operator_error[1] if operator_error else str(exc.errors()),
            ),
            headers=_response_headers(request),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            409: "conflict",
        }.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(request, code=code, message=str(exc.detail)),
            headers=_response_headers(request),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(request, code="internal_error", message="Internal server error"),
            headers=_response_headers(request),
        )
