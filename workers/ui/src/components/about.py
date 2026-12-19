"""About copy is kept verbatim; presentation uses the landing page stylesheet."""
from pathlib import Path
import re

from fasthtml.common import A, Article, Div, Figcaption, Figure, Footer, H1, H2, H3, Img, Li, P, Pre, Section, Ul

from components.layout import page
from diagram_assets import DIAGRAM_PATHS

ABOUT_TEXT = Path(__file__).with_name("about.md").read_text(encoding="utf-8")
_DOC_LINKS = {
    "iii engine": "https://iii.dev/docs/understanding-iii/engine",
    "iii Engine documentation": "https://iii.dev/docs/understanding-iii/engine",
    "iii Cloud": "https://cloud.iii.dev/",
}
_DOC_PATTERN = re.compile("(" + "|".join(re.escape(term) for term in _DOC_LINKS) + ")")
_SUBHEADINGS = {
    "Browser interaction", "Application composition", "Platform capabilities",
    "Identity and authorisation", "CSRF protection", "Browser security", "Registration",
    "Demonstrated", "Still limited or incomplete", "What is especially strong",
    "The architecture proves the real thesis", "The boundaries are unusually explicit",
    "It avoids internal HTTP theatre", "It demonstrates polyglot composition",
    "It treats failure semantics seriously", "The major architectural constraint",
}

_DIAGRAMS = {
    "The auth worker owns": (
        "architecture", 3502, 1334,
        "Browser requests pass through the HTTP worker and iii engine to the UI, auth, tasks, audit, cron and stream-edge workers, with shared state, database and queue resources.",
        "Application architecture",
        "Logical worker responsibilities and their connections through the iii engine.",
    ),
    "Task commands, mutations and outbox records": (
        "commands", 2856, 2256,
        "A CSRF-protected task command is authenticated and committed atomically with its outbox event. An observer and recovery sweeps dispatch event IDs to audit, which persists and acknowledges matching content.",
        "Task command lifecycle",
        "Synchronous command processing and asynchronous audit delivery, including idempotent retries and acknowledgement.",
    ),
    "Production runs on iii Cloud": (
        "deployment", 2530, 1496,
        "Local Linux runs iii Compose, a libkrun UI VM and SQLite; iii Cloud runs managed ingress, engine and container groups with PostgreSQL, Redis and RabbitMQ.",
        "Local and cloud deployment topology",
        "The same application contracts across separate local and cloud environments. The cloud topology reflects the documented deployment evidence.",
    ),
    "The authenticated SSE endpoint exists": (
        "replay", 2107, 2634,
        "Stream-edge verifies an opaque session token, polls committed events for the verified tenant and sends SSE frames through the response channel. Clients reconnect with their last received cursor.",
        "Authenticated SSE cursor replay",
        "Session verification, bounded SQL replay, stream rotation and cursor-based reconnection.",
    ),
}


def documentation_links(text):
    return [A(part, href=_DOC_LINKS[part]) if part in _DOC_LINKS else part
            for part in _DOC_PATTERN.split(text)]


def diagram_figure(key, width, height, alt, title, caption):
    path = DIAGRAM_PATHS[key]
    return Figure(
        Img(src=path, alt=alt, width=width, height=height),
        Figcaption(
            P(title, cls="about-diagram-title"),
            P(caption),
            A("Open full-size diagram", href=path, aria_label=f"Open full-size {title.lower()} diagram"),
        ),
        cls="about-diagram",
    )


def about_page(csrf, email=None):
    sections = []
    content = []

    def flush():
        if content:
            sections.append(Section(*content, cls="landing-section"))
            content.clear()

    # Split headings before paragraphs so adjacent headings retain their order.
    chunks = re.split(r"(?m)^(What this repository is|The short version|\d+\. [^\n]+|Explore the experiment|"
                      + "|".join(re.escape(s) for s in sorted(_SUBHEADINGS)) + r")$", ABOUT_TEXT)
    for chunk in chunks:
        text = chunk.strip("\n")
        if not text:
            continue
        if text == "What this repository is":
            content.append(H1(text))
        elif text in {"The short version", "Explore the experiment"} or re.match(r"^\d+\. ", text):
            flush()
            content.append(H2(*documentation_links(text)))
        elif text in _SUBHEADINGS:
            content.append(H3(text))
        else:
            for paragraph in re.split(r"\n\s*\n", text):
                lines = paragraph.splitlines()
                if any(marker in paragraph for marker in ("\n  |", "\n   |", "\n       |", "├──", "\t", "\n+ one", "\n  --", "\n  python")) or paragraph.startswith(("FastHTML ->", "FastHTML worker ->", "Terminal 1:", "Terminal 2:")):
                    content.append(Div(Pre(paragraph), cls="runtime-map landing-table-scroll"))
                elif len(lines) > 1:
                    content.append(Ul(*(Li(line) for line in lines)))
                else:
                    content.append(P(*documentation_links(paragraph), cls="landing-section-intro"))
                    for prefix, diagram in _DIAGRAMS.items():
                        if paragraph.startswith(prefix):
                            content.append(diagram_figure(*diagram))
    flush()
    return page(
        "About", Article(*sections, cls="landing"),
        Footer(A("TaskFlow", href="/"), Div(A("Open dashboard", href="/dashboard") if email else A("Create account", href="/signup"), A("Sign in", href="/login") if not email else None, A("View source on GitHub ↗", href="https://github.com/lgs/fasthtml-on-iii")), cls="landing landing-footer"),
        active="about", email=email, csrf=csrf,
    )
