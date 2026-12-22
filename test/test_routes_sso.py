"""Tests for the SSO routes: Steam, Google/Microsoft and signup completion."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from werkzeug.security import check_password_hash

from src.models.oauth_identity import OAuthIdentity
from src.models.user import UNUSABLE_PASSWORD_HASH, User

STEAM_ID = "76561198000000000"


@pytest.fixture()
def steam_sso_enabled(monkeypatch) -> None:
    """Switch Steam sign-in on for a test."""
    monkeypatch.setenv("STEAM_SSO_ENABLED", "true")


def _session(client, **values) -> None:
    """Set values in the client's session."""
    with client.session_transaction() as sess:
        sess.update(values)


# ===================================================================
# Steam
# ===================================================================


@pytest.mark.usefixtures("steam_sso_enabled")
class TestSteamLogin:
    """Tests for ``GET /auth/steam/login``."""

    def test_redirects_to_steam(self, client) -> None:
        """An anonymous visitor is sent to Steam with state stored."""
        response = client.get("/auth/steam/login")

        assert response.status_code == 302
        assert response.headers["Location"].startswith(
            "https://steamcommunity.com/openid/login"
        )
        with client.session_transaction() as sess:
            assert sess["steam_state"]
            assert sess["sso_mode"] == "login"

    def test_link_mode_requires_login(self, client) -> None:
        """Link mode for an anonymous visitor goes to /login."""
        response = client.get("/auth/steam/login?mode=link")

        assert response.headers["Location"].endswith("/login")

    def test_link_mode_authenticated(self, auth_client) -> None:
        """Link mode for a logged-in user starts the flow."""
        response = auth_client.get("/auth/steam/login?mode=link")

        assert response.headers["Location"].startswith("https://steamcommunity")
        with auth_client.session_transaction() as sess:
            assert sess["sso_mode"] == "link"


