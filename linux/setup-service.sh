#!/usr/bin/env bash
# Installs login.py as a systemd service, so the machine logs in to the IISERB
# portal by itself: at boot, after a network drop, and whenever the session ends.
#
#   sudo ./setup-service.sh              install and start (runs as the user calling sudo)
#   sudo ./setup-service.sh --user NAME  run the service as NAME instead
#   sudo ./setup-service.sh --uninstall  stop and remove the service
#   ./setup-service.sh --dry-run         print the service file, change nothing
#
# The service user must be able to read credentials.yaml.

set -euo pipefail

SERVICE_NAME="iiserb-login"
UNIT_PATH="/etc/systemd/system/${SERVICE_NAME}.service"
# login.py and credentials.yaml live one level up from this script.
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-/usr/bin/python3}"

RUN_USER="${SUDO_USER:-$(id -un)}"
ACTION="install"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --user)      RUN_USER="${2:?--user needs a name}"; shift 2 ;;
        --uninstall) ACTION="uninstall"; shift ;;
        --dry-run)   ACTION="dry-run"; shift ;;
        -h|--help)   sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)           echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

unit_file() {
    cat <<EOF
[Unit]
Description=IISERB network login client
Documentation=https://github.com/rahulshw/IISERB-login-client
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
WorkingDirectory=${REPO_DIR}
ExecStart=${PYTHON} -u ${REPO_DIR}/login.py
Restart=always
RestartSec=30
# Stop the client the way Ctrl-C does, so "systemctl stop" logs out of the portal.
KillSignal=SIGINT
TimeoutStopSec=30
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
}

if [[ "$ACTION" == "dry-run" ]]; then
    unit_file
    exit 0
fi

if [[ $EUID -ne 0 ]]; then
    echo "This needs root. Run: sudo $0 $*" >&2
    exit 1
fi

if ! command -v systemctl >/dev/null; then
    echo "systemd is not available on this machine." >&2
    exit 1
fi

if [[ "$ACTION" == "uninstall" ]]; then
    systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
    rm -f "$UNIT_PATH"
    systemctl daemon-reload
    echo "Removed the ${SERVICE_NAME} service and logged out of the portal."
    exit 0
fi

# ---- checks before installing -------------------------------------------

if ! id "$RUN_USER" >/dev/null 2>&1; then
    echo "User '$RUN_USER' does not exist." >&2
    exit 1
fi
if [[ "$RUN_USER" == "root" ]]; then
    echo "Refusing to run the client as root. Use: sudo $0 --user YOUR_USERNAME" >&2
    exit 1
fi

as_user() { sudo -u "$RUN_USER" -- "$@"; }

if ! as_user test -r "${REPO_DIR}/login.py"; then
    echo "User '$RUN_USER' cannot read ${REPO_DIR}/login.py." >&2
    exit 1
fi
if ! as_user test -r "${REPO_DIR}/credentials.yaml"; then
    echo "User '$RUN_USER' cannot read ${REPO_DIR}/credentials.yaml." >&2
    echo "Create it from credentials.example.yaml, or pass --user with the file's owner." >&2
    exit 1
fi
if ! as_user "$PYTHON" -c 'import requests, yaml' 2>/dev/null; then
    echo "User '$RUN_USER' is missing Python packages. Run as that user:" >&2
    echo "    $PYTHON -m pip install -r ${REPO_DIR}/requirements.txt" >&2
    exit 1
fi

# A copy started by hand would keep running next to the service.
others="$(pgrep -f "python.*login\.py" || true)"
if [[ -n "$others" ]] && ! systemctl is-active --quiet "$SERVICE_NAME"; then
    echo "Note: login.py is already running by hand (PID: $(echo $others))."
    echo "      Stop it with 'kill <PID>'; the service replaces it."
fi

# ---- install --------------------------------------------------------------

unit_file > "$UNIT_PATH"
chmod 644 "$UNIT_PATH"
systemctl daemon-reload
systemctl enable "$SERVICE_NAME" >/dev/null
systemctl restart "$SERVICE_NAME"

sleep 3
if systemctl is-active --quiet "$SERVICE_NAME"; then
    echo "Installed. ${SERVICE_NAME} is running as '$RUN_USER' and will start at every boot."
else
    echo "The service was installed but is not running. Recent log:" >&2
    journalctl -u "$SERVICE_NAME" -n 20 --no-pager >&2 || true
    exit 1
fi

cat <<EOF

Useful commands:
  systemctl status ${SERVICE_NAME}        is it running
  journalctl -u ${SERVICE_NAME} -f        live log
  sudo systemctl restart ${SERVICE_NAME}  after changing credentials.yaml
  sudo systemctl stop ${SERVICE_NAME}     stop and log out of the portal
  sudo $0 --uninstall                     remove it
EOF
