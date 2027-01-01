"""Generate the current Docker Watch operations and release guide as a PDF."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "Docker_Watch_Guide.pdf"
REPOSITORY_URL = "https://github.com/Raihanroo/Docker_Watch"
VERIFIED_COMMIT = "2cd47d5"
VERIFIED_CI_RUN = "53180835223"


def build_styles() -> dict[str, ParagraphStyle]:
    """Return the document styles."""
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "GuideTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=23,
            leading=28,
            textColor=colors.HexColor("#17324D"),
            alignment=TA_CENTER,
            spaceAfter=8,
        ),
        "subtitle": ParagraphStyle(
            "GuideSubtitle",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=11,
            leading=16,
            textColor=colors.HexColor("#4A5568"),
            alignment=TA_CENTER,
            spaceAfter=18,
        ),
        "h1": ParagraphStyle(
            "GuideH1",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=17,
            leading=21,
            textColor=colors.HexColor("#17324D"),
            spaceBefore=12,
            spaceAfter=8,
        ),
        "h2": ParagraphStyle(
            "GuideH2",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#1F6F8B"),
            spaceBefore=9,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "GuideBody",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9.2,
            leading=13.4,
            textColor=colors.HexColor("#20242A"),
            spaceAfter=6,
        ),
        "bullet": ParagraphStyle(
            "GuideBullet",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9.2,
            leading=13.4,
            leftIndent=13,
            bulletIndent=3,
            spaceAfter=3,
        ),
        "code": ParagraphStyle(
            "GuideCode",
            parent=base["Code"],
            fontName="Courier",
            fontSize=7.4,
            leading=10.2,
            leftIndent=7,
            rightIndent=7,
            borderColor=colors.HexColor("#CBD5E1"),
            borderWidth=0.5,
            borderPadding=7,
            backColor=colors.HexColor("#F4F7FA"),
            spaceBefore=4,
            spaceAfter=8,
        ),
        "small": ParagraphStyle(
            "GuideSmall",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#5B6470"),
        ),
    }


def paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    """Create a paragraph while keeping reportlab imports localized."""
    return Paragraph(text, style)


def bullets(items: list[str], styles: dict[str, ParagraphStyle]) -> list[Paragraph]:
    """Create a bullet list."""
    return [Paragraph(item, styles["bullet"], bulletText="•") for item in items]


def code(text: str, styles: dict[str, ParagraphStyle]) -> Preformatted:
    """Create a code block."""
    return Preformatted(text.strip("\n"), styles["code"])


def table(
    rows: list[list[str]],
    styles: dict[str, ParagraphStyle],
    widths: list[float] | None = None,
) -> Table:
    """Create a wrapped table with a consistent style."""
    converted = [[paragraph(cell, styles["small"]) for cell in row] for row in rows]
    result = Table(converted, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324D")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#B8C4D0")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FA")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return result


def add_page_number(canvas: Canvas, document: SimpleDocTemplate) -> None:
    """Draw the footer and page number."""
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#5B6470"))
    canvas.drawString(18 * mm, 10 * mm, "Docker Watch operations and release guide")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {document.page}")
    canvas.restoreState()


def build_story() -> list[object]:
    """Build the PDF content."""
    styles = build_styles()
    story: list[object] = [
        paragraph("Docker Watch (dwatch)", styles["title"]),
        paragraph(
            "Operations, live verification and release guide<br/>"
            "Prepared by Raihan Islam · 1 January 2027",
            styles["subtitle"],
        ),
        paragraph(
            "This guide reflects the repository state after the production-hardening work. "
            "It replaces the older guide that described commit e44fe58, 221 tests, sequential "
            "statistics and a 0.1.1 release recommendation.",
            styles["body"],
        ),
        paragraph("Verified project state", styles["h1"]),
        table(
            [
                ["Item", "Verified state"],
                ["Repository", f"{REPOSITORY_URL} at commit {VERIFIED_COMMIT}"],
                ["CI", f"Run {VERIFIED_CI_RUN} completed successfully"],
                ["Quality", "Ubuntu Python 3.10–3.13, Windows and macOS-15 passed"],
                ["Additional gates", "Live Docker, dependency audit and secret scan passed"],
                [
                    "Distribution",
                    "Build, strict twine check, py.typed and artefact secret scan passed",
                ],
                ["Local tests", "289 passed and 9 live-Docker tests skipped in the default suite"],
                ["Coverage", "88.72% locally; project gate is 85%"],
                ["Release version", "0.2.0 prepared; not yet published"],
            ],
            styles,
            [38 * mm, 132 * mm],
        ),
        Spacer(1, 7),
        paragraph(
            "The successful CI run is available at "
            f"{REPOSITORY_URL}/actions/runs/{VERIFIED_CI_RUN}. A green CI run proves the "
            "repository gates; it does not prove that PyPI publishing has been configured or used.",
            styles["body"],
        ),
        paragraph("What is complete", styles["h1"]),
        *bullets(
            [
                "Daemon startup uses a lock, readiness validation, PID identity checks and verified termination.",
                "Startup reconciliation, durable heal budgets, shutdown-aware delays and timer cleanup are implemented.",
                "Daemon logs rotate, SQLite history is bounded and notification retries are independent per channel.",
                "dwatch logs --all --follow, foreground logging and validated history filters are implemented.",
                "Container statistics use a bounded ThreadPoolExecutor with eight workers.",
                "dwatch history supports --24h, --7d, --days, --container and --kind.",
                "The README includes docs/demo.svg, generated from three disposable labelled containers.",
                "The release workflow runs the complete reusable CI gate before it can publish.",
            ],
            styles,
        ),
        paragraph("Safety", styles["h2"]),
        paragraph(
            "Use only disposable containers carrying the label <b>dwatch-e2e=true</b>. Never stop, "
            "kill or restart a real application container. Never place bot tokens, webhook URLs or "
            "chat IDs in source, screenshots, issues or chat messages. Keep credentials in environment "
            "variables and use ${VARIABLE} placeholders in configuration.",
            styles["body"],
        ),
        PageBreak(),
        paragraph("Local verification", styles["h1"]),
        paragraph(
            "Run the normal gates from the repository root. These commands establish local quality; "
            "the remote workflow remains the release authority because it also covers all supported "
            "operating systems and the live Docker job.",
            styles["body"],
        ),
        code(
            """
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy src
.venv/bin/bandit -q -r src -c pyproject.toml --skip B101
.venv/bin/python -m pytest -q
""",
            styles,
        ),
        paragraph("Opt-in live Docker suite", styles["h2"]),
        paragraph(
            "The live suite needs a reachable Docker daemon. It creates only containers carrying "
            "dwatch-e2e=true and removes them after each test.",
            styles["body"],
        ),
        code(
            """
