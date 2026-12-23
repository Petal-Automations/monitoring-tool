# Security

This describes what is built today. No external penetration test has been done.

## Threats and controls

| Threat | Control | Tested |
|---|---|---|
| Access to another tenant's data, IDOR | Membership check per request, tenant filters, row-level security | Yes |
| Privilege escalation | Nobody can grant or manage access they lack; only owners change owners; the last owner stays | Yes, with races |
| A manager reading other teams | Employee queries are limited to the teams a person leads; other records answer 404 | Yes |
| Misused invitation | Emailed only to the work address, single use, 7 days, cancelled when the address changes; the inviter cannot grant more than they have | Yes |
| Stolen or copied device credential | Bound to one device, renewed every 30 days, encrypted by Windows for one user, revocable at once | Yes |
| Someone else's computer linked to an employee | Links work once, for 24 hours, and need `devices.manage`; each new computer is listed and audited | Yes |
| Forged device data | Unknown fields and event types are refused; stored events cannot be changed. A person who controls their computer can still report false times. | Partly |
| Recording more than the employee accepted | The agent stops until the notice is accepted, and the server drops kinds that the policy or the accepted notice does not cover | Yes |
| Sensitive text in activity data | Keys and window titles are not collected; the server refuses a website that is more than a domain; exclusions apply on the computer, and websites also on the server | Yes |
| Screenshots of the wrong moment | The agent takes none during breaks, idle time or a locked session, or while an excluded program or website, a private window or an unknown browser is open and not minimized; it looks before and after each picture; the server refuses pictures that the policy or accepted notice does not cover | Yes, on Windows Server |
| Someone opens screenshots without permission | Private bucket; `screenshots.read` is given only to owners and administrators at first; managers see only their teams; signed addresses last 60 seconds; each one is in the access history, which the application cannot change | Yes |
| A report shows more than its reader may see | Made with the reader's current role and teams, by the same functions as the pages; checked again at each download; personal; downloads are audited; files are private and deleted after 7 days | Yes |
| Formulas in CSV files | Text that a spreadsheet would run as a formula gets an apostrophe in front | Yes |
| Many or huge reports | 30 an hour for each person, limits on days and rows, 14 minutes of time, and an own worker | Yes, except the time limit |
| Employee data reaches an AI provider without a decision | Off on the server and in each organization; the agreement is for one provider; names are replaced with codes; names of programs need a second decision; no screenshots; every request is audited | Yes, with a stand-in for the provider |
| Instructions hidden in a question, a team name or a program name | The model has no tools and no database access, and returns only a fixed form. The server checks teams, people and rights itself, and shows the text without formatting or links | Rights and form, yes |
| An AI invents numbers, or answers about other teams | Statements with a number or person that is not in their facts are left out; facts are read with the reader's rights, which are checked again when a text is opened | Yes |
| Costs through many AI requests | 30 an hour for each person, a monthly limit for each organization that also counts failed requests | Yes |
| A paid plan without a payment | No redirect is believed. The webhook needs an HMAC signature of its exact bytes, and even then the provider is asked for the state and the paid invoices | Yes, with a stand-in for the provider |
| Repeated, old or invented webhooks | Each is stored and used once; its content never changes a plan; at most 256 KB | Yes |
| More employees than paid for | Counted under a lock at each new or reactivated employee; seats that were chosen but not paid yet count already | Yes, with parallel requests |
| An organization's administrator, or a mistake in an endpoint, reaches the platform area | 404 without a row in `platform_admins`, which the application cannot write; the database functions and policies check it a second time; sign-in at most 12 hours old. A test calls every endpoint of the area | Yes |
| The platform's staff looks at customers' data | Only after the organization allows it, 1 to 72 hours, only `GET`, without recorded data; each request is in the audit log; it ends with the staff membership | Yes |
| Changes by the staff that nobody can explain later | A reason, and a history that the application can only add to | Yes |
| A message or scheduled report reaches someone who may no longer know it | Role and membership are checked when it is made, when the email leaves and when the page is opened | Yes |
| Personal data in emails | Emails name employees and computers only for kinds that a person turned on. Reports are never attached | Yes |
| A stolen password is changed or a session copied without notice | An email to the account, which cannot be turned off | Yes, for the password |
| Card data | Entered only on the page of the provider. WorkPulse stores amounts, states and IDs | By design |
| Harmful or false uploads | The signed address fixes size, type and SHA-256; the server decodes the whole JPEG before anyone can see it, and deletes anything else | Yes |
| Screenshots kept too long | A job deletes expired pictures from storage and database every 15 minutes, and nobody can open one after its time; the agent also deletes expired pictures that wait on the computer | Yes |
| Data is kept longer than the organization wants, or deleted by mistake | Jobs delete it, every hour. The database checks the time again itself. Changes wait a day, employees 7 days and organizations 14 days, and owners get an email | Yes |
| Someone deletes an organization with a stolen session | Only an owner, with the password and the name, and any owner can stop it for 14 days | Yes |
| A part of the server fails while computers send | The answer is 503, the agent sends again, and each record is stored once | Yes, for each push |
| A backup that cannot be restored | It is restored into a second system and compared, with its rules and rights | Yes, for each push |
| A live page that stays open after access ended | The connection proves token, membership and permission every minute; it carries no data; the token is in a message, not in the address | Yes |
| Open connections as an attack | Limits per address and person, 10 seconds for the first message, messages of at most 16 KB, a separate Redis pool | Yes, except the message size |
| Hidden changes to attendance | Measured spans cannot be changed; corrections need a reason and an audit entry | Yes |
| Password guessing | Limits per address, per account, and per account and address; Argon2id | Yes |
| A stolen password | An optional second step with an app (RFC 6238) or single-use recovery codes. Each code works once, and 10 wrong ones an hour stop further tries. Turning it on ends the sessions opened without it. Turning it off needs the password and a code | Yes |
| A stolen password of the platform's staff | The second step is required for the platform area and for support access | Yes |
| A stolen database reveals the keys of the apps | They are encrypted with `WP_ENCRYPTION_KEY`, which is not in the database. Recovery codes are stored as digests | Yes |
| Finding out who has an account | Same answer and similar timing for known and unknown addresses | Answers only |
| Stolen access token | 10-minute life, held in memory, dies with its session | Yes |
| Stolen refresh token | HttpOnly cookie, rotation, reuse ends the session | Yes |
| CSRF | Bearer tokens; the refresh cookie is `SameSite=Strict` with an Origin check | Yes |
| XSS | React escaping, Content Security Policy with a nonce per request | Policy active in the browser test, and checked for each push |
| SQL injection | Bound parameters through SQLAlchemy, unprivileged database role | Yes, thousands of unusual values for each push |
| Forged client address | The gateway replaces `X-Forwarded-For`; the API trusts only configured proxies | API part |
| Secrets in logs | Redaction by field name; invalid input is never echoed | Yes |
| Tampering with the audit log | The application role cannot change or delete entries | Yes |
| Unsafe production settings | The application refuses to start | Yes |
| Vulnerable dependencies | `pip-audit`, `npm audit`, `dotnet list package --vulnerable` and image scans for each push | Yes |
| Weak code, or secrets in the repository | CodeQL and a scan of the repository for each push | Yes |
| Personal data in the log of a failed database statement | The values are left out | By setting |

