# Windows agent

The agent runs on an employee's Windows computer, in that person's Windows session. It shows an icon
next to the clock for as long as it runs. It supports Windows 10 version 1809 and later, on x64.

## What it records today

- When the computer starts and shuts down, and when the person signs out of Windows.
- When the agent starts, stops, or ends unexpectedly, and whether it is connected.
- The computer's name, its Windows version and the agent's version.

If a monitoring policy turns it on, and only during working hours unless the policy says otherwise:

- **Active and idle time.** The agent asks Windows every 5 seconds when the keyboard or mouse was last
  used. It installs no hooks, so it cannot see keys or clicks. After the time in the policy, or while the
  session is locked, time counts as idle. Sleep is in neither.
- **Breaks** that the person starts and ends in the agent. Nothing else is recorded meanwhile.
- **The program in front**, by the name its maker gave it. Never the window title.
- **The website in front**, by its domain, in Edge and Chrome. See below.

It has no code that takes pictures of the screen or uses the camera, microphone or files. Screenshots
are planned for Phase 6.

### Websites

The agent reads the address bar through UI Automation, the Windows interface for screen readers. It
keeps the domain and drops the rest at once. It reads nothing while someone types in the address bar,
and nothing in InPrivate, Incognito or guest windows. It recognizes those by English words in the
window name, and those words are not kept. So it records websites only when the browser's interface is
English. In other languages and browsers, only the program is recorded.

### When the policy changes

The agent hears about a change within a minute. If the list of recorded data is different, it shows the
new list and records no activity until the person accepts it. The Computers page shows "Notice not
accepted" meanwhile. Without a connection, the agent follows the last policy for up to a week, because
it knows the working hours only that far.

## Link a computer

1. Install `WorkPulseAgent-<version>.exe`. This needs an administrator of the computer.
2. In the web application, open **Computers**, choose **Link a computer** and pick the employee. Send
   the link to that person. It works once, for 24 hours.
3. On the computer, open **WorkPulse**, choose **Link this computer** and paste the link.
4. The agent shows the organization, the employee and the list of recorded data. Recording starts
   when the person presses **I understand, link this computer**. The server stores which version of
   that list was accepted.

The installer holds no secret. The link names the server, so one installer works for every
organization and for a test server. Several people can share a computer. Each one links it in their
own Windows account.

## What the employee can do

The status window shows whether recording is on, what it covers, the last contact with the server and
the privacy contact. **Quit** stops the agent until the next sign-in, and the organization can see
that it was stopped. The same information is on the "My work" page.

## How it works

| Part | Contents |
|---|---|
| `src/WorkPulse.Agent.Core` | Linking, storage, queue, reporting, policy, activity spans. No Windows code, so an agent for macOS or Linux can reuse it. |
| `src/WorkPulse.Agent.Windows` | Icon, windows, Data Protection, shutdown and startup detection, idle time, program and website in front |
| `installer` | Inno Setup script, and scripts to build and test the installer |
| `tests/WorkPulse.Agent.Harness` | Runs the core without Windows for the browser tests. Never give it to anyone. |

- **Heartbeat.** Every 60 seconds. A computer without a heartbeat for 3 minutes counts as not
  connected. The server chooses the interval.
- **Offline.** Events are encrypted on disk and sent later. Retries wait 5 seconds to 5 minutes. Each
  event has an ID, so the server stores it once even if it is sent twice. The queue holds 50,000
  events. If it is full, the oldest go first, and the Computers page shows that events were lost.
- **Startup.** Windows logs every start, also with "fast startup", which does not reset the uptime
  counter. The agent reads that log and falls back to the counter.
- **Crash or power cut.** The next start reports the last minute in which the agent was alive.
- **Wrong clock.** If the computer's clock is more than 5 minutes off, the server corrects the
  reported times and shows a warning.
- **Logs.** `%LOCALAPPDATA%\WorkPulse\logs`, kept for 14 days, without credentials.

## Security

- The credential belongs to one device. It is stored with Windows Data Protection, so other Windows
  users cannot read it. The server stores only a digest.
- The credential changes every 30 days. The old one works until the new one is used, so a lost answer
  does not lock the computer out.
- Revoking a computer, or deactivating the employee, takes effect at the next request. The agent then
  deletes its credential and its queue.
- The agent accepts only `https` servers, except on the same computer. It always checks the
  certificate and never follows redirects.

A person with full control of the computer can stop the agent or read that Windows account's data.
The agent does not try to prevent this.

## Build and test

On any system with the .NET 10 SDK:

```sh
cd desktop-agent
dotnet build WorkPulse.Agent.slnx
dotnet test tests/WorkPulse.Agent.Core.Tests
```

On Windows, `dotnet test WorkPulse.Agent.slnx` also runs the Windows tests, and `installer\build.ps1`
builds the installer with [Inno Setup 6](https://jrsoftware.org/isinfo.php). `installer\test.ps1`
installs, updates and removes the agent, so run it only on a disposable machine. CI does all of this
on Windows and keeps the installer as the artifact `workpulse-agent-unsigned`.

## Remove it

Windows Settings, Apps, WorkPulse Agent, Uninstall. The folder `%LOCALAPPDATA%\WorkPulse` stays, with
the logs and the encrypted link. Delete it by hand, and revoke the computer in the web application.

## Not built yet

- **Signing.** Windows shows a warning for the installer until it is signed with a code-signing
  certificate.
- **Automatic updates.** They need signed packages, so they wait for the same certificate. Until then,
  install a newer version over the old one.
