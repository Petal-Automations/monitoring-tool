# How the numbers are calculated

Every number on the Analytics, Activity and Reports pages follows these rules. They are pure functions in
`backend/app/analytics/calculation.py` and `backend/app/attendance/`, so the same data always gives the same
result. To check a number, open an employee, then a day, and compare it with the timeline.

These numbers describe the use of a computer. They do not measure productivity. Reading, calls, meetings and
thinking can look idle, and an active hour can be of little use. WorkPulse has no productivity score.

## Kinds of time

| Time | Meaning | Where |
|---|---|---|
| Computer on, signed in, agent connected | Events of the computer and its connection | Computer history |
| Monitored time | When the policy and working hours allow recording | Policy of the employee |
| Attendance | From the first to the last activity or break of a working day | Attendance, reports |
| Active | There was keyboard or mouse input | Everywhere |
| Idle | No input for longer than the policy's limit | Everywhere |
| Break | The employee chose "Break" | Everywhere |
| Worked | Active and idle time together | Analytics, reports, "My work" |
| Planned | The shift without its planned break | Reports, "My work" |
| Overtime | Worked time beyond the planned time of the same day | Analytics, reports, "My work" |

- A working day belongs to the date on which its shift starts, in the employee's time zone. See
  [ARCHITECTURE](ARCHITECTURE.md#from-activity-to-attendance).
- Overlapping records of two computers count once.
- After a correction, worked time is the corrected attendance without the recorded breaks. Active and idle time
  stay as they were recorded.
- Nothing is planned on a day off, a holiday or a day of leave, so all work on such a day is overtime. A shift
  is planned from the moment it starts.
- Overtime is calculated for each day. A short day does not reduce the overtime of another day. Whether overtime
  is paid is for the organization to decide.

## Summaries

| Number | Calculation |
|---|---|
| Attendance rate | Days present, divided by days present and absent. Leave, holidays and days off do not count. |
| Worked per person and day | Worked time, divided by days present |
| Active share | Active time, divided by active and idle time |
| Late arrivals | Days on which the first activity came after the shift start and the grace period |
| Average working day | Active, idle and break time, each divided by days present |

- A "day" in these numbers is one person on one day.
- "Before" is the same number of days right before the period. "Last" periods are whole weeks and end
  yesterday, so a day that still runs does not lower an average.
- An employee counts from the hiring date, or from the day on which they were added when there is none. After
  deactivation, they stay in the numbers of earlier days.
- Teams and departments use today's members. Someone who moved takes their past days along.
- A week starts on Monday. The first and last week or month of a period can be cut off by the period.
- The pages calculate at most 80,000 days of people at a time. Beyond that, use a report.

## Programs, websites and categories

For each working day, WorkPulse adds up how long each program and website was in front while the person was
active. It repeats this whenever records arrive late.

Each organization decides which programs and websites belong to a category, and whether a category means work,
neutral or not work. The categories at the start are suggestions, and nothing is in them. Everything without a
rule is "Unclassified", which does not mean anything bad.

- A rule for a program needs its exact name. Upper and lower case are the same.
- A rule for a domain covers its subdomains. The longest matching domain wins, so `play.example.com` can be in
  another category than `example.com`.
- While a website is recorded, its time counts for the website and not for the browser. So every minute is in
  exactly one category.
- A changed rule applies to past days as well.

## Reports

| Report | One row for | Permission |
|---|---|---|
| Attendance | Each person and day | `attendance.read` |
| Working hours, Active and idle time | Each person | `attendance.read` |
| Overtime | Each person and day with overtime | `attendance.read` |
| Teams, Departments | Each group | `attendance.read` |
| Programs, Websites | Each program or website | `activity.read` |
| Screenshots, without the pictures | Each picture | `screenshots.read` |
| Computers | Each linked computer, at this moment | `devices.read` |

Every report also needs `reports.create`. It contains only employees whom its reader can see, checked when the
file is made and again at each download. If the teams of the reader change, old files cannot be opened any more.

Reports cover up to 366 days. A CSV file has at most 500,000 rows and a PDF file 5,000. Durations are hours with
decimals in CSV, and hours and minutes in PDF. PDF files can show Latin, Greek, Cyrillic, Arabic and the main
Indian scripts. Other characters appear as a question mark there, and are complete in CSV.

The subscription report shows active employees, seats and storage for each day, and needs `billing.read`. Reports by schedule and email follow with notifications.