A repeated refresh within 30 seconds returns the same successor token while that successor is unused
(see [ARCHITECTURE.md](ARCHITECTURE.md)). A thief who replays a token in that window shares the
session until either side refreshes later, and that reuse ends it.

## OWASP Top 10 (2021)

What `scripts/security_check.py` and the tests cover. It is a check by the makers and does not replace a penetration test.

| Category | Checked |
|---|---|
| A01 Access control | Every operation without a token, as a member of another organization, and with a role that lacks the permission |
| A02 Cryptography | Forged tokens, cookie flags, encrypted keys. TLS in front, STARTTLS for email, backups encrypted with a key that the server does not have |
| A03 Injection | Unusual values for every operation, formulas in CSV, CodeQL |
| A04 Design | The table above |
| A05 Settings | Private addresses, headers, other origins, containers without root, refusal of unsafe settings |
| A06 Old components | Scans of all packages and images |
| A07 Sign-in | Limits, second step, sessions, reset |
| A08 Integrity | Signed webhooks, checksums of uploads. The agent is not signed yet |
| A09 Logging | Audit log, redaction. 16 alerts, each with a test ([MONITORING](MONITORING.md)) |
| A10 Server-side requests | No endpoint fetches an address that a user enters |

## Accepted for now

- Working hours limit recording on the computer. The server does not check them again, because a late
  upload can belong to a schedule that has changed since.
