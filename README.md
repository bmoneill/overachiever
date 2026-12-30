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

Playstation is a bit more complicated, but PS support is not required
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

## Bugs

If you find a bug, submit an issue, PR, or email me with a description and/or patch.

## License

Copyright (c) 2026 Ben O'Neill <ben@oneill.sh>. This work is released under
the terms of the MIT License. See [LICENSE](LICENSE) for the license terms.
