# Troubleshooting the OVHcloud task page 500

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


## Symptom

The authenticated TaskFlow page showed `Unexpected server error` after the
latest OVHcloud deployment. The browser message is intentionally generic, so
the first goal was to locate the server-side exception without changing the
running service.

The initial read-only reachability checks were:

```sh
curl -i --max-time 15 https://vps-c0f6eee3.vps.ovh.net/readyz
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15 \
  vps-c0f6eee3.vps.ovh.net 'sudo -n docker ps'
```

DNS resolution and SSH authentication failed from the development environment,
so the operator ran the following diagnostics in a root shell on the VPS.

## Diagnostic steps

1. **Read the error handler and route.** The UI maps unexpected exceptions to
   HTTP 500; `/` and `/tasks` both load task data. This made the UI worker log,
   not the browser text, the useful evidence.
2. **Check Compose status and app logs.** The first commands failed before
   reaching Docker because `.release.env` contains the image tag, while Compose
   also needs `TASKFLOW_DOMAIN`. Adding the private runtime env file fixed
   interpolation:

   ```sh
   # Initial attempt: insufficient interpolation variables; Compose failed.
   docker compose --project-name taskflow-ovhcloud \
     --env-file deploy/ovhcloud/.release.env \
     -f deploy/ovhcloud/compose.yaml ps

   docker compose --project-name taskflow-ovhcloud \
     --env-file /etc/taskflow/runtime.env \
     --env-file deploy/ovhcloud/.release.env \
     -f deploy/ovhcloud/compose.yaml ps

   docker compose --project-name taskflow-ovhcloud \
     --env-file /etc/taskflow/runtime.env \
     --env-file deploy/ovhcloud/.release.env \
     -f deploy/ovhcloud/compose.yaml logs --since 30m --tail 120 app
   ```

   The app was healthy. Engine logs showed worker connections, but no useful
   UI exception in the container log excerpt. Filtering the container log for
   the last two minutes also returned nothing; the UI worker writes its own
   file under `.iii/compose/default/logs/`.

   ```sh
   docker compose --project-name taskflow-ovhcloud \
     --env-file /etc/taskflow/runtime.env \
     --env-file deploy/ovhcloud/.release.env \
     -f deploy/ovhcloud/compose.yaml logs --since 2m --tail 500 app \
     | grep -Ei -C 3 'Unexpected UI failure|invocation failed|tasks::list|sqlite|database|traceback|exception'
   ```
3. **Check worker and function registration.** This ruled out a missing task
   worker or function. Both were registered and connected; the database worker
   was connected too:

   ```sh
   docker exec taskflow-ovhcloud-app-1 \
     iii call engine::workers::list --engine ws://127.0.0.1:49134 \
     | grep -E '"name"|"status"|"function_count"'

   docker exec taskflow-ovhcloud-app-1 \
     iii call engine::functions::list --engine ws://127.0.0.1:49134 \
     | grep -C 3 -E 'tasks::list|tasks'
   ```

4. **Read the Compose worker log files.** Searching these logs found
   `Unexpected UI failure type=SyntaxError` and an ASGI traceback. The broad
   grep located the error, but `tail` showed only newer `/healthz` traffic, so
   the traceback was read by its line range:

   ```sh
   docker exec taskflow-ovhcloud-app-1 sh -c \
     'grep -niE "error|exception|traceback|sqlite|tasks::list" \
     /app/.iii/compose/default/logs/ui.log \
     /app/.iii/compose/default/logs/tasks.log \
     /app/.iii/compose/default/logs/database.log | tail -n 100'

   docker exec taskflow-ovhcloud-app-1 \
     tail -n 90 /app/.iii/compose/default/logs/ui.log

   docker exec taskflow-ovhcloud-app-1 \
     sed -n '445,478p' /app/.iii/compose/default/logs/ui.log
   ```

   The traceback pinpointed `workers/ui/src/components/landing.py:69`:
   `Div(A(Thanks goest to "iii", ...), and A(...))`. The malformed Python
   expression prevented the landing module from importing and caused the 500.

   The local source was inspected and attributed with:

   ```sh
   nl -ba workers/ui/src/components/landing.py | sed -n '55,78p'
   git status --short
   git blame -L 65,71 -- workers/ui/src/components/landing.py
   git log -1 --format='%H %s' -- workers/ui/src/components/landing.py
   git diff -- workers/ui/src/components/landing.py
   ```

## Fix and status

The footer was corrected to render text and links as FastHTML children. The
source change is in `workers/ui/src/components/landing.py`. It has not been
tested or deployed; `git diff --check` passed, and the VPS still needs a
deployment from the corrected checkout.
