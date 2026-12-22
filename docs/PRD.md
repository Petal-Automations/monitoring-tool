# Product requirements

The full requirements are in the project brief of 22 December 2026. This document records the
product decisions that the code follows.

## Purpose

WorkPulse AI helps organizations understand attendance, working time and computer use, with rules
that the people being monitored can read. Customers are IT and software companies, BPOs, agencies,
support teams, and remote or hybrid organizations of any size.

## Users

| User | Needs |
|---|---|
| Employee | To know when monitoring is on, what is collected, and see their own records |
| Supervisor, team manager | Status and activity of their own team |
| HR manager | Attendance, leave and working-time reports |
| Organization owner, admin | Policies, people, devices, billing and access control |
| Platform super admin | Customer organizations, plans and platform health |

## Capabilities

Attendance and work sessions; computer startup, shutdown, sign-in and uptime; active and idle time;
breaks; application and website usage; periodic screenshots; live status; activity timeline;
analytics and reports; AI summaries; subscription billing; employee portal; platform administration.
Status is tracked in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Limits that no setting can change

- No hidden screenshots, covert mode or concealed agent.
- No keylogging, credential capture or browser form capture.
- No webcam or microphone recording.
- No bypass of operating-system permissions, and no remote access without authorization.
- No automated decisions on hiring, firing, discipline or pay.

## Rules for measurement

Device uptime, signed-in time, attendance, active time, idle time, break time and monitored time are
separate measures. None of them is presented as productivity. Monitoring is limited to configured
working hours by default and stops during breaks. The default screenshot interval is 120 seconds,
and screenshots stay off until a policy turns them on.

## Pricing

Example prices per employee per month, stored as data and not in code: Basic ₹149, Professional
₹299, Business ₹449, Enterprise custom.
