"""Small OS-backed secret store for local Career-Ops credentials.

Windows: Dice credentials use Credential Manager; API secrets use DPAPI.
macOS: Dice credentials and API secrets use the user's Keychain via `/usr/bin/security`.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


_DICE_TARGET = "Career-Ops/Dice"
_KEYCHAIN_SECRETS = "Career-Ops/Secrets"
_DPAPI_PREFIX = "dpapi:v1:"
_KEYCHAIN_PREFIX = "keychain:v1:"
_SECURITY_BIN = "/usr/bin/security"


def _security_quote(value: str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run_security(args: list[str], *, stdin_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [_SECURITY_BIN, *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )


def _keychain_set(service: str, account: str, secret: str) -> bool:
    cmd = (
        f"add-generic-password -U -a {_security_quote(account)} "
        f"-s {_security_quote(service)} -w {_security_quote(secret)}\n"
    )
    proc = _run_security(["-i"], stdin_text=cmd)
    return proc.returncode == 0


def _keychain_get(service: str, account: str | None = None) -> tuple[str, str]:
    base = ["find-generic-password", "-s", service]
    if account:
        base.extend(["-a", account])
    proc = _run_security([*base, "-w"])
    if proc.returncode != 0:
        return "", ""
    secret = proc.stdout.rstrip("\r\n")
    if account:
        return account, secret
    meta = _run_security(base)
    match = re.search(r'"acct"<blob>="([^"]*)"', meta.stdout or "")
    return (match.group(1) if match else ""), secret


def protect_secret(value: str) -> str:
    if not value or value.startswith((_DPAPI_PREFIX, _KEYCHAIN_PREFIX)):
        return value
    if sys.platform == "darwin":
        key_id = hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]
        if not _keychain_set(_KEYCHAIN_SECRETS, key_id, value):
            raise OSError("macOS Keychain encrypted storage is unavailable. Existing credentials were preserved.")
        return _KEYCHAIN_PREFIX + key_id
    try:
        import win32crypt
        encrypted = win32crypt.CryptProtectData(value.encode("utf-8"), "Career-Ops", None, None, None, 0)
        return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
    except Exception:
        raise OSError("Windows encrypted storage is unavailable. Existing credentials were preserved.") from None


def unprotect_secret(value: str) -> str:
    if value.startswith(_KEYCHAIN_PREFIX):
        if sys.platform != "darwin":
            raise OSError("This Keychain credential can only be opened on macOS.")
        _, secret = _keychain_get(_KEYCHAIN_SECRETS, value[len(_KEYCHAIN_PREFIX):])
        if not secret:
            raise OSError("This credential could not be opened from the macOS Keychain.")
        return secret
    if not value.startswith(_DPAPI_PREFIX):
        return value
    try:
        import win32crypt
        encrypted = base64.b64decode(value[len(_DPAPI_PREFIX):], validate=True)
        _, decrypted = win32crypt.CryptUnprotectData(encrypted, None, None, None, 0)
        return decrypted.decode("utf-8")
    except Exception:
        raise OSError("This credential could not be opened by the current Windows user.") from None


def transform_config_secrets(config, transform):
    result = dict(config)
    for field in ("groq_api_key", "gemini_api_key", "gmail_app_password"):
        if isinstance(result.get(field), str):
            result[field] = transform(result[field])
    if isinstance(result.get("api_keys_list"), list):
        result["api_keys_list"] = [
            dict(entry, key=transform(entry["key"]))
            if isinstance(entry, dict) and isinstance(entry.get("key"), str) else entry
            for entry in result["api_keys_list"]
        ]
    return result


def write_protected_file(path, value):
    encrypted = protect_secret(value)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(encrypted)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _decode_blob(blob):
    if isinstance(blob, str):
        return blob
    if not isinstance(blob, (bytes, bytearray)):
        return ""
    data = bytes(blob)
    encodings = ("utf-16-le", "utf-8") if b"\x00" in data else ("utf-8", "utf-16-le")
    for encoding in encodings:
        try:
            value = data.decode(encoding).rstrip("\x00")
            if value and "\x00" not in value:
                return value
        except UnicodeDecodeError:
            pass
    return ""


def save_dice_credentials(username: str, password: str) -> bool:
    """Persist credentials in the current user's OS vault (Windows Credential Manager or macOS Keychain)."""
    if not username or not password:
        return False
    if sys.platform == "darwin":
        try:
            _run_security(["delete-generic-password", "-s", _DICE_TARGET])
            return _keychain_set(_DICE_TARGET, str(username), str(password))
        except Exception:
            return False
    if sys.platform != "win32":
        return False
    try:
        import win32cred
        win32cred.CredWrite({
            "Type": win32cred.CRED_TYPE_GENERIC,
            "TargetName": _DICE_TARGET,
            "UserName": str(username),
            "CredentialBlob": str(password),
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            "Comment": "Career-Ops Dice login",
        }, 0)
        return True
    except Exception:
        return False


def load_dice_credentials() -> tuple[str, str]:
    """Read the current user's Dice credential without logging its value."""
    if sys.platform == "darwin":
        try:
            return _keychain_get(_DICE_TARGET)
        except Exception:
            return "", ""
    if sys.platform != "win32":
        return "", ""
    try:
        import win32cred
        item = win32cred.CredRead(_DICE_TARGET, win32cred.CRED_TYPE_GENERIC, 0)
        return str(item.get("UserName") or ""), _decode_blob(item.get("CredentialBlob"))
    except Exception:
        return "", ""
