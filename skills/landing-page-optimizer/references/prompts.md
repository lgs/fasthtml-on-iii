# Reusable invocations

These are prompts for the skill, not new slash commands or shell flags.

## Full optimization

> Use $landing-page-optimizer in optimize mode on [URL] and [repository/page path].
> Audience: [who]. Traffic intent: [where they come from, if known].
> Primary goal: [specific reachable outcome]. Evidence: [product docs, source, analytics if available].
> Audit the existing page, verify claims, propose a focused conversion strategy, implement it in the current stack, and validate desktop/mobile behavior. Use specialist agents where useful and permitted. Keep production unchanged unless separately authorized.

## Refactor feature copy

> Use $landing-page-optimizer in copy mode. Refactor only [hero/features/trust/CTA] for [audience] to encourage [action]. Verify feature claims in [sources]. Show mechanism, benefit and proof without unsupported promises. Apply the copy to the existing component. Preserve layout, forms and auth behavior.

## Audit without editing

> Use $landing-page-optimizer in audit mode on [URL/path]. Evaluate offer clarity, intent match, proof, CTA friction, mobile usability and measurement gaps. Separate observations from hypotheses. Rank the most useful changes. We have no analytics; do not estimate conversion lift. Do not modify application code.

## Evaluate supplied funnel data

> Use $landing-page-optimizer in measure mode. Analyze [aggregate data path] for [defined population/window]. Primary outcome: [event]. Check denominator, attribution, duplicates and missing data before interpreting results. Identify bottlenecks and propose a test; distinguish causal evidence from observational differences. Do not install tracking.

## UX/design only

> Use $landing-page-optimizer in design mode to restructure [scope]. Keep [brand/stack constraints]. Produce a mobile-first section plan, CTA hierarchy and an annotated wireframe. Explain which visitor question each section answers. Do not edit application code.

## Measurement implementation

> Use $landing-page-optimizer to implement the agreed event contract using [existing analytics stack]. Track fixed CTA identifiers and server-confirmed outcomes, preserve existing consent behavior, and exclude credentials and form values. Verify event emission and receipt. Do not add a new vendor or deploy.

## Another LLM engine

Load `SKILL.md` as task instructions and make its linked files available at their relative paths. Select the relevant references rather than pasting every file. Supply the repository or page export and permitted tool access. Ask the engine to follow the workflow and provide the same deliverables; do not assume it has filesystem, browsing, agent-spawning or browser-testing tools.

If it cannot delegate, execute the professional roles sequentially and label that accurately. If it cannot edit source, return a copy deck and concrete patch guidance. If it cannot browse/render, identify the missing verification rather than inventing page observations. Skill syntax/discovery differs across engines; ordinary instructions still work.

## Minimal reusable brief

```text
Page URL / source:
Product evidence / official docs:
Audience and incoming intent:
Offer and main objection:
Primary conversion and eligible visitor:
Secondary action:
Mode and sections in scope:
Brand / stack / access constraints:
Analytics or research available (none is acceptable):
Requested artifacts:
Deployment authorization, if any:
```

Missing optional fields need not block progress. Explain reasonable assumptions; ask only about choices that materially change the task.
