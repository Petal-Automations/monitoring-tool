# Deployment

This is for real use. For a trial on one small server, [ONLINE_SERVER](ONLINE_SERVER.md) is much shorter.

WorkPulse runs on Kubernetes 1.34 or newer with the Helm chart in `infrastructure/helm/workpulse`. The chart installs the programs. The
database, Redis, the file storage and the mail server are services that you rent or run yourself, because a single database pod in the
cluster would lose everything with its disk.

**What was tested, and what was not.** Each push installs the chart in a real, empty cluster (k3s), uses it over HTTPS, upgrades it, breaks
it, rolls it back, and restores its backup. It has not run in the cluster of a cloud provider, nor with a managed database, a real mail
server or a public certificate. Do that on staging first.

| | Development | Staging | Production |
|---|---|---|---|
| Runs with | `docker compose` | The chart | The chart |
| `environment` | `development` | `staging` | `production` |
| Data | Invented | Invented, never a copy of customers | Real |
| Changes when | You start it | All checks of `main` passed | A person starts it, and a reviewer approves |

Staging and production share nothing: each has its own cluster or namespace, database, Redis, buckets and secrets.

## 1. What you need

| Part | Requirements |
|---|---|
| Kubernetes | 1.34+, two nodes or more, a network plugin that enforces NetworkPolicies, metrics-server |
| Ingress controller | One that is still maintained, such as Traefik. [ingress-nginx is not](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/). It has to allow WebSockets and bodies of 4 MB |
| PostgreSQL 17 | Managed, with a standby in another zone and restore to a point in time. At least 100 connections |
| Redis | Managed, with a replica, `maxmemory-policy noeviction` and saving to disk. Jobs wait there |
| Storage | Two private S3 buckets: files, and backups in another region or account |
| Mail | SMTP with STARTTLS on port 587, and SPF, DKIM and DMARC for the sender's domain |
| Name and certificate | A DNS name that points to the ingress controller. [cert-manager](https://cert-manager.io) can get the certificate |

**Database.** Run the statements of `infrastructure/postgres/init-roles.sh` once as the administrator. They make `workpulse_owner`, which
changes tables, and `workpulse_app`, which sees only rows that the rules allow. WorkPulse refuses to start with a role that could go around
the rules. If your provider encrypts connections, add `?sslmode=verify-full&sslrootcert=system` to both addresses.

**Bucket for files.** Block all public access, turn on encryption at rest, and delete objects after 366 days as a second safety. The chart's
key needs to read, write, delete and list. No CORS rules are needed.

**Bucket for backups.** Another account or region, with versions or an object lock of 30 days, so that a stolen key cannot destroy the old
backups. It needs a key of its own.

Each API pod opens up to 10 connections to the database. Six pods and the workers stay below 100.

## 2. Secrets

Nothing secret is in the chart, in its values, or in this repository. Make the Secrets by hand from files that you delete afterwards, or
with a tool such as External Secrets.

First make a key pair for the backups **on your own computer**. The cluster gets the public key only:

```sh
age-keygen -o workpulse-backup.key    # prints the public key: age1...
```

Keep `workpulse-backup.key` in two safe places. Without it, no backup can be read.

`workpulse.env`:

```sh
WP_DATABASE_URL=postgresql+psycopg://workpulse_app:...@db.internal:5432/workpulse
WP_REDIS_URL=rediss://:...@redis.internal:6379/0
WP_JWT_SECRET=          # openssl rand -hex 32
WP_ENCRYPTION_KEY=      # openssl rand -hex 32. Keep a copy with the backup key
WP_S3_ACCESS_KEY=
WP_S3_SECRET_KEY=
WP_SMTP_USERNAME=
WP_SMTP_PASSWORD=
# Optional: WP_AI_API_KEY (docs/AI.md), WP_BILLING_KEY_SECRET and WP_BILLING_WEBHOOK_SECRET (docs/BILLING.md),
# WP_ERROR_TRACKING_URL (docs/MONITORING.md)
```

`migration.env` holds `WP_MIGRATION_DATABASE_URL`, the same address with the role `workpulse_owner`. `backup.env` holds
`WP_BACKUP_ACCESS_KEY` and `WP_BACKUP_SECRET_KEY`. Remove the comments behind the values, because they would become part of them.

```sh
kubectl create namespace workpulse
kubectl label namespace workpulse pod-security.kubernetes.io/enforce=restricted
kubectl -n workpulse create secret generic workpulse --from-env-file=workpulse.env
kubectl -n workpulse create secret generic workpulse-migration --from-env-file=migration.env
kubectl -n workpulse create secret generic workpulse-backup --from-env-file=backup.env
```

## 3. Settings

Copy `infrastructure/helm/workpulse/values-production.yaml` to a private place and replace every name. `values.yaml` explains each value.
Look twice at these:

- `ingress.trustedProxies`: the network of the ingress controller's pods. If it is wrong, everybody shares one limit for sign-in attempts.
  The controller has to see the real address of visitors: with Traefik, set `externalTrafficPolicy: Local` or use the PROXY protocol.
- `networkPolicy.egress`: the ports to the outside. Put the addresses of your database and Redis there, if they do not change.
- `backup.settings.WP_BACKUP_RECIPIENT`: your public key.
- `settings`: everything from `backend/app/core/config.py` that is not secret.

## 4. Install

```sh
export KUBECONFIG=...
scripts/deploy.sh workpulse <full commit of main> /private/values-production.yaml
```

The script waits until all programs run. Before that, a job changes the database. Nothing new starts if the job fails. Then:

1. Open the address, create an organization, and confirm the email.
2. Link a computer, and look for its screenshot and a report.
3. Start a backup and restore it into an empty database (below).
4. Add yourself as staff ([PLATFORM](PLATFORM.md)), with a second step.
5. Set up [monitoring](MONITORING.md), and check that an alert arrives.

## 5. Deployment through GitHub

`.github/workflows/deploy.yml` publishes the images of each commit on `main` that passed all checks, to
`ghcr.io/petal-automations/monitoring-tool`. The rest is off until you set it up under
[Settings, Environments](https://github.com/Petal-Automations/monitoring-tool/settings/environments):

1. Create the environments `staging` and `production`. Allow only the branch `main` for both.
2. For `production`, add **required reviewers**. Without them the workflow refuses to run.
3. In each, add the secrets `KUBECONFIG` and `HELM_VALUES` (the whole values file), and the variable `PUBLIC_URL`.
   The account in the kubeconfig needs rights in the namespace `workpulse` only.
4. Set the repository variable `STAGING_READY` to `true`. From then on, staging gets every commit that passed.

For production, open [Actions, Deploy](https://github.com/Petal-Automations/monitoring-tool/actions/workflows/deploy.yml), start it with the
commit that staging runs, and let a reviewer approve. The workflow accepts only commits of `main` whose checks passed.

The packages on GitHub may be private at first. Then give the cluster a pull secret and name it in `image.pullSecrets`.

## 6. New versions and the way back

`scripts/deploy.sh` with another commit changes the version. Pods are replaced one after the other, so people notice nothing. In the test
cluster, no request failed.

- **The new version does not start:** the script goes back by itself.
- **It starts, but something is wrong:** `helm -n workpulse history workpulse`, then `helm -n workpulse rollback workpulse <revision> --wait`,
  or start the workflow with the earlier commit.

The way back changes the programs, never the database. This works because of one rule for developers: **a migration may not break the
version before it.** Add a column in one version, and remove the old one in the next. Never run `alembic downgrade` in production, because it
deletes what was written since. If a migration itself destroyed data, restore a backup.

## 7. Backups

Two kinds, because each covers what the other cannot:

| | Restore to a point in time | Encrypted dump |
|---|---|---|
| Made by | The database provider | The chart, every night (`backup.schedule`) |
| Loses at most | Minutes | One day |
| Helps against | Mistakes, broken disks | Loss of the provider's account |

Files are safe through versions and replication of their bucket. For small systems, `backup.files: true` copies them as well.

```sh
kubectl -n workpulse create job backup-now --from=cronjob/workpulse-backup    # make one now
kubectl -n workpulse logs job/backup-now -c store                              # prints its name
```

**Restore**, on a safe computer with Docker, the private key and `psql`. `restore.env` holds `WP_BACKUP_BUCKET`, `WP_BACKUP_REGION`,
`WP_BACKUP_ENDPOINT_URL`, both keys of the bucket, and the private key (`AGE-SECRET-KEY-1...`) as `WP_BACKUP_IDENTITY`:

```sh
mkdir -m 777 restore
run="docker run --rm --env-file restore.env -v $PWD/restore:/work ghcr.io/petal-automations/monitoring-tool/backend:<commit>"
$run python -m app.worker.backup list
$run python -m app.worker.backup fetch workpulse/2026-01-31T02-15-08Z/database.dump.age /work/database.dump
# Into a new, empty database, in which init-roles.sh has run:
pg_restore --dbname=postgresql://administrator@new-db/workpulse --single-transaction --exit-on-error restore/database.dump
```

Then put the new address into both Secrets and restart the programs. Delete the folder `restore`: it holds personal data. What to do after a
restore is in [BACKUP_AND_RESTORE](BACKUP_AND_RESTORE.md). Try this every three months.

## 8. Runbooks

**Alerts** are in [MONITORING](MONITORING.md), each with what to do.

**Change a secret.** Edit the Secret, then `kubectl -n workpulse rollout restart deployment`.

- `WP_JWT_SECRET`: put the old value into `WP_JWT_PREVIOUS_SECRET`, and remove it after an hour.
- `WP_ENCRYPTION_KEY`: put the old value into `WP_ENCRYPTION_PREVIOUS_KEY`, and keep it there as long as something is encrypted with it.
- Password of the database: create the new one, change the Secret, restart, and then remove the old one.
- Backup key: change `WP_BACKUP_RECIPIENT`. Old backups still need the old private key.

**A secret leaked.** Replace it first, and look for its use after that. For `WP_JWT_SECRET`, do not keep the old value: everybody signs in
again.

**The database is full or slow.** Look at the provider's list of slow queries. More API pods make it worse.

**A zone or the cluster is gone.** Make a new cluster, create the Secrets, run `scripts/deploy.sh` with the same commit and values, and change
the DNS name. The database, files and mail are outside the cluster. Computers keep their records and send them later.

**Stop everything** for a restore: `kubectl -n workpulse scale deployment --all --replicas=0`. The autoscaler does not touch a deployment with
zero pods. Start it again with `--replicas=1`, and the autoscaler adds the rest.

## Test it yourself

`scripts/cluster_check.py` does what this page says in a cluster on your computer. The job `cluster` in `.github/workflows/ci.yml` shows how to
start one.
