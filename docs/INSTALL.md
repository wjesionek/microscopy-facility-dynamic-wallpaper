# Installation

## 1. Wallpaper server

Any always-on Windows 10/11 or Windows Server machine that the instrument PCs can reach.

1. Install **Python 3.9+ for all users** (e.g. `C:\Program Files\Python312\`). The scheduled
   tasks run as SYSTEM, which can't use a per-user Python from `AppData`.
2. Put the repository somewhere **users cannot write to**, e.g. `C:\facility-wallpaper`:
   ```
   git clone https://github.com/wjesionek/microscopy-facility-dynamic-wallpaper.git C:\facility-wallpaper
   "C:\Program Files\Python312\python.exe" -m pip install -r C:\facility-wallpaper\requirements.txt
   ```
3. Create `config\settings.yaml` and `config\instruments.yaml` from the `.example` files
   (see [CONFIGURATION.md](CONFIGURATION.md)) and test:
   ```
   "C:\Program Files\Python312\python.exe" C:\facility-wallpaper\server\generate.py
   ```
4. Create the scheduled tasks (elevated prompt):
   ```
   C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File C:\facility-wallpaper\windows\server\install_server_tasks.ps1 -Python "C:\Program Files\Python312\python.exe" -FirewallSubnet 10.0.12.0/24
   ```
   This adds `Facility_Wallpaper_Generator` (every 2 min) and `Facility_Wallpaper_HTTP`
   (at boot). Add `-WithProcessMonitor` on a shared analysis server (see [RDS_SERVER.md](RDS_SERVER.md)).
5. Start both once (`schtasks /run /tn Facility_Wallpaper_HTTP`, then the generator) and open
   `http://<server>:8080/wallpaper_<id>.png` from an instrument PC.

Log: `logs\generator.log`, rotated at 10 MB.

## 2. Instrument PCs

Copy the `windows\client` folder to the PC (USB stick or network share) and run, as
administrator:

```
C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -ExecutionPolicy Bypass -File D:\client\install_client.ps1 -ServerUrl http://wallpaper-server:8080 -InstrumentId confocal-1
```

* `-Dual` for two monitors (uses `wallpaper_<id>_dual.png`, enable `dual_monitor` in the
  instrument config).
* `-IntervalMinutes 5` changes how often it checks.

The installer copies the client to `C:\Wallpaper`, writes `client.cfg` and creates the task
`Facility_Wallpaper_Client`, which runs at logon and every few minutes **in the session of
whoever is logged on** (group *Users*, no admin rights needed). Logs: `C:\Wallpaper\logs\`.

To point a PC at another instrument later, edit `C:\Wallpaper\client.cfg`.

### Notes

* Windows 7 / PowerShell 2 is supported. There the task is created with `schtasks.exe` for
  the installing user.
* If the server is unreachable, the previous wallpaper remains displayed.
* A Group Policy that locks the wallpaper will override the client. Don't set one on instrument PCs.

## 3. Updating

`git pull` on the server. Your `config\settings.yaml`, `config\instruments*.yaml`, `state\`
and `output\` are git-ignored and stay as they are.
