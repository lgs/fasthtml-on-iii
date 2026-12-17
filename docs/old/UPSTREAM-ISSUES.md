# Upstream issue reports

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../deployment/DEPLOYMENT.md).


## iii 0.26 registry compatibility

The current registry providers run with 0.26 observable functions, but many
still omit `observe.capture` during feature negotiation. The engine logs
legacy capture-semantics warnings for their observers. All local app SDKs are
0.26.0; fixing third-party negotiation requires newer provider artifacts, not
suppressing logs or editing runtime observer state. Track/retest this before
claiming warning-free alignment; see [migration validation](upgrades/UPGRADE_0_26_0.md).

## Previously filed reports

Reproduction details are grounded in `ARCHITECTURE.md` §11. Issues were filed
against public upstream repositories where one exists.

| Upstream | Issue | Local workaround / revert condition |
|---|---|---|
| iii | https://github.com/iii-hq/iii/issues/2096 | Historical; the application no longer uses iii-stream or versioned stream names. |
| iii | https://github.com/iii-hq/iii/issues/2097 | Literal toggle/delete paths; restore parameterized `{tid}` routes after fix. |
| FastHTML | https://github.com/AnswerDotAI/fasthtml/issues/923 | Native shared `@rt`; APIRouter can return after async preservation. |
| FastHTML | https://github.com/AnswerDotAI/fasthtml/issues/924 | Explicit `methods=[...]`; relax after sibling routes no longer shadow. |
| FastHTML | https://github.com/AnswerDotAI/fasthtml/issues/925 | Plain Starlette error responses; restore FT responses after signature/render fix. |
