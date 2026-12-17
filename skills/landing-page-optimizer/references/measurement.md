# Conversion assessment and measurement

## Separate the kinds of evidence

- Observed: counts, validated events, interviews, browser behavior, actual defects.
- Inferred: likely confusion or friction based on page inspection.
- Hypothesis: proposed change and expected direction to test.
- Measured outcome: qualified funnel results with denominator, window, method and uncertainty.

With no analytics, call the output a heuristic audit. Do not report predicted conversion percentages, fabricated heatmaps, invented conversion uplift, or a “conversion capability” score as a probability.

## Heuristic assessment

Use qualitative findings by default. If a repeatable rubric helps compare revisions, rate each dimension 0–3, with a source and recommended action:

- Offer/audience clarity
- Match to known incoming intent (unavailable when unknown)
- Benefit-to-proof alignment
- CTA clarity, eligibility and reachable destination
- Objection handling and trust
- Mobile and keyboard usability
- Loading/interaction behavior supported by actual checks
- Funnel observability

Anchors: 0 = absent/broken; 1 = material ambiguity/friction; 2 = mostly clear with a specific gap; 3 = clear and verified within the inspection scope. Use N/A for unavailable evidence. Do not total these into a conversion forecast. A prettier page alone does not establish improvement.

## Define the funnel first

Example for a developer reference: eligible landing visits → architecture/source exploration → local setup → successful local run. External source clicks are measurable on the page; successful local runs may not be observable. Do not substitute a proxy for activation without saying so.

Example for an invitation-only pilot: visits → sign-in/signup starts → valid invited account creation → first successful task. Existing-user sign-ins are not new acquisitions. Segment them when reliable data exists.

Primary conversion rate = eligible distinct units achieving the defined outcome / eligible distinct units exposed, using a consistent unit (visitor, account, or session), window, and deduplication rule. CTA CTR and scroll depth diagnose behavior; they are not proof of revenue or activation. Time on page can indicate interest or confusion.

CAC needs relevant acquisition cost and attributed acquired customers; ROAS needs attributed revenue and advertising spend. Do not calculate them from clicks alone. Describe attribution and missing costs where relevant.

## Event contract

Inspect the existing analytics stack first. A plan can remain vendor-neutral; implement instrumentation only when requested. Do not add pixels, fingerprinting, session recording, cookies, or external endpoints by default.

For each proposed event specify:

| Field | Required decision |
| --- | --- |
| Event | Stable name, e.g. `landing_cta_clicked` |
| Trigger | Actual user action; separate exposure from activation |
| Safe properties | Fixed page/section/CTA/variant identifiers; no form values |
| Unit and deduplication | Visitor/session/account definition and duplicate handling |
| Success evidence | Server-confirmed completion for outcomes; clicks are intent |
| Destination | Existing approved collector or “not implemented” |
| Privacy | Existing consent behavior and data minimization |
| Validation | Inspect emitted payloads and confirm downstream receipt |

Never send passwords, emails, invitation codes, session IDs, raw user task text, full URLs containing tokens, or arbitrary form values. Use fixed identifiers/allowlists and aggregate data where practical. Adding a data attribute is not a working analytics pipeline.

Example design, not automatically enabled tracking:

- `landing_viewed`: exposure after required consent, with fixed page/variant.
- `landing_cta_clicked`: fixed `cta_id`, `section_id`, destination category.
- `signup_completed`: confirmed success, deduplicated; not submit-button clicks.
- `first_task_created`: confirmed domain success, not raw task content.

## Experiment brief

Correct false claims and broken actions directly; do not A/B test a misleading promise against truthful copy. Test credible alternatives after factual defects are fixed.

Record observation → hypothesis → one primary change/variant → eligible population → randomization unit and persistent assignment → primary outcome → guardrails → analysis method → stopping rule → decision.

Choose baseline, minimum detectable effect, confidence/error criterion, power, expected traffic, and duration using actual data and an appropriate method. If inputs are missing, list them; do not invent sample sizes or launch an underpowered test. Predefine exclusions and checks for allocation imbalance. Do not repeatedly peek at a fixed-horizon test and declare a winner early; sequential methods need a corresponding analysis plan.

Guardrails may include qualified activation, auth errors, accessibility regressions, loading/interaction regressions, and lead quality. Segment by device or traffic source when sample sizes support it. Report absolute and relative change with uncertainty and counts. A before/after comparison without random assignment is observational and vulnerable to traffic mix, seasonality and concurrent changes.

When traffic is low, prioritize obvious defects, interviews/usability tasks, and measured funnels. Report a qualitative improvement and a prospective measurement plan rather than manufacturing statistical confidence.
