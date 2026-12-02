"""The swarm commands, against the Swarms API of a captured spec.

``fixtures/swarms-openapi.json`` holds the Swarms paths, the agent list,
and the schemas they use, from the Imbi API of ADR 0029.
"""

import collections.abc
import json
import os
import pathlib
import sys
import types
import typing

import httpx
import pytest

from imbi_cli import app, generator

_SPEC = pathlib.Path(__file__).parent / "fixtures" / "swarms-openapi.json"
_ORG = "/api/organizations/acme/swarms"
_RUN_ID = "6f1c2a52-8d1f-4f43-a7c9-0d0f6f0b8a11"

Route = tuple[str, str]
Reply = collections.abc.Callable[[httpx.Request], httpx.Response]

_client: dict[str, types.ModuleType] = {}


class Server:
    """Canned replies by (method, path), and the requests it saw."""

    def __init__(self) -> None:
        self.replies: dict[Route, list[Reply]] = {}
        self.requests: list[httpx.Request] = []

    def on(
        self, method: str, path: str, *replies: typing.Any, status: int = 200
    ) -> None:
        """Queue JSON bodies (or callables) for a route; the last repeats.

        A JSON body is sent with ``status``: 201 for a create or a start.
        """
        self.replies[(method, path)] = [
            reply if callable(reply) else self._json(reply, status)
            for reply in replies
        ]

    @staticmethod
    def _json(body: typing.Any, status: int) -> Reply:
        return lambda request: httpx.Response(status, json=body)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queued = self.replies.get((request.method, request.url.path))
        if not queued:
            return httpx.Response(404, json={"detail": "Not Found"})
        reply = queued.pop(0) if len(queued) > 1 else queued[0]
        return reply(request)

    def body(self, method: str, path: str) -> typing.Any:
        for request in self.requests:
            if (request.method, request.url.path) == (method, path):
                return json.loads(request.content)
        raise AssertionError(f"no {method} {path}")


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    if "root" not in _client:
        generator.render(_SPEC.read_text(encoding="utf-8"))
        assert app._root is not None
        _client["root"] = app._root
    monkeypatch.setattr(app, "_root", _client["root"])
    monkeypatch.setattr(app, "SWARM_POLL_SECONDS", 0)
    fake = Server()
    client_module = app._import(f"{app.PACKAGE_NAME}.client")

    def authenticated_client(target: app.Target) -> typing.Any:
        return client_module.AuthenticatedClient(
            base_url="http://imbi",
            token="t",
            httpx_args={"transport": httpx.MockTransport(fake.handle)},
        )

    monkeypatch.setattr(app, "authenticated_client", authenticated_client)
    return fake


def cli(*args: str) -> int:
    base = ["--url", "http://imbi", "--token", "t", "--organization", "acme"]
    try:
        return app.run([*base, "swarms", *args])
    except SystemExit as exc:
        return int(exc.code or 0)


def swarm_run(state: str, **counts: int) -> dict:
    return {
        "id": _RUN_ID,
        "version": 2,
        "target": {},
        "options": {},
        "state": state,
        "reason": None,
        "started_by": "ann",
        "accountable": "ann",
        "cost_limit": None,
        "planner_ticket_id": None,
        "selection_done_at": None,
        "created_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
        "ended_at": None,
        "counts": counts,
        "cost": "0.50",
    }


def project_run(
    slug: str, state: str, attempt: int = 1, **result: object
) -> dict:
    return {
        "id": "0b0b0b0b-0000-4000-8000-000000000000",
        "project_id": f"id-{slug}",
        "project_slug": slug,
        "attempt": attempt,
        "state": state,
        "short_id": None,
        "ticket_status": None,
        "outcome": None,
        "outcome_reason": None,
        "cost_total": None,
        "result": result or None,
        "external_write_at": None,
        "external_writes": [],
        "branch_heads": {},
        "created_at": "2026-12-01T00:00:00Z",
        "ended_at": None,
    }


def swarm(slug: str, draft_version: int, agent_id: str = "a-1") -> dict:
    return {
        "id": "1a1a1a1a-0000-4000-8000-000000000000",
        "slug": slug,
        "name": slug,
        "description": "",
        "owner_team": {"id": "t-1", "slug": "core", "name": "Core"},
        "agent_id": agent_id,
        "origin": "imbi",
        "active_version": None,
        "draft_version": draft_version,
        "created_by": "ann",
        "created_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
    }


