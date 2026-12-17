# Team roles and handoffs

The lead owns the scope and integrates recommendations. Roles are decision responsibilities, not a requirement to spawn a process for every job. For a short hero edit, combine strategy/copy and development/review. For a full optimization, use these lenses:

| Role | Inspect | Produce | Outcome to monitor |
| --- | --- | --- | --- |
| CRO specialist | CTA path, friction, drop-offs, existing tests | Prioritized hypotheses, experiment brief | Defined visitor-to-outcome rate |
| Growth/marketing analyst | Campaign promise, audience/source mix, funnel economics when available | Intent/offer fit, segment plan | Qualified conversion; CAC/ROAS only with cost and attribution data |
| UX researcher | Supplied interviews, support questions, session observations | Evidence-backed objections and unanswered questions | Task success and observed friction |
| Conversion copywriter + UX writer | Product claims, visitor language, eligibility, forms | Headline, benefit/proof copy, CTA and form microcopy | Qualified action rate; CTA CTR as a diagnostic |
| UX/UI designer + visual designer | Brand, hierarchy, mobile, interaction, visual explanation | Section plan, responsive composition, useful assets | Comprehension and task completion; engagement is contextual |
| Front-end developer | Existing components, routing, assets, security, performance | Focused patch and preview | Functional correctness, accessibility, loading behavior |
| Analytics engineer | Event schema, identity boundaries, success confirmation, existing stack | Event contract and validation or requested integration | Event accuracy, duplicate rate, funnel observability |
| Independent reviewer | Evidence and final artifact | Specific blockers and source-backed corrections | Claim accuracy, usable CTA path, regression risk |

## Collaboration protocol

1. Lead writes a compact shared brief and claims ledger with evidence references.
2. When separate agents are useful and permitted, parallelize independent CRO/research and copy/UX analysis after baseline discovery. Give each the same goal and constraints.
3. Each role returns: observation, source, recommendation, uncertainty, acceptance check. Hypotheses must be labeled. A role can say evidence is missing.
4. Lead resolves disagreements against the chosen conversion goal and verifiable product behavior. If unresolved, record alternative hypotheses instead of pretending consensus is proof.
5. Only the assigned implementation owner edits shared page files. Other roles review or own explicitly separate artifacts. Do not let multiple agents race on the same component.
6. Review the actual implementation and CTA destination after edits, not just the proposed wireframe. Report which roles used real agents versus sequential analysis.

## Reusable delegation brief

> Role: [role]. Optimize [scope] for [audience] to achieve [conversion].
> Read [evidence paths/URLs] and [skill path]. Constraints: [brand, stack, access, no-deploy boundary].
> Return findings with evidence, recommendations, uncertainty and acceptance checks.
> Do not edit shared files, fabricate user research or metrics, or access secrets.

Separate reviewer brief:

> Review [patch/page/preview] against [goal and constraints] and the raw product evidence.
> Find misleading claims, action/eligibility mismatches, layout or accessibility failures, and validation gaps.
> Return concrete blockers with sources; do not rewrite or deploy the application.

## Useful disagreements

- Copy says “instant sandbox,” but auth requires an invitation: truth review wins; fix the promise or choose a reachable action.
- Growth prefers more clicks, but downstream activation falls: investigate qualified outcomes before declaring success.
- Design proposes an animated canvas, but a native expandable map explains the mechanism: choose the simpler mechanism when it serves the same goal.
- Stakeholder wants “enterprise-ready,” but failover and load are untested: describe demonstrated capabilities and relevant limits.
