"""Common HTTP transport for credentialed provider requests."""

from urllib import request


_API_KEY_CODES = {"api_key_invalid", "api_key_expired", "invalid_api_key", "unauthorized"}
_QUOTA_CODES = {
    "insufficient_quota", "quota_exceeded", "quota_exhausted", "resource_exhausted",
    "billing_hard_limit_reached", "blocked_api_access", "insufficient_credits",
}


def failure_reason(status: int, body: dict) -> str:
    """Return a fixed reason code without retaining untrusted error text."""
    codes = {value.lower() for key in ("code", "status", "type") if isinstance(value := body.get(key), str)}
    details = body.get("details")
    if isinstance(details, list):
        codes.update(
            detail["reason"].lower() for detail in details
            if isinstance(detail, dict) and isinstance(detail.get("reason"), str)
        )
    if codes & _API_KEY_CODES or status == 401:
        return "authentication_error"
    if codes & _QUOTA_CODES or status == 402:
        return "quota_exhausted"
    if status == 403 or "permission_denied" in codes:
        return "authentication_error"
    if status == 429:
        return "rate_limit"
    if status in (408, 504):
        return "timeout"
    if status in (404, 410) or status >= 500:
        return "provider_unavailable"
    if 300 <= status < 400:
        return "redirect_blocked"
    return "http_error"


class _RejectRedirects(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(req: request.Request, *, timeout: float):
    handlers = [_RejectRedirects()]
    if req.host == "127.0.0.1:11434":
        handlers.append(request.ProxyHandler({}))
    return request.build_opener(*handlers).open(req, timeout=timeout)
