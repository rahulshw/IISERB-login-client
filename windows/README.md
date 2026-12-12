# Windows: log in and out automatically

`setup-windows.ps1` registers two scheduled tasks:

| Task | When it runs | What it does |
|---|---|---|
| IISERB Login | when the computer starts | runs `login.py`, which logs in and keeps the session alive |
| IISERB Logout | when Windows shuts down or restarts | runs `login.py --logout` |

> These scripts were written on Linux and have not been tested on a Windows machine. Please report what breaks.

## Before you start
1. Install Python from [python.org](https://www.python.org/downloads/windows/). In the installer tick **Add python.exe to PATH**. The Microsoft Store version does not work with scheduled tasks.
2. Do the steps in the [main README](../README.md): install the requirements and create `credentials.yaml`.
3. Do **not** put an `interface:` line in `credentials.yaml`. Choosing a network interface only works on Linux; on Windows the client uses the default connection.

## Install
Open PowerShell with **Run as administrator**, go to the repo folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\windows\setup-windows.ps1
```

It asks for your Windows password. Task Scheduler needs it to run the tasks before anyone has signed in.

## Check that it works
```powershell
python login.py --status
```
prints `online` when you are logged in. Both tasks are also listed in the Task Scheduler app, where you can see when they last ran.

`login.py` runs without a window. To see what it prints, end the "IISERB Login" task in Task Scheduler and run `python login.py` in a terminal.

## After changing your password
- Portal password: edit `credentials.yaml`, then restart the "IISERB Login" task (End, then Run) in Task Scheduler.
- Windows password: run the setup script again, otherwise the tasks stop starting.

## Remove
```powershell
powershell -ExecutionPolicy Bypass -File .\windows\setup-windows.ps1 -Uninstall
```

## A more reliable logout at shutdown (Windows Pro, Enterprise, Education)
The "IISERB Logout" task starts when a shutdown is requested, and Windows does not wait for it, so it can be cut off. A shutdown script is waited for:

1. Run `gpedit.msc`.
2. Go to Computer Configuration → Windows Settings → Scripts (Startup/Shutdown) → Shutdown.
3. Click Add and choose `windows\logout.cmd` (the setup script creates it).

Shutdown scripts run as the SYSTEM account, so Python and the packages must be installed for all users.

Windows Home has no `gpedit.msc`. If the logout task is cut off there, nothing breaks: the portal ends an unused session by itself after a while.

## Notes
- The tasks point at this copy of the repo. If you move the folder, run the setup script again.
- Sleep and hibernate do not log out. The client logs in again after waking if the portal asks for it.
