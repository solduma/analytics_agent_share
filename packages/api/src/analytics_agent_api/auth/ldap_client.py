"""LDAP authentication client using ldap3."""

import os

import ldap3
from ldap3.core.exceptions import LDAPBindError, LDAPException

from analytics_agent_api.settings import get_api_setting_section


class LDAPClient:
    """Authenticate users against an LDAP directory via service-account bind.

    Binds with a fixed service account, searches for the user by uid, then
    verifies the user's password via a secondary bind. This is the only
    supported mode — per-user direct bind is not used.
    """

    def __init__(
        self,
        server: str,
        base_dn: str,
        attr_map: dict[str, str],
        service_bind_dn: str,
        service_bind_password: str,
        use_tls: bool = False,
        strategy: str = ldap3.SYNC,
    ) -> None:
        self._server = ldap3.Server(server, use_ssl=use_tls, get_info=ldap3.NONE)
        self._base_dn = base_dn
        self._attr_map = attr_map
        self._service_bind_dn = service_bind_dn
        self._service_bind_password = service_bind_password
        self._strategy = strategy

    def authenticate(self, username: str, password: str) -> dict | None:
        """Authenticate a user and return their attributes, or None on failure."""
        try:
            conn = ldap3.Connection(
                self._server,
                user=self._service_bind_dn,
                password=self._service_bind_password,
                client_strategy=self._strategy,  # type: ignore[arg-type]
                auto_bind=ldap3.AUTO_BIND_NO_TLS,
            )
        except LDAPException:
            return None
        if not conn.bind():
            return None

        attrs = list(self._attr_map.values())
        conn.search(self._base_dn, f"(uid={username})", attributes=attrs)
        if not conn.entries:
            return None
        user_dn = conn.entries[0].entry_dn
        user_attrs = self._extract_attrs(conn.entries[0])

        # Verify the user's password via a secondary bind.
        try:
            user_conn = ldap3.Connection(
                self._server,
                user=user_dn,
                password=password,
                client_strategy=self._strategy,  # type: ignore[arg-type]
                auto_bind=ldap3.AUTO_BIND_NO_TLS,
            )
            if not user_conn.bind():
                return None
        except LDAPBindError:
            return None
        except LDAPException:
            return None

        return {"user_id": username, "username": username, **user_attrs}

    def _extract_attrs(self, entry: object) -> dict:
        def _get(ldap_attr: str) -> str | None:
            val = getattr(entry, ldap_attr, None)
            if val is None:
                return None
            values = val.values if hasattr(val, "values") else [str(val)]
            return values[0] if values else None

        role_attr = self._attr_map.get("role", "title")
        role_val = _get(role_attr)
        return {
            "name": _get(self._attr_map.get("name", "cn")),
            "department_id": _get(self._attr_map.get("department", "departmentNumber")),
            "roles": [role_val] if role_val else [],
        }


def ldap_client_from_config() -> LDAPClient:
    """Construct an LDAPClient from pyproject config.

    Reads all settings from [tool.analytics_agent.ldap] in pyproject.toml.
    APP_ENV selects the server URL: 'dev' uses ldap.dev.server, anything
    else uses ldap.prod.server.
    """
    ldap_cfg = get_api_setting_section("ldap")
    is_dev = os.getenv("APP_ENV", "").lower() == "dev"
    env_cfg: dict = ldap_cfg.get("dev" if is_dev else "prod", {})

    return LDAPClient(
        server=env_cfg.get("server", ""),
        base_dn=ldap_cfg.get("base_dn", "dc=corp,dc=com"),
        attr_map={
            "name": ldap_cfg.get("attr_name", "cn"),
            "department": ldap_cfg.get("attr_dept", "departmentNumber"),
            "role": ldap_cfg.get("attr_role", "title"),
        },
        use_tls=bool(env_cfg.get("use_tls", False)),
        service_bind_dn=ldap_cfg.get("service_bind_dn", ""),
        service_bind_password=ldap_cfg.get("service_bind_password", ""),
    )
