# Linux: log in and out automatically

`setup-service.sh` installs `login.py` as a systemd service. The service

- starts at boot and logs in as soon as the network is up,
- logs in again whenever the portal ends the session,
- restarts itself if it ever crashes,
- logs out when it is stopped, which includes shutdown and reboot.

## Before you start
Do the steps in the [main README](../README.md) first: install the requirements and create `credentials.yaml`.

If both wifi and ethernet are connected, add the wired interface to `credentials.yaml` (find its name with `ip -br link`):

```yaml
interface: enp2s0
```

## Install
Run it from the account that owns `credentials.yaml`:

```
sudo ./linux/setup-service.sh
```

The service runs as the user who called `sudo`. To run it as someone else, use `sudo ./linux/setup-service.sh --user NAME`. It refuses to run the client as root.

## Everyday commands
| Command | What it does |
|---|---|
| `systemctl status iiserb-login` | shows whether it is running |
| `journalctl -u iiserb-login -f` | shows the live log |
| `sudo systemctl restart iiserb-login` | needed after changing `credentials.yaml`; logs out and back in |
| `sudo systemctl stop iiserb-login` | stops it and logs out |
| `sudo systemctl start iiserb-login` | starts it and logs in |

## Remove
```
sudo ./linux/setup-service.sh --uninstall
```

## Notes
- The service points at this copy of the repo. If you move or rename the folder, run the setup script again.
- `./linux/setup-service.sh --dry-run` prints the service file without changing anything.
- Without systemd, a cron entry (`crontab -e`) starts the client at boot, but does not restart it or log out at shutdown:

  ```
  @reboot /usr/bin/python3 /path/to/IISERB-login-client/login.py >> /path/to/IISERB-login-client/login.log 2>&1
  ```
