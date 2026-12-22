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
| Password guessing | Limits per address, per account, and per account and address; Argon2id | Yes |
| Finding out who has an account | Same answer and similar timing for known and unknown addresses | Answers only |
| Stolen access token | 10-minute life, held in memory, dies with its session | Yes |
| Stolen refresh token | HttpOnly cookie, rotation, reuse ends the session | Yes |
| CSRF | Bearer tokens; the refresh cookie is `SameSite=Strict` with an Origin check | Yes |
| XSS | React escaping, Content Security Policy with a nonce per request | Policy active in the browser test |
| SQL injection | Bound parameters through SQLAlchemy, unprivileged database role | Partly |
| Forged client address | The gateway replaces `X-Forwarded-For`; the API trusts only configured proxies | API part |
| Secrets in logs | Redaction by field name; invalid input is never echoed | Yes |
| Tampering with the audit log | The application role cannot change or delete entries | Yes |
| Unsafe production settings | The application refuses to start | Yes |
| Vulnerable dependencies | `pip-audit`, `npm audit` and image scans in CI | Run locally |

A repeated refresh within 30 seconds returns the same successor token while that successor is unused
(see [ARCHITECTURE.md](ARCHITECTURE.md)). A thief who replays a token in that window shares the
session until either side refreshes later, and that reuse ends it.

## Accepted for now

- `style-src` allows inline styles, because the component libraries write them. Scripts need a nonce.
- Users and sessions have no row-level security, because they belong to people and not to a tenant.
- Whoever controls the database owner account can change the audit log.

## Not built yet

Multi-factor authentication, signing and automatic updates of the agent, upload validation, webhook verification, support
access controls, encryption at rest (a deployment setting) and secret management for Kubernetes.

## Operations

- Create secrets with `scripts/setup-env` or a secret manager. Never commit `.env`.
- Rotate `WP_JWT_SECRET` by moving the old value to `WP_JWT_PREVIOUS_SECRET` and clearing it after
  the access-token lifetime. A refresh token repeated across the change ends that session.
- Set `FORWARDED_ALLOW_IPS` to the ingress addresses. Use `*` only if nothing else can reach the API.
