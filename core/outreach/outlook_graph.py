"""Microsoft Graph mail adapter support for the Nvoids desktop application.

OAuth is delegated to the signed-in mailbox owner.  A desktop/public-client
registration needs only its client ID; a client secret must never be stored in
this local application.  On Windows the MSAL cache is encrypted with DPAPI.
Other platforms keep tokens in memory rather than writing plaintext tokens.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Callable

import requests
from bs4 import BeautifulSoup

from core.outreach.mail_contract import address_list, normalized_text


GRAPH_ROOT = "https://graph.microsoft.com/v1.0"
OUTLOOK_GRAPH_SCOPES = ["User.Read", "Mail.ReadWrite", "Mail.Send"]
_DPAPI_HEADER = b"NVOIDS-DPAPI1\n"
_MAX_SIMPLE_ATTACHMENT = 3 * 1024 * 1024


class OutlookGraphError(RuntimeError):
    """A human-readable Graph failure that never includes tokens or payloads."""


def _recipient_values(values) -> list[str]:
    return sorted(
        str(item.get("emailAddress", {}).get("address", "")).strip().casefold()
        for item in (values or [])
        if str(item.get("emailAddress", {}).get("address", "")).strip()
    )


def _html_content(value):
    soup = BeautifulSoup(value, "html.parser")
    for node in soup.select("head, style"):
        node.decompose()
    return " ".join(soup.get_text().split()), [link.get("href") for link in soup.select("a[href]")]


class OutlookGraphClient:
    def __init__(self, config: dict, log_fn=print, session=None):
        self.config = dict(config)
        self._configuration_error = ""
        filename = self.config.get("outlook_api_client_path")
        if not filename and self.config.get("email_provider") in {"outlook_api", "outlook_graph"}:
            filename = "config/outlook_client.json"
        if filename and not str(self.config.get("outlook_graph_client_id") or "").strip():
            try:
                path = Path(filename).expanduser()
                if not path.is_absolute():
                    path = Path(__file__).resolve().parents[2] / path
                registration = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(registration, dict):
                    raise ValueError()
                self.config["outlook_graph_client_id"] = registration["client_id"]
                self.config["outlook_graph_tenant"] = registration.get("tenant_id") or "consumers"
            except (KeyError, TypeError, ValueError, OSError):
                self._configuration_error = "Cannot read the Outlook client JSON. Choose the registration file or enter the client ID and tenant."
        self.log = log_fn
        self.session = session or requests.Session()
        self._cache = None
        self._app = None

    @property
    def client_id(self) -> str:
        return str(self.config.get("outlook_graph_client_id", "") or "").strip()

    @property
    def tenant(self) -> str:
        return str(self.config.get("outlook_graph_tenant", "common") or "common").strip()

    @property
    def cache_path(self) -> str:
        value = str(
            self.config.get("outlook_graph_token_cache_path", "config/outlook_graph_token_cache.bin")
            or "config/outlook_graph_token_cache.bin"
        ).strip()
        value = os.path.expanduser(os.path.expandvars(value))
        if not os.path.isabs(value):
            value = os.path.join(Path(__file__).resolve().parents[2], value)
        return os.path.abspath(value)

    def configuration_status(self) -> tuple[bool, str]:
        valid, message = self._base_configuration_status()
        if not valid:
            return valid, message
        if os.path.isfile(self.cache_path):
            if os.name != "nt":
                return False, "A persistent Outlook token cache is supported only through Windows encryption."
            try:
                serialized = self._read_encrypted_cache()
                payload = json.loads(serialized) if serialized else {}
                if not isinstance(payload, dict):
                    raise ValueError("invalid cache")
            except Exception:
                return False, "The encrypted Outlook authorization cache cannot be read by this Windows user. Re-authorize."
            return True, "Microsoft app registration and encrypted authorization cache are configured."
        if os.name == "nt":
            return True, "Microsoft app registration is valid; click Connect / Re-authorize Outlook API."
        return True, "Configuration is valid. Tokens will remain session-only on this platform."

    def _base_configuration_status(self) -> tuple[bool, str]:
        if self._configuration_error:
            return False, self._configuration_error
        if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", self.client_id):
            return False, "Enter the Application (client) ID from a Microsoft Entra desktop app registration."
        if not re.fullmatch(r"(?:common|organizations|consumers|[0-9a-fA-F-]{36}|[A-Za-z0-9.-]+)", self.tenant):
            return False, "Tenant must be common, organizations, consumers, a tenant ID, or a verified tenant domain."
        if importlib.util.find_spec("msal") is None:
            return False, "Microsoft OAuth support is not installed. Run the project setup script."
        return True, "Microsoft public-client configuration is valid."

    def _read_encrypted_cache(self) -> str:
        raw = Path(self.cache_path).read_bytes()
        if not raw.startswith(_DPAPI_HEADER):
            raise ValueError("Outlook token cache is not DPAPI encrypted")
        import win32crypt

        return win32crypt.CryptUnprotectData(raw[len(_DPAPI_HEADER):], None, None, None, 0)[1].decode("utf-8")

    def _write_encrypted_cache(self, serialized: str) -> None:
        if os.name != "nt":
            self.log("[Outlook API] Secure persistent token storage is unavailable; authorization is session-only.")
            return
        import win32crypt

        protected = win32crypt.CryptProtectData(
            serialized.encode("utf-8"), "Nvoids Outlook OAuth", None, None, None, 0
        )
        # pywin32 311 returns bytes directly; older builds returned a tuple.
        encrypted = protected[1] if isinstance(protected, tuple) else protected
        target = Path(self.cache_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=target.name, suffix=".tmp", delete=False) as handle:
                temp_name = handle.name
                handle.write(_DPAPI_HEADER + encrypted)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)

    def _token_cache(self):
        if self._cache is not None:
            return self._cache
        import msal

        cache = msal.SerializableTokenCache()
        if os.path.isfile(self.cache_path):
            cache.deserialize(self._read_encrypted_cache())
        self._cache = cache
        return cache

    def _application(self):
        if self._app is None:
            valid, message = self._base_configuration_status()
            if not valid:
                raise OutlookGraphError(message)
            import msal

            self._app = msal.PublicClientApplication(
                self.client_id,
                authority=f"https://login.microsoftonline.com/{self.tenant}",
                token_cache=self._token_cache(),
            )
        return self._app

    def _persist_changed_cache(self) -> None:
        cache = self._token_cache()
        if cache.has_state_changed:
            self._write_encrypted_cache(cache.serialize())

    @staticmethod
    def _result_error(result: dict) -> str:
        code = str(result.get("error", "authorization_failed") or "authorization_failed")
        return f"Microsoft authorization failed ({code}). Check the app registration and try again."

    def authorize(self) -> str:
        valid, message = self._base_configuration_status()
        if not valid:
            raise OutlookGraphError(message)
        import msal

        previous = self._app, self._cache
        self._app, self._cache = None, msal.SerializableTokenCache()
        try:
            result = self._application().acquire_token_interactive(
                scopes=OUTLOOK_GRAPH_SCOPES,
                port=0,
                prompt="select_account",
            )
            if not isinstance(result, dict) or not result.get("access_token"):
                raise OutlookGraphError(self._result_error(result if isinstance(result, dict) else {}))
            self._persist_changed_cache()
        except Exception:
            self._app, self._cache = previous
            raise
        claims = result.get("id_token_claims") or {}
        return str(claims.get("preferred_username") or claims.get("email") or "signed-in account")

    def has_cached_account(self) -> bool:
        """Inspect the local MSAL cache only; do not refresh tokens or call Graph."""
        try:
            return bool(self._application().get_accounts())
        except Exception:
            return False

    def access_token(self) -> str:
        app = self._application()
        accounts = app.get_accounts()
        if len(accounts) != 1:
            raise OutlookGraphError(
                "Outlook API needs one signed-in account. Open Email Config and click Connect / Re-authorize Outlook API."
            )
        result = app.acquire_token_silent(OUTLOOK_GRAPH_SCOPES, account=accounts[0])
        self._persist_changed_cache()
        if not isinstance(result, dict) or not result.get("access_token"):
            raise OutlookGraphError(
                "Stored Outlook authorization expired or was revoked. Open Email Config and re-authorize."
            )
        return str(result["access_token"])

    def check_connection(self) -> str:
        profile = self._request("GET", "/me?$select=mail,userPrincipalName",
                                self.access_token(), expected={200})
        identity = profile.get("mail") or profile.get("userPrincipalName")
        if not identity:
            raise OutlookGraphError("Microsoft Graph did not return an account identity.")
        return str(identity)

    def _request(
        self, method: str, path: str, token: str, *, expected: set[int], payload=None, extra_headers=None
    ):
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        headers.update(extra_headers or {})
        for attempt in range(2):
            try:
                response = self.session.request(method, GRAPH_ROOT + path, headers=headers,
                                                json=payload, timeout=30)
            except requests.Timeout as exc:
                raise OutlookGraphError("Microsoft Graph timed out. Check the mailbox before retrying a write.") from exc
            except requests.RequestException as exc:
                raise OutlookGraphError("Could not connect to Microsoft Graph. Check your internet connection.") from exc
            if response.status_code != 429:
                break
            retry_after = str(getattr(response, "headers", {}).get("Retry-After", ""))
            if method == "GET" and attempt == 0 and len(retry_after) <= 2 and retry_after.isdecimal() and int(retry_after) <= 10:
                time.sleep(int(retry_after))
                continue
            wait = f" Wait at least {retry_after} seconds." if retry_after.isdecimal() else " Wait before retrying."
            raise OutlookGraphError("Microsoft Graph is throttling requests." + wait)
        if response.status_code not in expected:
            code = "request_failed"
            try:
                code = str((response.json().get("error") or {}).get("code") or code)
            except Exception:
                pass
            if response.status_code in {401, 403}:
                raise OutlookGraphError(
                    f"Microsoft rejected mailbox access ({code}). Re-authorize and verify Mail.ReadWrite/Mail.Send permissions."
                )
            raise OutlookGraphError(f"Microsoft Graph could not complete the mailbox operation ({code}).")
        if response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except Exception as exc:
            raise OutlookGraphError("Microsoft Graph returned an unreadable response.") from exc

    @staticmethod
    def _recipients(values: list[str]) -> list[dict]:
        return [{"emailAddress": {"address": value}} for value in values]

    def create_verified_draft(
        self,
        job: dict,
        subject: str,
        body: str,
        attachment_path: str,
        on_external_action: Callable[[], None],
        *,
        body_is_html: bool = False,
    ) -> str:
        attachment_bytes = b""
        attachment_name = ""
        if attachment_path:
            attachment_name = os.path.basename(attachment_path)
            attachment_bytes = Path(attachment_path).read_bytes()
            if len(attachment_bytes) > _MAX_SIMPLE_ATTACHMENT:
                raise OutlookGraphError("The résumé exceeds Outlook API's 3 MB simple-attachment limit.")

        to_values = address_list(job.get("Recruiter Email", ""))
        cc_values = address_list(job.get("CC", ""))
        bcc_values = address_list(job.get("BCC", ""))
        message = {
            "subject": subject,
            "body": {"contentType": "HTML" if body_is_html else "Text", "content": body},
            "toRecipients": self._recipients(to_values),
            "ccRecipients": self._recipients(cc_values),
            "bccRecipients": self._recipients(bcc_values),
        }
        if attachment_name:
            message["attachments"] = [{
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": attachment_name,
                "contentType": "application/octet-stream",
                "contentBytes": base64.b64encode(attachment_bytes).decode("ascii"),
            }]

        token = self.access_token()
        on_external_action()
        created = self._request("POST", "/me/messages", token, expected={201}, payload=message)
        message_id = str(created.get("id", "") or "")
        if not message_id:
            raise OutlookGraphError("Microsoft Graph did not confirm draft creation with a message ID.")

        saved = self._request(
            "GET",
            f"/me/messages/{message_id}?$select=id,subject,body,toRecipients,ccRecipients,bccRecipients,hasAttachments",
            token,
            expected={200},
            extra_headers={"Prefer": 'outlook.body-content-type="html"' if body_is_html
                           else 'outlook.body-content-type="text"'},
        )
        expected_recipients = {
            "toRecipients": sorted(x.casefold() for x in to_values),
            "ccRecipients": sorted(x.casefold() for x in cc_values),
            "bccRecipients": sorted(x.casefold() for x in bcc_values),
        }
        if str(saved.get("subject", "")) != subject:
            raise OutlookGraphError("Saved Outlook draft subject does not match the intended message.")
        for field, expected_values in expected_recipients.items():
            if _recipient_values(saved.get(field)) != expected_values:
                raise OutlookGraphError(f"Saved Outlook draft {field} do not match the intended message.")
        saved_body = saved.get("body") or {}
        if body_is_html:
            body_matches = (str(saved_body.get("contentType", "")).lower() == "html"
                            and _html_content(saved_body.get("content", "")) == _html_content(body))
        else:
            body_matches = normalized_text(saved_body.get("content", "")) == normalized_text(body)
        if not body_matches:
            raise OutlookGraphError("Saved Outlook draft body does not match the intended message.")
        if bool(saved.get("hasAttachments")) != bool(attachment_name):
            raise OutlookGraphError("Saved Outlook draft attachment state does not match.")
        if attachment_name:
            attachment_result = self._request(
                "GET", f"/me/messages/{message_id}/attachments", token, expected={200}
            )
            attachments = attachment_result.get("value") or []
            if len(attachments) != 1:
                raise OutlookGraphError("Saved Outlook draft attachment count does not match.")
            item = attachments[0]
            try:
                stored_bytes = base64.b64decode(item.get("contentBytes", ""), validate=True)
            except Exception as exc:
                raise OutlookGraphError("Saved Outlook attachment could not be verified.") from exc
            if str(item.get("name", "")) != attachment_name or stored_bytes != attachment_bytes:
                raise OutlookGraphError("Saved Outlook attachment name or content does not match.")
        return message_id

    def send_draft(self, message_id: str) -> None:
        token = self.access_token()
        self._request("POST", f"/me/messages/{message_id}/send", token, expected={202, 204})
