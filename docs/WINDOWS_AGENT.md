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

- **Pictures of all screens**, at the interval in the policy. See below.

It has no code that uses the camera or the microphone, or that reads the person's files.

### The live page

With each heartbeat, the agent also sends what it records at that moment: active, idle or on a break, since
when, and the program and website in front. It sends nothing more than it records anyway. A change between
active, idle and break goes to the server right away, and a new program or website with the next heartbeat,
within a minute. The server keeps only the latest state.

### Websites

The agent reads the address bar through UI Automation, the Windows interface for screen readers. It
keeps the domain and drops the rest at once. It reads nothing while someone types in the address bar,
and nothing in InPrivate, Incognito or guest windows. It recognizes those by English words in the
window name, and those words are not kept. So it records websites only when the browser's interface is
English. In other languages and browsers, only the program is recorded.

### Pictures of the screens

They are a separate switch in the policy, and need "Active, idle and break time" as well. The first one
comes a whole interval after recording starts or a break ends. Each time, the icon shows a red dot for a
few seconds, and the status window shows when the last one was taken.

The agent takes no picture:

- outside the times in which it records activity, during a break, or while the computer is idle or locked;
- while an excluded program or website is open and not minimized, also behind other windows;
- while a private browser window is open and not minimized. A browser window counts as private when the
  agent cannot tell: Edge and Chrome in another language than English, their app windows without an
  address bar, and browsers such as Brave, Opera and Vivaldi;
- when a program or website is excluded and the agent cannot recognize one that is visible. For Firefox,
  it cannot read the address, so any excluded website stops pictures while Firefox is open;
- while less than 1 GB is free on the disk.

It looks at the open windows before and after the picture, and drops the picture if something changed.
Windows that protect themselves against pictures stay black. A browser that the agent does not know at
all counts as an ordinary program, so exclude it by name if people use one.

A picture waits as an encrypted file until the storage has it, and is then deleted. At most 1,000 pictures
or 500 MB wait. Pictures that are older than the deletion time in the policy are deleted without being sent.

### When the policy changes

The agent hears about a change within a minute. If the list of recorded data is different, it shows the
new list and records no activity until the person accepts it. The Computers page shows "Notice not
accepted" meanwhile. Without a connection, the agent follows the last policy for up to a week, because
it knows the working hours only that far.

## Link a computer

1. In the web application, open **Computers**, choose **Add a computer**, pick the employee and download
   the agent file. It works for one computer, for 24 hours. The page also says what this person's policy records.
2. Open the file on the employee's computer, in that person's Windows account. Installing needs an
   administrator of the computer. Windows warns about an unknown publisher until the installer is signed.
3. WorkPulse opens and shows the organization, the employee and the list of recorded data. Recording starts
   when the person presses **I understand, link this computer**. The server stores which version of
   that list was accepted. If the person closes the window, the agent asks again at the next sign-in.

The computer appears on the Computers page at once, and what it records on the live page within about a minute.
Activity, programs, websites and pictures need a policy that turns them on, and they are off at first.

If the agent is already installed, open the same file again, or open **WorkPulse**, choose **Link this
computer** and paste the link that the dialog also shows. A computer that is already linked shows the notice of the new
link. If the person agrees, it reports only to the new one, and what it had not sent yet is deleted. The old entry stays on
the Computers page until it is revoked. Several people can share a computer. Each one links it in their own Windows account.

### How the file knows the employee

The server takes the installer, which is the same for everybody, and writes the link behind its end. Whoever has
the file can link one computer to that employee, as with the link itself, so send it only to that person. The agent
keeps the link encrypted until it is used. A silent installation (`/VERYSILENT`) does not open WorkPulse, so it does
not use the link.

### Publish a version

The server fetches the installer of its own version from the releases of this repository, the first time somebody
downloads it, and keeps it in `/tmp`. It needs outgoing `https` to `github.com` and
`release-assets.githubusercontent.com`. `WP_AGENT_INSTALLER` names a file or another address instead.

