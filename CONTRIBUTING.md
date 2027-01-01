# Contributing to Docker Watch

Thanks for taking the time to contribute.

## Getting Started

```bash
git clone https://github.com/Raihanroo/Docker_Watch.git
cd Docker_Watch
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install
```

## The Process

Every change goes through the same steps. The gates are automated, so you
can run them all locally before pushing.

```bash
ruff check .          # lint
ruff format .         # formatting
mypy src              # strict type check
bandit -r src         # security scan
pytest -q             # tests and coverage
```

The live Docker end-to-end suite is opt-in and needs a reachable daemon:

```bash
DWATCH_LIVE_DOCKER=1 pytest -q -m live_docker --no-cov
```

Or let the hooks do it:

```bash
pre-commit run --all-files
```

## Architecture

The package is split into layers, and each layer may only depend on the ones
below it.

| Layer | Package | Rule |
|---|---|---|
| Domain | `docker_watch/domain` | Pure logic. No I/O, no Docker import. |
| Ports | `docker_watch/ports` | Protocols describing what the application needs. |
| Adapters | `docker_watch/adapters` | The only code that touches Docker, SQLite or HTTP. |
| Application | `docker_watch/application` | Use-cases that orchestrate the ports. |
| Config | `docker_watch/config` | Pydantic models and the loader. |
| Security | `docker_watch/security` | Redaction and secret handling. |
| Interface | `docker_watch/cli`, `docker_watch/ui` | Typer commands and Rich rendering. |
| Daemon | `docker_watch/daemon` | The background worker and its lifecycle. |

Two rules keep the design honest:

1. **The domain layer has no I/O.** If a change needs the filesystem, the
   network or Docker, it belongs in an adapter.
2. **The interface layer holds no logic.** Commands parse input, call a
   use-case and render the result.

## Adding a Feature

1. Define the contract in `ports` if a new external capability is needed.
2. Implement the rule in `domain`, with no I/O.
3. Write the adapter.
4. Add the use-case in `application`.
5. Expose it in `cli` and render it in `ui`.
6. Add tests. The domain and application layers must be covered without mocks;
   adapters are tested with fakes.

## Commit Messages

Conventional Commits, as described in the build guide:

```
feat: add a filter for the log output
fix: handle a container that disappears mid-sweep
test: cover the cooldown expiry
docs: explain the configuration format
refactor: move the threshold maths into the domain
chore: bump the dependency versions
```

## Pull Requests

- Keep the change focused on one thing.
- The CI pipeline must be green.
- Update the README and the changelog when behaviour changes.
- New behaviour needs a test that would fail without the change.

## Code Style

The formatter is Ruff, with a line length of 100. Docstrings on every public
function and class. Type hints everywhere, checked with mypy in strict mode.
