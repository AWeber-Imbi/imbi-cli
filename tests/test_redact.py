"""Verbose logging never shows a credential-carrying header."""

import httpx
import pytest

from imbi_cli import app


@pytest.mark.parametrize(
    "name",
    [
        "Authorization",
        "Cookie",
        "Private-Token",
        "Proxy-Authorization",
        "Set-Cookie",
        "X-API-Key",
    ],
)
def test_redact_headers_hides_credentials(name: str) -> None:
    headers = httpx.Headers({name: "secret-value", "Accept": "*/*"})
    redacted = app.redact_headers(headers)
    assert redacted[name.lower()] == "***"
    assert redacted["accept"] == "*/*"


def test_verbose_logging_shows_no_credential(
    caplog: pytest.LogCaptureFixture,
) -> None:
    request = httpx.Request(
        "GET",
        "https://imbi.example.com/api/status",
        headers={"Authorization": "Bearer t0ken", "Cookie": "session=c00kie"},
    )
    response = httpx.Response(
        200,
        headers={"Set-Cookie": "session=n3w; HttpOnly"},
        request=request,
    )
    with caplog.at_level("DEBUG"):
        app.log_request(request)
        app.log_response(response)
    assert caplog.records
    for secret in ("t0ken", "c00kie", "n3w"):
        assert secret not in caplog.text
