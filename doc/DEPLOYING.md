# Overachiever Deployment Guide

## Table of contents

- [API keys](#api-keys)
- [PlayStation setup](#playstation-setup)
- [Setting up your .env](#setting-up-your-env)
- [Platform icons](#platform-icons)
- [Launching](#launching)
  - [With Docker](#with-docker)
  - [Without Docker](#without-docker)
  - [The start script](#the-start-script)
- [Creating users](#creating-users)
- [Image compressor](#image-compressor)
- [Troubleshooting](#troubleshooting)
  - [Games on multiple platforms](#games-on-multiple-platforms)
  - [Missing icons](#missing-icons)
  - [API response cache](#api-response-cache)
  - [Duplicate accounts](#duplicate-accounts)


## API keys

Overachiever utilizes four APIs:

- [Steam Web API](https://steamcommunity.com/dev)
- [OpenXBL](https://xbl.io)
- [MailTrap](https://mailtrap.io) (optional)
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

Each process sends at most 100 PSN requests per 15 minutes. If you run more than
two gunicorn workers, lower `MAX_REQUESTS_PER_WINDOW` in
`src/api/psn_client.py`. Every logged-in user, and all other visitors together,
may use a third of that. Pages show previously synced trophies once the
allowance is used up.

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

#### e. `ALLOW_REGISTRATION` (optional, default=`false`)

Allow new users to be registered. If this is disabled, you can still
[create users](#creating-users) yourself.

#### f. `TRUSTED_PROXY_COUNT` (optional, default=`0`)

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

#### a. `MAILTRAP_API_KEY` (optional)

Put your MailTrap API key here.

#### b. `MAILTRAP_SENDER_EMAIL`

Sender email for mail from OverAchiever.

#### c. `MAILTRAP_SENDER_NAME`

Sender name for mail from OverAchiever.

#### d. `MAILTRAP_USE_SANDBOX` (optional, default=`true`)

Whether to run this in the MailTrap sandbox mode, which catches emails instead of
delivering them. Set this to `false` to send emails to your users.

#### e. `MAILTRAP_INBOX_ID`

MailTrap inbox ID for OverAchiever mail. Required in sandbox mode. Leave it
empty if `MAILTRAP_USE_SANDBOX` is `false`, or no emails can be sent.

## Platform icons

SVG platform icons for Steam, Xbox, and PlayStation should be placed in
`src/static/[steam|psn|xbox].svg` respectively.

## Launching

Create your `.env`, then start the server in one of the following ways.

### With Docker

Run `docker compose up --build`. The container runs
[the start script](#the-start-script), and the site is only reachable from the
machine itself, at <http://localhost:8001>.

### Without Docker

Install the requirements into a virtual environment in `.venv` (the Docker image
uses Python 3.14), then run the start script:

```shell
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
GUNICORN_BIND=127.0.0.1:8001 ./start.sh
```

`GUNICORN_BIND` keeps other machines from reaching gunicorn directly. They should
go through a reverse proxy which handles HTTPS.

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

Before raising `GUNICORN_WORKERS`, see [PlayStation setup](#playstation-setup).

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
is replaced by a JPEG 128 pixels high, with the same aspect ratio, in
`src/static/img`.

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

### Missing icons

Some icons may not be retrieved automatically. Import them with an
image URL or a local file. Syncs keep imported icons; import again to
change one.

```shell
python -m scripts.import_icon game <game_id> <url_or_file>
python -m scripts.import_icon achievement <game_id> <achievement_id_or_name> <url_or_file>
```

`<game_id>` is the number in the game's `/games/title/<game_id>` address. With
Docker, prefix the commands with `docker compose exec web`.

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
