"""The global options, and the ones an archive does not offer."""

import argparse

import pytest

from imbi_cli import app

_ARCHIVE_ONLY = ("--spec-path", "--spec-file")
_ALWAYS = (
    "--url",
    "--token",
    "--organization",
    "--timeout",
    "--env-file",
    "-v",
    "--verbose",
    "--version",
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=app.PROG_NAME)
    app.add_global_options(parser)
    return parser


def _option_strings(parser: argparse.ArgumentParser) -> set[str]:
    return {
        option
        for action in parser._actions
        for option in action.option_strings
    }


def test_help_offers_the_spec_and_archive_options_when_installed() -> None:
    assert {*_ALWAYS, *_ARCHIVE_ONLY} <= _option_strings(_parser())


def test_help_hides_the_spec_and_archive_options_when_archived(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app, "ARCHIVED", True)
    options = _option_strings(_parser())
    assert set(_ALWAYS) <= options
    assert options.isdisjoint(_ARCHIVE_ONLY)


def test_the_unavailable_parser_hides_them_too_when_archived(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app, "ARCHIVED", True)
    options = _option_strings(app.unavailable_parser("no client"))
    assert set(_ALWAYS) <= options
    assert options.isdisjoint(_ARCHIVE_ONLY)


def test_an_archive_rejects_the_options_it_does_not_offer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(app, "ARCHIVED", True)
    with pytest.raises(SystemExit) as caught:
        _parser().parse_args(["--spec-file", "spec.json"])
    assert caught.value.code == app.USAGE_EXIT
    captured = capsys.readouterr()
    assert "unrecognized arguments: --spec-file" in captured.err


def test_the_pre_parse_tolerates_an_option_an_archive_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app, "ARCHIVED", True)
    globals_only = argparse.ArgumentParser(prog=app.PROG_NAME, add_help=False)
    app.add_global_options(globals_only)
    namespace, unknown = globals_only.parse_known_args(
        ["--spec-file", "spec.json", "projects", "list-projects"]
    )
    assert namespace.version is False
    assert "--spec-file" in unknown


def test_resolve_defaults_the_options_an_archive_leaves_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app, "ARCHIVED", True)
    namespace, _ = _parser().parse_known_args([])
    settings = app.resolve(namespace)
    assert settings.spec_path == "openapi.json"
    assert settings.spec_file is None


def test_the_pre_parse_reads_global_options_before_the_command() -> None:
    namespace, rest = app.pre_parse(
        ["--verbose", "--timeout", "5", "projects", "list-projects"]
    )
    assert namespace.verbose is True
    assert namespace.timeout == 5.0
    assert rest == ["projects", "list-projects"]


def test_the_pre_parse_reads_the_version_flag_alone() -> None:
    namespace, rest = app.pre_parse(["--version"])
    assert namespace.version is True
    assert rest == []


@pytest.mark.parametrize(
    "argv",
    [
        ["workflows", "get-workflow-version", "--version", "17"],
        ["workflows", "get-workflow-version", "--version=17"],
        ["projects", "list-projects", "--timeout", "5", "--url", "x"],
    ],
)
def test_the_pre_parse_leaves_a_commands_own_options_alone(
    argv: list[str],
) -> None:
    namespace, rest = app.pre_parse(argv)
    assert namespace.version is False
    assert namespace.timeout is None
    assert namespace.url is None
    assert rest == argv


def test_the_pre_parse_keeps_an_unknown_option_in_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app, "ARCHIVED", True)
    namespace, rest = app.pre_parse(
        ["--spec-file", "spec.json", "projects", "list-projects"]
    )
    assert namespace.version is False
    assert rest == ["--spec-file", "spec.json", "projects", "list-projects"]
