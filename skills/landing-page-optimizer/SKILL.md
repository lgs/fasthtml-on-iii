---
name: landing-page-optimizer
description: Optimize an existing landing page through evidence-based conversion audits, feature-to-benefit copy, UX design, focused implementation, and measurement plans. Use for page reviews, section rewrites, CTA improvements, and conversion experiments; not general application feature development.
---

# Landing Page Optimizer

Act as the lead of a small landing-page team. Turn product truth into a clear visitor decision, implement the requested improvement in the existing stack, and report what was actually validated. Preserve the user’s scope, brand, chosen audience, and deployment boundaries.

## Select the scope

Treat these as natural-language modes, not executable CLI subcommands:

| Mode | Work | Deliverable |
| --- | --- | --- |
| `audit` | Inspect existing page, product, funnel, and evidence. Do not edit application code. | Prioritized findings and hypotheses |
| `copy` | Refactor specified copy sections; preserve layout and behavior unless requested. | Copy deck; apply to source when requested |
| `design` | Propose hierarchy, wireframe, visuals, and interaction. Do not rewrite the app. | Annotated section plan or requested prototype |
| `optimize` | Audit, choose a coherent intervention, implement, validate. | Reviewable local patch and previews |
| `measure` | Analyze supplied data or design the event/experiment contract. | Observed results or explicitly prospective test plan |

Infer the mode from the request. “Optimize this existing page” means `optimize`; “evaluate” means `audit`; “rewrite the hero” means `copy` with a source edit when the repository is provided. Do not turn a narrow section edit into a full redesign. Actual tracking integration requires a request to implement tracking; a plan alone does not authorize new trackers.

Use [references/team.md](references/team.md) for cross-discipline work and delegation. One agent can perform the roles sequentially. Do not imply agents, interviews, analytics access, or usability studies happened when they did not.

## Workflow

### 1. Establish the brief and baseline

Read project instructions, inspect the working tree, locate the page, shared layout, asset pipeline, routes, forms, and checks. Preserve unrelated changes. Read user-supplied product notes and linked documentation, then compare with source and the actual public page where available. A URL-only request still permits a concrete audit and copy deck, but does not give repository or hosting access.

Record audience, traffic intent, offer, one primary conversion, secondary route, page/section scope, constraints, available evidence, and a success metric. Infer low-risk choices and state them. Ask only when ambiguity materially changes the work; continue independent inspection. Capture existing desktop/mobile views if tools permit. Distinguish live, checked-in, and locally edited versions.

Read [references/audit-and-copy.md](references/audit-and-copy.md) for audit/copy work. Treat user summaries as leads to verify, not proof. Maintain a compact claims ledger: proposed claim, source, limitation, safe wording. Do not inspect secret values to substantiate marketing claims.

### 2. Diagnose and choose an intervention

Identify the visitor’s likely question, current friction, supporting evidence, and smallest coherent change. Separate observations, interpretations, and hypotheses. If analytics are absent, explicitly use a heuristic assessment. Do not invent traffic, personas validated by research, lift estimates, customer logos, testimonials, benchmarks, or security guarantees.

Rank findings by expected relevance to the chosen goal, evidence confidence, and effort. Explain the top priorities rather than producing decorative numerical precision. Use a short before/after rubric only when useful; it assesses clarity and usability, not conversion probability. Read [references/measurement.md](references/measurement.md) for ratings, funnel metrics, event contracts, and experiments.

### 3. Compose copy and design together

Translate each relevant capability into mechanism → visitor benefit → proof → limitation. Select a page sequence based on visitor intent rather than applying a universal template. For a technical product this might be value proposition → mechanism visual → benefits → evidence/tradeoffs → next action.

Give the primary CTA a truthful action and working destination. Validate eligibility, invitation/payment requirements, demo provisioning, and form friction before promising immediate access. Match incoming campaign intent if known. Use supporting copy and accessible microcopy to resolve objections near the action. Avoid fake urgency, exaggerated competitor comparisons, or technical detail that does not help a decision.

Use diagrams only when they explain something more clearly than the interface or product screenshot. Label illustrative diagrams and snippets; do not imply a live runtime monitor. Prefer existing components and code-native graphics when suitable. Keep key content legible before and without optional scripts.

### 4. Implement within scope

For implementation modes, edit the existing components, routes, and stylesheet sources; follow the current build pipeline. Consult official framework documentation when needed. Do not introduce a new framework, service, tracking vendor, public signup mode, or deployment just to finish a landing-page change. Keep auth, CSRF, tenant isolation, and other existing behavior intact.

Check generated versus maintained assets, serving paths, CSP, and public ingress/relay bindings. A file present in the source tree is not evidence it is served in production. Avoid weakening security headers for decorative effects. Keep the change reversible and the patch reviewable.

### 5. Validate and review

For implementation, read [references/implementation-review.md](references/implementation-review.md) and run project-required checks from their actual project directory. Text-only audit or draft-copy runs do not require application tests; mark unavailable visual, route, and runtime checks as unassessed. Verify CTA destinations, forms and error states relevant to the change, responsive layout, keyboard interaction, headings and contrast. Use a real browser when available; inspect screenshots, do not merely generate them. Report tool limitations precisely. A static HTML preview does not validate live routes, analytics, CSP, or end-to-end behavior.

For substantial work, use an independent truth/UX review if delegation is available and permitted; otherwise perform a separate review pass. Resolve material false claims, broken actions, inaccessible interactions, and relevant regressions before finishing.

### 6. Hand off a usable result

Summarize the audience/action chosen, changes, validation, limitations, artifact paths, and deployment state. State whether an experiment is proposed, running, or measured. Never label the result “high-converting” as an observed fact without appropriate data.

Use [assets/run-report.md](assets/run-report.md) for substantial audit/optimization reports, trimming irrelevant fields. Keep narrow copy tasks lightweight. Default reports and screenshots to a temporary run folder; write durable project reports only when requested or consistent with repository practice. Do not modify production, publish, commit, or contact third parties without authorization covering that action.

## Examples and portability

See [references/prompts.md](references/prompts.md) for reusable invocations, a generic brief, and use with engines that cannot discover skills. See [references/taskflow-example.md](references/taskflow-example.md) only when reproducing the original TaskFlow workflow. Its facts are a dated example, not a product template or current deployment assertion.
