# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2027-01-01

### Added

- Container statistics are collected concurrently with a bounded worker pool,
  keeping dashboard and daemon refreshes responsive on hosts with many containers.
- `dwatch history` accepts the `--24h` and `--7d` period aliases from the project
  plan in addition to `--days N`.
- The README includes a compact `dwatch top` demo image generated from disposable
  containers, and the source distribution includes the image it references.

- An opt-in live Docker end-to-end suite covers stats, threshold polling, log
  filtering, event streaming, startup reconciliation, health checks, auditing
  and healing against a real daemon.
- CI runs the quality gates on Windows and macOS as well as Ubuntu, and runs
  the live Docker suite on Ubuntu.
- The release workflow calls the full CI workflow and cannot publish until all
  quality, dependency, secret and live Docker jobs pass.
- The release workflow verifies that the tag, `pyproject.toml` version and
  package `__version__` agree, and that the wheel contains `py.typed`.
- Runtime directories and files use owner-only POSIX permissions where the
  platform supports them.

- The daemon reconciles crashes and unhealthy containers that already existed
  when it started.
- The auto-heal budget is durable and resets after the configured stable period.
- Failed notification deliveries are queued per channel and retried with
  exponential backoff.
- History retention and row limits keep the SQLite database bounded.
- The daemon PID file stores a process identity token, preventing a stale PID
  from targeting an unrelated process.
- Daemon startup reports success only after the worker validates Docker and
  completes startup reconciliation.
- Daemon logs rotate at 5 MiB and retain two previous generations.

- A single guide covers the Discord setup, the live alert test, the demo
  preparation and the PyPI release, replacing the separate test guide.
- The project plan and the Bangla build guide are published in the repository
  and linked from the README.

### Changed

- The source distribution now ships `CONTRIBUTING.md` and the two PDF guides, so
  the relative links in the README resolve on the PyPI project page instead of
  pointing at files that are not in the archive.
- The pre-commit hooks run in an environment that contains the project
  dependencies, so they no longer fail with `No module named 'docker'` on a
  machine without an activated virtual environment.
- The CI actions were moved to releases that target Node.js 24, which removes
  the deprecation warning on every run.

### Fixed

- Alert, storage and notification failures no longer terminate the daemon's
  polling loop.
- Graceful and forced daemon termination is verified before success is reported.
- Heal delays can be interrupted during daemon shutdown.
- Repeated resource breaches are not duplicated in history during cooldown.
- `dwatch logs --all --follow` streams every line instead of applying the error
  filter.
- Foreground daemon mode configures logging and suppresses credential-bearing
  HTTP request URLs.

- `dwatch daemon start` now actually runs the watcher: the worker module had no
  entry point, so the background process started and exited immediately without
  detecting anything or sending an alert.
- The daemon log no longer contains the Telegram bot token, which `httpx` wrote
  inside every request URL.
- Unhealthy containers are detected from real Docker events.
- An alert is sent when auto-heal gives up.
- Containers stopped with `docker stop` or restarted are no longer treated as crashes.
- The daemon reopens the Docker event stream when it breaks.
- Quoted token, API-key, password and secret assignments are fully redacted
  without consuming their closing quote.
- Daemon termination detects an unreaped process on macOS through `ps`, so a
  stopped worker is no longer reported as still running.
- CI uses a currently supported macOS runner and completes the distribution build
  after every Ubuntu, Windows, macOS, live Docker, audit and secret-scan gate.

## [0.1.0] - 2026-12-10

### Added

- `dwatch top`: live, colour-coded dashboard showing CPU, memory, network I/O
  and health for every running container, refreshed every 1-2 seconds.
- `dwatch logs <container> --errors`: filters container logs down to the error
  lines, matching `ERROR`, `CRITICAL`, `FATAL`, `Exception`, `Traceback`,
  `panic`, `segfault` and out-of-memory wording, case-insensitively.
- `dwatch logs --follow`: streams matching lines as the container produces them.
- `dwatch doctor`: audits the Docker host for dangling images and volumes,
  containers running as root, missing healthchecks, missing memory limits,
  privileged mode and mutable `latest` tags.
- `dwatch history --days N`: reports crashes and resource spikes recorded in
  the local SQLite history database.
- `dwatch init`: writes a validated default configuration file.
- `dwatch daemon start|stop|status|run`: manages the background watcher, with
  a PID file, a bounded log file and a foreground mode for systemd.
- Telegram and Discord alerting through HTTPX, including a configurable
  per-container cooldown, and recent log lines attached to each alert.
- Optional auto-heal that restarts crashed or unhealthy containers, with a
  hard cap on the number of attempts.
- Layered architecture: a pure `domain` package, a `ports` package of
  protocols, `adapters` for Docker, SQLite and HTTP, an `application` layer of
  use-cases, and `cli` and `ui` layers for the interface.
- Configuration validated with Pydantic, with `${VARIABLE}` placeholders
  resolved from the environment so credentials never need to be committed.
- Secret redaction applied to every alert body and error message.
- Quality gates: Ruff lint and format, mypy in strict mode, Bandit, a
  repository secret scanner, pip-audit and pytest with an 85 percent coverage
  floor.
- GitHub Actions pipeline running the gates on Python 3.10 to 3.13, a
  dependency audit, a secret scan and a build with artefact inspection.
- Trusted publishing to PyPI from a tagged release.

### Fixed

- The PID probe no longer terminates the process it inspects on Windows; the
  process list is queried instead of signalling the PID.
- The daemon log descriptor is closed in the parent after the child is spawned,
  so the log file is never held open by two processes.
- String enums are Python 3.10 compatible.
- Numeric Telegram chat IDs are coerced before use, and token redaction
  covers the whole credential.
- CPU percentage and the fake event-store clock compute correctly.
- The built artefacts are scanned with the repository's own secret scanner
  instead of a substring list, so documented environment variable names are
  no longer reported as leaked credentials.

[0.2.0]: https://github.com/Raihanroo/Docker_Watch/releases/tag/v0.2.0
[0.1.0]: https://github.com/Raihanroo/Docker_Watch/releases/tag/v0.1.0
