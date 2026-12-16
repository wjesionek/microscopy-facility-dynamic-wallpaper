# Shared analysis server (RDS / several RDP users)

Many facilities have one powerful workstation or server where several users work at once
over Remote Desktop with licensed software (ZEN, Imaris, LAS X, Huygens, arivis ...).
Two problems show up again and again:

1. **Licences blocked by "Disconnect".** The user closes the RDP window, their session
   and software keep running, and the licence stays taken.
2. **Nobody knows who is using what.**

The server wallpaper shows, for each licensed program: whether it is running, **for which
users**, and today's reservations of that licence. It also shows CPU/RAM/GPU load and a clear
"Sign out, don't Disconnect" notice.

![Server wallpaper](img/server_wallpaper.png)

## Pieces

| Piece | Runs as | What it does |
|---|---|---|
| `windows/server/monitor_processes.ps1` | SYSTEM, every minute | writes `state/processes.json` (who runs what; the account's *Full name* is shown if set) and `state/metrics.json` (CPU/GPU averaged over 2 min via a small sample file, RAM, VRAM via `nvidia-smi`) |
| `server/generate.py` | SYSTEM, every 2 min | renders `wallpaper_server.png` and copies it atomically to `C:\Wallpaper\cache\current.png` |
| GPO *Desktop Wallpaper* | - | points every user at `C:\Wallpaper\cache\current.png` |
| `windows/rds/wallpaper_refresh.ps1` | each user, at logon + every 2 min | if `current.png` changed, tells Windows to redraw the wallpaper in that session |

Why so many parts: a SYSTEM task cannot change the desktop of other users' sessions, and
Windows does not redraw a wallpaper just because the file on disk changed. The refresher
runs in every session (scheduled task on the group *BUILTIN\Users*, `MultipleInstances
Parallel`). A per-session stamp means it does nothing when the file didn't change.

**Security:** users only need *read* access to `C:\Wallpaper`. The repository, configs and
generator stay in a folder users can't read, and no script users could modify is ever run with
higher rights. This works even when users are not allowed to run their own code.

## Setup

1. Server part as in [INSTALL.md](INSTALL.md), with the monitor:
   ```
   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\server\install_server_tasks.ps1 -WithProcessMonitor
   ```
2. `config\process_monitor.example.json` → `config\process_monitor.json`. List the process
   names (without `.exe`) under keys of your choice:
   ```json
   "processes": { "zen_blue": ["ZEN"], "zen_black": ["AIMApplication"], "imaris": ["Imaris"], "lasx": ["LMSApplication"] }
   ```
   Find the names in Task Manager → Details while the program runs.
3. In `settings.yaml` enable `server_wallpaper`, refer to those keys in `software[].lines`,
   and add the copy:
   ```yaml
   publish:
     copies:
       - from: 'wallpaper_server.png'
         to: 'C:\Wallpaper\cache\current.png'
   ```
   Software reservations: add an instrument per licence in `instruments.yaml` with
   `wallpaper: false` and refer to it with `instrument:`.
4. Install the refresher (elevated):
   ```
   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\rds\install_refresher.ps1
   ```
5. GPO: *User Configuration → Administrative Templates → Desktop → Desktop → Desktop
   Wallpaper* = `C:\Wallpaper\cache\current.png`, style *Fill*. Run `gpupdate /force`. Users who
   were already signed in need to sign out and back in once.
6. Check everything:
   ```
   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\rds\check_health.ps1
   ```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Only one user's wallpaper updates | refresher task must use `MultipleInstances Parallel` (the installer sets it) |
| Users who were signed in before installation don't update | the time trigger covers them; reinstall the refresher if it's missing |
| "Status unknown" on the wallpaper | `state/processes.json` older than `process_state_max_age_min`; check the monitor task |
| User shown as account name instead of full name | set *Full name* of the local account (`Set-LocalUser -Name jdoe -FullName 'Jane Doe'`) |
| Wallpaper half grey / corrupted | shouldn't happen: all writes are atomic. Check disk space. |
