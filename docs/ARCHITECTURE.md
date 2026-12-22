# Architecture

## Components

```
Browser ──► Gateway / ingress ──► Web (Next.js)
                     └── /api ──► API (FastAPI) ──► PostgreSQL
Windows agent           ────────►      │       └──► Redis ──► Worker, scheduler (Celery) ──► SMTP
                                       └── signed URLs ──► Private object storage
```

The backend is a modular monolith. The API, worker, scheduler and migration job are one image with
different commands, so they scale separately and always run the same code.

| Module | Responsibility | Since |
|---|---|---|
| `core` | Settings, database, security, errors, rate limits, logging | Phase 1 |
| `health`, `worker`, `notifications` | Probes, job queue, email | Phase 1 |
| `auth` | Accounts, sessions, tokens, tenant context | Phase 2 |
| `organizations` | Organizations, settings, members, roles | Phase 2 |
| `audit` | Append-only audit log | Phase 2 |
| `structure` | Departments, teams, locations, schedules, holidays | Phase 3 |
| `employees` | Employee records, invitations, employee portal | Phase 3 |
| `devices` | Linking, device credentials, heartbeat, device events | Phase 4 |
| `monitoring` | Policies, the notice made from them, activity and usage | Phase 5 |
| `attendance` | Working days, corrections, leave | Phase 5 |
| `screenshots` | Upload, checks, access history and deletion of pictures | Phase 6 |
| `live` | What people do now, and news about it | Phase 7 |
| `analytics` | Totals for each day, categories, comparisons | Phase 8 |
| `reports` | CSV and PDF files, made in the background | Phase 8 |
| `ai` | Summaries and questions, with an exchangeable provider | Phase 9 |
| `billing` | Plans, limits, subscriptions, with an exchangeable payment provider | Phase 10 |
| `portal` | What employees see about themselves | Phase 5 |

A later phase adds `admin`.

## Tenant isolation

Two independent layers protect customer data:

1. **API.** The client names an organization in the path or the `X-Organization-ID` header.
   `resolve_tenant` looks up the signed-in user's membership and answers 404 without one. Queries
   also filter by that organization.
2. **Database.** The request then sets `app.current_org_id` for its transaction. PostgreSQL row-level
   security hides every other tenant's rows, even from a query that forgot its filter. The API
   refuses to start with a role that could bypass this.

Setting the context per transaction keeps pooled connections from carrying it to the next request.

## From activity to attendance

1. The agent asks for its policy, which has the notice, the kinds of data, the exclusions and the working
   hours of the coming week. It records only while the notice is accepted and the hours allow it.
2. It turns observations into spans of at most 5 minutes, such as "active from 10:00 to 10:05", and
   queues them encrypted until the server confirms them.
3. The server stores a span only if the current policy and the accepted notice both cover that kind.
4. Each new span recalculates the working days it touches. The result does not depend on the order of
   arrival, so a day that arrives late after a lost connection is right as well.

A working day belongs to the date on which its shift starts, and begins 4 hours before that shift.
Attendance runs from the first to the last activity or break. Active, idle and break time are parts of
it, and overlapping spans of two computers count once. What remains is time without a report.

## From a computer to the live page

1. The agent sends what it records at the moment with each heartbeat, every minute. When someone starts
   work, becomes idle or takes a break, it sends a heartbeat right away.
2. The API keeps only what the current policy and the accepted notice cover, and overwrites the state before.
   It publishes "changed" for that organization in Redis, after the commit.
3. Each open live page has a WebSocket. It passes the word on, at most every 2 seconds, and the page loads
   the list with an ordinary request. So the rules about who may see whom exist only once.
4. The page also loads the list every 30 seconds. If the WebSocket is lost, the page says so and connects
   again.

A computer that shuts down says goodbye, and one that loses power counts as not connected after 3 minutes.
Each API process can hold 1,000 live pages. More of them fall back to loading every 30 seconds.

## The way of a screenshot

1. The agent takes a picture only if the policy, the accepted notice, the hours and the open windows allow
   it. It waits encrypted on the computer.
2. The agent describes the picture to the API: time, size and SHA-256. If the policy still allows it, the
   API answers with an address in the storage that accepts exactly that file for 5 minutes.
3. The agent uploads the file directly, so the API carries no pictures. Then it asks the API to check it.
4. The API reads the object and decodes the JPEG completely. Only then can people see the picture.
5. A viewer asks for addresses. The API writes the access log first and returns addresses for 60 seconds.
6. A job deletes expired pictures every 15 minutes: the object first, then the row. If it stops in between,
   the next run finds the row again.

