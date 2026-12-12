"""Login client for the IISER Bhopal network (FortiGate captive portal).

Reads the username and password from credentials.yaml next to this file, logs
in whenever the portal asks for it, and keeps the session alive in between.
Run `python login.py --help` for the options.
"""

import argparse
import os
import re
import signal
import socket
import sys
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
import yaml
from requests.adapters import HTTPAdapter

PORTAL_HOST = 'gateway.iiserb.ac.in'
PROBE_URL = 'http://www.gstatic.com/generate_204'  # answers 204 when online
# The portal identifies the session by source address, so this works for any session.
GENERIC_LOGOUT_URL = f'https://{PORTAL_HOST}:1003/logout?'
CREDENTIALS_FILE = Path(__file__).resolve().parent / 'credentials.yaml'
# Remembers the current session's links, so a later run can keep it alive or log out.
SESSION_FILE = Path(__file__).resolve().parent / '.session.yaml'

CHECK_INTERVAL = 20        # seconds between connectivity checks
KEEPALIVE_INTERVAL = 120   # seconds between keepalive refreshes
TIMEOUT = 10               # seconds per HTTP request
RETRY_AFTER_REJECT = 60    # wait after a rejected login; doubles up to the max
RETRY_AFTER_REJECT_MAX = 1800

PORTAL_URL_RE = re.compile(r'https?://[^\s"\'<>]+/fgtauth\?[0-9A-Za-z]+')
KEEPALIVE_URL_RE = re.compile(r'https?://[^\s"\'<>]+/keepalive\?[0-9A-Za-z]+')
LOGOUT_URL_RE = re.compile(r'https?://[^\s"\'<>]+/logout\?[0-9A-Za-z]+')
HIDDEN_INPUT_RE = re.compile(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"')
FORM_ACTION_RE = re.compile(r'<form[^>]*action="([^"]*)"')

stop_event = threading.Event()


class LoginRejected(Exception):
    """The portal refused the username or password."""


def log(message):
    print(f'{datetime.now():%Y-%m-%d %H:%M:%S} {message}', flush=True)


class InterfaceAdapter(HTTPAdapter):
    """Sends every request out of one network interface (Linux only)."""

    def __init__(self, interface, **kwargs):
        self.interface = interface
        super().__init__(**kwargs)

    def init_poolmanager(self, *args, **kwargs):
        kwargs['socket_options'] = [
            (socket.IPPROTO_TCP, socket.TCP_NODELAY, 1),
            (socket.SOL_SOCKET, socket.SO_BINDTODEVICE, self.interface.encode() + b'\0'),
        ]
        super().init_poolmanager(*args, **kwargs)


def make_session(interface=None):
    session = requests.Session()
    session.headers['User-Agent'] = 'Mozilla/5.0 (X11; Linux x86_64) IISERB-login-client'
    if interface:
        if not hasattr(socket, 'SO_BINDTODEVICE'):
            sys.exit('Choosing a network interface is only supported on Linux. '
                     'Remove "interface" from credentials.yaml (or drop --interface).')
        adapter = InterfaceAdapter(interface)
        session.mount('http://', adapter)
        session.mount('https://', adapter)
    return session


def load_config(path):
    if not path.exists():
        sys.exit(f'{path} not found. Copy credentials.example.yaml to credentials.yaml '
                 'and fill in your username and password.')
    if os.name != 'nt' and path.stat().st_mode & 0o077:
        log(f'warning: {path} is readable by other users; run: chmod 600 {path}')
    with open(path) as handle:
        config = yaml.safe_load(handle) or {}
    if not isinstance(config, dict) or not config.get('username') or not config.get('password'):
        sys.exit(f'{path} must contain non-empty "username" and "password" entries.')
    # str(): an unquoted all-digit password is parsed by YAML as a number
    return str(config['username']), str(config['password']), config.get('interface')


def save_session(keepalive_url, logout_url):
    try:
        fd = os.open(SESSION_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as handle:
            yaml.safe_dump({'keepalive': keepalive_url, 'logout': logout_url}, handle)
    except OSError as exc:
        log(f'warning: could not save the session to {SESSION_FILE}: {exc}')


def load_session():
    """Returns (keepalive_url, logout_url) of the last login, or (None, None)."""
    try:
        with open(SESSION_FILE) as handle:
            data = yaml.safe_load(handle) or {}
        return data.get('keepalive'), data.get('logout')
    except (OSError, yaml.YAMLError, AttributeError):
        return None, None


def clear_session():
    try:
        SESSION_FILE.unlink()
    except OSError:
        pass


def check_portal_url(url):
    """The password is only ever sent to the IISERB gateway over HTTPS."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname != PORTAL_HOST:
        raise RuntimeError(f'unexpected portal address {parts.scheme}://{parts.netloc}')


def probe(session):
    """Returns ('online', None), ('portal', login_url) or ('offline', reason)."""
    try:
        r = session.get(PROBE_URL, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        return 'offline', f'{type(exc).__name__}: {exc}'
    if r.status_code == 204:
        return 'online', None
    # The firewall replaces the answer with a redirect to its login page.
    match = PORTAL_URL_RE.search(r.headers.get('Location', '') + ' ' + r.text)
    if match:
        return 'portal', match.group(0)
    return 'offline', f'unexpected answer to the probe (HTTP {r.status_code})'


def login(session, login_url, username, password):
    """Logs in. Returns (keepalive_url, logout_url); either may be None."""
    check_portal_url(login_url)
    page = session.get(login_url, timeout=TIMEOUT).text
    fields = dict(HIDDEN_INPUT_RE.findall(page))
    if 'magic' not in fields:
        raise RuntimeError('the login page did not contain a magic value')
    fields['username'] = username
    fields['password'] = password

    action = FORM_ACTION_RE.search(page)
    post_url = urljoin(login_url, action.group(1) if action else '/')
    check_portal_url(post_url)
    # data= sends a normal form post, which is what the portal expects
    r = session.post(post_url, data=fields, headers={'Referer': login_url}, timeout=TIMEOUT)

    keepalive = KEEPALIVE_URL_RE.search(r.text)
    logout_match = LOGOUT_URL_RE.search(r.text)
    if not keepalive and ('name="password"' in r.text or 'failed' in r.text.lower()):
        raise LoginRejected('the portal rejected the username or password')
    logout_url = logout_match.group(0) if logout_match else None
    if keepalive and not logout_url:
        logout_url = keepalive.group(0).replace('/keepalive?', '/logout?')
    return (keepalive.group(0) if keepalive else None), logout_url


def logout(session, logout_url):
    try:
        check_portal_url(logout_url)
    except RuntimeError as exc:
        log(f'logout failed: {exc}')
        return False
    # The portal sometimes drops the connection, so judge by the result and try twice.
    error = None
    for _ in range(2):
        try:
            session.get(logout_url, timeout=TIMEOUT)
        except requests.RequestException as exc:
            error = exc
        if probe(session)[0] != 'online':
            clear_session()
            log('logged out')
            return True
        threading.Event().wait(1)  # stop_event may already be set here
    log(f'logout failed: {error}' if error else 'logout was sent but the connection is still online')
    return False


def run(session, username, password, once=False):
    # Pick up the session of an earlier run, if it is still the active one.
    keepalive_url, logout_url = load_session()
    since_keepalive = KEEPALIVE_INTERVAL
    retry_wait = RETRY_AFTER_REJECT
    wait_left = 0
    last_report = None

    while not stop_event.is_set():
        state, detail = probe(session)

        if state == 'portal':
            # The portal is asking again, so any remembered session is over.
            keepalive_url = logout_url = None
            clear_session()

        if state == 'portal' and wait_left <= 0:
            try:
                keepalive_url, logout_url = login(session, detail, username, password)
                since_keepalive = 0
                if keepalive_url or logout_url:
                    save_session(keepalive_url, logout_url)
                state, detail = probe(session)
                if state == 'online':
                    log('logged in successfully')
                    retry_wait = RETRY_AFTER_REJECT
                    last_report = 'online'
                else:
                    log(f'login was sent but the connection is still {state}')
            except LoginRejected as exc:
                log(f'{exc}; trying again in {retry_wait} s. Check credentials.yaml.')
                wait_left = retry_wait
                retry_wait = min(retry_wait * 2, RETRY_AFTER_REJECT_MAX)
                if once:
                    return 1
            except (requests.RequestException, RuntimeError) as exc:
                log(f'login attempt failed: {exc}')
        elif state == 'online' and keepalive_url and since_keepalive >= KEEPALIVE_INTERVAL:
            since_keepalive = 0
            try:
                check_portal_url(keepalive_url)
                session.get(keepalive_url, timeout=TIMEOUT)
            except (requests.RequestException, RuntimeError):
                pass  # the next probe decides whether a new login is needed

        report = state if state != 'offline' else f'offline ({detail})'
        if report != last_report:
            log({'online': 'online', 'portal': 'login required'}.get(state, report))
            last_report = report

        if once:
            return 0 if state == 'online' else 1
        stop_event.wait(CHECK_INTERVAL)
        since_keepalive += CHECK_INTERVAL
        wait_left -= CHECK_INTERVAL

    return logout_url


def main():
    parser = argparse.ArgumentParser(description='IISERB login client for internet access.')
    parser.add_argument('--config', type=Path, default=CREDENTIALS_FILE,
                        help='credentials file (default: credentials.yaml next to login.py)')
    parser.add_argument('--interface',
                        help='network interface to use, e.g. enp2s0 (overrides credentials.yaml)')
    parser.add_argument('--once', action='store_true', help='log in if needed, then exit')
    parser.add_argument('--status', action='store_true', help='print the current state and exit')
    parser.add_argument('--logout', action='store_true', help='log out of the current session and exit')
    args = parser.parse_args()

    if args.status:
        interface = args.interface
        if not interface:
            try:
                with open(args.config) as handle:
                    interface = (yaml.safe_load(handle) or {}).get('interface')
            except (OSError, yaml.YAMLError, AttributeError):
                pass  # no readable config: check the default connection
        state, detail = probe(make_session(interface))
        print(state + (f' ({detail})' if detail else ''))
        return 0 if state == 'online' else 1

    username, password, interface = load_config(args.config)
    session = make_session(args.interface or interface)

    if args.logout:
        if probe(session)[0] != 'online':
            log('not logged in')
            return 0
        return 0 if logout(session, load_session()[1] or GENERIC_LOGOUT_URL) else 1

    interrupted = []

    def handle_signal(signum, _):
        interrupted.append(signum)
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    result = run(session, username, password, once=args.once)
    if args.once:
        return result
    # Ctrl-C (SIGINT) logs out; the systemd service is stopped the same way.
    # A plain kill (SIGTERM) leaves the session logged in.
    if signal.SIGINT in interrupted:
        log('Interrupt received. Logging out.')
        logout(session, result or GENERIC_LOGOUT_URL)
    return 0


if __name__ == '__main__':
    sys.exit(main())
