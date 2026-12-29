"""The user's keys for online services (R8): in the operating system's password store
(Windows Credential Manager, macOS Keychain, Secret Service on Linux) via `keyring`,
never in the database, config.toml, the repo or logs.

Fallback: environment variables (`CRATEWISE_ACOUSTID_CLIENT`, …), e.g. for developers or
a Linux machine without a password store. An environment variable wins over the store.
"""

from __future__ import annotations

import os

from cratewise.config import own_world

SERVICE = "cratewise"
OWN_SERVICE = "cratewise-dev"  # never the installed app's keys (G0)
KEYS = {
    "acoustid_client": "AcoustID application key",
    # Required for lookups from 1 January 2027 (PLAN_ENRICH.md, Q12).
    "acoustid_user": "AcoustID user key",
    "anthropic": "Anthropic API key",
}


def _service() -> str:
    return OWN_SERVICE if own_world() else SERVICE


class KeyStoreError(Exception):
    """The password store can't be used; the message is meant for the user."""

    user_facing = True


def env_name(name: str) -> str:
    return f"CRATEWISE_{name.upper()}"


def _check(name: str) -> None:
    if name not in KEYS:
        raise KeyError(name)


def get_key(name: str) -> str | None:
    _check(name)
    env = os.environ.get(env_name(name), "").strip()
    if env:
        return env
    try:
        import keyring

        value = keyring.get_password(_service(), name)
    except Exception:  # no usable backend: treat as "not set"
        return None
    return value.strip() or None if value else None


def key_source(name: str) -> str | None:
    """'env', 'store' or None (not set). Never the key itself."""
    _check(name)
    if os.environ.get(env_name(name), "").strip():
        return "env"
    return "store" if get_key(name) else None


def set_key(name: str, value: str) -> None:
    _check(name)
    value = value.strip()
    if not value:
        raise KeyStoreError("The key is empty.")
    if len(value) > 200 or any(c.isspace() for c in value):
        raise KeyStoreError("That doesn't look like a key (no spaces, at most 200 characters).")
    try:
        import keyring

        keyring.set_password(_service(), name, value)
        stored = keyring.get_password(_service(), name)
    except Exception as e:
        raise KeyStoreError(
            "This computer's password store can't be used "
            f"({type(e).__name__}). Set the environment variable {env_name(name)} instead."
        ) from None
    if (stored or "").strip() != value:
        # Saved "successfully" but not there: a store that silently drops passwords.
        raise KeyStoreError(
            "The password store didn't keep the key. "
            f"Set the environment variable {env_name(name)} instead."
        )


def delete_key(name: str) -> None:
    _check(name)
    try:
        import keyring

        keyring.delete_password(_service(), name)
    except Exception:  # not stored, or no backend: nothing to delete
        pass
