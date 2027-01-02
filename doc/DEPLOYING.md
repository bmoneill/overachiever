# Overachiever Deployment Guide

## Table of contents

- [API keys](#api-keys)
- [PlayStation setup](#playstation-setup)
- [Setting up your .env](#setting-up-your-env)
- [Platform icons](#platform-icons)
- [Launching](#launching)
  - [With Docker](#with-docker)
  - [Without Docker](#without-docker)
  - [Reverse proxy](#reverse-proxy)
  - [The start script](#the-start-script)
  - [Health check](#health-check)
- [Terms and privacy policy](#terms-and-privacy-policy)
- [Creating users](#creating-users)
- [Image compressor](#image-compressor)
- [Running scripts](#running-scripts)
- [Your data](#your-data)
  - [Backup](#backup)
  - [Restore](#restore)
- [Upgrading](#upgrading)
- [Troubleshooting](#troubleshooting)
  - [Games on multiple platforms](#games-on-multiple-platforms)
  - [Missing account names](#missing-account-names)
  - [Missing icons](#missing-icons)
  - [Reported guides](#reported-guides)
  - [API response cache](#api-response-cache)
  - [Duplicate accounts](#duplicate-accounts)

## API keys

Overachiever utilizes four APIs:

- [Steam Web API](https://steamcommunity.com/dev)
- [OpenXBL](https://xbl.io)
- [MailTrap](https://mailtrap.io) (only if registration is enabled)
- PSN API (via [PSNAWP](https://pypi.org/project/PSNAWP/), optional)

Sign up for free API keys for the Steam Web API, OpenXBL, and MailTrap
using the links provided. These will go in your `.env`. A PlayStation setup
guide is provided in the next section.

## PlayStation setup

Sony has no public trophy API, so PlayStation support uses
[PSNAWP](https://pypi.org/project/PSNAWP/), an unofficial wrapper. Sony's terms
prohibit automated access and **the account used may be banned**, so use a
dedicated PSN account rather than your own.

1. Sign in to the dedicated account at <https://www.playstation.com>.
2. In the same browser, open <https://ca.account.sony.com/api/v1/ssocookie> and
   copy the 64-character `npsso` value.
3. Set `PSN_NPSSO` in `.env` and restart Overachiever.

The token grants access to the account, so treat it like a password. It lasts
about two months. When it expires, PlayStation syncing stops and previously
synced trophies stay visible until you replace it.

Users link their account with their online ID, and prove that it is theirs by
adding a one-time code to the "About Me" text of their PSN profile. They must
allow anyone to see their profile and trophies in their PlayStation privacy
settings.

Each process sends at most 100 PSN requests per 15 minutes, and all of them
together at most 200, however many gunicorn workers you run. Every logged-in
user, and all other visitors together, may use 33 of those. Pages show
previously synced trophies once the allowance is used up.

## Setting up your `.env`

Your `.env` may contain the following fields:

### 1. Basic Settings

#### a. `SECRET_KEY` (required)

Flask app secret key. The application does not start without one. Generate it
with:

```shell
python3 -c 'import secrets; print(secrets.token_hex())'
```

#### b. `SESSION_COOKIE_SECURE` (optional, default=`true`)

Only send the session cookie over HTTPS. Browsers also send it to `localhost`
(except Safari). If logging in has no effect because you serve the site over
plain HTTP, set this to `false`.

#### c. `TRUSTED_HOSTS` (optional, default=`localhost`)

Comma-separated host names this site is served under, such as
`example.com,www.example.com`. Requests for any other host get a
`400 Bad Request`. If you are hosting on your own public web server, edit this.

#### d. `PUBLIC_BASE_URL` (optional, default=`http://localhost:8001`)

Public address of the site, including `http://` or `https://`. This is used for
links in emails, for the share option for game/achievement progress, and as the
address Steam returns to when users link their account. Linking a Steam account
only works for visitors who use this address. If you are hosting on your own
public web server, or on another port, edit this.

If it starts with `https://`, the site also tells browsers to use only HTTPS for
its host name for the next 180 days (HSTS). Browsers that have visited it cannot
open it over plain HTTP in that time, even if you change this back.

#### e. `ALLOW_REGISTRATION` (optional, default=`false`)

Allow new users to be registered. If this is disabled, you can still
[create users](#creating-users) yourself.

#### f. `OPERATOR_CONTACT` (optional)

Contact shown in the Terms of Service and the Privacy Policy, such as an email
address. Without it, they only refer to "the operator of this website". Set this
if other people use your site. See
[Terms and privacy policy](#terms-and-privacy-policy).

#### g. `DATABASE` (optional, default=`overachiever.db`)

Path of the SQLite database, by default in the root of the repository. Leave
this unset with Docker, where the database has to stay in its volume. See
[Your data](#your-data).

#### h. `TRUSTED_PROXY_COUNT` (optional, default=`0`)

Number of reverse proxies in front of the site. Logins, registrations and
password resets are limited per visitor, who can only be told apart by the
`X-Forwarded-For` header that a proxy adds. With one proxy, set this to `1`.
Each proxy must add the address it was contacted from to the end of the header,
or replace the header with it.

Visitors can send this header as well. Only set this if they cannot reach
gunicorn without going through the proxy, or they can get around the limits.

If this is `0`, the header is ignored. Visitors who seem to come from a private
address, such as that of a proxy on the same machine, are then not limited
individually. Passwords are still limited to 10 attempts per account in 15
minutes.

### 2. Xbox

#### a. `OPENXBL_API_KEY` (required)

API key for OpenXBL. Put your API key here.

#### b. `OPENXBL_HOURLY_LIMIT` (optional, default=`150`)

Requests per hour allowed. Free plan includes 150 requests, so this is the
default.

### 3. Steam

#### a. `STEAM_API_KEY` (required)

Steam Web API key. Put your API key here.

#### b. `STEAM_HOURLY_LIMIT` (optional, default=`4000`)

Requests per hour to the Steam Web API. Allows 100,000 per day.

### 4. PSN

#### a. `PSN_NPSSO` (optional)

NPSSO token of a dedicated PSN account (see "PlayStation Setup"). Leave empty
to disable PlayStation syncing.

### 5. MailTrap

MailTrap is used for email verification for new accounts, for resetting
forgotten passwords and for changing email addresses. If you do not need any of
these, all parameters here can be left out.

If registration is enabled, set:

- `MAILTRAP_API_KEY`
- to try it out, `MAILTRAP_INBOX_ID`. The emails only arrive in that inbox.
- to send emails to your users, `MAILTRAP_USE_SANDBOX=false` and
  `MAILTRAP_SENDER_EMAIL`. MailTrap only delivers emails from a sending domain
  that you have verified in your MailTrap account.

#### a. `MAILTRAP_API_KEY` (required if registration is enabled)

Put your MailTrap API key here.

#### b. `MAILTRAP_SENDER_EMAIL` (optional, default=`noreply@overachiever.io`)

Sender email for mail from OverAchiever. You cannot send emails from the default
address, which belongs to overachiever.io, so it is only of use in sandbox mode.

#### c. `MAILTRAP_SENDER_NAME` (optional, default=`OverAchiever`)

Sender name for mail from Overachiever.

#### d. `MAILTRAP_USE_SANDBOX` (optional, default=`true`)

Whether to run this in the MailTrap sandbox mode, which catches emails instead of
delivering them. Set this to `false` to send emails to your users.

#### e. `MAILTRAP_INBOX_ID`

MailTrap inbox ID for Overachiever mail. Required in sandbox mode. Leave it
empty if `MAILTRAP_USE_SANDBOX` is `false`, or no emails can be sent.

## Platform icons

The logos of Steam, Xbox and PlayStation are not part of the repository, so the
site shows the names of the platforms instead. To use icons, add square SVG
files with these names. Any of them can be left out.

| File                   | Platform    |
| ---------------------- | ----------- |
| `src/static/steam.svg` | Steam       |
| `src/static/xbox.svg`  | Xbox        |
| `src/static/psn.svg`   | PlayStation |

Without Docker, they appear on the next page view. The Docker image contains a
copy of `src/static`, so rebuild it after adding or changing an icon:

```shell
docker compose up --build
```

Browsers keep icons for 14 days, so visitors may see a replaced one later.

## Launching

Create your `.env`, then start the server in one of the following ways.

### With Docker

Run `docker compose up --build`. The container runs
[the start script](#the-start-script), and the site is only reachable from the
machine itself, at <http://localhost:8001>.

### Without Docker

Python 3.13 or newer is required (the Docker image uses 3.15). Install the
requirements into a virtual environment in `.venv`, then run the start script:

```shell
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
GUNICORN_BIND=127.0.0.1:8001 ./start.sh
```

`GUNICORN_BIND` keeps other machines from reaching gunicorn directly. They should
go through a [reverse proxy](#reverse-proxy) which handles HTTPS.

### Reverse proxy

A public site needs a web server in front of it which handles HTTPS. For a site
at `achievements.example.com`, set these in `.env`:

```shell
TRUSTED_HOSTS=achievements.example.com
PUBLIC_BASE_URL=https://achievements.example.com
```

The proxy has to pass on the `Host` header, or every request gets a
`400 Bad Request`. It also has to tell the site the visitor's address, and that
the visitor uses HTTPS. With nginx:

```nginx
server {
    listen 443 ssl;
    server_name achievements.example.com;
    ssl_certificate /etc/letsencrypt/live/achievements.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/achievements.example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        # Replaces what the visitor sent. $proxy_add_x_forwarded_for would keep
        # it, so that visitors could pretend to have another address.
        proxy_set_header X-Forwarded-For $remote_addr;
    }
}
```

[Caddy](https://caddyserver.com) sets these headers by default, and obtains the
certificate itself:

```caddyfile
achievements.example.com {
    reverse_proxy 127.0.0.1:8001
}
```

gunicorn only believes `X-Forwarded-Proto` if the proxy runs on the same
machine. If it does not, set `FORWARDED_ALLOW_IPS` to the address of the proxy
where you set `GUNICORN_BIND`. With Docker, `compose.yaml` takes care of this.

### The start script

`start.sh` starts the [image compressor](#image-compressor) in the background,
then serves the site with gunicorn. It activates `.venv` if there is one, and can
be run from any directory.

These environment variables change how it runs. Set them in the shell or service
that runs the script. It does not read them from `.env`. With Docker, they do
reach the script from `.env`, but leave `GUNICORN_BIND` alone there, as the
published port expects the default.

| Variable             | Default        | Meaning                              |
| -------------------- | -------------- | ------------------------------------ |
| `GUNICORN_BIND`      | `0.0.0.0:8001` | Address and port gunicorn listens on |
| `GUNICORN_WORKERS`   | `2`            | Worker processes                     |
| `GUNICORN_THREADS`   | `4`            | Threads per worker process           |
| `COMPRESSOR_PORT`    | `9800`         | Port of the image compressor         |
| `COMPRESSOR_WORKERS` | `4`            | Images compressed at the same time   |

The script turns into the gunicorn process. To stop the site, send that process
the `TERM` signal. The compressor notices within a second and stops too, also if
gunicorn crashes. The `HUP` signal makes gunicorn load changed code and leaves
the compressor running.

### Health check

`/health` answers `ok` as long as the site responds to requests. It does not
check the database or the platform APIs. As for any other page, the host has to
be one of the `TRUSTED_HOSTS`.

The Docker image requests it every 30 seconds, and `docker compose ps` shows the
result. Docker does not restart an unhealthy container by itself.

## Terms and privacy policy

The site publishes `src/static/tos.md` at `/terms` and `src/static/privacy.md`
at `/privacy`. They were written for overachiever.io. If other people use your
site, set `OPERATOR_CONTACT` in `.env`, read both documents, and change what is
different for you. In particular, check:

- the services that receive data, such as MailTrap and your hosting provider
- how long you keep data, including server logs and backups
- the governing law, which is that of Massachusetts in the terms

When you change them, update the date at the top of both, and `TERMS_VERSION` in
`src/helpers/terms.py`, which is stored for each user who agrees to them. With
Docker, rebuild the image afterwards.

## Creating users

If registration is disabled, or if the site cannot send emails, create users on
the command line. The script asks for a password, and the user can log in right
away:

```shell
python -m scripts.manage_user create <username> <email>
```

If someone has registered but did not receive the verification email, let them
log in without it:

```shell
python -m scripts.manage_user verify <username>
```

With Docker, prefix the commands with `docker compose exec web`.

## Image compressor

`scripts/image_compressor.py` is a small service which shrinks the images that
the site downloads, such as game covers, achievement icons and avatars. Each one
is replaced by a JPEG, or by a PNG if it is transparent, in `src/static/img`.
Images higher than 128 pixels are scaled down to that height, with the same
aspect ratio.

The new version is first written to a file ending in `.compressing` next to the
image. If the compressor is killed, such a file can remain. It is deleted when
the compressor next starts, once it is an hour old.

The start script runs it for you. To run it on its own:

```shell
python -m scripts.image_compressor
```

It listens on TCP port 9800 by default. After a download, the site sends it the
path of the file, one path per line. It answers `QUEUED <path>`, or `ERROR <message>` if
there is no such file.

The compressor reads these from the environment, not from `.env`:

| Variable             | Default     | Meaning                            |
| -------------------- | ----------- | ---------------------------------- |
| `COMPRESSOR_HOST`    | `127.0.0.1` | Address to listen on               |
| `COMPRESSOR_PORT`    | `9800`      | Port to listen on                  |
| `COMPRESSOR_WORKERS` | `4`         | Images compressed at the same time |

The site also reads `COMPRESSOR_PORT`, to know where to connect. To change the
port of both, set it when you run the start script:

```shell
COMPRESSOR_PORT=9801 ./start.sh
```

The site always connects to `localhost`, so if you change `COMPRESSOR_HOST` to
an address that `localhost` does not reach, it no longer reaches the compressor.
Never make the compressor reachable from other machines: it
has no authentication, and overwrites any image it is given the path of.

The site works without the compressor, but keeps images at their original size
and logs `Image compressor is not reachable`. Those images are not compressed
later, and neither are images still waiting when the compressor stops.

## Running scripts

This guide contains commands such as `python -m scripts.import_icon`. Without
Docker, run them in the root of the repository after `source .venv/bin/activate`.
With Docker, start the site and put `docker compose exec web` in front:

```shell
docker compose exec web python -m scripts.import_icon game 12 https://example.com/icon.png
```

They then run in the container, which cannot see your files. Copy a file there
before you pass it to a script:

```shell
docker compose cp icon.png web:/tmp/icon.png
docker compose exec web python -m scripts.import_icon game 12 /tmp/icon.png
```

## Your data

| Data     | Without Docker    | With Docker          |
| -------- | ----------------- | -------------------- |
| Database | `overachiever.db` | `db-data` volume     |
| Images   | `src/static/img`  | `image-cache` volume |

The paths are relative to the root of the repository. In the container, the
database is `/app/data/overachiever.db`. `docker compose down` keeps the
volumes, but `docker compose down -v` deletes them.

Most images are downloaded again when they are missing and a user's games are
synced. Only the [icons you imported](#missing-icons), whose names start with
`manual-`, cannot be recovered without a backup.

### Backup

Do not copy the database file while the site is running, since the copy can be
corrupt. Let SQLite make the copy. The new file must not exist yet:

```shell
.venv/bin/python -m sqlite3 overachiever.db "VACUUM INTO 'backup.db'"
tar -C src/static/img -cf images.tar .
```

With Docker:

```shell
docker compose exec web python -m sqlite3 data/overachiever.db "VACUUM INTO 'data/backup.db'"
docker compose cp web:/app/data/backup.db backup.db
docker compose exec web rm data/backup.db
docker compose exec -T web tar -C src/static/img -cf - . > images.tar
```

`python -m sqlite3` needs Python 3.12 or newer. The backup contains email
addresses and password hashes, so keep it private. Your `.env` is not part of
it.

### Restore

This replaces the current database. Stop the site first, then run:

```shell
rm -f overachiever.db-journal
cp backup.db overachiever.db
mkdir -p src/static/img
tar -C src/static/img -xf images.tar
```

Start the site again afterwards. With Docker:

```shell
docker compose stop web
docker compose run --rm -T web \
    sh -c 'rm -f data/overachiever.db-journal && cat > data/overachiever.db' < backup.db
docker compose run --rm -T web tar -C src/static/img -xf - < images.tar
docker compose up -d
```

## Upgrading

Make a [backup](#backup) first. The site adds new tables and columns to the
database when it starts, and there is no command to undo that.

```shell
git pull
.venv/bin/pip install -r requirements.txt
```

Then stop the site and run the start script again. With Docker:

```shell
git pull
docker compose up --build -d
```

## Troubleshooting

Below are fixes for common issues that may arise.

### Games on multiple platforms

When a game is first synced, it is combined with the same game on other
platforms. Names are compared by their letters and digits only, so
capitalization, spaces and symbols do not matter. The achievements of combined
games are matched in the same way.

Different games can share a name, such as "DOOM" from 1993 and 2016. They are
separated again once their achievements are synced, if not a single achievement
name is the same. Each entry is then combined with the game of that name which it
does share an achievement name with, if there is one. Until the achievements of
an entry are synced, only its name is known, so it can be combined with the wrong
game. Entries you combine yourself stay together.

If a game has different names, or was synced before this feature existed, combine
its entries yourself. The IDs are the numbers in the address of a game, such as
`/games/title/12`. The first game keeps its name and cover:

```shell
python -m scripts.combine_games 12 34 --dry-run  # preview only
python -m scripts.combine_games 12 34
```

To undo this, or if different games were combined, take an entry out of its game
again. Nothing is combined with that entry automatically from then on. Previewing
it with any ID of the game lists the IDs of all its entries:

```shell
python -m scripts.uncombine_game 34 --dry-run  # preview only
python -m scripts.uncombine_game 34
```

### Missing account names

The names and pictures of platform accounts are stored when users link them.
Versions from before December 26, 2026 did not do so, and the settings show
"Linked" in place of the names of such accounts. After upgrading from one of
these versions, run this once:

```shell
python -m scripts.backfill_platform_profiles
```

It asks the platforms for the profile of every account that is missing one. If
it reports failed requests, run it again later. With Docker, prefix the command
with `docker compose exec web`.

### Missing icons

Some icons may not be retrieved automatically. Import them with an
image URL or a local file. Syncs keep imported icons; import again to
change one.

```shell
python -m scripts.import_icon game <game_id> <url_or_file>
python -m scripts.import_icon achievement <game_id> <achievement_id_or_name> <url_or_file>
```

`<game_id>` is the number in the game's `/games/title/<game_id>` address. With
Docker, see [Running scripts](#running-scripts).

### Reported guides

Users can delete their own guides and report those of others. Nobody is notified
of reports, so check for them from time to time:

```shell
python -m scripts.moderate_guides list
```

Remove a guide by the ID in that list. This also deletes its ratings and reports,
and cannot be undone. If a guide can stay, dismiss its reports instead:

```shell
python -m scripts.moderate_guides remove 12 --dry-run  # preview only
python -m scripts.moderate_guides remove 12
python -m scripts.moderate_guides dismiss 12
```

With Docker, prefix the commands with `docker compose exec web`.

### API response cache

Responses of OpenXBL and Steam are cached in the database for an hour, and
failures for a minute. All worker processes share this cache, so their number
does not affect how many requests are sent. To clear it, delete all rows of the
`cached_responses` table.

### Duplicate accounts

Usernames and email addresses must differ in more than upper and lower case. If
older accounts do not, the log lists their IDs at every start. The accounts keep
working, and their users have to log in with the exact spelling of their
username.

Decide which of them to keep. Ask the user of another one to change its email
address or delete it in the settings, or rename it in the database:

```sql
UPDATE users SET username = 'new_name' WHERE id = 12;
```

The message disappears once the site was restarted after that.
