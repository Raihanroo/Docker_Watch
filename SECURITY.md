# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |
| < 0.1 | No |

## Reporting a Vulnerability

Please do not open a public issue for a security problem.

Report it privately through GitHub's security advisory form:

1. Go to <https://github.com/Raihanroo/Docker_Watch/security/advisories/new>
2. Describe the issue, the version affected and how to reproduce it.
3. You will get an acknowledgement within 72 hours.

We aim to confirm the issue and publish a fix within 14 days. We will credit
you in the advisory unless you prefer to stay anonymous.

## Scope

Docker Watch reads the Docker socket and can restart containers. Issues that
qualify include:

- Credentials leaking into logs, alert messages, error output or the SQLite
  history database.
- Command injection through container names, configuration values or webhook
  URLs.
- The configuration file being written with a weaker permission than intended.
- The daemon following symlinks into a directory it should not touch.

Issues that are out of scope:

- Running Docker Watch as root.
- A writable Docker socket, which already means full control of the host.
- Denial of service by pointing the tool at a hostile Docker daemon.

## How the Project Handles Secrets

- Tokens and webhook URLs are never written to disk by the tool. The default
  configuration file contains `${VARIABLE}` placeholders that are resolved
  from the environment at load time.
- Every alert body and every error message passes through the redaction layer
  in `docker_watch.security`, which masks Telegram tokens, Discord webhook
  secrets, GitHub tokens, AWS keys and Slack tokens.
- The repository ships a secret scanner (`scripts/scan_secrets.py`) that runs
  as a pre-commit hook and blocks commits containing credentials.
- GitHub Actions runs a Gitleaks scan over the full history.
- The built wheel and sdist are inspected before release to confirm they
  contain no secrets.

## Reporting Scope

The project is pre-1.0. Breaking changes to the configuration format are
possible between minor versions, and the changelog records them.
