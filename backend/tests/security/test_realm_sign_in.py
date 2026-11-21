"""The realm's sign-in and sign-up as ADR-0030 has them: the `raindeer` login theme, the three
locales, self-registration with the email as the username, and nothing that would send mail."""

import json
from pathlib import Path
from typing import Any

KEYCLOAK = Path(__file__).resolve().parents[3] / "infra" / "keycloak"
THEME = KEYCLOAK / "themes" / "raindeer" / "login"
LOCALES = ("fi", "sv", "en")


def _realm() -> dict[str, Any]:
    realm: dict[str, Any] = json.loads(
        (KEYCLOAK / "realm-raindeer.json").read_text(encoding="utf-8")
    )
    return realm


def _properties(path: Path) -> dict[str, str]:
    """A Java properties file as Keycloak's theme files use it: `key=value`, `#` comments."""
    entries: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "!")):
            continue
        key, _, value = line.partition("=")
        entries[key.strip()] = value.strip()
    return entries


def test_the_realm_uses_the_raindeer_login_theme_and_name() -> None:
    realm = _realm()

    assert realm["loginTheme"] == "raindeer"
    assert realm["displayName"] == "rAIndeer"


def test_the_realm_offers_finnish_swedish_and_english_finnish_first() -> None:
    realm = _realm()

    assert realm["internationalizationEnabled"] is True
    assert sorted(realm["supportedLocales"]) == sorted(LOCALES)
    assert realm["defaultLocale"] == "fi"


def test_registration_is_open_with_the_email_as_the_username() -> None:
    realm = _realm()

    assert realm["registrationAllowed"] is True
    assert realm["registrationEmailAsUsername"] is True
    assert realm["loginWithEmailAllowed"] is True
    assert realm["duplicateEmailsAllowed"] is False


def test_nothing_needs_mail_and_the_dev_realm_stays_local() -> None:
    realm = _realm()

    # The stack sends mail only to Mailpit (ADR-0030): no verification, no reset.
    assert realm["verifyEmail"] is False
    assert realm["resetPasswordAllowed"] is False
    [web] = [c for c in realm["clients"] if c["clientId"] == "raindeer-web"]
    # The demo on 3100 and the showcase's live stack on 3200 (task L.1), both local.
    assert web["redirectUris"] == ["http://localhost:3100/*", "http://localhost:3200/*"]
    assert web["webOrigins"] == ["http://localhost:3100", "http://localhost:3200"]
    assert web["attributes"]["post.logout.redirect.uris"] == (
        "http://localhost:3100/*##http://localhost:3200/*"
    )


def test_the_theme_extends_keycloak_v2_with_the_three_locales() -> None:
    properties = _properties(THEME / "theme.properties")

    assert properties["parent"] == "keycloak.v2"
    assert properties["locales"].split(",") == list(LOCALES)
    assert "css/raindeer.css" in properties["styles"].split()


def test_every_theme_text_is_in_finnish_swedish_and_english() -> None:
    keys = {
        locale: set(_properties(THEME / "messages" / f"messages_{locale}.properties"))
        for locale in LOCALES
    }

    assert keys["en"], "no texts"
    assert keys["fi"] == keys["en"]
    assert keys["sv"] == keys["en"]


def test_the_bundled_fonts_carry_their_licence() -> None:
    fonts = THEME / "resources" / "fonts"

    for family in ("manrope", "inter"):
        assert list(fonts.glob(f"{family}-*.woff2")), family
        assert (fonts / f"OFL-{family}.txt").is_file(), family
