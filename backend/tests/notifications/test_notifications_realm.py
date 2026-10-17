"""The `raindeer-notifier` client in the realm export: client credentials only, and a service
account that can view users and nothing else (ADR-0019)."""

import json
from pathlib import Path
from typing import Any

REALM_FILE = Path(__file__).resolve().parents[3] / "infra" / "keycloak" / "realm-raindeer.json"


def _realm() -> dict[str, Any]:
    realm: dict[str, Any] = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    return realm


def test_the_notifier_is_a_confidential_client_with_only_the_service_account_flow() -> None:
    [client] = [c for c in _realm()["clients"] if c["clientId"] == "raindeer-notifier"]

    assert client["publicClient"] is False
    assert client["clientAuthenticatorType"] == "client-secret"
    assert client["secret"] == "${RAINDEER_NOTIFIER_CLIENT_SECRET}"
    assert client["serviceAccountsEnabled"] is True
    for flow in ("standardFlowEnabled", "implicitFlowEnabled", "directAccessGrantsEnabled"):
        assert client[flow] is False, flow
    assert client["attributes"]["oauth2.device.authorization.grant.enabled"] == "false"
    assert client["attributes"]["oidc.ciba.grant.enabled"] == "false"
    assert "redirectUris" not in client


def test_the_service_account_holds_view_users_only() -> None:
    [account] = [
        u for u in _realm()["users"] if u.get("serviceAccountClientId") == "raindeer-notifier"
    ]

    assert account["username"] == "service-account-raindeer-notifier"
    assert account["realmRoles"] == []
    assert account["clientRoles"] == {"realm-management": ["view-users"]}
    assert "credentials" not in account and "email" not in account


def test_no_other_account_has_realm_management_roles() -> None:
    holders = [
        u["username"] for u in _realm()["users"] if "realm-management" in u.get("clientRoles", {})
    ]

    assert holders == ["service-account-raindeer-notifier"]
