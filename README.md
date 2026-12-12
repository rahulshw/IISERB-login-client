# Login client to connect to the IISER Bhopal network
## Features
1. Logs in automatically whenever the portal asks for it, and keeps the session alive, so seamless internet
2. Reads the username and password from a YAML file, so it can run unattended in the background
3. Can be pinned to one network interface (for example ethernet while wifi is also connected)

## How to use
1. Clone this repo and cd to this directory
2. run `pip install -r requirements.txt`
3. run `cp credentials.example.yaml credentials.yaml && chmod 600 credentials.yaml`, then put your username and password in `credentials.yaml`
4. run `python login.py`

`credentials.yaml` is listed in `.gitignore`, so it is never committed.

## Options
- `python login.py --status` prints `online`, `portal` (login required) or `offline` and exits
- `python login.py --once` logs in if needed and exits
- `python login.py --interface enp2s0` uses that interface; the same can be set with `interface:` in `credentials.yaml`

Pressing Ctrl-C logs you out. Stopping the program any other way leaves the session logged in.

## Run in the background
At every boot, with cron (`crontab -e`):

```
@reboot /usr/bin/python3 /path/to/IISERB-login-client/login.py >> /path/to/IISERB-login-client/login.log 2>&1
```

#### Note
Binding to an interface works on Linux only.
