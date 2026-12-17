import type { Call } from "./service.js";
import { object, SCOPES, STATE_KEY } from "./service.js";

export class MonitorService {
  constructor(
    private readonly call: Call,
    private readonly stateGet: string,
    private readonly clock = Date.now
  ) {}

  async monitor(): Promise<{ ok: true; metrics_written: true }> {
    const now = this.clock();
    const checks: Record<string, unknown> = {};

    // Check 1: auth::ready probe
    try {
      const readyResponse = await this.call("auth::ready", {});
      if (
        !object(readyResponse) ||
        typeof readyResponse.ready !== "boolean" ||
        typeof readyResponse.cleanup_registration !== "string"
      ) {
        checks.ready_probe = { status: "error", error: "invalid_response" };
      } else {
        const alert =
          readyResponse.ready === false ||
          readyResponse.cleanup_registration !== "active";
        checks.ready_probe = {
          status: alert ? "alert" : "ok",
          ready: readyResponse.ready,
          cleanup_registration: readyResponse.cleanup_registration,
        };
      }
    } catch (error) {
      checks.ready_probe = {
        status: "error",
        error: error instanceof Error ? error.message : "unknown",
      };
    }

    // Check 2: active cron observer verification
    try {
      const observersResponse = await this.call(
        "engine::observers::list",
        { function_id: "cron::on-tick", worker: "auth" }
      );
      if (
        !object(observersResponse) ||
        !Array.isArray(observersResponse.observers)
      ) {
        checks.cron_binding = { status: "error", error: "invalid_response" };
      } else {
        const cleanupBinding = observersResponse.observers.find(
          (observer: unknown) =>
            object(observer) &&
            object(observer.target) &&
            observer.target.function_id === "auth::cleanup" &&
            observer.target.namespace === (process.env.III_NAMESPACE || "default") &&
            observer.state === "active"
        );
        checks.cron_binding = {
          status: cleanupBinding ? "ok" : "missing",
          found: !!cleanupBinding,
        };
      }
    } catch (error) {
      checks.cron_binding = {
        status: "error",
        error: error instanceof Error ? error.message : "unknown",
      };
    }

    // Check 3: expired session snapshot
    const expiredCounts: Record<string, number> = {};
    for (const [name, scope] of Object.entries(SCOPES)) {
      try {
        const stateResponse = await this.call(this.stateGet, {
          scope,
          key: STATE_KEY,
        });
        if (stateResponse === null) {
          expiredCounts[name] = 0;
        } else if (
          !object(stateResponse) ||
          stateResponse.version !== 1 ||
          !object(stateResponse.entries)
        ) {
          expiredCounts[name] = -1;
        } else {
          let expired = 0;
          for (const [key, value] of Object.entries(stateResponse.entries)) {
            if (
              object(value) &&
              typeof value.expires_at === "number" &&
              value.expires_at <= now
            ) {
              expired++;
            }
          }
          expiredCounts[name] = expired;
        }
      } catch (error) {
        expiredCounts[name] = -1;
      }
    }
    checks.expired_entries = { status: "ok", scopes: expiredCounts };

    // Check 4: table growth snapshot
    const tableMetrics: Record<string, unknown> = {};
    const tables = [
      { name: "audit_log", query: "SELECT COUNT(*) as count FROM audit_log" },
      {
        name: "task_outbox",
        query: "SELECT COUNT(*) as count FROM task_outbox",
      },
      {
        name: "task_commands",
        query: "SELECT COUNT(*) as count FROM task_commands",
      },
      {
        name: "task_outbox_delivery",
        query: "SELECT COUNT(*) as count FROM task_outbox_delivery",
      },
      {
        name: "task_outbox_delivery_stuck",
        query: "SELECT COUNT(*) as count FROM task_outbox_delivery d JOIN task_outbox o ON o.event_id=d.event_id WHERE d.acknowledged_at IS NULL AND o.created_at < ?",
        params: [new Date(now - 86_400_000).toISOString()],
      },
    ];

    for (const { name, query, params } of tables) {
      try {
        const result = await this.call("database::query", {
          db: "primary",
          sql: query,
          ...(params ? { params } : {}),
          timeout_ms: 5000,
        });
        if (
          object(result) &&
          Array.isArray(result.rows) &&
          result.rows.length === 1 &&
          object(result.rows[0]) &&
          /^(0|[1-9][0-9]*)$/.test(String(result.rows[0].count)) &&
          Number.isSafeInteger(Number(result.rows[0].count))
        ) {
          tableMetrics[name] = { count: Number(result.rows[0].count), status: "ok" };
        } else {
          tableMetrics[name] = { status: "error", error: "invalid_response" };
        }
      } catch (error) {
        tableMetrics[name] = {
          status: "error",
          error: error instanceof Error ? error.message : "unknown",
        };
      }
    }
    checks.table_growth = tableMetrics;

    // Write metrics to state
    await this.call("state::set", {
      scope: "ops:lifecycle",
      key: "monitor",
      value: { timestamp: now, checks },
    });

    return { ok: true, metrics_written: true };
  }
}
