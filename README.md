# Docker Watch (`dwatch`)

[![CI](https://github.com/Raihanroo/Docker_Watch/actions/workflows/ci.yml/badge.svg)](https://github.com/Raihanroo/Docker_Watch/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/docker-watch.svg)](https://pypi.org/project/docker-watch/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A lightweight, zero-configuration CLI and background daemon that watches your Docker
containers, alerts you when something breaks, and can heal them automatically.

No dashboard server. No database to install. One command and it works.

```
pip install docker-watch
```

---

## Why

Containers crash, run out of memory or quietly become unhealthy, and the first
sign is usually a complaint from a user. Existing tools are either
dashboard-heavy (Portainer, Grafana) or purely interactive (ctop, lazydocker),
and both need extra setup.

Docker Watch is for small teams, students and solo engineers who want to know
immediately, from the terminal or their phone, and pay nothing for it.

---

## Demo

![dwatch top showing three disposable containers](docs/demo.svg)

The image is a captured `dwatch top` render using only disposable containers labelled
`dwatch-e2e=true`; it contains no host names, tokens, webhook URLs or chat IDs.

## Commands

| Command | What it does |
|---|---|
| `dwatch top` | Live, colour-coded dashboard of CPU, memory, network and health |
| `dwatch logs <container> --errors` | Only the error lines from a container log |
| `dwatch doctor` | Audit for dangling images, root containers, missing healthchecks |
| `dwatch history --days 7` | Crashes and resource spikes recorded over a period |
| `dwatch history --24h` / `--7d` | History for the last day or week |
| `dwatch history --container web --kind crash` | History filtered by container and event kind |
| `dwatch init` | Write a validated default configuration file |
| `dwatch daemon start` | Start the background watcher |
| `dwatch daemon stop` | Stop the background watcher |
| `dwatch daemon status` | Show whether the watcher is running |
| `dwatch daemon run` | Run in the foreground, for systemd or debugging |

---

## Quick start

```bash
pip install docker-watch

dwatch top                      # live dashboard
dwatch logs myapp --errors      # only the problems
dwatch doctor                   # what is misconfigured
dwatch init                     # create ~/.docker-watch/config.yaml
dwatch daemon start             # watch continuously and alert me
```

---

## Alerts

Set your credentials as environment variables. Never put them in the config file.

```bash
# Telegram
export TG_TOKEN="123456789:AA..."
export TG_CHAT_ID="987654321"

# Discord (optional)
export DISCORD_WEBHOOK="https://discord.com/api/webhooks/..."
```

Then:

```bash
dwatch init
dwatch daemon start
docker kill myapp      # an alert arrives within seconds
```

Every alert carries the container name, the reason, and the last few log lines,
so you do not have to go hunting afterwards.

Alerts are rate limited per container and per event kind. By default a container
raises at most one alert of each kind every ten minutes.

---

## Configuration

`dwatch init` writes `~/.docker-watch/config.yaml`:

```yaml
thresholds:
  cpu_percent: 80
  memory_percent: 90

cooldown_minutes: 10
poll_seconds: 10

auto_heal: false
max_restarts: 3
heal_delay_seconds: 10
heal_reset_minutes: 30
history_retention_days: 30
history_max_rows: 5000

notify:
  telegram:
    token: "${TG_TOKEN}"
    chat_id: "${TG_CHAT_ID}"
  # discord:
  #   webhook_url: "${DISCORD_WEBHOOK}"
```

Any `${VARIABLE}` is resolved from the environment at load time, which keeps the
file safe to commit. The file is validated when it is read: a mistake produces a
clear message instead of a crash later.

The tool works with no configuration file at all.

The restart budget is stored in SQLite, so it survives a daemon restart and is
cleared only after the container stays healthy for `heal_reset_minutes`.
History is bounded by both age and row count. Failed Telegram or Discord
deliveries are queued and retried with exponential backoff, independently for
each channel.

---

## Auto-heal

Set `auto_heal: true` and a container that crashed or became unhealthy is
restarted automatically. The number of attempts is capped, so a container that
is genuinely broken is not restarted forever. When the budget is used up you get
an alert saying so.

---

## Architecture

```
Docker Engine  <--- docker.sock --->  adapters/docker_adapter
                                            |
              +--------------+--------------+------------------+
              |              |              |                  |
   application/monitoring  application/alerting  application/healing
              |              |              |                  |
              |              |      application/audit  application/log_scan
              |              |              |                  |
              +--------------+--------------+------------------+
                            |
                   ports/ (protocols)
                            |
        +-------------------+-------------------+
        |                   |                   |
  adapters/sqlite_store  adapters/http_notifier   domain/
```

The `domain` package holds the business rules and has no I/O at all, which is
what makes the core logic testable without Docker running. The `ports` package
defines the interfaces. The `adapters` are the only place that talks to Docker,
SQLite or the network.

---

## Development

```bash
git clone https://github.com/Raihanroo/Docker_Watch.git
cd Docker_Watch
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

ruff check .          # lint
ruff format .         # format
mypy src              # strict type check
bandit -r src         # security scan
pytest -q             # tests
```

Every one of these runs in CI on every push, across Python 3.10 to 3.13.
CI also runs Python 3.12 on Windows and macOS, plus an opt-in live Docker
end-to-end suite on Ubuntu.

Run the live Docker suite locally with:

```bash
DWATCH_LIVE_DOCKER=1 pytest -q -m live_docker --no-cov
```

The suite creates only containers carrying the `dwatch-e2e=true` label and
removes them after each test.

Install the git hooks once so the same checks run before each commit:

```bash
pre-commit install
```

---

## Documentation

| Document | Description |
| --- | --- |
| [Docker_Watch_Project_Plan.pdf](Docker_Watch_Project_Plan.pdf) | The project plan: goals, architecture and the layered design of the tool. |
| [Docker_Watch_Build_Guide_Bangla.pdf](Docker_Watch_Build_Guide_Bangla.pdf) | The build guide in Bangla, covering the environment setup and running the tool. |
| [Docker_Watch_Guide.pdf](Docker_Watch_Guide.pdf) | The complete guide: Discord setup, live alert test, demo preparation and PyPI release. |

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Commit messages follow the
Conventional Commits style: `feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`.

## Security

Please do not report vulnerabilities in public issues. See
[SECURITY.md](SECURITY.md).

## License

MIT, see [LICENSE](LICENSE).
