<!-- markdownlint-disable MD013 -- badges may be longer -->
<div align="center">
    <h1><b><a href="https://overachiever.io">Overachiever</a>: A multi-platform achievement manager</b></h1>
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
    <a href="https://coveralls.io/github/bmoneill/overachiever?branch=main">
    <img alt="Coverage status" src="https://coveralls.io/repos/github/bmoneill/overachiever/badge.svg?branch=main" />
    </a>
</div>
<!-- markdownlint-enable MD013 -->

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Building / Deploying](#building--deploying)
- [Development](#development)
- [Bugs](#bugs)
- [License](#license)

## Overview

This is an achievement manager for Xbox, Steam and PlayStation users, utilizing
[Flask](https://flask.palletsprojects.com/en/stable/), the
[Steam Web API](https://steamcommunity.com/dev), the
[OpenXBL API](https://xbl.io/), and
[PSNAWP](https://pypi.org/project/PSNAWP/). Its profile and achievement pages
load much faster than those on the Xbox website (see [Speed](#speed)).

Using Overachiever, you can easily access and share your achievement statistics
across your Xbox, Steam and PlayStation libraries, as well as access user-contributed guides
for locked achievements.

![The games of a player, with their progress on each platform](doc/screenshot.png)

### Speed

Median time until a page's content appears, measured on December 31, 2026:

| Page                                               | Overachiever | Xbox website |
| -------------------------------------------------- | -----------: | -----------: |
| Player profile                                     |       0.15 s |        2.9 s |
| One game's achievements (Call of Duty®: Black Ops) |       0.18 s |        2.3 s |

Both sites showed the same player, in the same desktop browser on the same
connection, with repeat visits (warm cache) and five or six loads per page.
Xbox requires signing in to view profiles, so it was measured signed in, and
Overachiever signed out. For Overachiever, whose pages are rendered on the
server, the time is `DOMContentLoaded`; for Xbox, it is when the games or
achievements were added to the page. Neither includes loading images. The two
sites do not show exactly the same information.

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
- [x] Timeline of recent unlocks, following other players
- [x] Same game on several platforms shown as one
- [x] PlayStation support
- [x] Achievement guide ranking
- [x] Sharing achievements and completion on X and Facebook
- [ ] SSO support

## Building / Deploying

You need API keys for the following external APIs:

- [Steam Web API](https://steamcommunity.com/dev)
- [OpenXBL](https://xbl.io)
- [MailTrap](https://mailtrap.io) (if registration is enabled)

PlayStation is a bit more complicated, but PS support is not required
for deployment. Run the following in your checkout to get a development
server up:

```shell
cp .env.example .env
# Configure, add API keys to .env
docker compose up --build
```

The site will be available at <http://localhost:8001>. Registration is disabled
by default, so create a user to log in with:

```shell
docker compose exec web python -m scripts.manage_user create <username> <email>
```

See [DEPLOYING.md](doc/DEPLOYING.md) for a more detailed guide.

## Development

Python 3.13 or newer is required. Install the requirements and the development
tools into a virtual environment:

```shell
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

To run the site without Docker, set up `.env` as described above, then start the
Flask development server. It reloads when you change the code:

```shell
flask --app src run --debug --port 8001
```

Run the tests and linters before opening a PR. CI runs the same commands, with
the tests on Python 3.13, 3.14 and 3.15, and Pylint on 3.13 and 3.14:

```shell
python -m pytest test
ruff check
ruff format --check
PYTHONPATH=src pylint --fail-on=E,F --fail-under=9.0 $(git ls-files 'src/*.py')
```

Some tests run the scripts of the website in Node.js. It is installed with the
development tools, so you do not need your own.

`requirements.txt` contains what the site needs to run, and
`requirements-dev.txt` the tools on top of that. Pylint reports some uses of
SQLAlchemy, such as `func.count()`, as errors although they work. Disable the
message on that line only.

### Commit messages

Commit messages and pull request titles follow
[Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/), such as
`fix(sync): keep saved unlocks`. The types are `build`, `chore`, `ci`, `docs`,
`feat`, `fix`, `perf`, `refactor`, `revert`, `style` and `test`. The first line
can have up to 100 characters, including the `(#123)` that a squash merge adds
to a title.

CI checks every commit of a pull request except merge commits, so reword
`fixup!` commits and Git's `Revert "..."` messages. To check a branch yourself
(needs Node.js 22.18 or newer):

```shell
npm ci --ignore-scripts --prefix .github/commitlint
PR_NUMBER=0 PR_TITLE="feat: your title" BASE_SHA=origin/main HEAD_SHA=HEAD \
    .github/commitlint/check.sh
```

## Bugs

If you find a bug, submit an issue, PR, or email me with a description and/or patch.

## License

Copyright (c) 2026-2027 Ben O'Neill <ben@oneill.sh>. This work is released under
the terms of the MIT License. See [LICENSE](LICENSE) for the license terms.