def agent(agent_id: str, slug: str) -> dict:
    return {
        "id": agent_id,
        "name": slug,
        "slug": slug,
        "version": 1,
        "created_at": "2026-12-01T00:00:00Z",
        "organization": {"name": "Acme", "slug": "acme"},
    }


def test_the_generated_commands_are_renamed(server: Server) -> None:
    server.on("GET", f"{_ORG}/", [swarm("a", 1)])
    assert cli("list") == 0
    assert server.requests[0].url.path == f"{_ORG}/"


def test_the_generated_start_command_is_hidden(server: Server) -> None:
    assert cli("start-swarm-run", "--slug", "fix") == app.USAGE_EXIT


def test_an_export_is_written_as_bytes(
    server: Server, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    archive = b"\x1f\x8b\x08\x00\xff\xfe binary"
    server.on(
        "GET",
        f"{_ORG}/fix/versions/2/export",
        lambda request: httpx.Response(
            200, content=archive, headers={"content-type": "application/gzip"}
        ),
    )
    assert cli("export-swarm-version", "--slug", "fix", "--version", "2") == 0
    assert capsysbinary.readouterr().out == archive


def test_run_sends_the_target_and_the_options(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.on("POST", f"{_ORG}/fix/runs", swarm_run("selecting"), status=201)
    code = cli(
        "run",
        "fix",
        "--project-type",
        "api",
        "--dry-run",
        "--concurrency",
        "4",
        "--cost-limit",
        "2.5",
        "--keep-workspace-on-failure",
        "--no-exit-on-error",
        "--log-level",
        "debug",
        "--swarm-version",
        "3",
    )
    assert code == 0
    assert server.body("POST", f"{_ORG}/fix/runs") == {
        "target": {"project_type": "api"},
        "options": {
            "dry_run": True,
            "concurrency": 4,
            "exit_on_error": False,
            "keep_workspace_on_failure": True,
            "log_level": "debug",
            "cost_limit": 2.5,
        },
        "version": 3,
    }
    captured = capsys.readouterr()
    assert json.loads(captured.out)["id"] == _RUN_ID
    assert f"swarms follow --org-slug acme fix {_RUN_ID}" in captured.err


def test_run_needs_exactly_one_target(server: Server) -> None:
    assert cli("run", "fix") == app.USAGE_EXIT
    assert cli("run", "fix", "--all-projects", "--project-type", "a") == 2


def test_follow_polls_until_the_end_and_prints_the_results(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    run_path = f"{_ORG}/fix/runs/{_RUN_ID}"
    server.on(
        "GET",
        run_path,
        swarm_run("running", active=2),
        swarm_run("running", active=2),
        swarm_run("finished", succeeded=2),
    )
    server.on(
        "GET",
        f"{run_path}/project-runs",
        [
            project_run("a", "failed", detail="boom"),
            project_run(
                "a", "succeeded", attempt=2, pull_request_url="https://pr/1"
            ),
            project_run("b", "succeeded", no_change=True),
        ],
    )
    assert cli("follow", "fix", _RUN_ID) == 0
    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        "running: active 2; cost $0.50",
        "finished: succeeded 2; cost $0.50",
    ]
    assert captured.out.splitlines() == [
        "PROJECT  STATE      RESULT        REASON",
        "a        succeeded  https://pr/1",
        "b        succeeded  no change",
    ]


def test_follow_exits_1_when_a_project_run_fails(server: Server) -> None:
    run_path = f"{_ORG}/fix/runs/{_RUN_ID}"
    server.on("GET", run_path, swarm_run("finished", failed=1))
    server.on(
        "GET",
        f"{run_path}/project-runs",
        [project_run("a", "failed", detail="boom\ntrace")],
    )
    assert cli("follow", "fix", _RUN_ID) == 1


def test_results_names_the_pushed_commit_and_the_reason(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.on(
        "GET",
        f"{_ORG}/fix/runs/{_RUN_ID}/project-runs",
        [
            project_run("a", "succeeded", pushed_commit="abc123"),
            project_run("b", "failed", detail="clone failed\nmore"),
        ],
    )
    assert cli("results", "fix", _RUN_ID) == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "a        succeeded  pushed abc123",
        "b        failed                    clone failed",
    ]


def _dry_run_routes(server: Server, slug: str) -> None:
    run_path = f"{_ORG}/{slug}/runs/{_RUN_ID}"
    server.on(
        "POST", f"{_ORG}/{slug}/runs", swarm_run("selecting"), status=201
    )
    server.on("GET", run_path, swarm_run("finished", succeeded=1))
    server.on(
        "GET",
        f"{run_path}/project-runs",
        [
            project_run(
                "a",
                "succeeded",
                diff_stat=" x.py | 2 +-\n 1 file changed",
                patch="--- a/x.py\n+++ b/x.py",
            )
        ],
    )


def test_dry_run_makes_a_missing_swarm_from_the_directory(
    server: Server, tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = tmp_path / "Fix_Things"
    (directory / "prompts").mkdir(parents=True)
    (directory / "config.toml").write_text('name = "Fix things"\n')
    (directory / "prompts" / "task.md").write_text("Do it")
    (directory / "notes.txt").write_text("not sent")
    server.on("POST", f"{_ORG}/", swarm("fix-things", 1), status=201)
    _dry_run_routes(server, "fix-things")

    code = cli(
        "dry-run",
        str(directory),
        "--project-id",
        "p1",
        "--owner-team",
        "core",
        "--agent",
        "bot",
    )

    assert code == 0
    assert server.body("POST", f"{_ORG}/") == {
        "name": "Fix things",
        "description": "",
        "definition": {"name": "Fix things"},
        "files": {"prompts/task.md": "Do it"},
        "slug": "fix-things",
        "owner_team": "core",
        "agent": "bot",
    }
    assert server.body("POST", f"{_ORG}/fix-things/runs") == {
        "target": {"project_ids": ["p1"]},
        "options": {"dry_run": True},
        "version": 1,
    }
    captured = capsys.readouterr()
    assert "rename it to workflow.toml" in captured.err
    assert "=== a ===\n x.py | 2 +-\n 1 file changed\n--- a/x.py" in (
        captured.out
    )


def test_dry_run_saves_the_draft_of_an_existing_swarm(
    server: Server, tmp_path: pathlib.Path
) -> None:
    (tmp_path / "fix").mkdir()
    (tmp_path / "fix" / "workflow.toml").write_text('description = "D"\n')
    server.on("GET", f"{_ORG}/fix", swarm("fix", 3))
    server.on(
        "GET",
        "/api/organizations/acme/agents/",
        [agent("a-0", "other"), agent("a-1", "bot")],
    )
    server.on("PUT", f"{_ORG}/fix", swarm("fix", 4))
    _dry_run_routes(server, "fix")

    assert cli("dry-run", str(tmp_path / "fix"), "--project-id", "p1") == 0
    body = server.body("PUT", f"{_ORG}/fix")
    assert (body["name"], body["owner_team"], body["agent"]) == (
        "fix",
        "core",
        "bot",
    )
    assert server.body("POST", f"{_ORG}/fix/runs")["version"] == 4


def test_dry_run_needs_the_team_and_agent_for_a_new_swarm(
    server: Server, tmp_path: pathlib.Path
) -> None:
    (tmp_path / "workflow.toml").write_text("")
    assert cli("dry-run", str(tmp_path), "--project-id", "p1") == 2


def test_dry_run_refuses_a_file_over_1_mib(
    server: Server, tmp_path: pathlib.Path
) -> None:
    (tmp_path / "templates").mkdir()
    (tmp_path / "workflow.toml").write_text("")
    (tmp_path / "templates" / "big").write_bytes(b"x" * (1024 * 1024 + 1))
    assert cli("dry-run", str(tmp_path), "--project-id", "p1") == 1
    assert server.requests == []


@pytest.mark.parametrize("link", ["templates/key", "workflow.toml", "prompts"])
def test_dry_run_refuses_a_symlink(
    server: Server, tmp_path: pathlib.Path, link: str
) -> None:
    outside = tmp_path / "outside"
    (outside / "ssh").mkdir(parents=True)
    (outside / "ssh" / "id_rsa").write_text("secret")
    (outside / "workflow.toml").write_text("")
    directory = tmp_path / "fix"
    (directory / "templates").mkdir(parents=True)
    if link != "workflow.toml":
        (directory / "workflow.toml").write_text("")
    target = {
        "templates/key": outside / "ssh" / "id_rsa",
        "workflow.toml": outside / "workflow.toml",
        "prompts": outside / "ssh",
    }[link]
    (directory / link).symlink_to(target)
    assert cli("dry-run", str(directory), "--project-id", "p1") == 1
    assert server.requests == []


def test_safe_escapes_control_characters() -> None:
    text = "a\x1b[31mred\x07\tb\nc\r\x9b2J"
    assert app.safe(text) == "a\\x1b[31mred\\x07\tb\nc\\x0d\\x9b2J"


def test_server_text_is_printed_with_its_controls_escaped(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    run_path = f"{_ORG}/fix/runs/{_RUN_ID}"
    server.on(
        "GET",
        run_path,
        {**swarm_run("failed"), "reason": "planner_\x1b]0;x\x07"},
    )
    server.on(
        "GET",
        f"{run_path}/project-runs",
        [project_run("a\x1b[2J", "failed", detail="\x1b[31mboom")],
    )
    assert cli("follow", "fix", _RUN_ID) == 1
    captured = capsys.readouterr()
    assert "\x1b" not in captured.out + captured.err
    assert "a\\x1b[2J" in captured.out
    assert "\\x1b[31mboom" in captured.out
    assert "planner_\\x1b]0;x\\x07" in captured.err


def test_follow_polls_again_when_a_retry_opens_a_finished_run(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    run_path = f"{_ORG}/fix/runs/{_RUN_ID}"
    server.on(
        "GET",
        run_path,
        swarm_run("finished", failed=1),
        swarm_run("finished", succeeded=1),
    )
    server.on(
        "GET",
        f"{run_path}/project-runs",
        [project_run("a", "failed"), project_run("a", "pending", attempt=2)],
        [project_run("a", "failed"), project_run("a", "succeeded", attempt=2)],
    )
    assert cli("follow", "fix", _RUN_ID) == 0
    assert capsys.readouterr().out.splitlines()[1:] == ["a        succeeded"]


def test_follow_exits_1_when_the_run_does_not_end_in_time(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.on("GET", f"{_ORG}/fix/runs/{_RUN_ID}", swarm_run("paused"))
    assert cli("follow", "fix", _RUN_ID, "--max-wait", "0.01") == 1
    assert f"run {_RUN_ID} is still paused" in capsys.readouterr().err


def test_an_http_error_is_printed_with_its_controls_escaped(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    server.on(
        "GET",
        f"{_ORG}/fix/runs/{_RUN_ID}/project-runs",
        lambda request: httpx.Response(500, content=b"bad\x1b[2J"),
    )
    assert cli("results", "fix", _RUN_ID) == 1
    assert "HTTP 500: bad\\x1b[2J" in capsys.readouterr().err


def test_dry_run_refuses_a_definition_over_1_mib(
    server: Server, tmp_path: pathlib.Path
) -> None:
    (tmp_path / "workflow.toml").write_bytes(b"#" * (1024 * 1024 + 1))
    assert cli("dry-run", str(tmp_path), "--project-id", "p1") == 1
    assert server.requests == []


@pytest.mark.parametrize("value", ["2026-12-01", "nan", "inf"])
def test_dry_run_refuses_a_value_with_no_json_form(
    server: Server,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    value: str,
) -> None:
    (tmp_path / "workflow.toml").write_text(f"since = {value}\n")
    assert cli("dry-run", str(tmp_path), "--project-id", "p1") == 1
    assert "could not read" in capsys.readouterr().err
    assert server.requests == []


def test_dry_run_refuses_a_symlink_to_an_empty_directory(
    server: Server, tmp_path: pathlib.Path
) -> None:
    (tmp_path / "empty").mkdir()
    directory = tmp_path / "fix"
    directory.mkdir()
    (directory / "workflow.toml").write_text("")
    (directory / "prompts").symlink_to(tmp_path / "empty")
    assert cli("dry-run", str(directory), "--project-id", "p1") == 1
    assert server.requests == []


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="chmod 0 does not block reads for root or on Windows",
)
def test_dry_run_refuses_a_directory_it_cannot_read(
    server: Server, tmp_path: pathlib.Path
) -> None:
    (tmp_path / "templates").mkdir()
    (tmp_path / "workflow.toml").write_text("")
    (tmp_path / "templates" / "a").write_text("a")
    (tmp_path / "templates").chmod(0)
    try:
        assert cli("dry-run", str(tmp_path), "--project-id", "p1") == 1
    finally:
        (tmp_path / "templates").chmod(0o755)
    assert server.requests == []