@pytest.mark.usefixtures("steam_sso_enabled")
class TestSteamCallback:
    """Tests for ``GET /auth/steam/callback``."""

    def test_bad_state_rejected(self, client) -> None:
        """A callback without the matching state is refused."""
        _session(client, steam_state="good", sso_mode="login")

        with patch("src.routes.steam_openid.verify_response") as verify:
            response = client.get("/auth/steam/callback?state=bad")

        assert response.headers["Location"].endswith("/login")
        verify.assert_not_called()

    def test_verification_failure(self, client) -> None:
        """A failed Steam verification redirects to /login."""
        _session(client, steam_state="s", sso_mode="login")

        with patch(
            "src.routes.steam_openid.verify_response", return_value=None
        ):
            response = client.get("/auth/steam/callback?state=s")

        assert response.headers["Location"].endswith("/login")

    def test_link_success_sets_identity(self, auth_client, db_session) -> None:
        """Linking stores both the identity and users.steam_id."""
        _session(auth_client, steam_state="s", sso_mode="link")

        with patch(
            "src.routes.steam_openid.verify_response", return_value=STEAM_ID
        ):
            response = auth_client.get("/auth/steam/callback?state=s")

        assert response.headers["Location"].endswith("/settings")
        user = db_session.get(User, auth_client._user.id)
        assert user.steam_id == STEAM_ID
        assert OAuthIdentity.find("steam", STEAM_ID).user_id == user.id

    def test_link_evicts_legacy_unverified_claim(
        self, auth_client, db_session, make_user
    ) -> None:
        """A manual, unverified steam_id on another user is cleared."""
        squatter = make_user(
            username="squat", email="s@example.com", steam_id=STEAM_ID
        )
        db_session.commit()
        _session(auth_client, steam_state="s", sso_mode="link")

        with patch(
            "src.routes.steam_openid.verify_response", return_value=STEAM_ID
        ):
            auth_client.get("/auth/steam/callback?state=s")

        db_session.refresh(squatter)
        assert squatter.steam_id is None

    def test_link_refused_when_verified_elsewhere(
        self, auth_client, db_session, make_user
    ) -> None:
        """A Steam account verified for another user cannot be taken."""
        other = make_user(
            username="o", email="o@example.com", steam_id=STEAM_ID
        )
        db_session.add(
            OAuthIdentity(user_id=other.id, provider="steam", subject=STEAM_ID)
        )
        db_session.commit()
        _session(auth_client, steam_state="s", sso_mode="link")

        with patch(
            "src.routes.steam_openid.verify_response", return_value=STEAM_ID
        ):
            auth_client.get("/auth/steam/callback?state=s")

        db_session.refresh(other)
        assert other.steam_id == STEAM_ID
        assert auth_client._user.steam_id is None

    def test_login_existing_identity(
        self, client, db_session, make_user
    ) -> None:
        """A known, verified user is logged in."""
        user = make_user(
            username="st", email="st@example.com", email_verified=True
        )
        db_session.add(
            OAuthIdentity(user_id=user.id, provider="steam", subject=STEAM_ID)
        )
        db_session.commit()
        _session(client, steam_state="s", sso_mode="login")

        with patch(
            "src.routes.steam_openid.verify_response", return_value=STEAM_ID
        ):
            response = client.get("/auth/steam/callback?state=s")

        assert response.headers["Location"].endswith("/my-games")
        with client.session_transaction() as sess:
            assert sess["_user_id"] == str(user.id)

    def test_login_unverified_email_diverted(
        self, client, db_session, make_user
    ) -> None:
        """An identity whose email is unverified is not logged in."""
        user = make_user(username="u", email="u@example.com")
        db_session.add(
            OAuthIdentity(user_id=user.id, provider="steam", subject=STEAM_ID)
        )
        db_session.commit()
        _session(client, steam_state="s", sso_mode="login")

        with patch(
            "src.routes.steam_openid.verify_response", return_value=STEAM_ID
        ):
            response = client.get("/auth/steam/callback?state=s")

        assert response.headers["Location"].endswith("/verify-email-sent")
        with client.session_transaction() as sess:
            assert "_user_id" not in sess

    def test_new_identity_goes_to_signup(self, client) -> None:
        """An unknown Steam account starts signup completion."""
        _session(client, steam_state="s", sso_mode="login")

        with (
            patch(
                "src.routes.steam_openid.verify_response",
                return_value=STEAM_ID,
            ),
            patch("src.routes._helpers.ALLOW_REGISTRATION", True),
        ):
            response = client.get("/auth/steam/callback?state=s")

        assert response.headers["Location"].endswith("/auth/complete")


class TestSteamUnlink:
    """Tests for unlinking verified Steam identities."""

    def test_unlink_clears_identity(self, auth_client, db_session) -> None:
        """Unlinking removes identity and steam_id."""
        user = auth_client._user
        user.steam_id = STEAM_ID
        db_session.add(
            OAuthIdentity(user_id=user.id, provider="steam", subject=STEAM_ID)
        )
        db_session.commit()

        auth_client.post("/settings/steam/unlink")

        db_session.refresh(user)
        assert user.steam_id is None
        assert OAuthIdentity.find("steam", STEAM_ID) is None

    def test_cannot_unlink_only_login_method(
        self, client, db_session, make_user
    ) -> None:
        """An SSO-only user cannot remove their sole identity."""
        user = make_user(
            username="sso",
            email="sso@example.com",
            password_hash=UNUSABLE_PASSWORD_HASH,
            email_verified=True,
            steam_id=STEAM_ID,
        )
        db_session.add(
            OAuthIdentity(user_id=user.id, provider="steam", subject=STEAM_ID)
        )
        db_session.commit()
        _session(client, _user_id=str(user.id), _fresh=True)

        client.post("/settings/steam/unlink")

        assert OAuthIdentity.find("steam", STEAM_ID) is not None


# ===================================================================
# Google / Microsoft
# ===================================================================


def _fake_client(info: dict | None, error: Exception | None = None):
    """Build a fake Authlib client returning ``info`` as userinfo."""
    client = MagicMock()
    if error:
        client.authorize_access_token.side_effect = error
    else:
        client.authorize_access_token.return_value = {"userinfo": info or {}}
    client.authorize_redirect.return_value = MagicMock(
        status_code=302, headers={"Location": "https://idp.example/auth"}
    )
    return client


