# Backup and restore

This describes Docker Compose. For Kubernetes, with encrypted backups every night, see [DEPLOYMENT](DEPLOYMENT.md#7-backups).

## Make a backup

```sh
scripts/backup.sh /srv/backups
```

It writes a folder named after the time, while the system runs:

| File | Content |
|---|---|
| `database.dump` | The whole database, with rules, rights and functions |
| `files.tar` | Screenshots and report files |
| `SHA256SUMS` | Checksums. The restore refuses changed files |

A folder that ends with `.part` is not complete. The queue in Redis is not in the backup. Emails and reports that waited there are lost,
and people can ask for them again.

**Three things are your part:**

1. Keep the folder encrypted and on another machine. It holds personal data and pictures.
2. Keep a copy of `.env` in a different place, such as a password manager. Without `WP_ENCRYPTION_KEY`, nobody with a second step can sign in.
3. Delete old backups. Data that was deleted in WorkPulse stays in them. 30 days are a usual time.

## Restore

On a server without data, with the old `.env` and the same or a newer version of WorkPulse:

```sh
scripts/restore.sh /srv/backups/2026-01-31T02-00-00Z
docker compose up -d --wait
```

The script stops if the database already holds tables, so it cannot overwrite a system. To replace a broken system, first
move it away, and delete its volumes only when you are sure.

After a restore:

- The jobs delete again what became too old.
- Repeat deletions of employees, organizations and accounts that were decided after the backup was made. Nobody else knows about them.
- Links and passwords are those from the time of the backup. A computer whose credential was renewed after it has to be linked again.
- Computers send again only what they had not sent. What was stored between the backup and the failure is lost.

## Test it

```sh
uv run --no-project --with httpx --with pyjwt python scripts/backup_check.py
```

It makes a backup, restores it into a second system, and compares every table, rule, right and file. Then a person signs in there and opens
a file. GitHub does this for each push. On 2026-12-22, a small system (16,600 rows, 38 files, 1.9 MB) needed 2 seconds for the backup
and 13 seconds for the restore. Measure it again with your own amount of data, and repeat a restore of a real backup every three months.
