"""Developer-facing reference architecture, rendered entirely with FastHTML."""
from fasthtml.common import (
    A, Code, Details, Div, Footer, H1, H2, H3, Li, P, Pre, Section,
    Span, Summary, Table, Tbody, Td, Th, Thead, Tr, Ul,
)

from components.layout import page

REPO = "https://github.com/lgs/fasthtml-on-iii"


def source_link(label, path=""):
    return A(label, href=f"{REPO}/blob/main/{path}" if path else REPO)


def worker(name, language, responsibility, invocation):
    return Details(
        Summary(Span(name, cls="worker-name"), Span(language, cls="worker-language")),
        P(responsibility), Pre(Code(invocation)), cls="worker-node",
    )


def landing_page(csrf, email=None):
    def access_actions():
        if email:
            return Div(A("Open dashboard", href="/dashboard", cls="landing-button"),
                       A("View source on GitHub ↗", href=REPO, cls="landing-button landing-button-secondary"), cls="landing-actions")
        return Div(A("Create account", href="/signup", cls="landing-button"),
                   A("Sign in", href="/login", cls="landing-button landing-button-secondary"),
                   A("View source on GitHub ↗", href=REPO, cls="landing-button landing-button-secondary"), cls="landing-actions")

    hero = Section(
        Div(
            P(Span(cls="landing-dot"), "FastHTML × iii · REFERENCE APPLICATION", cls="landing-eyebrow"),
            H1("FastHTML at the Edge.", Span("Decomposed Workers at the Core.")),
            P("Try a live task manager built with FastHTML, HTMX and the iii execution engine. "
              "Explore how Python presentation, TypeScript domain workers and a transactional outbox work together without a custom internal REST gateway.", cls="landing-lead"),
            access_actions(),
            P("Open registration · your own workspace", cls="landing-caption") if not email else P("Welcome back. Your workspace is ready.", cls="landing-caption"),
            A("View System Architecture Blueprint ↓", href="#architecture",
              cls="inline-flex min-h-11 items-center text-sm font-medium underline underline-offset-4"),
            cls="landing-hero-copy",
        ),
        Div(
            Div(Span("ONE REQUEST, END TO END"), Span("01 / CREATE TASK"), cls="terminal-bar"),
            Div(P("Browser + HTMX", cls="request-browser"),
                P("↓ HTTPS", cls="request-arrow"),
                Div(Span("http", cls="request-tag"), "Public ingress → ui::http_entry", cls="request-step"),
                P("↓", cls="request-arrow"),
                Div(Span("ui", cls="request-tag"), "FastHTML · session + CSRF checks", cls="request-step"),
                P("↓ iii invocation", cls="request-arrow"),
                Div(Span("tasks", cls="request-tag"), "Task + command + outbox → PostgreSQL", cls="request-step"),
                P("↳ Queue → audit worker", cls="request-async"), cls="request-body"),
            Div(Span("HTML fragment → browser"), Span("Synchronous result / durable side effects"), cls="terminal-bottom"),
            cls="landing-terminal", aria_label="Task creation request path",
        ), cls="landing-hero",
    )
    proof = Div(*[Div(Span(value), P(label)) for value, label in (
        ("10", "illustrated capabilities"), ("2", "application languages"),
        ("5 + 5", "app + core registry workers"), ("0", "custom internal REST gateways"),
    )], cls="landing-proof", aria_label="Architecture at a glance")
    architecture = Section(
        P("01 / THE COMPOSITION", cls="landing-eyebrow"),
        H2("Ten capabilities. One execution fabric."),
        P("The UI renders HTML. Domain workers own decisions. Registry workers provide infrastructure. "
          "Expand a worker to inspect its role and a representative function.", cls="landing-section-intro"),
        Div(
            Div(Span("BROWSER"), Span("HTTPS → http → ui"), cls="runtime-ingress"),
            Div(H3("iii execution engine"), P("Function invocation · queue delivery · committed-event replay"), cls="runtime-engine"),
            Div(
                Div(P("APPLICATION WORKERS", cls="worker-group-label"),
                    worker("ui", "Python / FastHTML", "Renders pages and HTMX fragments; verifies browser sessions and CSRF before invoking domain functions.", 'await call("tasks::list", {"session_id": session_id, ...})'),
                    worker("tasks", "TypeScript", "Owns task commands, idempotency and transactional outbox writes. Identity comes from a verified session.", "tasks::create"),
                    worker("auth", "TypeScript", "Verifies passwords and authoritative sessions; owns rate limiting and open account registration.", "auth::login → auth::verify → auth::logout"),
                    worker("audit", "TypeScript", "Consumes durable audit events with queue retry and dead-letter handling.", "Outbox → queue → audit → database"),
                    worker("stream-edge", "TypeScript", "Authenticates SSE requests and replays committed tenant events. Dashboard live updates are not yet connected.", "GET /events-sse")),
                Div(P("REGISTRY WORKERS", cls="worker-group-label"),
                    worker("database", "PostgreSQL / SQLite", "Provides managed PostgreSQL in iii Cloud and SQLite locally. Task, command and outbox records commit together.", "database::beginTransaction → commitTransaction"),
                    worker("state", "Session state", "Stores authoritative session records and rate counters; session expiry is enforced on reads.", "state::get · state::set · state::delete"),
                    worker("queue", "Durable delivery", "Delivers background work with retries and dead-letter recovery.", "Durable delivery → retry → dead letter → redrive"),
                    worker("cron", "Scheduling", "Schedules recovery sweeps for incomplete domain and outbox work.", "Scheduled recovery → outbox processing"),
                    worker("http", "HTTP ingress", "Accepts browser traffic and relays requests into the FastHTML worker.", "ui::http_entry")), cls="worker-columns"),
            cls="runtime-map",
        ),
        P("These are capability boundaries. The cloud deployment uses managed PostgreSQL, state and queue resources; local development uses SQLite.", cls="landing-caption"),
        id="architecture", cls="landing-section scroll-mt-28",
    )
    pillars = Section(
        P("02 / THE ENGINEERING PAYOFF", cls="landing-eyebrow"),
        H2("Clear boundaries. Less integration glue. Recoverable background work."),
        Div(*[Div(Span(number, cls="pillar-number"), H3(title), P(copy), cls="landing-pillar") for number, title, copy in (
            ("01", "Keep presentation separate from domain rules.", "FastHTML renders pages; HTMX updates fragments. The UI invokes domain workers through iii rather than a custom internal REST gateway, keeping task rules out of route handlers and making ownership easier to follow."),
            ("02", "Commit changes. Retry audit delivery.", "Task mutations, command records and outbox events commit in one database transaction. Queued audit delivery runs separately, with retries and recovery sweeps—so a failed delivery can be retried without repeating the task mutation."),
            ("03", "Choose languages by responsibility.", "Python owns presentation; TypeScript owns authentication and domain logic. Five registry workers provide storage, state, queues, scheduling and HTTP ingress—an inspectable example of capability composition without implementing every platform service yourself."),
        )], cls="landing-pillars"), cls="landing-section",
    )
    comparison = Section(
        P("03 / THE TRADEOFFS", cls="landing-eyebrow"), H2("Service boundaries, with a compact deployment."),
        P("These are common deployment patterns, not guarantees about every monolith or service architecture.", cls="landing-section-intro"),
        Div(Table(
            Thead(Tr(*[Th(label, scope="col") for label in ("Concern", "Single-process app", "Separate services", "TaskFlow today")])),
            Tbody(*[Tr(Th(row[0], scope="row"), *[Td(cell) for cell in row[1:]]) for row in (
                ("Internal calls", "In-process methods", "Network APIs / RPC", "iii worker functions"),
                ("Presentation", "Framework of choice", "Framework of choice", "FastHTML + HTMX"),
                ("Side effects", "App-managed jobs", "Queue + service consumers", "Outbox + durable queue"),
                ("Storage", "Application choice", "Shared or per-service", "Tenant-scoped PostgreSQL (SQLite locally)"),
                ("Failure boundary", "Application process", "Service / infrastructure", "Managed worker groups; shared resources"),
            )])), cls="landing-table-scroll", role="region", aria_label="Architecture comparison", tabindex="0"),
        cls="landing-section",
    )
    start = Section(
        Div(P("04 / EXPLORE IT YOURSELF", cls="landing-eyebrow"), H2("Inspect the architecture. Try the sandbox. Run it locally."),
            P("Follow a request through the ten-worker runtime, then explore the repository and use the "
              "locked worker composition to explore the stack locally."),
            Div(source_link("Architecture blueprint ↗", "docs/ARCHITECTURE.md"),
                source_link("Local setup ↗", "README.md"), cls="landing-resource-links")),
        Div(H3("Test the live sandbox"),
            P("Create an account with email and password, or use GitHub when configured. Start managing tasks in your own workspace." if not email else "Return to your workspace to manage tasks."),
            access_actions(),
            P("scrypt password hashing · rate-limited login · CSRF-protected mutations", cls="landing-caption"), cls="landing-access"),
        cls="landing-start landing-section", id="get-started",
    )
    notes = Section(
        H2("Built to inspect, including the limits."),
        Ul(Li("Local setup targets iii 0.28.x; all five app workers use iii SDK 0.28.0 with exact dependency locks. The Python UI uses FastHTML 0.15.5. Registry artifacts are locked independently."),
           Li("First-party password authentication with scrypt; authoritative sessions support revocation."),
           Li("Single-replica iii Cloud application backed by PostgreSQL. Horizontal scaling, failover and load behaviour remain unvalidated."),
           Li("Committed-event SSE replay exists; the dashboard does not yet consume it.")),
        source_link("Read the operational documentation ↗", "docs/deployment/DEPLOYMENT.md"), cls="landing-notes",
    )
    footer = Footer(Span("TaskFlow / FastHTML × iii"),
                    Div(A("About", href="/about"), source_link("Source"), A("FastHTML", href="https://www.fastht.ml/"), A("iii.dev", href="https://iii.dev/")), cls="landing-footer")
    return page("Build decomposed web apps without a custom internal REST layer.",
                Div(hero, proof, architecture, pillars, comparison, start, notes, footer, cls="landing"), active="home", email=email, csrf=csrf)
