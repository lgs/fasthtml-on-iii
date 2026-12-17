# Evidence, positioning and copy

## Baseline evidence

Inspect the page title/description, first viewport, section sequence, mobile layout, CTAs and destinations, forms, eligibility, proof, and footer. Follow public links read-only; submitting credentials, creating accounts, or mutating live data requires authorization covering those actions. Do not replay session recordings containing private data into a report.

Reconcile supplied product summaries with source and official documentation. Identify which deployment/version was actually inspected. If a live URL is unreachable, report it and continue from repository evidence; do not claim live verification.

A claims ledger can be as small as:

| Claim | Evidence | Boundary | Permitted copy |
| --- | --- | --- | --- |
| Native internal function calls | Route handler and domain registration | Public HTTP ingress still exists | “Compose domain functions without a custom internal REST gateway” |
| Durable side effects | Transaction/outbox and queue consumer | Retries have operational limits | “Transactional writes with retryable background delivery” |
| Immediate access | Verified signup/login path | Invite-only or shared demo tenant | Describe the real access condition |

Verify numbers, versions, comparisons, security terms, isolation boundaries, and availability. “Pinned” does not mean “production-hardened.” Logical separation does not establish process/host fault isolation. A schema does not prove end-to-end compile-time type safety. A transaction does not establish zero loss in every failure mode.

## Conversion brief

- Who arrives, from where, with what prior knowledge?
- What job or pain are they trying to resolve?
- What does the product actually offer today?
- What one action would demonstrate progress, and what qualifies success?
- What proof can the page show? What objections must it answer?
- Which sections are in scope, and which brand/access/technical constraints are fixed?

With no research, describe the audience as an assumption based on product and traffic intent. State what interviews or usability observations would resolve uncertainty. Do not generate fictional interview quotes.

## Copy composition

Draft two or three distinct angles when an angle is unsettled; recommend one with reasons. Variants should differ in mechanism or emphasis, not synonyms. Implement only the chosen/reasonably inferred direction; do not ship random rotation as an A/B test.

For each section, connect:

1. Visitor question: “Will this fit my existing stack?”
2. Outcome: “Keep server-rendered UI and separate domain ownership.”
3. Mechanism: the actual function invocation, workflow, or product feature.
4. Proof: inspectable code, observed behavior, attributed customer evidence, or measured result.
5. Next action: a destination available to this visitor.

Useful copy-deck fields: section, job, existing copy, proposed copy, evidence, intended effect, CTA destination. For narrow edits, a concise before/after is enough.

Hero: identify the offer and its relevant benefit quickly. Explain unfamiliar mechanisms in the subheading. A specific, truthful headline is preferable to universal claims such as “bulletproof” or “indestructible.”

Feature section: benefits require mechanisms; do not merely replace technical nouns with adjectives. Keep technical detail when it helps this audience assess fit. For nontechnical products, do not import a developer-architecture narrative.

Trust: place relevant proof next to the objection it resolves. Do not invent metrics, logos, testimonials, guarantees, certifications, scarcity, or benchmarks. Show limits when they materially affect the purchase/adoption decision.

CTA: name the action and expectation. “Sign in,” “Use an invitation,” “Read the setup,” and “Request a quote” are different commitments. Avoid claiming “free,” “two seconds,” “no card,” or “isolated workspace” without evidence. Provide clear labels, prerequisites, and error recovery for forms.

Comparison: compare the same dimension across credible alternatives. Avoid asserting all monoliths lack queues, all services require SPAs, or one storage engine inherently guarantees tenant isolation. State deployment-specific tradeoffs.

## Choosing a page sequence

An existing page may need only a rewritten hero or relocated proof. Preserve sections that already serve the goal. A developer reference may benefit from an architecture visual and source links; a service business may need offer, location, proof, and quote request; ecommerce may need product evidence, pricing, delivery, and purchase path. Do not require a comparison matrix, diagram, or long FAQ when it adds friction.