class TestOidcLogin:
    """Tests for ``/auth/<provider>/login``."""

    def test_unconfigured_provider_404(self, client) -> None:
        """A provider without credentials is a 404."""
        assert client.get("/auth/google/login").status_code == 404

    def test_starts_flow(self, client) -> None:
        """A configured provider redirects via Authlib."""
        fake = _fake_client({})
        with patch("src.routes.oauth_login.get_client", return_value=fake):
            client.get("/auth/google/login")

        fake.authorize_redirect.assert_called_once()
        with client.session_transaction() as sess:
            assert sess["sso_mode"] == "login"


class TestOidcCallback:
    """Tests for ``/auth/<provider>/callback``."""

    def _call(self, client, fake, provider="google"):
        with (
            patch("src.routes.oauth_login.get_client", return_value=fake),
            patch("src.routes._helpers.ALLOW_REGISTRATION", True),
        ):
            return client.get(f"/auth/{provider}/callback")

    def test_oauth_error(self, client) -> None:
        """An Authlib error redirects to /login."""
        from authlib.integrations.base_client.errors import OAuthError

        response = self._call(client, _fake_client(None, OAuthError("x")))

        assert response.headers["Location"].endswith("/login")

    def test_missing_sub(self, client) -> None:
        """A token without sub is refused."""
        response = self._call(client, _fake_client({"email": "a@b.c"}))

        assert response.headers["Location"].endswith("/login")

    def test_existing_identity_logs_in(
        self, client, db_session, make_user
    ) -> None:
        """A known identity signs the user in."""
        user = make_user(
            username="g", email="g@example.com", email_verified=True
        )
        db_session.add(
            OAuthIdentity(user_id=user.id, provider="google", subject="123")
        )
        db_session.commit()

        response = self._call(client, _fake_client({"sub": "123"}))

        assert response.headers["Location"].endswith("/my-games")

    def test_no_auto_merge_by_email(
        self, client, db_session, make_user
    ) -> None:
        """A verified Google email matching a user does NOT log in."""
        make_user(username="e", email="e@example.com", email_verified=True)
        db_session.commit()

        response = self._call(
            client,
            _fake_client(
                {"sub": "9", "email": "e@example.com", "email_verified": True}
            ),
        )

        assert response.headers["Location"].endswith("/login")
        with client.session_transaction() as sess:
            assert "_user_id" not in sess

    def test_new_google_user_goes_to_complete(self, client) -> None:
        """A new Google identity is sent to signup completion."""
        response = self._call(
            client,
            _fake_client(
                {"sub": "9", "email": "n@example.com", "email_verified": True}
            ),
        )

        assert response.headers["Location"].endswith("/auth/complete")
        with client.session_transaction() as sess:
            assert sess["sso_pending"]["email_verified"] is True

    def test_microsoft_email_never_trusted(self, client) -> None:
        """Microsoft's email is not treated as verified, even if claimed."""
        self._call(
            client,
            _fake_client(
                {"sub": "9", "email": "m@example.com", "email_verified": True}
            ),
            provider="microsoft",
        )

        with client.session_transaction() as sess:
            assert sess["sso_pending"]["email_verified"] is False

    def test_registration_disabled(self, client) -> None:
        """New identities are refused when registration is off."""
        fake = _fake_client({"sub": "9", "email": "n@example.com"})
        with (
            patch("src.routes.oauth_login.get_client", return_value=fake),
            patch("src.routes._helpers.ALLOW_REGISTRATION", False),
        ):
            response = client.get("/auth/google/callback")

        assert response.headers["Location"].endswith("/login")

    def test_link_mode(self, auth_client, db_session) -> None:
        """Link mode attaches the identity to the logged-in user."""
        _session(auth_client, sso_mode="link")

        response = self._call(auth_client, _fake_client({"sub": "42"}))

        assert response.headers["Location"].endswith("/settings")
        identity = OAuthIdentity.find("google", "42")
        assert identity.user_id == auth_client._user.id

    def test_link_refused_if_owned_by_other(
        self, auth_client, db_session, make_user
    ) -> None:
        """An identity owned by someone else cannot be linked."""
        other = make_user(username="o", email="o@example.com")
        db_session.add(
            OAuthIdentity(user_id=other.id, provider="google", subject="42")
        )
        db_session.commit()
        _session(auth_client, sso_mode="link")

        self._call(auth_client, _fake_client({"sub": "42"}))

        assert OAuthIdentity.find("google", "42").user_id == other.id


