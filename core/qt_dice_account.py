"""Explicit Dice account operations. Never return credentials to Qt or its logs."""
from pathlib import Path
import sys
import threading

from utils.process_lock import instance_lock


def mask_account_identifier(username: str) -> str:
    """Return a non-secret display identifier for stored account indicators."""
    raw = str(username or '').strip()
    if not raw:
        return ''
    if '@' in raw:
        local, domain = raw.split('@', 1)
        head = local[:2] if len(local) > 2 else local[:1]
        return f"{head}{'***' if len(local) > 1 else '*'}@{domain}"
    if len(raw) <= 2:
        return raw[0] + '*'
    return f"{raw[:2]}***{raw[-1]}"


def vault_name() -> str:
    return 'macOS Keychain' if sys.platform == 'darwin' else ('Windows Credential Manager' if sys.platform == 'win32' else 'Secure store')


def check_login(username, password):
    from core.dice_login import validate_dice_credentials
    return validate_dice_credentials(username, password, headless=True)


def save_login(username, password):
    # Use the normal secure migration path; never report session-only storage
    # as a successful persistent save.
    from core.dice_login import update_dice_credentials
    return update_dice_credentials(username, password) == 'secure'


def account_status_summary(root: str | Path) -> dict:
    """Inspect whether Dice credentials are stored without exposing secret material."""
    repo_root = Path(__file__).resolve().parent.parent
    if Path(root).resolve() != repo_root:
        return {'configured': False, 'account_label': '', 'vault': vault_name(), 'connection_state': 'Not configured'}
    try:
        from core.credential_store import load_dice_credentials
        user, pwd = load_dice_credentials()
        configured = bool(str(user or '').strip() and str(pwd or ''))
        return {
            'configured': configured,
            'account_label': mask_account_identifier(user) if configured else '',
            'vault': vault_name(),
            'connection_state': 'Configured (unverified session)' if configured else 'Not configured',
        }
    except Exception:
        return {'configured': False, 'account_label': '', 'vault': vault_name(), 'connection_state': 'Unavailable'}


class DiceAccount:
    def __init__(self, root, check=check_login, save=save_login):
        self.root = Path(root)
        self.check, self.save = check, save
        self.lock = threading.Lock()
        self.busy = False
        self._saved_ok = False

    def idle(self):
        with self.lock:
            return not self.busy

    def request(self, bridge, action, payload):
        if action == 'test_saved_login':
            from core.credential_store import load_dice_credentials
            username, password = load_dice_credentials()
            if not str(username or '').strip() or not str(password or ''):
                raise ValueError('No saved Dice credentials found in secure storage.')
            payload = {'username': username, 'password': password}
            request_action = 'test_login'
        else:
            request_action = action
            if action not in ('test_login', 'save_credentials') or set(payload) != {'username', 'password'}:
                raise ValueError('Invalid account request')
            username, password = payload['username'], payload['password']
            if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or not password:
                raise ValueError('Enter both the Dice username and password.')
        with self.lock:
            if self.busy:
                raise ValueError('An account operation is already active')
            self.busy = True
        try:
            threading.Thread(target=self._work, args=(bridge, request_action, username.strip(), password, action),
                             name='Dice-account').start()
        except BaseException:
            with self.lock:
                self.busy = False
            raise

    def _work(self, bridge, action, username, password, reported_action=None):
        ok = False
        event_action = reported_action or action
        message = 'Account operation failed. Check the entered account and try again.'
        store_label = vault_name()
        masked = mask_account_identifier(username)
        try:
            with instance_lock('dice', self.root/'data'):
                bridge.snapshot.emit('dice', {})
                checking = action == 'test_login'
                bridge.request_finished.emit('dice', {'message': 'Checking Dice sign-in…' if checking
                                                    else f'Saving credentials in {store_label}…'})
                ok = bool((self.check if checking else self.save)(username, password))
                if checking:
                    message = ('Dice confirmed sign-in. No jobs were searched or submitted.' if ok else
                               'Dice did not confirm sign-in. Check the account, network or sign-in challenge.')
                    bridge.snapshot.emit('dice', {
                        'account_status': {
                            'configured': True,
                            'account_label': masked,
                            'vault': store_label,
                            'connection_state': 'Connected' if ok else 'Authentication required',
                        }
                    })
                else:
                    message = (f'Dice credentials saved in {store_label}.' if ok else
                               'Credentials were not saved in the OS vault. No plaintext password was written.')
                    if ok:
                        with self.lock:
                            self._saved_ok = True
                        bridge.snapshot.emit('dice', {
                            'account_status': {
                                'configured': True,
                                'account_label': masked,
                                'vault': store_label,
                                'connection_state': 'Configured (saved)',
                            }
                        })
        except TimeoutError:
            message = 'Dice is already in use. Finish the other Dice operation and try again.'
        except Exception:
            # Provider error text can contain login URLs or identifying values.
            pass
        finally:
            with self.lock:
                self.busy = False
            bridge.snapshot.emit('dice', {})
            bridge.request_finished.emit('dice', dict(action=event_action, ok=ok, message=message))
