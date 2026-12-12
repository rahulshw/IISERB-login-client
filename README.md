# Login client to connect to the IISER Bhopal network
## Features
1. Logs in automatically whenever the portal asks for it, and keeps the session alive, so seamless internet
2. Reads the username and password from a YAML file, so it can run unattended in the background
3. Can be set up to log in when the computer starts and log out when it shuts down, on Linux and Windows
4. Can be pinned to one network interface on Linux (for example ethernet while wifi is also connected)

## How to use
1. Clone this repo and cd to this directory
2. run `pip install -r requirements.txt`
3. Copy `credentials.example.yaml` to `credentials.yaml` and put your username and password in it. On Linux also run `chmod 600 credentials.yaml`
4. run `python login.py`

`credentials.yaml` is listed in `.gitignore`, so it is never committed.

## Log in and out automatically
| System | Instructions | Setup script |
|---|---|---|
| Linux | [linux/README.md](linux/README.md) | `linux/setup-service.sh` |
| Windows | [windows/README.md](windows/README.md) | `windows/setup-windows.ps1` |

## Options
- `python login.py --status` prints `online`, `portal` (login required) or `offline` and exits
- `python login.py --once` logs in if needed and exits
- `python login.py --logout` logs out and exits
- `python login.py --interface enp2s0` uses that interface (Linux only); the same can be set with `interface:` in `credentials.yaml`

Pressing Ctrl-C logs you out. A plain `kill` leaves the session logged in.
