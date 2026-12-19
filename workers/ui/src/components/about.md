What this repository is

TaskFlow is a hands-on engineering experiment in building complex distributed systems with the iii engine and deploying them on iii Cloud, which is currently in alpha. A working task manager provides a concrete application for exploring how independently defined workers interact to deliver a complete web experience.

The iii engine is a thin Rust runtime and WebSocket routing layer that connects modular workers and dispatches function calls and observer-driven invocations across languages, runtimes and machines. See the iii Engine documentation for routing and worker lifecycle details.

The project brings together Python, FastHTML and HTMX with TypeScript workers for authentication, task commands, audit processing and event replay. It explores the coordination of synchronous requests, asynchronous delivery, shared persistence and recovery, from local development to a managed cloud deployment.

The short version

A browser interaction travels through the HTTP worker to the iii engine, which invokes the FastHTML UI. The UI renders pages and calls domain functions over the engine's function bus. Each worker contributes a specific capability through an explicit contract, making it possible to experiment with the interaction between application components and platform services.

1. Application architecture

The auth worker owns password verification, GitHub identity binding and authoritative sessions. Tasks owns tenant-scoped commands and committed events. Audit projects those events using a durable queue and recovery sweeps. Stream-edge provides authenticated SSE replay. Registry workers supply database, state, queue, scheduling and HTTP capabilities. Together, they illustrate how application-specific logic can be composed with reusable infrastructure workers through iii.

Task commands, mutations and outbox records commit atomically. Retries reuse their original command key, and audit acknowledgement depends on persisted content. This workflow provides a practical way to explore consistency, idempotency, concurrency and recovery across synchronous and asynchronous worker interactions.

2. Access and identity

Registration is open. Create a private workspace using email and password, or continue with GitHub when configured. Returning GitHub identities use the same local account. Users with an existing email account can link GitHub after signing in. Linking requires an authenticated account, and password registration leaves mailbox ownership unverified.

Sessions are authoritative in the state worker. Protected requests revalidate the session and mutations require CSRF protection. Tenant and actor identity are derived from the verified session. These interactions demonstrate how authorization and identity can be enforced across distributed worker boundaries.

3. Deploying on iii Cloud

Production runs on iii Cloud's alpha-stage managed runtime with HTTPS ingress, the iii engine, container groups, PostgreSQL, state and queue resources. Local development uses a separately supervised engine, iii Compose and SQLite. Both environments use the same application contracts, with independent data stores. Exploring this transition from local composition to cloud deployment is a central objective of the project.

The authenticated SSE endpoint exists and supports cursor-based event replay. Dashboard integration remains future work. The verified topology uses one UI replica and one stream-edge replica. Load testing, multi-replica failover, fault isolation and production restore remain separate areas for investigation as the cloud platform evolves.

Explore the experiment

Use the live task manager to follow a real application flow, inspect the engineering diagrams and source code, and run the locked worker composition locally. The repository is a practical exploration of the iii execution model, distributed-system coordination and the experience of deploying composed applications on iii Cloud during its alpha stage.
