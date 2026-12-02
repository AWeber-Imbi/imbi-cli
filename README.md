# imbi-cli

Command-line interface for [Imbi](https://github.com/AWeber-Imbi/imbi).

Client and commands are generated at runtime, in memory, from
`$IMBI_URL/openapi.json` via
[openapi-python-client](https://github.com/openapi-generators/openapi-python-client).
One command group per tag, one command per operation, parameters typed
per the spec.

Each invocation regenerates. Spec source: `--url`/`IMBI_URL` or a
saved file via `--spec-file`/`IMBI_SPEC_FILE`.

The spec is rendered into Python and executed, so point `imbi-cli` only
at an Imbi instance you trust — the same one you trust with your API
token.

## Install
This will install the `imbi-cli` command.

```sh
uv tool install git+https://github.com/AWeber-Imbi/imbi-cli
```

## Setup

```sh
export IMBI_URL=https://imbi.example.com
export IMBI_TOKEN=your-api-key-here
```

| Variable             | Required | Description                                |
|----------------------|----------|--------------------------------------------|
| `IMBI_URL`           | yes      | Base URL                                   |
| `IMBI_TOKEN`         | yes      | API token                                  |
| `IMBI_SPEC_FILE`     | no       | Saved spec path                            |
| `IMBI_ORGANIZATION`  | no       | Default organization slug                  |
| `IMBI_VERBOSE`       | no       | Same as `-v`                               |
| `IMBI_ENV_FILE`      | no       | Dotenv file with the above                 |

`--version` runs standalone; with a spec, names the Imbi version too.

Pin a spec (offline, fixed version):

```sh
curl -o ~/.imbi-openapi.json "$IMBI_URL/openapi.json"
export IMBI_SPEC_FILE=~/.imbi-openapi.json
```

### Dotenv file

```sh
# ~/.imbi.env
IMBI_URL=https://imbi.example.com
IMBI_TOKEN=your-api-key-here
IMBI_ORGANIZATION=aweber
```

```sh
export IMBI_ENV_FILE=~/.imbi.env
imbi-cli projects list-projects
```

Accepts `export` prefixes and quoted values. Environment vars win.

## Usage

```sh
imbi-cli --help
imbi-cli projects --help
imbi-cli projects get-project --org-slug aweber --project-id 7
```

```sh
imbi-cli --version
imbi-cli build-pyz
./imbi-cli_v2.13.1.pyz projects list-projects
```

`build-pyz`: executable `.pyz` with CLI + generated client baked in.
Default name carries the Imbi version (`imbi-cli_v2.13.1.pyz`, else
`imbi-cli_unknown.pyz`). Needs `httpx` and `attrs`. `--version` and
`--help` name the Imbi version it was built from.

Options mirror operation parameters:

- Fixed values shown: `--granularity {day,hour,raw}`
- Booleans: `--flag` / `--no-flag`
- Multi-value repeats: `--status open --status closed`

`-v`: log each request/response (method, URL, status, redacted
headers) to stderr. `--url`: override target for one call.

JSON bodies: `--body '<json>'`, `--body-file <path>`, or `--body-stdin`:

```sh
echo '{"name": "critical", "color": "#ff0000"}' \
    | imbi-cli tags create-tag --org-slug aweber --body-stdin
```

## Swarms

A swarm runs one `workflow.toml` directory across many projects, on the
Imbi server (ADR 0029). These commands replace the local engine of
`imbi-automations`. They exist when the server has the Swarms API.

```sh
imbi-cli swarms list
imbi-cli swarms show --slug fix-ci
imbi-cli swarms run fix-ci --project-type api --concurrency 4
imbi-cli swarms follow fix-ci <run-id>
imbi-cli swarms results fix-ci <run-id>
```

`run` needs one target: `--project-id` (repeat it), `--project-type`,
`--all-projects`, or `--repository-url`. The `[filter]` of the
definition applies to `--project-type` and `--all-projects` only. The
run options come from the server's `SwarmRunOptions` schema:
`--dry-run`, `--concurrency`, `--exit-on-error`, `--cost-limit`,
`--include-archived`, `--keep-workspace-on-failure`, `--log-level`.
Only the Boolean options have a `--no-` form (`--no-dry-run`,
`--no-exit-on-error`, `--no-include-archived`,
`--no-keep-workspace-on-failure`). An option you leave off gets the
server default. `--swarm-version` names a version (default: the active
version).

`follow` prints the progress of a run to stderr until the run ends,
then the results table. It exits 1 when the run does not finish or a
project run is `failed`, `cancelled`, `conflict`, or `interrupted`.
It also exits 1 when the run has not ended after `--max-wait` seconds
(default: 86400), for example a paused run that no one resumes.
`results` prints the table once: project, state, result (pull request
URL, pushed commit, `no change`, or the diff stat of a dry run), and
reason.

### Test a local directory

```sh
imbi-cli swarms dry-run ./fix_ci --project-id 42 --project-id 43 \
    --owner-team platform --agent swarm-bot
```

1. The slug is the directory name in lower case, with `_` changed to
   `-` (`fix-ci`).
2. `workflow.toml` and the files under `prompts/` and `templates/`
   become the draft of the swarm. The old `config.toml` name works,
   with a warning. Limits: 1 MiB for each file, 10 MiB in total.
3. A missing swarm is made; that needs `--owner-team` and `--agent`. An
   existing swarm keeps its team and agent unless you name others.
4. A dry run of the draft starts for the named projects. The command
   follows it, then prints the results and each project's diff stat
   and patch. A dry run makes no push and no pull request.

You need `swarm:read`, `swarm:write`, `swarm:run`, and `project:read`,
and membership of the owner team: a dry run of a draft runs its shell
commands as the agent. To save an existing swarm without `--agent`,
you also need `agent:read`. A draft that pushes to the default branch
also needs `swarm:push_default_branch`, although a dry run does not
push.

## Development

Tasks live in the [justfile](justfile):

```sh
Available recipes:
    [dev]
    install   # Install imbi-cli as a uv tool
    run *args # Run the CLI, e.g. `just run projects list-projects`
    sync      # Install/sync the development environment

    [quality]
    check     # Run all checks
    fmt       # Format
    lint      # Lint
    mypy      # Type-check imbi_cli
    test      # Run the tests
```

`tests/fixtures/openapi.json`: captured Imbi 2.13.1 spec for tests.
`tests/fixtures/swarms-openapi.json`: the Swarms paths, the agent list,
and their schemas, from the Imbi API of ADR 0029. To refresh it, dump
the spec in an Imbi monorepo checkout
(`.venv/bin/python scripts/dump_openapi.py > spec.json`), then keep the
`/swarms` paths (not `/harness/`), `GET .../agents/`, the schemas
they reference, and the `HTTPBearer` security scheme. It comes from the spec of the API pull request #1194,
with the export path of #1201 (`application/octet-stream`) added.
`src/imbi_cli/generator/openapi.py`: pre-generation spec transforms —
shortened operationIds, most-specific tag per operation, non-nullable
path parameters, dropped colliding schema titles.

Client exists at runtime; annotations through it are `typing.Any`.
`mypy` checks the rest.
