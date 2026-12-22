# Privacy

This is a technical description and not legal advice. WorkPulse AI does not make an organization
compliant. Each organization, with its legal advisers, decides whether monitoring is lawful where
it operates, what notice or consent it needs, and how long it may keep data.

## Data collected today

| Data | Purpose | Kept |
|---|---|---|
| Name, email address, password hash | Sign-in | No deletion workflow yet |
| IP address, browser, session times | Session list and security | 30 days after the session ends |
| Employee record: name, work email, code, job title, team, location, start date | Organization structure | No deletion workflow yet |
| Audit entries, with IP address | Accountability | No limit yet |

| Computer name, Windows and agent version, last contact | Which computers are linked, and whether they work | No deletion workflow yet |
| Start and end of the computer, the Windows session and the agent | Device history, and attendance from Phase 5 | No deletion workflow yet |

The last two come from the [Windows agent](WINDOWS_AGENT.md), only after the employee has read the
list of recorded data and linked the computer. **Nothing else is monitored**: no activity, applications,
websites or screenshots.

## Rules for the monitoring phases

These are requirements for later phases, not existing features.

1. An employee sees a notice that names the data collected before monitoring starts.
2. The agent shows its state at all times and cannot be hidden.
3. Collection needs an assigned, active policy. Without one, the agent collects nothing.
4. Working hours limit collection by default. Breaks and pauses stop it.
5. Exclusions apply on the computer, so excluded content is never uploaded.
6. Websites are recorded as domains only, without paths, queries or page content.
7. Screenshots stay off until a policy enables them. Viewing one needs a permission and is recorded.
8. Scheduled jobs delete expired data from the database and from object storage.
9. Employees can see their own records and ask for an export.
10. Nothing goes to an external AI provider unless the organization turns that on.

Employees can already see their own record, their schedule, whether monitoring is on, and the
organization's privacy contact, on their "My work" page. The audit log names the fields changed on an
employee record, but not their values.
