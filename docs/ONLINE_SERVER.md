# WorkPulse on one online server

For a trial with test data. The dashboard gets its own https address, and the Windows program can connect from any network. **Nothing runs on
your own computer.** For real employees and customers, see [DEPLOYMENT](DEPLOYMENT.md) and what is still missing in the
[release report](RELEASE_REPORT.md).

## What you need

- **A server** with Ubuntu 24.04 or newer, 4 GB of memory, 40 GB of disk and a public IPv4 address. Choose a place near the employees, such as Mumbai
  or Bangalore. A new, empty one is best. If another website already runs there, the script says so and stops.
- **Open ports** 80, 443 and 8025. Many providers open all of them. AWS Lightsail opens only some: add the others under "Networking".
- **A domain name, if you have one.** Add an A record, such as `workpulse.example.com`, with the address of the server.
  Without one, WorkPulse uses a free name such as `203-0-113-5.sslip.io`.

Use a name of your own if you want to keep the system. The free name belongs to a service that many people share, so it can fail to get a
certificate on a busy day. If the name changes later, every computer has to be linked again.

## Set it up

1. Open the terminal of the server. Most providers have a button for it in the browser, called "Terminal", "Console" or "Connect". On Linode it is "Launch LISH Console", and you sign in as `root`.
2. Paste one line, and press Enter:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/Petal-Automations/monitoring-tool/main/scripts/install-server.sh | sudo bash
   ```

   With your own domain name, end the line with `| sudo bash -s -- workpulse.example.com` instead.
3. After some minutes it shows the address of the dashboard, and a second address with a password for the emails.
4. Open the dashboard, create your organization, and click the link in the email that arrives on the second address.

## Emails

At first, the server sends no real email. It keeps each one on the page with the emails, also invitations and new passwords for other people.
This also keeps strangers out: without that password, nobody can confirm a new account.

To send real emails, add these lines to `/opt/workpulse/.env`, and paste the line from above again. From then on, everyone who finds the address
can create an organization.

```sh
WP_SMTP_HOST=smtp.example.com
WP_SMTP_PORT=587
WP_SMTP_USERNAME=
WP_SMTP_PASSWORD=
WP_EMAIL_FROM=WorkPulse AI <no-reply@example.com>
```

Some providers block port 587, such as DigitalOcean, and Linode for new accounts. Linode opens it if you ask its support.

## Later

Run these as administrator in `/opt/workpulse`.

| To | Do this |
|---|---|
| Get the newest version | Paste the line from above again. Address, passwords and data stay |
| Make a backup | `scripts/backup.sh`, then keep a copy elsewhere, with `.env`. See [BACKUP_AND_RESTORE](BACKUP_AND_RESTORE.md) |
| See what is wrong | `docker compose ps`, and `docker compose logs --tail 50 api` |
| Add platform staff | See [PLATFORM](PLATFORM.md) |
| Stop it | `docker compose stop`. The provider still charges until you delete the server |

## What was tested

Each push sets it up on a throwaway machine with the same script, twice, and uses it over https (`scripts/server_check.py`). That machine has
no public address, so **a certificate from a public authority and a server at a provider are not tested yet.** The first real setup does that.

It is one machine without a spare: if it stops, the dashboard stops. Linked computers keep their records and send them later.
