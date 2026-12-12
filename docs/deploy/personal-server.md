# Personal server: slot deploys, rollback and backups

A personal server runs the installed app as a user service (`make service-install`:
systemd on Linux, launchd on macOS) on a pinned commit of `main`. The build's identity
is its git commit. `make service-deploy` moves the service to another commit;
`make service-backup` exports a `.vab` from it.

## Slot layout

```text
~/services/vocal-analyzer/
  slot-a/        a full checkout with its own .venv and frontend bundle
  slot-b/        the other checkout; the deploy clones it on first use
  current ->     relative symlink to the slot the service runs from
  deploys.log    one line per deploy attempt
```

The service runs from one slot while the deploy builds the requested commit in the
other. A failed build (`make sync web-install web-build`) therefore never stops or
changes the running service, and the previous build stays on disk for a rollback. The
service's `WorkingDirectory` decides which slot is live; `current` follows it after
each successful deploy.

## Bootstrap

Every build compiles the live analyzer's Rust binding, so the host needs a C compiler
and the toolchain `rust/rust-toolchain.toml` pins. Install rustup once, then the pinned
toolchain; a deploy whose commit changes the pin installs the new one the same way.

```sh
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain none
mkdir -p ~/services/vocal-analyzer
git clone https://github.com/sophieships/vocal-analyzer.git ~/services/vocal-analyzer/slot-a
cd ~/services/vocal-analyzer/slot-a
(cd rust && ~/.cargo/bin/rustup toolchain install)
make sync
export VOCAL_ALLOWED_HOSTS='<machine>.<tailnet>.ts.net'
export VOCAL_WEB_SECRET="$(openssl rand -base64 24)"
make service-install
make service-verify
ln -s slot-a ../current
make tailnet-on
```

The service answers only loopback names and the names in `VOCAL_ALLOWED_HOSTS`, which the
installer saves in `~/.config/vocal-analyzer/service.env` and every later deploy keeps.
`make tailnet-on` checks that the running service accepts the tailnet name and has an
access key configured. Follow the [remote access instructions](../user/en/remote-access.md)
to restrict read access to trusted devices before opening the port.

`make tailnet-on` serves the app on the tailnet's port 443. When another service holds
443, restrict access to a separate port in your tailnet policy. Run `make service-verify`
before adding the route directly:

```sh
tailscale serve --bg --https=8642 http://127.0.0.1:8642
```

Set `VOCAL_PORT` before `make service-install` and every later deploy or backup to run
the service on a port other than 8642.

## Deploying

```sh
cd ~/services/vocal-analyzer/current
make service-deploy                 # origin/main
make service-deploy REV=<commit>    # any commit, branch or tag origin has
```

Over ssh, a non-interactive shell often lacks the PATH that finds Node.js 24, which the
frontend build needs (the Makefile adds `~/.cargo/bin` for the Rust build itself). Pass it
explicitly:

```sh
ssh <host> 'PATH=<node bin dir>:$HOME/.local/bin:$PATH make -C ~/services/vocal-analyzer/current service-deploy'
```

`<node bin dir>` is the folder holding `node` in an interactive shell (`dirname "$(command -v node)"`);
`~/.local/bin` is where `uv` installs itself. The deploy stops early with a PATH hint
when `node --version` is missing or below 24.

A deploy:

1. Takes `~/services/vocal-analyzer/.deploy.lock`, so two deploys never overlap. A
   crash can leave the folder behind; remove it when no deploy is running.
2. Fetches origin and resolves `REV` to a commit. When the live slot already runs that
   commit, answers its health check and `current` points at it, the deploy logs
   `already-deployed` and stops.
3. Checks out the commit in the idle slot and builds it. A slot with uncommitted
   changes is refused.
4. Stops the service and copies the data folder and the config folder into
   `<backups>/pre-deploy/<UTC time>-<old short sha>/{data,config}`. `<backups>` is the
   folder beside the data folder named `vocal-analyzer-backups`. The newest two
   snapshots are kept.
5. Runs the idle slot's `scripts/install_service.sh`, then waits up to about 30 s for
   `/api/v1/health` and `/api/v1/sessions?limit=1` to answer 200.
6. On success, points `current` at the new slot. On failure, rolls back (below).

Running it again after a crash at any step finishes the same deploy or reports it as
already deployed.

## Reading deploys.log

```text
2026-11-07T18:02:11Z 1692d76d1... -> cd3b66400... ok
```

Each line has the UTC time, the commit that was live, the commit asked for, and the
result:

| Result | Meaning | Exit code |
|---|---|---|
| `ok` | The service runs the new commit. | 0 |
| `already-deployed` | The commit was already live and healthy. | 0 |
| `build-failed` | Fetch, checkout or build failed; the service was not stopped. | 1 |
| `rolled-back` | The new build did not answer; data and the old slot were restored. | 1 |
| `rollback-failed` | The old slot did not answer after the restore either. | 2 |

## Rollback

When the new build does not answer, the deploy stops the service, moves the data and
config folders aside to `<folder>.failed-<UTC time>`, restores the snapshot, and
reinstalls the old slot. The moved-aside folders are kept for inspection and are never
deleted by the scripts. After `rollback-failed`, the script prints the snapshot path
and the moved-aside paths; restore by hand from them.

To go back to an earlier commit on purpose, deploy it: `make service-deploy REV=<commit>`.
SQLite databases carry a schema version, and a build refuses a database newer than its
own migrations ([ADR 0003](../adr/0003-durable-formats-and-migrations.md)). Going back past a
migration therefore means restoring the pre-deploy snapshot taken before that
migration: stop the service, move the data folder aside, copy the snapshot's `data`
folder into its place, then deploy the older commit. Recordings made since that
snapshot are not in it, so the rollback drops them.

## Nightly backups

`make service-backup` downloads `/api/v1/backup` from the running service into
`<backups>/nightly/vocal-analyzer-<UTC time>.vab` and keeps the newest seven
(`VOCAL_BACKUP_KEEP` changes the count). `scripts/backup_service.sh <folder>` writes
elsewhere. A failed download leaves no file behind and exits non-zero.

On Linux, run it nightly with a systemd user service and timer.
`~/.config/systemd/user/vocal-analyzer-backup.service`:

```ini
[Unit]
Description=vocal-analyzer nightly backup
Wants=vocal-analyzer.service
After=vocal-analyzer.service

[Service]
Type=oneshot
ExecStart=%h/services/vocal-analyzer/current/scripts/backup_service.sh
```

`~/.config/systemd/user/vocal-analyzer-backup.timer`:

```ini
[Unit]
Description=vocal-analyzer nightly backup

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

```sh
systemctl --user daemon-reload
systemctl --user enable --now vocal-analyzer-backup.timer
systemctl --user list-timers vocal-analyzer-backup.timer
```

`loginctl enable-linger $USER` keeps user timers running while you are logged out. On
macOS, a launchd agent with a `StartCalendarInterval` key that runs the same script
does the same job.

## Sharing the host with CI runners

When the host also runs CI jobs, a drop-in gives the app a larger CPU share under
contention. `~/.config/systemd/user/vocal-analyzer.service.d/priority.conf`:

```ini
[Service]
CPUWeight=1000
```

Then `systemctl --user daemon-reload && systemctl --user restart vocal-analyzer.service`.
The installer rewrites only the unit file, so the drop-in survives deploys.
