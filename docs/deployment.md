# Deploying to a Linux server

One server runs everything with Docker Compose: the database, the API, the web server, a maintenance job and nightly backups. Only the web server is reachable from outside.

[Updating](#updating) means a short outage. In tests on a development PC, without the sample users, the site was unavailable for 12 to 21 seconds while `docker compose up -d` replaced the app containers, and about 25 seconds when the database was replaced too. Allow more on a slow or busy server (over a minute has been seen) or when a migration has much to do.

HTTPS has not been tested with a real domain yet, only with a local certificate. Treat the first deployment as that test, and go through the [checklist](#go-live-checklist).

## Requirements

- A Linux server with 2 GB RAM. Adding 2 GB of swap is a sensible margin for building the images on the server.
- 20 GB of disk. The database, images and backups need much less at first; the rest is room for updates and old dumps.
- [Docker Engine](https://docs.docker.com/engine/install/) 25 or newer with the Compose plugin, and `git`. Check with `docker version` and `docker compose version`.
- A domain name you control.

The commands below assume your user can run `docker` (it is in the `docker` group). Otherwise put `sudo` in front.

## DNS and firewall

1. Add a DNS `A` record for your domain, pointing at the server. Do not add an `AAAA` (IPv6) record, and remove any that exists. The Compose networks are IPv4 only, so Docker would normally relay IPv6 visitors through one internal address: to the app they would all be one client, sharing one login rate limit.
2. Open ports 80/tcp, 443/tcp and 443/udp, both in your provider's firewall and on the server. With `ufw`:

   ```bash
   sudo ufw allow OpenSSH
   sudo ufw allow 80,443/tcp
   sudo ufw allow 443/udp
   sudo ufw enable
   ```

Port 80 is needed to get the certificate. The database is not published. Docker's published ports bypass `ufw` rules, so do not rely on `ufw` to hide a port you publish yourself.

## Get the code onto the server

Put it in `/opt/game-tracker` (the examples below use that path).

```bash
sudo mkdir -p /opt/game-tracker && sudo chown "$USER" /opt/game-tracker
git clone <repository-url> /opt/game-tracker
```

If the version you want is not in a repository the server can reach, send it from your computer as a git bundle. On your computer, with that version on the `main` branch:

```bash
git bundle create game-tracker.bundle main
scp game-tracker.bundle you@server:
```

On the server:

```bash
git clone -b main game-tracker.bundle /opt/game-tracker
```

## Create the settings

```bash
cd /opt/game-tracker
./deploy/init-env.sh games.example.com
```

This writes `.env` with random database passwords, your domain as `SITE_ADDRESS`, and `PUBLIC_ORIGIN=https://games.example.com`. It never overwrites an existing `.env`. Keep `.env` private.

Review [the settings](#settings) before the first start, in particular `LOAD_SAMPLE_USERS`, `DEMO_ENABLED` and `REGISTRATION_ENABLED`.

## First start

```bash
docker compose up -d --build
```

This builds the images, starts MySQL, creates the tables, loads the data (about 118,000 games) and then starts the site. Expect several minutes for the whole first start; it depends mostly on the server's disk and network. Loading the data itself took about a minute on a development PC, and a small server will be slower. Watch the loading with:

```bash
docker compose logs -f setup
```

If the load is interrupted, running `docker compose up -d` again redoes it.

## Check that it works

```bash
docker compose ps -a
curl -fsS https://games.example.com/api/ready
```

`setup` should show `Exited (0)`; `db`, `api`, `web`, `maintenance` and `backup` should be running and `healthy`. `/api/ready` answers `{"status":"ok"}` once the database is reachable and up to date. Then open the site, register an account, log out and log in again.

## Logs

```bash
docker compose logs -f               # everything
docker compose logs --tail 100 api   # one service: db, setup, api, web, maintenance, backup
```

Each service keeps at most three 10 MB log files. Unexpected errors shown to users include a request id; search the `api` log for it.

## Updating

```bash
cd /opt/game-tracker
docker compose run --rm --no-deps backup once
git pull
docker compose build --pull
docker compose pull db backup
docker compose up -d
docker compose ps -a
```

With a bundle, copy a new one over the old `~/game-tracker.bundle` first; `git pull` reads from it. `setup` applies new database migrations before the new API starts. The site is down from `docker compose up -d` until the new containers are healthy, usually well under a minute.

Migrations are not undone by going back to older code. To roll back an update that changed the database, check out the old commit, rebuild, and only then [restore](#restoring) the dump you took before updating:

```bash
git checkout <old-commit>
docker compose build
./deploy/restore.sh gametracker-YYYYMMDDTHHMMSSZ.sql.gz
```

Do not skip the build. The restore script starts whatever images were built last, and the newer ones would apply their migrations to the restored database again. `git log` shows the commits; `git checkout main` goes back before the next update.

## Settings

Edit `.env`, then run `docker compose up -d` to apply. The full list is in [.env.example](../.env.example) and [architecture.md](architecture.md#settings-environment-variables).

| Setting | Default | Meaning |
|---|---|---|
| `SITE_ADDRESS` | | Your domain. A bare domain turns on HTTPS. |
| `PUBLIC_ORIGIN` | | `https://` plus your domain, with no path. |
| `REGISTRATION_ENABLED` | `true` | `false`: nobody can create an account. Existing accounts still work. |
| `DEMO_ENABLED` | `true` | `false`: no demo login, and existing demo sessions stop working. |
| `LOAD_SAMPLE_USERS` | `true` | `false`: load the games without the made-up users. Only read while the database is empty. |
| `SESSION_DAYS` | `30` | How long a login lasts. |
| `BACKUP_KEEP_DAYS` | `14` | Older dumps are deleted after a successful new one. |

Keep `COOKIE_SECURE=true` and `ALLOW_INSECURE_HTTP=false` on a server.

The demo account is shared by every visitor. They can change its library and platforms, which are reset once a day. To reset it now:

```bash
docker compose exec api python -m app.cli reset-demo
```

## Removing the sample users

The 25,000 sample users, their libraries and their reviews are made up. To delete them from a running site (real accounts are not touched):

```bash
docker compose run --rm --no-deps backup once
docker compose exec api python -m app.cli remove-sample-users
```

The command says how many users it will delete and asks you to type `yes`.

The ratings and top-rated lists then come only from your own users, so they start out nearly empty. Also set `LOAD_SAMPLE_USERS=false` in `.env`, so that a rebuild from an empty database does not bring them back.

Before running the site publicly, check the terms of the data sources: [IGDB](https://api-docs.igdb.com/) and the [SteamSpy-based dataset](https://huggingface.co/datasets/FronkonGames/steam-games-dataset).

## Backups

The `backup` service dumps the database to `./backups` every night at 03:00 UTC, and at start if there is no dump from the last 24 hours. Its health check turns unhealthy if the newest dump is more than 26 hours old.

```bash
docker compose run --rm --no-deps backup once   # dump now
./deploy/restore.sh                             # list dumps
```

**These dumps are on the same machine as the database.** If the server or its disk is lost, so are they. Copy them somewhere else.

**The dumps contain usernames and password hashes.** The files are readable by root only. Keep the copy private, and encrypted if the destination is not yours.

### Copy them off the server

With `rsync` to another machine over SSH. Create a key for root and authorize it on the destination:

```bash
sudo ssh-keygen -t ed25519 -f /root/.ssh/backup_key -N ""
sudo ssh-copy-id -i /root/.ssh/backup_key.pub backup@backup.example.com
```

Then create `/etc/cron.d/game-tracker-backup` containing one line:

```
30 4 * * * root rsync -a --exclude='.*' -e 'ssh -i /root/.ssh/backup_key' /opt/game-tracker/backups/ backup@backup.example.com:game-tracker-backups/
```

The time is the server's local time; make it later than 03:00 UTC. This never deletes from the destination, so prune old files there.

Or with [rclone](https://rclone.org/) to cloud storage: run `sudo rclone config` to define a remote (an [encrypted](https://rclone.org/crypt/) one is best), then use this line instead:

```
30 4 * * * root rclone copy /opt/game-tracker/backups offsite:game-tracker-backups --exclude ".*"
```

Run the command once by hand with `sudo` and check that the files arrived.

## Restoring

```bash
./deploy/restore.sh                                           # list the dumps
./deploy/restore.sh gametracker-YYYYMMDDTHHMMSSZ.sql.gz       # restore one
```

The script checks the dump, asks you to type `restore`, stops the site, takes a safety dump of the current data, replaces the database and starts the site again. If the database is too broken to dump, run it with `SKIP_SAFETY_BACKUP=1` in front. Everything written after the dump was taken is lost, including new accounts. Everyone has to log in again: the script deletes all sessions, so that one ended after the dump (by logging out or changing a password) does not start working again. A password changed after the dump is back to the old one.

The site is down for the whole restore. With the full data this took 3.5 minutes on a busy PC.

On a new server: follow this guide up to the first start, copy the dump into `/opt/game-tracker/backups/` (with `sudo`), and restore it. The new server's `.env` passwords do not have to match the old ones.

Try a restore once before you need one.

## Forgotten passwords

The app has no email, so it cannot send reset links. A logged-in user can change their password in the app. For someone who cannot log in, first make sure the person asking really owns the account, then set a new password as the operator:

```bash
docker compose exec api python -m app.cli set-password <username>
```

It asks for the new password twice without showing it, applies the same rules as registration and logs that account out everywhere. It refuses the sample users and the demo account. From a script, add `-T` after `exec` and send the password as one line on standard input; keep it out of your shell history.

Give the user the temporary password over a channel you trust, and ask them to change it.

## Changing the database passwords

`DB_PASSWORD` and `DB_ROOT_PASSWORD` in `.env` are applied only when the database is first created. Editing them later locks the app out. To change them, change MySQL first.

1. Make two new values, for example with `openssl rand -hex 24`.
2. Open MySQL as root (this uses the current root password from the container's environment):

   ```bash
   docker compose exec db sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot'
   ```

3. At the `mysql>` prompt, with your new values (use your `DB_USER` if you changed it):

   ```sql
   ALTER USER 'gametracker'@'%' IDENTIFIED BY 'new-app-password';
   ALTER USER 'root'@'%' IDENTIFIED BY 'new-root-password';
   ALTER USER 'root'@'localhost' IDENTIFIED BY 'new-root-password';
   exit
   ```

4. Put the same two values in `.env`, then run `docker compose up -d`.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `DB_PASSWORD is not set` | There is no `.env` in the folder you run `docker compose` from. |
| `port is already allocated` | Another web server is using port 80 or 443. Stop it. |
| `Pool overlaps with other one on this address space` | Set `PROXY_SUBNET_PREFIX` in `.env` to another private range, such as `172.30.200`. |
| Certificate errors | `docker compose logs web`. DNS must point here and ports 80 and 443 must be open. Let's Encrypt limits repeated failures, so fix the cause before retrying. |
| "This request came from a different site." | `PUBLIC_ORIGIN` must be exactly the address in the browser, including `www.` if used. |
| Cannot log in on plain `http://` | Cookies are secure. Use the `https://` address. |
| "Too many attempts" | Login limits: 5 failures per username and address, 30 per address, per 15 minutes. Wait. |
| `setup` failed | `docker compose logs setup`, fix the cause, then `docker compose up -d`. |
| `api` not healthy | `docker compose logs api db`. |
| `Access denied` for the database user | The password in `.env` differs from the one in MySQL. See [changing the database passwords](#changing-the-database-passwords). |
| `backup` unhealthy | `docker compose logs backup`. Check free space with `df -h`. |
| Disk full | Old images and build cache: `docker image prune` and `docker builder prune` (these affect all projects on the machine). |

`docker compose down` stops the site and keeps the data. **`docker compose down -v` deletes the database and certificates.**

## Go-live checklist

- [ ] `https://` loads with a valid certificate, and `http://` redirects to it.
- [ ] The domain has an `A` record and no `AAAA` record, so that visitors do not [share one login rate limit](#dns-and-firewall).
- [ ] `/api/ready` answers, and every service in `docker compose ps -a` is healthy (`setup` exited 0).
- [ ] Register, log in, log out, add a game to the library and write a review.
- [ ] `COOKIE_SECURE=true`, `ALLOW_INSECURE_HTTP=false`.
- [ ] Decided on `REGISTRATION_ENABLED`, `DEMO_ENABLED` and the sample users.
- [ ] Checked the terms of the data sources.
- [ ] A dump exists, the off-server copy runs, and you have restored one once.
- [ ] `.env` has a private copy somewhere safe.
- [ ] Only ports 22, 80 and 443 are open.
- [ ] The server installs security updates.
- [ ] Something outside the server checks `/api/ready` and tells you when it fails.
