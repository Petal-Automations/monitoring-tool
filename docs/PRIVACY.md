# Privacy

This is a technical description and not legal advice. WorkPulse AI does not make an organization
compliant. Each organization, with its legal advisers, decides whether monitoring is lawful where
it operates, what notice or consent it needs, and how long it may keep data.

## Data collected today

| Data | Purpose | Kept |
|---|---|---|
| Name, email address, password hash | Sign-in | Until the person deletes the account |
| IP address, browser, session times | Session list and security | 30 days after the session ends |
| Employee record: name, work email, code, job title, team, location, start date | Organization structure | Until the employee is erased |
| Audit entries, with IP address | Accountability | With the organization |
| Computer name, Windows and agent version, last contact | Which computers are linked, and whether they work | Until the employee is erased |
| Start and end of the computer, the Windows session and the agent | Device history | Until the time that the organization chose, 365 days for new organizations |
| Active, idle and break time, if a policy turns it on | Attendance | Until the time that the organization chose, 365 days for new organizations |
| Name of the program in front, if a policy turns it on | Activity reports | Until the time that the organization chose, 365 days for new organizations |
| Domain of the website in front, if a policy turns it on | Activity reports | Until the time that the organization chose, 365 days for new organizations |
| What a computer records right now, for the live page | Live view for managers | Only the latest state. Each contact replaces it, and a shutdown deletes it |
| Pictures of the screens, if a policy turns them on, with time, computer and program | Decided by the organization | 1 to 365 days, 30 by default, then deleted by a job |
| Who opened which picture, and when | Accountability | With the organization, or until the employee is erased |
| Daily totals of programs and websites | Analytics and reports | Until the time that the organization chose, 365 days for new organizations |
| Report files with any of this data | Download by the person who asked for it | 7 days, then deleted by a job |
| AI summaries, questions and answers, with the names of employees | Shown to the person who asked | 30 days, then deleted by a job |
| Notifications, with names of employees and computers | Shown and emailed to people whose role covers them | 90 days, then deleted by a job. Sent emails stay in the mailbox |
| Scheduled reports: kind, period, team | Making the report again | Until the person deletes the schedule or leaves |
| What the staff of the platform did, and requests for support access, with IP address | Accountability | No limit yet |
| Subscription, amounts and states of payments, IDs at the payment provider. No names or cards | Billing | With the organization |
| Calculated attendance and corrections | Attendance | With the organization, or until a time of 30 to 3650 days that it chose |
| Leave days, paid or unpaid. There is no field for a reason. | Attendance | With the organization, or until a time of 30 to 3650 days that it chose |

The computer and activity data comes from the [Windows agent](WINDOWS_AGENT.md), only after the employee
has read the list of recorded data and accepted it. **Activity is off in every new organization.** When a
policy change alters that list, activity recording waits until the employee accepts the new one.
**Screenshots are a separate switch, and also off.** Before you turn them on, ask whether less would do.

The staff of the platform sees no employee data. With [support access](PLATFORM.md), which the organization has to allow, it sees names, email addresses and computers
of employees for a limited time, and still nothing about their work.

## Deletion

| What | Who decides | When it happens |
|---|---|---|
| Activity, programs, websites and device history by age | Whoever can change the settings of the organization | Automatically after 30 to 3650 days, checked every hour. A changed time deletes nothing for one day |
| Attendance and leave by age | The same, and off at first, because a law can ask for a minimum time | Never before the activity of the same day |
| A former employee with everything recorded, pictures and computers | Whoever manages employees, after the employee was deactivated | 7 days later. It can be stopped until then |
| An organization with everything in it, also its audit log | An owner, with the password. All owners get an email | 14 days later. It can be stopped until then. A paid subscription has to be cancelled first |
| An account | The person, with the password and the second step | At once. The last owner of an organization has to hand it over or delete it first |

The jobs `maintenance.purge_recorded_data` and `maintenance.erase` do this, and the health page of the platform shows
whether they run. The application's database role cannot delete recorded data. It can only call functions that check the time
themselves. A computer that was away for long cannot bring deleted days back.

These things remain for some time and expire by themselves: reports that name an erased employee (7 days), AI texts (30 days) and
notifications (90 days). The audit log keeps the ID of an erased employee, and not the name. Sent emails stay in the mailbox.
**Backups still hold deleted data until they are deleted**, see [backup and restore](BACKUP_AND_RESTORE.md).
Organizations that existed before this was built keep everything until they choose a time.

## Rules for monitoring

All of these rules are built.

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
