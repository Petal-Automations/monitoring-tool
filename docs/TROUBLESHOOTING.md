# Troubleshooting

Alerts have their own list in [MONITORING](MONITORING.md), and a cluster has its runbooks in [DEPLOYMENT](DEPLOYMENT.md).

Every answer of the API carries `X-Request-ID`, and an error page shows it. Find it in the log of the API:

```sh
docker compose logs api | grep <the ID>
```

## The system on your computer

| Symptom | Cause and fix |
|---|---|
| `run scripts/setup-env first` | There is no `.env`. Run the setup script. |
| `password authentication failed` after deleting `.env` | The database volume keeps the old passwords. `docker compose down -v` starts over and **deletes local data**. |
| API stops with `bypasses row-level security` | `WP_DATABASE_URL` uses the owner or a superuser. Use `workpulse_app`. |
| Sign-in answers 429 | A rate limit. Wait, or clear local limits with `docker compose exec redis redis-cli --scan --pattern 'rl:*'` and `DEL`. |
| No email arrives | Run `docker compose logs worker`, then look at http://localhost:8025. |
| A payment does not arrive | See [BILLING](BILLING.md#when-something-is-wrong). |
| An AI summary stays at "Reading the numbers" | Run `docker compose logs ai-worker`. |
| A report stays at "Waiting to start" | Run `docker compose logs report-worker`. It is a separate worker for the `reports` queue. |
| Port 8080 is in use | Change `WP_PORT` in `.env`. |

## The Windows agent

Its log is in `%LOCALAPPDATA%\WorkPulse\logs`, and the Computers page shows the last error and whether records are waiting.

| Symptom | Cause and fix |
|---|---|
| Linking says that the code is not valid | A code works once and for a short time. Make a new one on "My work". |
| Linking refuses the address | The agent accepts only `https`, except on the same computer. To try another computer, see [Test with another computer](WINDOWS_AGENT.md#test-with-another-computer). |
| It is linked, and records nothing | One of these: no policy with activity covers the employee, it is outside the working hours, a break is on, or the employee has not accepted the notice. The window of the agent says which. |
| No websites | Only Edge and Chrome are read, and only while the address bar is visible. Private windows are never recorded. |
| No screenshots | The policy needs its own switch for them, and the server needs `WP_S3_*`. An excluded program or a private window stops them. |
| "Clock is wrong" | The clock of the computer is more than 5 minutes off. Turn on automatic time in Windows. |
| It does not update itself | See `%ProgramFiles%\WorkPulse Updates\updates.log`, and [updates](WINDOWS_AGENT.md#updates). An update waits while the agent runs. |