DWATCH_LIVE_DOCKER=1 .venv/bin/python -m pytest -q -m live_docker --no-cov
""",
            styles,
        ),
        paragraph("Clean package rehearsal", styles["h2"]),
        code(
            """
rm -rf /tmp/dwatch-dist /tmp/dwatch-clean
.venv/bin/python -m build --outdir /tmp/dwatch-dist
.venv/bin/python -m twine check --strict /tmp/dwatch-dist/*
python3 -m venv /tmp/dwatch-clean
/tmp/dwatch-clean/bin/pip install /tmp/dwatch-dist/*.whl
/tmp/dwatch-clean/bin/dwatch version
/tmp/dwatch-clean/bin/dwatch --help
/tmp/dwatch-clean/bin/dwatch history --help
""",
            styles,
        ),
        paragraph(
            "Expected: dwatch version prints dwatch 0.2.0. The wheel must include "
            "docker_watch/py.typed. The history help must show --days, --24h, --7d, --container and --kind.",
            styles["body"],
        ),
        paragraph("Live alert test", styles["h1"]),
        paragraph(
            "Use two terminals. Load credentials into the daemon terminal before starting it. "
            "Do not print the values. The test verifies delivery, cooldown and the durable heal limit.",
            styles["body"],
        ),
        code(
            """
# Terminal A
cd /home/raihan/Desktop/Docker_Watch
set -a; . ./.env; set +a
.venv/bin/dwatch daemon run

# Terminal B
docker run -d --label dwatch-e2e=true --name dwatch-smoke \\
  --restart=no alpine:3.20 sleep 600
docker kill dwatch-smoke
""",
            styles,
        ),
        paragraph(
            "The first non-zero exit should produce one crash alert on every configured channel. "
            "Start the same container and kill it again inside the configured cooldown to verify that "
            "a duplicate alert is suppressed.",
            styles["body"],
        ),
        code(
            """
docker start dwatch-smoke
sleep 2
docker kill dwatch-smoke
""",
            styles,
        ),
        paragraph("Durable auto-heal limit", styles["h2"]),
        paragraph(
            "Set auto_heal: true, max_restarts: 1 and a short heal_delay_seconds. Restart the daemon, "
            "then crash a fresh labelled container twice. The first crash should be healed. The second "
            "should exhaust the budget and leave the container exited. The budget is stored in SQLite, "
            "so restarting the daemon between the two crashes must not reset it.",
            styles["body"],
        ),
        code(
            """
docker rm -f dwatch-smoke-heal 2>/dev/null
docker run -d --label dwatch-e2e=true --name dwatch-smoke-heal \\
  --restart=no alpine:3.20 sleep 600
docker kill dwatch-smoke-heal
sleep 5
docker inspect --format '{{.State.Status}}' dwatch-smoke-heal
docker kill dwatch-smoke-heal
sleep 5
docker inspect --format '{{.State.Status}}' dwatch-smoke-heal
docker rm -f dwatch-smoke dwatch-smoke-heal
""",
            styles,
        ),
        PageBreak(),
        paragraph("History and logs", styles["h1"]),
        code(
            """
dwatch history --24h
dwatch history --7d
dwatch history --days 30 --container web --kind crash
dwatch logs web --errors
dwatch logs web --all --follow
""",
            styles,
        ),
        paragraph(
            "History rejects non-positive periods, unknown event kinds and conflicting --24h/--7d "
            "aliases. The logs --all --follow form streams every line and does not apply the error filter.",
            styles["body"],
        ),
        paragraph("Demo asset", styles["h1"]),
        paragraph(
            "docs/demo.svg is a Rich terminal rendering of dwatch top. It shows dwatch-demo-api, "
            "dwatch-demo-worker and dwatch-demo-cache, all running and labelled dwatch-e2e=true. "
            "The file contains no credentials. Its clip-path references are complete after the release "
            "asset repair, and the SVG is included in the source distribution and linked from README.md.",
            styles["body"],
        ),
        paragraph("Release process", styles["h1"]),
        paragraph(
            "Do not move or overwrite the existing v0.1.0 tag. The next release is 0.2.0 because the "
            "changes include substantial features and hardening. Publishing remains the final step and "
            "must happen only after TestPyPI and PyPI authentication are verified.",
            styles["body"],
        ),
        paragraph("1. Confirm release files", styles["h2"]),
        code(
            """
grep -n '^version' pyproject.toml
grep -n '__version__' src/docker_watch/__init__.py
grep -n '^## \\[0.2.0\\]' CHANGELOG.md
git tag --list --sort=version:refname
git status --short
""",
            styles,
        ),
        paragraph(
            "Both version declarations must be 0.2.0. The changelog must contain a dated 0.2.0 section. "
            "The working tree must contain only the intended release changes before committing.",
            styles["body"],
        ),
        paragraph("2. TestPyPI rehearsal", styles["h2"]),
        paragraph(
            "Create a TestPyPI account and an API token, then upload the already checked distributions. "
            "Use a token scoped only to the rehearsal project. Never commit the token or print it in logs.",
            styles["body"],
        ),
        code(
            """
python3 -m venv /tmp/dwatch-testpypi
/tmp/dwatch-testpypi/bin/pip install twine
TWINE_USERNAME=__token__ TWINE_PASSWORD='<testpypi-token>' \\
  /tmp/dwatch-testpypi/bin/twine upload \\
  --repository testpypi /tmp/dwatch-dist/*
python3 -m venv /tmp/dwatch-testpypi-install
/tmp/dwatch-testpypi-install/bin/pip install \\
  --index-url https://test.pypi.org/simple/ \\
  --extra-index-url https://pypi.org/simple/ docker-watch==0.2.0
/tmp/dwatch-testpypi-install/bin/dwatch version
""",
            styles,
        ),
        paragraph(
            "A successful upload and install are required. If TestPyPI reports that the version already "
            "exists, do not delete or overwrite it; prepare the next version instead.",
            styles["body"],
        ),
        paragraph("3. Configure PyPI authentication", styles["h2"]),
        paragraph(
            "Preferred: create a PyPI pending trusted publisher for project docker-watch, owner Raihanroo, "
            "repository Docker_Watch, workflow release.yml and environment pypi. The existing GitHub "
            "environment alone does not establish a trusted publisher. Alternative: add the repository "
            "secret PYPI_API_TOKEN so the workflow's explicit fallback can run.",
            styles["body"],
        ),
        paragraph("4. Commit, tag and publish", styles["h2"]),
        code(
            """
git add CHANGELOG.md README.md docs/demo.svg pyproject.toml \\
  src/docker_watch/__init__.py scripts/generate_guide.py \\
  Docker_Watch_Guide.pdf
git commit -m "chore(release): prepare v0.2.0"
git push origin main
git tag -a v0.2.0 -m "Release v0.2.0"
git push origin v0.2.0
gh run watch --repo Raihanroo/Docker_Watch --exit-status
""",
            styles,
        ),
        paragraph(
            "The tag triggers release.yml. It first runs the complete reusable CI workflow, verifies that "
            "v0.2.0, pyproject.toml and package __version__ agree, builds and checks both distributions, "
            "verifies py.typed, and only then attempts PyPI publication.",
            styles["body"],
        ),
        paragraph("5. Verify the public release", styles["h2"]),
        code(
            """
python3 -m venv /tmp/dwatch-public
/tmp/dwatch-public/bin/pip install docker-watch==0.2.0
/tmp/dwatch-public/bin/dwatch version
/tmp/dwatch-public/bin/dwatch --help
""",
            styles,
        ),
        paragraph(
            "Confirm that the command prints dwatch 0.2.0, the PyPI project page lists 0.2.0, and the "
            "GitHub release points to the same tag. Finally, record the release URL and verification "
            "results in the release notes without including credentials.",
            styles["body"],
        ),
        paragraph("Release checklist", styles["h1"]),
        table(
            [
                ["Gate", "Required result"],
                ["Version", "pyproject.toml, package __version__, changelog and tag all say 0.2.0"],
                ["Quality", "Ruff, strict mypy, Bandit and tests pass"],
                ["Platforms", "Ubuntu, Windows and macOS-15 CI jobs pass"],
                ["Live Docker", "Opt-in live suite passes"],
                ["Supply chain", "Dependency audit, secret scan and artefact checks pass"],
                ["Package", "sdist and wheel pass strict twine checks; wheel includes py.typed"],
                ["Clean install", "Wheel installs and dwatch version prints 0.2.0"],
                ["TestPyPI", "Upload and isolated install succeed"],
                ["PyPI authentication", "Trusted publisher or API-token fallback is configured"],
                ["Publication", "Release workflow, GitHub release and public install all succeed"],
            ],
            styles,
            [43 * mm, 127 * mm],
        ),
        Spacer(1, 9),
        KeepTogether(
            [
                paragraph("Important release boundary", styles["h2"]),
                paragraph(
                    "The repository and CI are release-ready, but a release is not complete until the "
                    "TestPyPI rehearsal, PyPI authentication, tag workflow, GitHub release and public "
                    "installation have each been observed successfully.",
                    styles["body"],
                ),
            ]
        ),
    ]
    return story


def main() -> None:
    """Generate the guide."""
    document = SimpleDocTemplate(
        str(OUTPUT),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title="Docker Watch Operations and Release Guide",
        author="Raihan Islam",
        subject="Docker Watch verification and release procedure",
    )
    document.build(build_story(), onFirstPage=add_page_number, onLaterPages=add_page_number)
    print(f"Generated {OUTPUT} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