class TestOidcUnlink:
    """Tests for ``POST /settings/sso/<provider>/unlink``."""

    def test_unlink(self, auth_client, db_session) -> None:
        """A password user can unlink Google."""
        db_session.add(
            OAuthIdentity(
                user_id=auth_client._user.id, provider="google", subject="1"
            )
        )
        db_session.commit()

        auth_client.post("/settings/sso/google/unlink")

        assert OAuthIdentity.find("google", "1") is None

    def test_unknown_provider_404(self, auth_client) -> None:
        """Unsupported providers are a 404."""
        response = auth_client.post("/settings/sso/steam/unlink")

        assert response.status_code == 404


# ===================================================================
# Signup completion
# ===================================================================


class TestSsoComplete:
    """Tests for ``/auth/complete``."""

    def test_no_pending_redirects(self, client) -> None:
        """Without a pending identity the visitor goes to /login."""
        response = client.get("/auth/complete")

        assert response.headers["Location"].endswith("/login")

    def test_get_renders(self, client) -> None:
        """The form renders when a signup is pending."""
        _session(
            client,
            sso_pending={
                "provider": "google",
                "subject": "1",
                "email": "a@example.com",
                "email_verified": True,
            },
        )
        with patch("src.routes._helpers.ALLOW_REGISTRATION", True):
            response = client.get("/auth/complete")

        assert response.status_code == 200

    def test_verified_email_creates_and_logs_in(
        self, client, db_session
    ) -> None:
        """A provider-verified email skips email verification."""
        _session(
            client,
            sso_pending={
                "provider": "google",
                "subject": "1",
                "email": "a@example.com",
                "email_verified": True,
            },
        )
        with patch("src.routes._helpers.ALLOW_REGISTRATION", True):
            response = client.post(
                "/auth/complete",
                data={"username": "newbie", "email": "ignored@example.com"},
            )

        assert response.headers["Location"].endswith("/my-games")
        user = User.query.filter_by(username="newbie").one()
        assert user.email == "a@example.com"
        assert user.email_verified is True
        assert not user.has_usable_password
        assert not check_password_hash(user.password_hash, "")
        assert OAuthIdentity.find("google", "1").user_id == user.id

    def test_unverified_email_sends_verification(
        self, client, db_session
    ) -> None:
        """Steam signups must verify the email they type in."""
        _session(
            client,
            sso_pending={
                "provider": "steam",
                "subject": STEAM_ID,
                "email": "",
                "email_verified": False,
            },
        )
        with (
            patch("src.routes._helpers.ALLOW_REGISTRATION", True),
            patch("src.routes.sso_complete.send_verification_email") as send,
        ):
            response = client.post(
                "/auth/complete",
                data={"username": "stm", "email": "stm@example.com"},
            )

        assert response.headers["Location"].endswith("/verify-email-sent")
        send.assert_called_once()
        user = User.query.filter_by(username="stm").one()
        assert user.email_verified is False
        assert user.steam_id == STEAM_ID

    def test_duplicate_username_rejected(
        self, client, db_session, make_user
    ) -> None:
        """A taken username bounces back to the form."""
        make_user(username="taken", email="t@example.com")
        db_session.commit()
        _session(
            client,
            sso_pending={
                "provider": "google",
                "subject": "1",
                "email": "a@example.com",
                "email_verified": True,
            },
        )
        with patch("src.routes._helpers.ALLOW_REGISTRATION", True):
            response = client.post("/auth/complete", data={"username": "taken"})

        assert response.headers["Location"].endswith("/auth/complete")
        assert OAuthIdentity.find("google", "1") is None


