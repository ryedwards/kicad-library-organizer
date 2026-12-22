"""API keys saved from the app, kept in the operating system's credential store.

Windows: Credential Manager (encrypted to your Windows login; see Control Panel > Credential Manager >
Windows Credentials, entries "KiLO"). macOS: Keychain. Linux: Secret Service, if a keyring is running.
Keys never go into the repo folder, and the app only ever sends back where a key came from, never its value.
"""
from __future__ import annotations

SERVICE = "KiLO"
# the only names the app will store (supplier API credentials)
ALLOWED = ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET", "MOUSER_API_KEY")


class KeystoreError(RuntimeError):
    pass


def _kr():
    try:
        import keyring
        from keyring.backends import fail
    except Exception as e:  # noqa: BLE001
        raise KeystoreError(f"credential store unavailable ({e})") from e
    if isinstance(keyring.get_keyring(), fail.Keyring):
        raise KeystoreError("no credential store on this system (on Linux, start a keyring such as GNOME Keyring)")
    return keyring


def get(name: str) -> str:
    """Saved value, or '' (also when there's no credential store)."""
    try:
        return _kr().get_password(SERVICE, name) or ""
    except Exception:  # noqa: BLE001 - a broken store must never break key lookup
        return ""


def put(name: str, value: str | None) -> None:
    """Save a key (value) or remove it (None / '')."""
    if name not in ALLOWED:
        raise KeystoreError(f"{name} isn't a key KiLO stores")
    kr = _kr()
    value = (value or "").strip()
    try:
        if value:
            kr.set_password(SERVICE, name, value)
        elif kr.get_password(SERVICE, name) is not None:
            kr.delete_password(SERVICE, name)
    except KeystoreError:
        raise
    except Exception as e:  # noqa: BLE001
        raise KeystoreError(f"couldn't update the credential store: {e}") from e
