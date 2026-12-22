# Platform administration, support access and notifications

For whoever runs WorkPulse AI for several organizations.

## Who belongs to the staff

Only whoever controls the server can decide that. No page and no endpoint can, not even for the staff itself, because the
database refuses it to the application.

```sh
docker compose run --rm migrate python -m app.admin.cli add someone@example.com
docker compose run --rm migrate python -m app.admin.cli remove someone@example.com
docker compose run --rm migrate python -m app.admin.cli list
```

The person needs an account with a verified email address. After the next sign-in, "Platform" appears in the
navigation. The area asks for the password again every 12 hours. For everyone else it does not exist and answers 404,
whatever their role in an organization is.

The area and support access also need the second step for sign-in. Each member of the staff turns it on under "Your
account" with an authenticator app. Keep these accounts few.

## Someone lost their phone and their recovery codes

First make sure who is asking, for example with a call to a number that you know already. Then:

```sh
docker compose run --rm migrate python -m app.admin.cli reset-second-factor someone@example.com
```

This works for every account, ends all its sessions, and is in the history. The password alone signs in afterwards.

## What the area does

| Page | What it is for |
|---|---|
| Overview | Totals of all organizations, plans and monthly income |
| Organizations | Numbers and subscription of each one. Suspend it, give it a plan, end a trial, ask for support access |
| Plans and prices | Create and change plans. What a plan contains changes at once for everyone who has it. A new price is only for new customers |
| Accounts | Find an account, and disable or enable it |
| System health | Database, Redis, storage, waiting work, and when each regular job last worked |
| History | Everything that the staff did. The application cannot change or delete it |

The staff sees numbers about an organization, its owners, invoices and subscriptions. **It sees no employee and no recorded data.**
Every change to an organization or account needs a reason. Those about an organization are in its own audit log too, with the reason.

- **Suspending** closes an organization to its members and stops recording. It deletes nothing and does not cancel a paid
  subscription. Cancel that in Razorpay, or the customer keeps paying.
- **Giving a plan** is for agreements outside the price list, such as Enterprise, or a longer trial. Nothing is charged, there are no
  extra days, and it ends by itself. It is refused while a paid subscription runs.
- **Settings of the server**, such as keys, are shown only as "set up" or not. They are changed on the server.

## Support access

Sometimes numbers are not enough to help. Then:

1. A person of the staff asks for access to one organization, with a reason and a time of 1 to 72 hours.
2. Whoever has `support.manage` there, at first owners and administrators, gets a message and an email. They allow or refuse it under
   "Support access". Without an answer, the request ends after 7 days.
3. The time starts when they allow it. That one person can then open the organization, sees a red line about it on every page, and
   can only look.
4. It ends by itself, or as soon as the organization ends it, or when the person leaves the staff.

They see how things are set up: settings, roles, members, employees, computers, policies and the subscription. They cannot see attendance,
activity, screenshots, the audit log, reports or AI texts. Each request for data is written to the organization's audit log with its address.

## Notifications

| Kind | Who hears about it | At first |
|---|---|---|
| Someone links a computer | `devices.manage` | In the application |
| A computer reports a problem, repeated each week | `devices.manage` | In the application |
| No contact with a computer for 3 days | `devices.manage` | In the application |
| Late and missing people on the day before, from 7:00 | `attendance.read` | In the application |
| A plan ends within 3 days or has ended, a payment failed | `billing.read` | Also by email |
| The staff of the platform asks for access | `support.manage` | Also by email |
| A scheduled report or AI summary is ready, or failed | Its owner | Also by email |

Each person changes this for themselves, for each organization. Whoever sees only their own teams hears only about them. The role is checked again
when an email leaves and when the page is opened, so a former member gets nothing. Messages are deleted after 90 days.

Changed passwords, and sessions that were ended because an old key was used again, are always reported by email.

Emails wait in the database and leave once a minute. A failed one is tried again after 2, 4, 8 minutes and so on, 8 times in all, about
four hours. Then it counts as given up, and System health shows it. An email can arrive twice if a worker stops at the wrong moment.

## Scheduled reports

Everyone who can make reports can schedule up to 20, for each day, week or month. They run at 6:00 in the time zone of the organization, about
the period before. Each run uses the rights, the plan and the AI consent of that moment. If one of them is missing, nothing is made, and the page says
why. The email contains a link and never the file. If the server was off at 6:00, the report is made later, about the same days. If it was off for several periods, only the
first of them is made up for.

## Not built

- Use of the API for each organization. Technical metrics are in [MONITORING](MONITORING.md).
- Changing the configuration of the server in the browser. Secrets do not belong there.
- Messages to a phone, or to chat applications.