Browsers load pictures directly from the storage. If it has another origin than the web application, set
`STORAGE_ORIGIN` for the web container, so that the Content Security Policy allows it, and `WP_S3_PUBLIC_URL`
for the API. In Compose, the gateway serves both from one origin.

## The way of a report

1. The API checks the permissions, stores the request and queues it after the commit.
2. A separate worker makes the file, so that a long report does not hold up emails. It looks up the person's
   role and teams again and reads the data with the same functions as the pages, inside the same row-level
   security.
3. The file goes to the private storage. The page asks every 2 seconds whether it is there.
4. Each download checks the permissions and teams once more, is written to the audit log, and gets an address for
   60 seconds.
5. A job deletes files after 7 days, and marks reports as failed that did not finish within 2 hours.

[ANALYTICS](ANALYTICS.md) explains the calculations.

## The way of an AI summary

A separate worker makes it, because a provider can take a minute. It acts with the rights that the person has at
that moment, and holds no database connection while it waits. The provider returns a query or text in a fixed
form, and never reaches the database. [AI](AI.md) explains the steps, what is sent and how it is checked.

## The way of a payment

The provider's own page takes the payment. Its webhook only says that something happened: a job then asks the
provider what is true, and only that answer changes a plan. A regular check finds what a lost webhook missed. Every
limit in the product asks one function, `entitlements_of`. [BILLING](BILLING.md) explains the steps.

## The way of a notification

Whoever notices something calls `notify` in the same transaction: an endpoint, or a job that looks every 15 minutes. It finds the people whose
role covers it, and adds one row for each. A unique key makes sure that nobody hears the same thing twice, even if two jobs notice it. The row
is also the outbox: a job sends waiting emails every minute, holds the row locked meanwhile, and keeps the number of attempts and
the last error. [PLATFORM](PLATFORM.md) lists the kinds.

## Staff of the platform

They are ordinary users with a row in `platform_admins`, which the application can only read. Numbers about all organizations come from database functions
that return nothing to anyone else. For one organization, the staff gets the same request context as a member only during a support access,
with a role that exists only in memory and only for `GET`. Everything that needs a tenant passes the same function, so new endpoints follow this
by themselves.

## Decisions

| Decision | Reason |
|---|---|
| One Next.js application, not three | The admin app, employee portal and super-admin area share sign-in, components and API client. They are separate route areas. The super-admin area can still get its own hostname at the ingress. |
| Refresh token in an HttpOnly cookie, access token in memory | A script injected into the page cannot read the long-lived credential. |
| Sessions checked on every request | Sign-out, removal and disabling take effect at once, for one indexed query. |
| Repeat window for refresh tokens | Reloading a page can drop the response with the new cookie. The same successor is returned for 30 seconds while it is unused. Any other reuse ends the session. |
| Commit before the response | FastAPI normally finishes dependencies after responding, which would report a failed commit as success. |
| Email tokens created by the worker | Tokens never pass through the queue, and response time does not reveal whether an account exists. |
| The policy decides what is recorded, and the notice is generated from it | The text that an employee accepts can never differ from what the agent does. |
| Website domains through UI Automation, not a browser extension | No extension to install or approve in every browser. It works in Edge and Chrome with an English interface. |
| Tokens in the `#` part of links | Browsers do not send it to servers, so tokens stay out of access logs. |
| The WebSocket carries no data | One place decides what a person may see, and a mistake in the live channel cannot leak anything. |
| Attendance numbers are calculated when asked, usage is stored for each day | Corrections, leave and holidays change past days, and 40,000 days take 1.4 seconds. Usage has far more rows, so its daily totals are stored. |
| The AI chooses from a list of numbers and does not calculate | Each number can be compared with the data by a program. A wrong one is left out instead of shown. |
| Webhooks trigger a question and are not believed | Repeated, late or reordered messages cannot do harm, and no order of events has to be programmed. |
| Every change of plan is a new subscription | Razorpay cannot change one that is paid by UPI, eMandate or many Indian cards. |
| Without a payment provider, nothing is limited | Nobody could pay there. |
| Staff of the platform is chosen on the command line | A stolen session or a mistake in an endpoint cannot create more of them. |
| Support access needs the customer | The platform cannot open employee data on its own, and the customer can prove who looked. |
| Rate limits fail closed | They guard credentials. Without Redis, sign-in answers 503. |
| SeaweedFS as local object storage | MinIO's open-source repository is archived. The application uses only the S3 API. |
| The database, Redis and storage are not in the Helm chart | One database pod in the cluster looks safe and is not. |
| Programs roll back, the database does not | Going back in the schema deletes data. Every migration therefore keeps the version before it working. |
| Workers show life by touching a file | Asking them would start a Python program every few seconds. |
| `user_sessions` instead of `employee_sessions` | Sessions belong to a user, who can be in several organizations. |
