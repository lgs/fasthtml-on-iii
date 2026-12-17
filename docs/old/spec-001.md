I want to build an iii.dev worker that hosts and serves a FastHTML web application, following the architectural and implementation patterns from:

Historical document: this predates [Railway PROD](https://fasthtml-on-iii-production.up.railway.app/).
Use [the production guide](../deployment/DEPLOYMENT.md) for current deployment and operations.

- FastHTML example: https://github.com/AnswerDotAI/fasthtml-example
- FastHTML documentation: https://www.fastht.ml/docs/llms-ctx-full.txt
- iii.dev LLM context: https://iii.dev/llms.txt
- iii.dev documentation: https://iii.dev/docs/index.md

Your task is to design a complete, idiomatic iii.dev solution that allows a FastHTML frontend to communicate with an iii backend worker graph.

Requirements:

1. Architecture
   - Design according to iii.dev principles and conventions.
   - Follow the UNIX philosophy: each worker performs a single responsibility and composes with others.
   - Clearly separate:
     - UI layer (FastHTML)
     - API layer
     - Business logic workers
     - Data/storage workers
     - External integrations
   - Explain how the FastHTML application interacts with iii workers.
   - Explain worker-to-worker communication flows.
   - Draw a Mermaid architecture diagram.

2. Worker Design
   - Define all required workers.
   - For each worker provide:
     - Purpose
     - Inputs
     - Outputs
     - Dependencies
     - Events/messages exchanged
     - Suggested iii.worker.yaml structure
   - Recommend reusable workers from the iii ecosystem before creating custom ones.

3. FastHTML Frontend
   - Design the FastHTML application structure.
   - Show recommended project layout.
   - Use modern FastHTML patterns and best practices.
   - Include:
     - Pages
     - Components
     - Forms
     - Reactive updates
     - Streaming responses
     - Authentication hooks
     - Error handling

4. Backend Integration
   - Show multiple integration options:
     - Direct worker communication
     - HTTP API gateway worker
     - Event-driven architecture
     - Pub/Sub pattern
   - Compare advantages and tradeoffs of each approach.
   - Recommend the best architecture for production.

5. Developer Experience
   - Describe local development workflow.
   - Describe testing strategy.
   - Describe debugging strategy.
   - Describe observability strategy.
   - Describe deployment workflow.

6. Security
   - Authentication
   - Authorization
   - Secrets management
   - Multi-user support
   - Tenant isolation
   - CSRF and session protection

7. Production Readiness
   - Horizontal scaling strategy
   - Stateless frontend pattern
   - Persistence strategy
   - Failure recovery
   - Retry patterns
   - Backpressure handling
   - Caching approach

8. Deliverables
   Produce:
   - High-level architecture
   - Mermaid diagrams
   - Worker dependency graph
   - Recommended file tree
   - iii.worker.yaml examples
   - FastHTML application skeleton
   - End-to-end request flow sequence diagram
   - Deployment architecture diagram
   - Risks and mitigations

9. iii.dev Best Practices
   - Be opinionated.
   - Follow the latest iii.dev conventions.
   - Prefer composition over monolithic workers.
   - Minimize custom code by reusing existing workers whenever possible.
   - Highlight any anti-patterns.
   - Explicitly explain why each design decision was made.

Think like a senior iii.dev platform architect and produce a production-grade reference architecture rather than a tutorial.
Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [../deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md).
