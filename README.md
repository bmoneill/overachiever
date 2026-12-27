<div align="center">
    <h1><b><a href="https://overachiever.io">OverAchiever</a>: A multi-platform achievement manager</b></h1>
    <a href="https://github.com/bmoneill/overachiever/actions/workflows/deploy.yml">
    <img alt="Deploy status" src="https://github.com/bmoneill/overachiever/actions/workflows/deploy.yml/badge.svg?branch=main" />
    </a>
    <a href="https://github.com/bmoneill/overachiever/actions/workflows/bandit.yml">
        <img alt="Bandit Status" src="https://github.com/bmoneill/overachiever/actions/workflows/bandit.yml/badge.svg?branch=main" />
    </a>
    <a href="https://github.com/bmoneill/overachiever/actions/workflows/pylint.yml">
    <img alt="Pylint status" src="https://github.com/bmoneill/overachiever/actions/workflows/pylint.yml/badge.svg?branch=main" />
    </a>
    <a href="https://github.com/bmoneill/overachiever/actions/workflows/pytest.yml">
    <img alt="Pytest Status" src="https://github.com/bmoneill/overachiever/actions/workflows/pytest.yml/badge.svg?branch=main" />
    </a>
</div>

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Deploying](#deploying)
  - [Docker](#docker)
- [Bugs](#bugs)
- [License](#license)

## Overview

This is an achievement manager for Xbox, Steam and PlayStation users, utilizing
[Flask](https://flask.palletsprojects.com/en/stable/), the
[Steam Web API](https://steamcommunity.com/dev), the
[OpenXBL API](https://xbl.io/), and
[PSNAWP](https://pypi.org/project/PSNAWP/). It is substantially faster than
the Xbox Android app.

Using Overachiever, you can easily access and share your achievement statistics
across your Xbox, Steam and PlayStation libraries, as well as access user-contributed guides
for locked achievements.

## Features

- [x] Fast, simple UI
- [x] Steam support
- [x] Xbox support
- [x] Search bar, filtering
- [x] Comprehensive user profiles with linked accounts, etc
- [x] Easy deployment
- [x] User-contributed achievement guides
- [x] User showcase
- [x] User stats
- [x] PlayStation support
- [x] Achievement guide ranking
- [x] Sharing achievements and completion on X and Facebook
- [ ] SSO support

## Building / Deploying

You need API keys for the following external APIs:

- [Steam Web API](https://steamcommunity.com/dev)
- [OpenXBL](https://xbl.io)
- [MailTrap](https://mailtrap.io) (if registration is enabled)

```shell
cp .env.example .env
# Configure, add API keys to .env
docker compose up --build
```

The site is then available at <http://localhost:8001>, but only on the same
machine. To make it public, run a reverse proxy that handles HTTPS there, such as
nginx, and forward requests to `127.0.0.1:8001`. If the proxy runs on another
machine, change the address under `ports` in `compose.yaml`.

Your `.env` file is not copied into the image, since anyone with the image could
read it. Docker Compose passes the settings to the container instead. Run
`docker compose up -d` after changing them.

### Hosting Under Your Own Domain

Requests are only accepted for `overachiever.io`, `www.overachiever.io` and
`localhost`. To use another domain, set `TRUSTED_HOSTS` in your `.env` file to a
comma-separated list of host names. All other requests get a `400 Bad Request`.

### Shared Links

Links shared on X and Facebook must be absolute. If they come out wrong, for
instance with `http://` behind a proxy that handles HTTPS, set
`PUBLIC_BASE_URL` in your `.env` file to the public address of the site.

### Secret Key

`SECRET_KEY` protects user sessions, so the application does not start without
one. Generate it and add it to your `.env` file:

```shell
python3 -c 'import secrets; print(secrets.token_hex())'
```

### Serving Without HTTPS

Browsers only send the session cookie over HTTPS, and to `localhost` (except
Safari). If logging in has no effect because you serve the site over plain HTTP,
set `SESSION_COOKIE_SECURE` to `false` in your `.env` file.

### PlayStation setup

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

### Disabling User Registration

User registration is disabled by default to protect API rate limits.
To enable registration, change `ALLOW_REGISTRATION` to `true` in your
`.env` file.

## Games on Multiple Platforms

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

## Missing Icons

Some icons may not be retrieved automatically. Import them with an
image URL or a local file. Syncs keep imported icons; import again to
change one.

```shell
python -m scripts.import_icon game <game_id> <url_or_file>
python -m scripts.import_icon achievement <game_id> <achievement_id_or_name> <url_or_file>
```

`<game_id>` is the number in the game's `/games/title/<game_id>` address. With
Docker, prefix the commands with `docker compose exec web`.

## Bugs

If you find a bug, submit an issue, PR, or email me with a description and/or patch.

## License

Copyright (c) 2026 Ben O'Neill <ben@oneill.sh>. This work is released under
the terms of the MIT License. See [LICENSE](LICENSE) for the license terms.
