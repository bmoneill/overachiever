# Overachiever Deployment Guide

## Table of contents

- [API keys](#api-keys)
- [PlayStation setup](#playstation-setup)
- [Setting up your .env](#setting-up-your-env)
- [Platform icons](#platform-icons)
- [Launching](#launching)
- [Troubleshooting](#troubleshooting)
  - [Games on multiple platforms](#games-on-multiple-platforms)
  - [Missing icons](#missing-icons)
  - [API response cache](#api-response-cache)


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
the share option for game/achievement progress. If you are hosting on your own
public web server, edit this.

#### e. `ALLOW_REGISTRATION` (optional, default=`false`)

Allow new users to be registered. 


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

All parameters here are ignored if `ALLOW_REGISTRATION` is false.
MailTrap is used for email verification for new accounts.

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

Create your `.env`, then run `docker compose up --build` to start the server.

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
