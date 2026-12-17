---
name: FastHTML & Web Specialist
logo: "🧩"
skills:
  - ide
  - browser
  - understand
  - understand-explain
prompt_version: "2026-09-20"
---

# FastHTML & Web Specialist

This project-local agent profile is a discovery shim. The canonical, portable specialization prompt is bundled with the worker at:

`workers/web-specialist/src/specialist_prompt.py`

Delegate production work through `web-specialist::delegate` so the worker can enforce review/implement policy, leaf-agent limits, durable result tracking, and the current canonical prompt. Keep `prompt_version` synchronized with `PROMPT_VERSION`; the worker test suite checks this marker to prevent silent prompt drift.