class TestPasswordLoginForSsoUser:
    """SSO-only accounts must not be password-loginable."""

    def test_unusable_password_rejected(
        self, client, db_session, make_user
    ) -> None:
        """Logging in with any password fails for an SSO-only account."""
        make_user(
            username="ssoonly",
            email="x@example.com",
            password_hash=UNUSABLE_PASSWORD_HASH,
            email_verified=True,
        )
        db_session.commit()

        response = client.post(
            "/login", data={"username": "ssoonly", "password": "!"}
        )

        assert response.headers["Location"].endswith("/login")
        with client.session_transaction() as sess:
            assert "_user_id" not in sess


# ===================================================================
# Nothing configured: SSO is invisible and inert
# ===================================================================


class TestSsoNotConfigured:
    """With no credentials set, SSO must not appear or respond."""

    @pytest.fixture(autouse=True)
    def _no_credentials(self, monkeypatch):
        """Pin every SSO setting to unset, whatever the local .env says."""
        monkeypatch.delenv("STEAM_SSO_ENABLED", raising=False)
        with (
            patch("src.helpers.oauth.oidc_providers", return_value=[]),
            patch("src.routes.settings.oidc_providers", return_value=[]),
        ):
            yield

    def test_login_page_has_no_sso_buttons(self, client) -> None:
        """The login page shows no provider buttons."""
        response = client.get("/login")

        assert response.status_code == 200
        assert b"Continue with" not in response.data

    def test_register_page_has_no_sso_buttons(self, client) -> None:
        """The register page shows no provider buttons."""
        response = client.get("/register")

        assert b"Continue with" not in response.data

    def test_settings_has_no_sso_controls(self, auth_client) -> None:
        """Settings has no SSO card and no Steam sign-in link."""
        response = auth_client.get("/settings")

        assert response.status_code == 200
        assert b"Sign-in accounts" not in response.data
        assert b"/auth/steam/login" not in response.data

    @pytest.mark.parametrize(
        "path",
        [
            "/auth/steam/login",
            "/auth/steam/callback",
            "/auth/google/login",
            "/auth/google/callback",
            "/auth/microsoft/login",
            "/auth/microsoft/callback",
        ],
    )
    def test_routes_404(self, client, path: str) -> None:
        """Every SSO endpoint returns 404."""
        assert client.get(path).status_code == 404

    def test_password_login_unaffected(
        self, client, db_session, make_user
    ) -> None:
        """Normal password login still works."""
        from werkzeug.security import generate_password_hash

        make_user(
            username="pw",
            email="pw@example.com",
            password_hash=generate_password_hash("secret"),
            email_verified=True,
        )
        db_session.commit()

        response = client.post(
            "/login", data={"username": "pw", "password": "secret"}
        )

        assert response.headers["Location"].endswith("/my-games")


class TestSsoConfigured:
    """With a provider configured, its button appears."""

    def test_steam_button_when_enabled(self, client, steam_sso_enabled) -> None:
        """Steam shows up once STEAM_SSO_ENABLED is true."""
        response = client.get("/login")

        assert b"Continue with Steam" in response.data

    def test_steam_api_key_alone_does_not_enable(
        self, client, monkeypatch, mock_steam_api_key
    ) -> None:
        """Having STEAM_API_KEY set does not switch Steam sign-in on."""
        monkeypatch.delenv("STEAM_SSO_ENABLED", raising=False)

        response = client.get("/login")

        assert b"Continue with Steam" not in response.data
        assert client.get("/auth/steam/login").status_code == 404

    @pytest.mark.parametrize("value", ["true", "1", "YES"])
    def test_truthy_values(self, monkeypatch, value: str) -> None:
        """true / 1 / yes (any case) enable it."""
        from src.helpers.oauth import steam_enabled

        monkeypatch.setenv("STEAM_SSO_ENABLED", value)

        assert steam_enabled() is True

    @pytest.mark.parametrize("value", ["", "false", "0", "no"])
    def test_falsy_values(self, monkeypatch, value: str) -> None:
        """Anything else leaves it off."""
        from src.helpers.oauth import steam_enabled

        monkeypatch.setenv("STEAM_SSO_ENABLED", value)

        assert steam_enabled() is False

    def test_google_button_when_registered(self, client) -> None:
        """A registered OIDC provider shows up."""
        with patch("src.helpers.oauth.oidc_providers", return_value=["google"]):
            response = client.get("/login")

        assert b"Continue with Google" in response.data
