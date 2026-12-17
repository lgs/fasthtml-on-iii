"""About copy is kept verbatim; presentation uses the landing page stylesheet."""
from pathlib import Path
import re

from fasthtml.common import A, Article, Div, Footer, H1, H2, H3, Li, P, Pre, Section, Ul

from components.layout import page

ABOUT_TEXT = Path(__file__).with_name("about.txt").read_text(encoding="utf-8")
_SUBHEADINGS = {
    "Browser interaction", "Application composition", "Platform capabilities",
    "Identity and authorisation", "CSRF protection", "Browser security", "Registration",
    "Demonstrated", "Still limited or incomplete", "What is especially strong",
    "The architecture proves the real thesis", "The boundaries are unusually explicit",
    "It avoids internal HTTP theatre", "It demonstrates polyglot composition",
    "It treats failure semantics seriously", "The major architectural constraint",
}


def about_page(csrf, email=None):
    sections = []
    content = []

    def flush():
        if content:
            sections.append(Section(*content, cls="landing-section"))
            content.clear()

    # Split headings before paragraphs so adjacent headings retain their order.
    chunks = re.split(r"(?m)^(What this repository is|The short version|\d+\. [^\n]+|Final explanation|"
                      + "|".join(re.escape(s) for s in sorted(_SUBHEADINGS)) + r")$", ABOUT_TEXT)
    for chunk in chunks:
        text = chunk.strip("\n")
        if not text:
            continue
        if text == "What this repository is":
            content.append(H1(text))
        elif text in {"The short version", "Final explanation"} or re.match(r"^\d+\. ", text):
            flush()
            content.append(H2(text))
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
                    content.append(P(paragraph, cls="landing-section-intro"))
    flush()
    return page(
        "About", Article(*sections, cls="landing"),
        Footer(A("TaskFlow", href="/"), Div(A("Open dashboard", href="/dashboard") if email else A("Create account", href="/signup"), A("Sign in", href="/login") if not email else None, A("View source on GitHub ↗", href="https://github.com/lgs/fasthtml-on-iii")), cls="landing landing-footer"),
        active="about", email=email, csrf=csrf,
    )
