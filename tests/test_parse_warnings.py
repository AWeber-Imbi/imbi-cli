"""A document the generator reads only in part still builds a client.

``fixtures/parse-warnings-openapi.json`` holds a JSON endpoint, an
``application/gzip`` download, and an ``application/x-tar`` download the
generator cannot read.
"""

import collections.abc
import gzip
import json
import pathlib
import sys
import typing
import zipfile

import httpx
import pytest
from openapi_python_client import config as opc_config
from openapi_python_client.parser import errors as opc_errors

from imbi_cli import app, generator
from imbi_cli.generator import archive, openapi

# the package's render() function shadows the render module
from imbi_cli.generator.render import (
    _PATH_PREFIX,
    _Finder,
    project,
    raise_for_errors,
)

_SPEC = (
    pathlib.Path(__file__).parent / "fixtures" / "parse-warnings-openapi.json"
)
_TICKET = "/api/organizations/acme/tickets/T-1/swarm"
_LEFT_OUT = (
    "imbi-cli: warning: GET "
    "/api/organizations/{org_slug}/tickets/{short_id}/swarm/archive "
    "left out of the API client: "
    "Unsupported content_type application/x-tar"
)
_WORKSPACE = gzip.compress(b"workspace")


def _generated(name: str) -> bool:
    return name == app.PACKAGE_NAME or name.startswith(f"{app.PACKAGE_NAME}.")


@pytest.fixture
def fresh_client(
    monkeypatch: pytest.MonkeyPatch,
) -> collections.abc.Iterator[None]:
    """Room to render a new client, since a process binds only 1."""
    monkeypatch.setattr(app, "_root", None)
    monkeypatch.setattr(app, "SERVER_VERSION", None)
    monkeypatch.setattr(
        sys,
        "meta_path",
        [each for each in sys.meta_path if not isinstance(each, _Finder)],
    )
    monkeypatch.setattr(sys, "path_hooks", list(sys.path_hooks))
    monkeypatch.setattr(
        sys,
        "path_importer_cache",
        {
            path: entry
            for path, entry in sys.path_importer_cache.items()
            if not str(path).startswith(_PATH_PREFIX)
        },
    )
    saved = {
        name: sys.modules.pop(name)
        for name in list(sys.modules)
        if _generated(name)
    }
    yield
    for name in [name for name in sys.modules if _generated(name)]:
        del sys.modules[name]
    sys.modules.update(saved)


def _client(
    reply: httpx.Response, requests: list[httpx.Request]
) -> typing.Any:
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return reply

    return app._import(f"{app.PACKAGE_NAME}.client").AuthenticatedClient(
        base_url="http://imbi",
        token="t",
        httpx_args={"transport": httpx.MockTransport(handle)},
    )


@pytest.mark.usefixtures("fresh_client")
def test_a_gzip_download_returns_its_bytes() -> None:
    generator.render(_SPEC.read_text(encoding="utf-8"))
    requests: list[httpx.Request] = []
    reply = httpx.Response(
        200, content=_WORKSPACE, headers={"content-type": "application/gzip"}
    )
    download = app.operation("tickets", "download_swarm_workspace")
    response = download.sync_detailed(
        client=_client(reply, requests), org_slug="acme", short_id="T-1"
    )
    assert response.status_code == 200
    assert response.content == _WORKSPACE
    assert [request.url.path for request in requests] == [
        f"{_TICKET}/workspace"
    ]


@pytest.mark.usefixtures("fresh_client")
def test_an_unsupported_download_is_left_out_and_named_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    generator.render(_SPEC.read_text(encoding="utf-8"))
    assert capsys.readouterr().err.splitlines() == [_LEFT_OUT]
    assert app.operations("tickets") == ["download_swarm_workspace"]


@pytest.mark.usefixtures("fresh_client")
def test_every_other_endpoint_still_works(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    teams = [{"slug": "platform", "name": "Platform"}]
    requests: list[httpx.Request] = []
    monkeypatch.setattr(
        app,
        "authenticated_client",
        lambda target: _client(httpx.Response(200, json=teams), requests),
    )
    code = app.run(
        [
            *("--spec-file", str(_SPEC), "--url", "http://imbi"),
            *("--token", "t", "--organization", "acme"),
            *("teams", "list-teams"),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out) == teams
    assert captured.err.splitlines() == [_LEFT_OUT]
    assert [request.url.path for request in requests] == [
        "/api/organizations/acme/teams/"
    ]


def test_an_error_level_problem_still_fails_the_build() -> None:
    document = openapi.normalize(_SPEC.read_text(encoding="utf-8"))
    del document["info"]
    with pytest.raises(app.SpecError, match="could not build an API client"):
        project(
            document,
            opc_config.MetaType.NONE,
            pathlib.Path(app.PACKAGE_NAME),
        )


def test_raise_for_errors_names_only_the_errors() -> None:
    warning = opc_errors.ParseError(detail="a warning")
    raise_for_errors([warning])
    error = opc_errors.GeneratorError(detail="an error")
    with pytest.raises(app.SpecError) as caught:
        raise_for_errors([warning, error])
    assert "an error" in str(caught.value)
    assert "a warning" not in str(caught.value)


def test_an_archive_names_the_left_out_endpoint_once_when_built(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "imbi-cli.pyz"
    archive.generate(
        openapi.normalize(_SPEC.read_text(encoding="utf-8")), target
    )
    assert capsys.readouterr().err.splitlines() == [_LEFT_OUT]
    with zipfile.ZipFile(target) as archived:
        names = archived.namelist()
    tickets = f"{app.PACKAGE_NAME}/api/tickets"
    assert f"{tickets}/download_swarm_workspace.py" in names
    assert f"{tickets}/download_swarm_archive.py" not in names
