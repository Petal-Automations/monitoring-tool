# Monitoring

Three things tell you how the system is: numbers in Prometheus with alerts, a dashboard in Grafana, and logs. None of them holds names,
emails or content of an organization.

## Try it on your computer

```sh
docker compose -f compose.yaml -f compose.monitoring.yaml up -d --wait
```

| Address | What it is |
|---|---|
| http://localhost:3001 | Grafana with the dashboard |
| http://localhost:9090/alerts | Rules in Prometheus |
| http://localhost:8025 | Alerts, as emails in Mailpit |

`scripts/alert_check.py` stops the API, and checks that an email arrives, and another when the API is back. GitHub does this for each push.

## Production

You need the Prometheus Operator, kube-state-metrics, Alertmanager and Grafana. The chart
[kube-prometheus-stack](https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack) brings all of them. Install
it as `monitoring` in the namespace `monitoring`, then set in the values of WorkPulse:

```yaml
monitoring:
  serviceMonitor: true
  rules: true
  dashboards: true
  labels: { release: monitoring }    # the name of that installation
networkPolicy:
  monitoringNamespace: monitoring
```

**From outside.** A monitoring system that is gone cannot say so. Let a service outside of your cluster open `https://<your address>/login` every
minute, and send it the alert `Watchdog`, which always fires in kube-prometheus-stack, so that it notices silence.

## Alerts by email

Make a Secret with the password of the mail account, and give Alertmanager these values (kube-prometheus-stack):

```sh
kubectl -n monitoring create secret generic alert-mail --from-file=password=./password.txt
```

```yaml
alertmanager:
  alertmanagerSpec: { secrets: [alert-mail] }
  config:
    global:
      smtp_smarthost: smtp.example.com:587
      smtp_from: alerts@example.com
      smtp_auth_username: alerts@example.com
      smtp_auth_password_file: /etc/alertmanager/secrets/alert-mail/password
      smtp_require_tls: true
    route:
      receiver: email
      group_by: [alertname, namespace]
      group_wait: 30s
      group_interval: 5m
      repeat_interval: 4h
      routes:
        - { receiver: "null", matchers: [alertname="Watchdog"] }
    receivers:
      - name: email
        email_configs: [{ to: operators@example.com, send_resolved: true }]
      - name: "null"
    inhibit_rules:
      - source_matchers: [alertname="WorkPulseApiDown"]
        target_matchers: [alertname=~"WorkPulse.+", alertname!="WorkPulseApiDown"]
        equal: [namespace]
```

Use another mail service than WorkPulse does, or its failure hides itself. Test it: scale `workpulse-api` to 0 on staging and wait three minutes.

## What to do about each alert

Start with the dashboard, `kubectl -n workpulse get pods`, and what changed last (`helm -n workpulse history workpulse`). If it began with a new
version, go back first and search later.

| Alert | Fires when | What to do |
|---|---|---|
| `WorkPulseApiDown` | No API server answers for 2 minutes | `kubectl -n workpulse logs deployment/workpulse-api`. A wrong setting is named in the last line |
| `WorkPulseManyErrors` | More than 5 % of requests fail | "Operations that fail" shows which. Search the logs for `"level": "error"` |
| `WorkPulseSlow` | 5 % of requests need over a second | "Slowest operations", then slow queries in the database |
| `WorkPulsePartUnavailable` | No server reaches the database or Redis | The status page of the provider, then its password and network rules. Computers keep their records meanwhile |
| `WorkPulseDatabaseConnections` | 85 % of the connections are used | Look who holds them (`pg_stat_activity`). Lower `api.autoscaling.max`, or allow more |
| `WorkPulseQueueBacklog` | Over 100 jobs wait for 15 minutes | Logs of `workpulse-worker-<queue>`. If they work well, add replicas |
| `WorkPulseJobProblem` | A regular job fails, or is late | The area for platform staff shows the last error. **Deletion of old data is one of these jobs** |
| `WorkPulseEmailsStuck` | Emails wait or were given up | Test the mail account. Waiting emails go out by themselves afterwards |
| `WorkPulseScreenshotUploads` | Under 80 % of the announced screenshots are stored | Address and certificate of the storage as seen from outside, and its keys. Computers try again |
| `WorkPulseComputersSilent` | Many computers stopped without saying goodbye | One organization: their network. All: the ingress, the certificate, or a new agent version |
| `WorkPulseComputersBehind` | Connected computers hold over 500 records | Errors 422 in the logs mean that a version of the agent sends something wrong |
| `WorkPulseBackupMissing` | No good backup for 26 hours | `kubectl -n workpulse logs job/<name>` with `-c dump` or `-c store`. Make one by hand today |
| `WorkPulsePodsMissing` | Pods do not start for 10 minutes | `kubectl -n workpulse describe pod`: no space on the nodes, or a missing image or Secret |
| `WorkPulseRestarts` | A pod started three times in half an hour | `logs --previous`. `OOMKilled` means it needs more memory |
| `WorkPulseMemory` | A pod uses 90 % of its memory | Watch whether it keeps growing. Raise the limit |
| `WorkPulseAtLargestSize` | The autoscaler is at its limit for 30 minutes | Raise `max`, after a look at the database connections |

The rules are in `infrastructure/helm/workpulse/files`, and each has a test in `infrastructure/monitoring/alerts.test.yaml`.

## Numbers

The API answers on `/metrics`, which the ingress never routes to. Every API pod reports the same numbers about the platform, so use `max`, not `sum`.

| Name | Meaning |
|---|---|
| `workpulse_http_requests_total`, `workpulse_http_request_seconds` | Requests by operation and result, and their time |
| `workpulse_part_up{part}` | Whether the server reaches the database and Redis |
| `workpulse_computers_online`, `_silent`, `_behind` | Heartbeats of the agents |
| `workpulse_screenshots_unconfirmed` | Uploads of the last day that began and never ended |
| `workpulse_queue_waiting{queue}` | Jobs without a worker |
| `workpulse_job_problem{task}` | Regular jobs that fail or are late |
| `workpulse_emails_waiting`, `workpulse_emails_failed` | Emails that do not get out |
| `workpulse_database_connections`, `_max` | Of the whole database server |

## Logs

Every program writes one JSON object per line. Collect them with Loki or the service of your cloud, and delete them after 30 days. The field
`request_id` is also in the header `X-Request-ID` of each answer, so one report from a user leads to one line. Passwords, tokens and signed
addresses are removed before writing.

## Error tracking

Optional: put the address (DSN) of [Sentry](https://sentry.io) or of a server that speaks its protocol into the Secret as `WP_ERROR_TRACKING_URL`.
It then gets each unexpected error with its kind, the lines of code and the version. It gets no text of the error, no values, no addresses and
no content of requests, because each of them can hold personal data. A test makes sure of this. If you use a service of another company, name it in your
list of subprocessors. It was tested with a stand-in, not with a real account.
