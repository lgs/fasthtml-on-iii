import { defineRailway, preserve, project, service, volume } from "railway/iac";

// Own only TaskFlow; leave the existing engine and Caddy services unchanged.
export const partial = "fasthtml-on-iii";

export default defineRailway(() => {
  const data = volume("fasthtml-on-iii-volume", {
    region: "europe-west4-drams3a",
    sizeMB: 500,
    allowOnlineResize: true,
    alerts: { usage: { "80": {}, "95": {}, "100": {} } },
  });
  const app = service("fasthtml-on-iii", {
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile.railway", buildEnvironment: "V3" },
    deploy: {
      startCommand: null,
      healthcheckPath: "/readyz",
      healthcheckTimeout: 300,
      overlapSeconds: 0,
      drainingSeconds: 30,
    },
    env: {
      PORT: "3111",
      TASKFLOW_ENV: "production",
      TASKFLOW_DEMO_MODE: "0",
      TASKFLOW_SIGNUP_ENABLED: "1",
      TASKFLOW_INVITE_SECRET: preserve(),
      III_DISABLE_TRACE_PAYLOADS: "1",
      TASKFLOW_SESSION_SECRET: preserve(),
      TASKFLOW_ADMIN_EMAIL: preserve(),
      TASKFLOW_ADMIN_PASSWORD: preserve(),
    },
    replicas: { "europe-west4-drams3a": 1 },
    volumeMounts: { "/var/lib/taskflow": data },
  });
  return project("giving-mercy", { resources: [app, data] });
});
