# TaskFlow: worked example

This records the originating redesign on 2026-10-18. Recheck source and live behavior before reusing these facts; the example does not establish today’s deployment state.

## Inputs and diagnosis

The user supplied a detailed architectural summary, the FastHTML reference at https://www.fastht.ml/docs/llms-ctx.txt, the existing VPS page, and suggested marketing copy. The goal was to make the engineering value visible to senior developers and architects.

The original live page led with a large authentication flowchart. Product source showed a FastHTML UI participating as an iii worker, with ten production capabilities and invitation-based access. The page’s strongest differentiator was the composition model; the task manager was the reference workload.

The supplied suggestions were useful hypotheses, not a verified copy deck:

| Suggested claim | Evidence boundary | Better decision |
| --- | --- | --- |
| Instant isolated sandbox | Demo users shared `t-demo`; public pilot used invitations | Source/architecture exploration, then truthful hosted access |
| Ten isolated workers | Capabilities shared the production container/engine/volume | Separate capability ownership without fault-isolation claims |
| Indestructible side effects / zero loss | Outbox transaction, queue retries and recovery existed | Explain the mechanism and recovery behavior |
| Type-safe internal invocation | Worker schemas existed; compile-time guarantees across languages were not established | Direct worker functions with explicit contracts |
| Production-ready/highly scalable | Single replica/SQLite; failover/load unvalidated | Production-shaped reference with explicit operating limits |

## Sequence that produced the patch

1. Read repository instructions and identify the landing component, shared layout, auth routes, maintained/served CSS and test project.
2. Read the linked FastHTML documentation. Inspect the public page and compare with local source.
3. Check the repo’s actual authentication and domain boundaries rather than implementing the supplied auto-provisioning pitch.
4. Select architecture/source exploration as the immediate public action; retain sign-in and invitation-based signup for hosted access.
5. Write the hero: “FastHTML at the edge. Functions at the core.” Explain the internal function composition in the supporting copy.
6. Build a native expandable ten-worker map and request trace, followed by engineering benefits, a fair comparison, next steps and limits. This is an explanatory map, not live telemetry.
7. Keep FastHTML/FastTags and CSS. Use native `details`/`summary`, without adding a frontend framework or interactive-canvas dependency.
8. Update stale landing expectations while retaining CSRF and protected-route coverage. Validate the authenticated dashboard separately from the public home.
9. Run the suite from `workers/ui`, the package containing the locked dependencies. In that run: 31 passed, 8 deselected. This is historical evidence, not a promise for future runs.
10. Render browser previews at desktop, 390px and 320px widths; check page overflow and disclosure behavior. Injected-CSS previews validated layout, not the production relay, full CSP behavior or conversion lift.
11. Inspect screenshots and deliver a local patch and previews. No deployment was performed during that redesign turn.

## Project paths to rediscover/verify

- `workers/ui/src/components/landing.py`: page composition.
- `workers/ui/src/components/layout.py`: shared shell/assets.
- `workers/ui/src/routes/index.py`: public home and protected dashboard.
- `workers/ui/src/routes/login.py`: login and invitation-based signup UI.
- `workers/ui/styles/landing.css` and `workers/ui/static/landing.css`: check the maintained/build relationship before edits.
- `workers/ui/src/main.py`: HTTP relay bindings; adding a static file alone may not expose it through ingress.
- `tests/test_landing.py`: public/authenticated behavior coverage.
- `docs/ARCHITECTURE.md` and deployment docs: architecture evidence and release constraints.

Validate asset URLs and CSP through the application when changing delivery. Preserve the existing Compose daemon and namespace ownership. Landing work should not restart or deploy infrastructure unless that is part of the authorized task.

## What generalizes

Read product truth → reconcile claims → choose a reachable visitor action → translate mechanisms into benefits → compose copy and layout → implement in place → validate → measure later with real data.

What does not generalize: worker count, iii/FastHTML, invitation access, chosen headline, green palette, comparison table, test counts, or the need for an architecture diagram.