The Deploy workflow publishes the installer from `main` after all checks have passed, once for each version. So raise the
version with every change to the agent, in `desktop-agent/Directory.Build.props` and `backend/app/devices/installer.py`.

## What the employee can do

The status window shows whether recording is on, what it covers, the last contact with the server and
the privacy contact. **Quit** stops the agent until the next sign-in, and the organization can see
that it was stopped. The same information is on the "My work" page.

## How it works

| Part | Contents |
|---|---|
| `src/WorkPulse.Agent.Core` | Linking, storage, queue, reporting, policy, activity spans. No Windows code, so an agent for macOS or Linux can reuse it. |
| `src/WorkPulse.Agent.Windows` | Icon, windows, pictures of the screens, Data Protection, shutdown and startup detection, idle time, program and website in front |
| `installer` | Inno Setup script, and scripts to build and test the installer |
| `tests/WorkPulse.Agent.Harness` | Runs the core without Windows for the browser tests. Never give it to anyone. |

- **Heartbeat.** Every 60 seconds, and when activity, idle time or a break begins. A computer without a heartbeat for 3 minutes counts as not
  connected, and one that shuts down does so at once. The server chooses the interval.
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

## Updates

An installer can be built so that computers fetch later versions by themselves. An ordinary build, such as
the one that CI keeps, never looks for any. The window of the agent says which kind it is.

Windows runs two tasks, which everybody can see in the Task Scheduler under `WorkPulse`. `Update` looks for a
new version when the computer starts and every four hours. `Start` opens the agent again after an update.

1. The computer fetches `latest.json` and `latest.json.sig` from the address in the installer. It refuses
   an offer that the maker has not signed, or that is not newer.
2. It fetches the installer, and deletes it again if its size or SHA-256 differs from the signed offer.
3. It waits until the agent does not run, usually until the next start of the computer. Nobody's work is interrupted.
4. It installs, and asks the new version whether it works. If not, the old files come back and this
   version is not tried again.

This signature is separate from the code-signing certificate that Windows wants for installers.

**Set it up once.** Make the key on a computer that is not connected to the build system, and keep it like the
key of a safe. Whoever has it can run programs as the system on every computer with the agent.

```sh
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out update-key.pem
openssl pkey -in update-key.pem -pubout -outform DER | base64 -w0    # the public key
```

**For each version,** on Windows with PowerShell 7:

```powershell
.\installer\build.ps1 -Version 0.8.0 -UpdateAddress https://updates.example.com/agent/ -UpdateKey <public key>
.\installer\release.ps1 -Installer .\artifacts\installer\WorkPulseAgent-0.8.0.exe `
    -Address https://updates.example.com/agent/WorkPulseAgent-0.8.0.exe -Key D:\update-key.pem
```

Upload the installer first, then `latest.json.sig`, then `latest.json`. Try the version on a computer of your own
before. To take back a version, release the old code again with a higher number, because no computer goes to a lower one.

If the key is lost or stolen, computers have to get an installer with a new key by hand.

## Build and test

On any system with the .NET 10 SDK:

```sh
cd desktop-agent
dotnet build WorkPulse.Agent.slnx
dotnet test tests/WorkPulse.Agent.Core.Tests
```

On Windows, `dotnet test WorkPulse.Agent.slnx` also runs the Windows tests, and `installer\build.ps1`
builds the installer with [Inno Setup 6](https://jrsoftware.org/isinfo.php). `installer\test.ps1`
installs, updates and removes the agent, and `installer\test-update.ps1` lets it update itself, so run them only on a disposable machine. CI does all of this
on Windows and keeps the installer as the artifact `workpulse-agent-unsigned`.

## Remove it

Windows Settings, Apps, WorkPulse Agent, Uninstall. The folder `%LOCALAPPDATA%\WorkPulse` stays, with
the logs and the encrypted link. Delete it by hand, and revoke the computer in the web application.

## Not built yet

- **Signing.** Windows shows a warning for the installer until it is signed with a code-signing
  certificate. A signature covers the whole file, so the link then has to travel in another way than behind its end.
