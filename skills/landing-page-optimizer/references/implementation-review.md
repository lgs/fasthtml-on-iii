# Implementation and review

## Before editing

Identify maintained source versus built assets and whether the public route matches the local version. Use existing framework components and routing conventions. Read official framework references when the implementation is unfamiliar; preserve server-rendered flows when they are the project’s choice. Do not rebuild a FastHTML app as a client SPA to change a landing page.

Check public asset routing, proxy/relay allowlists, cache policy, and CSP. A local static preview can bypass all four. Prefer existing CSS and native HTML interactions; an accessible `details` element may be enough for a technical explorer. Avoid adding decorative dependencies that complicate delivery.

## Acceptance checks proportional to scope

- CTA: points to the promised destination, meets access conditions, and works for relevant signed-in/signed-out states. Check anchors are real and not hidden beneath sticky navigation.
- Copy: published capabilities and numbers have sources; illustrative snippets are labeled/recognizable; current limitations are not erased by the headline.
- Layout: inspect actual desktop and narrow-mobile screenshots, including at least one constrained width such as 320px. Check long text, stacked CTAs, wrapped navigation and intentional table scrolling. Horizontal page overflow is a defect; a labeled scrolling comparison region can be intentional.
- Interaction: keyboard navigation, visible focus, meaningful names, semantic headings, form labels/errors, no traps, and useful content if optional scripts fail. An automated browser pass alone does not certify accessibility compliance.
- Contrast and motion: check foreground/background combinations and reduced-motion behavior when animation exists. Do not claim contrast validation if it was only guessed from appearance.
- Auth/forms: preserve CSRF, server-derived identity, protected routes, error handling, and invitation requirements. Update meaningful stale expectations when changing copy; do not delete security assertions to get green tests.
- Assets: use the real build where available; confirm referenced public assets are delivered through the application/ingress. A screenshot with injected CSS tests layout, not production asset serving.
- Performance: inspect resource additions and loading failures. If reporting timings or audit scores, give tool, conditions and limitations; lab results are not field conversion evidence.
- SEO for changed pages: appropriate title/description and heading structure; preserve index/canonical policy. Do not change a private pilot’s discoverability as incidental optimization.
- Repository: run required checks from the owning package directory and inspect the diff for accidental generated state or secrets. Test only behavior appropriate to the change; do not add tests that merely mirror every sentence.

## Independent review

Give the reviewer the brief, actual patch, raw evidence and preview, not a conclusion it must endorse. Require sources and reproducible problems. Resolve material blockers; distinguish untested concerns from confirmed bugs. The lead reconciles feedback and performs final relevant checks.

## Handoff

Provide local preview artifacts, changed paths, checks/results and unresolved limitations. State whether the work is only local, committed, published, or deployed. A mocked/offline browser check is not a live authenticated production journey. If deployment was requested, follow repository release/rollback procedures and existing authorization; this skill does not create a new mandatory approval gate.
