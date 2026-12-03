# HomeLab Baby Console

HomeLab Baby Console is a self-hosted web app for tracking a baby's feedings,
sleep, diapers, measurements, and photos. It builds on
[Baby Buddy](https://github.com/babybuddy/babybuddy) and adds quick logging, a
care dashboard, and optional messaging integrations. Open the app from a phone
or computer on your network. The web app runs on its own with Docker Compose.

## Install the web app

Use a copy of this repository or unpack the release source archive. You'll need
Docker with Compose v2. The release build targets Linux/AMD64. Other hosts need
Docker's AMD64 emulation.

From the project directory, create a local configuration file with a unique
application key. If you already have a `.env`, keep the existing key.

```sh
(umask 077; set -C; printf 'BABYBUDDY_SECRET_KEY=%s\n' "$(openssl rand -hex 32)" > .env)
docker compose --env-file build/versions.env --env-file .env up --build -d --wait
```

Open **http://127.0.0.1:8000**. Sign in with **admin / admin**, change the
default password immediately, then add a child. Set your time zone in the
account settings so entries and daily summaries use your local day.

The default bind address only accepts connections from the Docker host.
To use the app from another device, set `BABYBUDDY_BIND_IP` and
`BABYBUDDY_ALLOWED_HOSTS` in `.env` to the host's LAN address, or put the app
behind an HTTPS reverse proxy and set `BABYBUDDY_ALLOWED_HOSTS` and
`BABYBUDDY_CSRF_TRUSTED_ORIGINS` to match the public hostname and HTTPS origin.
Keep the service on a trusted network. See the [environment example](.env.example)
for the port and time zone settings.

You can also start with the prebuilt Linux/AMD64 image and skip the Docker build.
See the [release downloads and instructions](https://github.com/ChaliSo/homelab-baby-console/releases).

## Back up your data

The `babybuddy-data` Docker volume holds the SQLite database and uploaded
media under `/config`. A normal `docker compose … down` preserves that volume.
The `--volumes` flag deletes it.

Stop the app before copying the entire volume for a consistent backup. Keep
your `.env` with the backup in private storage. See the
[recovery guide](docs/hbl07-recovery.md) for database backup, restore, and
rollback details.

## Optional messaging and automation

[Bridge](wechat-ha-baby-bridge/README.md) runs as a separate service and talks to
Baby Buddy through its API. It supports private Telegram chat. WeChat iLink,
Feishu, Home Assistant event writes, and Agent providers are experimental. Each
integration requires its own credentials and configuration. See the
[release notes](docs/release-0.1.0-rc.1.md) for supported features and the
[isolated integration profile](docs/hbl02-local-integration.md) for an end-to-end
test using a fake message channel.

## Development and release

Run `make check` to verify provenance, Python tests, frontend assets, and
operational scripts. See [BUILDING.md](docs/BUILDING.md) for toolchain setup and
the `make images`, `make source-archive`, and `make sbom` targets.
`Sources/` and `Tests/` hold an archived Apple-platform experiment.

This project is distributed under the [BSD 2-Clause License](LICENSE). It uses
Baby Buddy v2.9.2 as its starting point and preserves upstream copyright and
license notices. See [UPSTREAM.md](UPSTREAM.md) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
