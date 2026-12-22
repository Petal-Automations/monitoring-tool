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
| Start and end of the computer, the Windows session and the agent | Device history | No deletion workflow yet |
| Active, idle and break time, if a policy turns it on | Attendance | No deletion workflow yet |
| Name of the program in front, if a policy turns it on | Activity reports | No deletion workflow yet |
| Domain of the website in front, if a policy turns it on | Activity reports | No deletion workflow yet |
| What a computer records right now, for the live page | Live view for managers | Only the latest state. Each contact replaces it, and a shutdown deletes it |
| Pictures of the screens, if a policy turns them on, with time, computer and program | Decided by the organization | 1 to 365 days, 30 by default, then deleted by a job |
| Who opened which picture, and when | Accountability | No limit yet |
| Daily totals of programs and websites | Analytics and reports | No deletion workflow yet |
| Report files with any of this data | Download by the person who asked for it | 7 days, then deleted by a job |
| AI summaries, questions and answers, with the names of employees | Shown to the person who asked | 30 days, then deleted by a job |
| Notifications, with names of employees and computers | Shown and emailed to people whose role covers them | 90 days, then deleted by a job. Sent emails stay in the mailbox |
| Scheduled reports: kind, period, team | Making the report again | Until the person deletes the schedule or leaves |
| What the staff of the platform did, and requests for support access, with IP address | Accountability | No limit yet |
| Subscription, amounts and states of payments, IDs at the payment provider. No names or cards | Billing | No deletion workflow yet |
| Leave days, paid or unpaid. There is no field for a reason. | Attendance | No deletion workflow yet |

The computer and activity data comes from the [Windows agent](WINDOWS_AGENT.md), only after the employee
has read the list of recorded data and accepted it. **Activity is off in every new organization.** When a
policy change alters that list, activity recording waits until the employee accepts the new one.
**Screenshots are a separate switch, and also off.** Before you turn them on, ask whether less would do.

The staff of the platform sees no employee data. With [support access](PLATFORM.md), which the organization has to allow, it sees names, email addresses and computers
of employees for a limited time, and still nothing about their work.

## Rules for monitoring

Rules 1 to 7, 9 and 10 are built, and 8 for screenshots, reports, notifications and AI texts.

1. An employee sees a notice that names the data collected before monitoring starts.
2. The agent shows its state at all times and cannot be hidden.
3. Collection needs an assigned, active policy. Without one, the agent collects nothing.
4. Working hours limit collection by default. Breaks and pauses stop it.
5. Exclusions apply on the computer, so excluded content is never uploaded.
6. Websites are recorded as domains only, without paths, queries or page content.
7. Screenshots stay off until a policy enables them. Viewing one needs a permission and is recorded, and the employee sees who looked.
8. Scheduled jobs delete expired data from the database and from object storage.
9. Employees can see their own records and ask for an export.
10. Nothing goes to an external AI provider unless the organization turns that on. Employees see it on their page. [AI](AI.md) lists what is sent.

Employees can already see their own attendance, worked time and overtime, live state, timeline, programs, websites and screenshots, as
their managers do. They can download all of it for up to 31 days at a time, with the list of people who opened
their pictures. They also see their record, their schedule, whether monitoring is on and the
organization's privacy contact, on their "My work" page. The audit log names the fields changed on an
employee record, but not their values.