- Looking at a person's activity is not in the audit log. Each opened screenshot is in its access history.
- Someone who loses access to a live page still hears "changed" for up to a minute. That word says only that
  something happened in the organization.
- The wording of AI texts is not checked, only numbers and people. The page says so and shows the facts.
- `scripts/backup.sh` writes a plain copy, so its place has to be encrypted. The backups on Kubernetes are encrypted. Both hold deleted
  data until they are deleted themselves.
- Entries of the audit log are kept as long as the organization.
- A nickname or a misspelled name in a question goes to the AI provider as it was typed.
- A code from an app can be entered on a false page that passes it on at once. Only passkeys prevent that, and they are not built.
- An organization cannot require the second step from its members yet.
- The answer to a correct password shows whether an account uses the second step.
- The staff can find every account by name and email address, because it has to help people who cannot sign in.
- An address in the audit log, such as `/employees`, says what support opened, and not each name on the page.
- Whoever has the password of the database owner can add staff. That is written to the history, which this account could change.
- One account can create up to 10 organizations, each with a trial.
- An employee's export is not in the audit log.
- `scripts/other-computers.ps1` puts the agent's part of the API on the internet while it runs, and Cloudflare can read
  what passes. It is for tests with test data.
- A signed address works for anyone who has it, for 60 seconds. Uploads have 5 minutes.
- A changed agent could upload the same picture again within 5 minutes after it was deleted. Nobody could
  open it, but it would stay in storage. Give the production bucket a lifecycle rule that deletes objects
  after 366 days.
- Pillow 13.0.0 has CVE-2026-137940, without a fixed version. It is a crash in ImageMath with 32-bit TIFF
  images. The API opens only JPEG files and does not use ImageMath, so CI ignores this one entry.
- `style-src` allows inline styles, because the component libraries write them. Scripts need a nonce.
- Whoever has the private key for [updates of the agent](WINDOWS_AGENT.md#updates) can run programs on every computer that has it. The key
  is never on a server or in the repository.
- Users and sessions have no row-level security, because they belong to people and not to a tenant.
- Whoever controls the database owner account can change the audit log.

## Not built yet

A code-signing certificate for the installer. Encryption at rest is a setting of the database and storage that you choose.

## In the cluster

- No program runs as root, can write to its own disk, has a right it does not need, or has a token for Kubernetes. The namespace can enforce
  the strictest rules (`restricted`).
- Network rules forbid what is not listed. The web server connects to nothing, and nobody reaches the keys of the cloud account.
- Only the migration and the backup get the account that owns the tables.
- The cluster has the public key for backups only. Whoever takes it over cannot read the old ones.
- `/metrics` and `/health` are not routed from outside. They name no organization and no person.
- GitHub refuses to touch production unless its environment has required reviewers.

## Operations

- Create secrets with `scripts/setup-env` or a secret manager. Never commit `.env`.
- Rotate `WP_JWT_SECRET` by moving the old value to `WP_JWT_PREVIOUS_SECRET` and clearing it after
  the access-token lifetime. A refresh token repeated across the change ends that session.
- Rotate `WP_ENCRYPTION_KEY` by moving the old value to `WP_ENCRYPTION_PREVIOUS_KEY`. Keep both, because existing
  entries are not encrypted again. Without the right key, nobody can use their app to sign in, so store a copy away from the
  server.
- Set `FORWARDED_ALLOW_IPS` to the ingress addresses. Use `*` only if nothing else can reach the API.
