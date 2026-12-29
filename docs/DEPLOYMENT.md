# InteractIQ deployment

Written for whoever runs the InteractIQ server. Updated 29 December 2026. Earlier server addresses in older documents no longer work.

## Current server

| Item | Value |
|---|---|
| Instance | `i-09a921c82c56c40f6`, m7i-flex.large, 2 vCPU, 8 GB RAM, 4 GB swap |
| System | Ubuntu 24.04, Python 3.12 |
| Application | `/home/ubuntu/interactiq/web` |
| Settings and secrets | `/home/ubuntu/interactiq/api.env`, readable by `ubuntu` only |
| Recordings and reports | `/home/ubuntu/interactiq-data/sessions` |
| Services | `interactiq-api`, `interactiq-tunnel`, `ollama` |
| Listening addresses | API `127.0.0.1:8000`, Ollama `127.0.0.1:11434`. Only SSH is public |

**The public address is temporary.** It comes from a Cloudflare Quick Tunnel and changes whenever the tunnel or server restarts. `interactiq-tunnel-sync` then updates `INTERACTIQ_PUBLIC_BASE_URL` and restarts the API. It cannot update Supabase, so after a change, set the Supabase Site URL and redirect list to the new address, or sign-up and password emails will point to the old one. A domain with a named tunnel removes this problem.

To see the current address:

```bash
grep INTERACTIQ_PUBLIC_BASE_URL /home/ubuntu/interactiq/api.env
```

## Release a new version

On the development machine:

```bash
.venv/Scripts/python.exe -m pytest -q
cd frontend && npm test && npm run build && cd ..
bash deploy/build_release.sh interactiq_release.tgz
scp -i <key.pem> interactiq_release.tgz ubuntu@<server>:/tmp/
```

On the server:

```bash
tar -xzOf /tmp/interactiq_release.tgz deploy/apply_release.sh > /tmp/apply_release.sh
bash /tmp/apply_release.sh /tmp/interactiq_release.tgz                       # code only
bash /tmp/apply_release.sh /tmp/interactiq_release.tgz 006_platform.sql      # with a migration
```

`apply_release.sh` does this in order, and stops at the first problem:

1. Refuses archives that contain secrets, keys, recordings, or `node_modules`.
2. Refuses to run while a recording is being analysed.
3. Runs the full test suite on the new version, before anything changes.
4. Applies the named migrations, each in one transaction. It rolls back if a new table has no row-level security.
5. Copies the running version to `/home/ubuntu/interactiq/backups/`.
6. Installs, restarts `interactiq-api` only, and waits for a healthy answer.
7. Restores the backup by itself if the new version does not become healthy.

It never touches `api.env`, recordings, or the tunnel. `deploy.sh` and `rollback.sh` are for a server with a Git checkout and Node, which this one does not have.

Apply a migration that adds tables before starting code that uses them. The API never creates tables in PostgreSQL by itself.

## First start with migration 006

This release changes who can get in:

1. **New accounts wait for approval.** Accounts that existed before keep their role.
2. **Name an administrator.** Add a line to `api.env` with a login address that is already confirmed, then restart the API. The person becomes an administrator at the next login.

```bash
echo 'INTERACTIQ_ADMIN_EMAIL=<your login address>' >> /home/ubuntu/interactiq/api.env
sudo systemctl restart interactiq-api
```

3. Open **Administration** in the menu. It shows waiting accounts, failed recordings, disk, memory, and who did what.

## Roll back by hand

```bash
ls /home/ubuntu/interactiq/backups
B=/home/ubuntu/interactiq/backups/<name>
rsync -a --delete --exclude /data/ $B/ /home/ubuntu/interactiq/web/
sudo systemctl restart interactiq-api
curl -s http://127.0.0.1:8000/api/health
```

Migrations 005 and 006 only add tables and tighten read rules, so older code keeps working with them in place. Older code does not know about approval: after going back, everyone who registers is a teacher again.

## Service settings outside `api.env`

These files hold no secrets and are kept in `deploy/`:

| File | Installed as | Purpose |
|---|---|---|
| `interactiq-api-ai.conf` | `/etc/systemd/system/interactiq-api.service.d/ai.conf` | Turns local AI on |
| `interactiq-api-offline.conf` | `/etc/systemd/system/interactiq-api.service.d/offline.conf` | Speech models load from the cache only |
| `ollama-interactiq.conf` | `/etc/systemd/system/ollama.service.d/interactiq.conf` | Memory and address limits |

## Local AI

See [QWEN_OLLAMA_SETUP.md](QWEN_OLLAMA_SETUP.md).

## Video, only if a school asks for it

Video is off. Two people must agree before a class is analysed with video: the administrator here, and the teacher for each class.

```bash
cd /home/ubuntu/interactiq/web
../.venv/bin/pip install "onnxruntime>=1.17"                                        # once
PYTHONPATH=src ../.venv/bin/python -m classroom_analytics.pipeline.hand_raise       # once, downloads the 38 MB body-point model
echo 'INTERACTIQ_ENABLE_VIDEO=1' >> /home/ubuntu/interactiq/api.env
sudo systemctl restart interactiq-api
```

On the current server both downloads are already done. Only the setting is missing, on purpose.

What it measures and how well: [VIDEO_INTELLIGENCE_EVALUATION.md](VIDEO_INTELLIGENCE_EVALUATION.md).

## Remove old recordings

Nothing is deleted by itself. This shows what would go, and deletes only with `--apply`. Reports stay.

```bash
cd /home/ubuntu/interactiq/web && set -a && . ../api.env && set +a
PYTHONPATH=src ../.venv/bin/python -m classroom_analytics.api.retention --days 90
```

## One-time named tunnel

1. Confirm the owner controls the domain and Cloudflare zone.
2. Install `cloudflared` on the EC2 host.
3. Run `cloudflared tunnel login`.
4. Set `INTERACTIQ_TUNNEL_HOSTNAME` to the chosen hostname, for example `api.YOUR_DOMAIN.com`.
5. Run `deploy/install-named-tunnel.sh` once.
6. Copy `deploy/interactiq-api.service` to `/etc/systemd/system/` and enable it.
7. Put `INTERACTIQ_PUBLIC_BASE_URL=https://HOSTNAME` in `/home/ubuntu/interactiq/api.env`.
8. Leave frontend `VITE_API_BASE_URL` empty when FastAPI serves the UI.

Tunnel credentials stay in `/etc/cloudflared/` with mode `600`. They are not stored in Git.

HTTPS is terminated by Cloudflare. The origin remains HTTP on localhost.

## Status commands

```bash
sudo systemctl status interactiq-api interactiq-tunnel
sudo journalctl -u interactiq-api -n 100 --no-pager
sudo journalctl -u interactiq-tunnel -n 100 --no-pager
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS https://HOSTNAME/api/health
```

## Frontend environment

```bash
# same-origin production
VITE_API_BASE_URL=

# optional split hosting after a permanent hostname exists
# VITE_API_BASE_URL=https://HOSTNAME
```

## Reboot check

After an EC2 reboot, both services must come back automatically and `https://HOSTNAME/api/health` must still answer on the same hostname.
