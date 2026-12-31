"""One-time setup on the central PC. Run: venv\\Scripts\\python launcher\\install.py

Makes the desktop icon, opens the launcher when this user signs in, and
schedules the daily backup. Safe to run again.
"""
import secrets
import subprocess
import sys

import common

BACKUP_TIME = "18:00"
LAUNCHER = common.PROJECT / "launcher" / "launcher.pyw"
BACKUP = common.PROJECT / "launcher" / "backup.py"

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($place in @(@('Desktop', ''), @('Startup', ' --minimised'))) {
    $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($place[0])) 'GCOP Membership System.lnk'))
    $link.TargetPath = '<PYTHONW>'
    $link.Arguments = '"<LAUNCHER>"' + $place[1]
    $link.WorkingDirectory = '<PROJECT>'
    $link.IconLocation = '<ICON>'
    $link.Description = 'Start the GCOP Membership System'
    $link.Save()
}
$action = New-ScheduledTaskAction -Execute '<PYTHONW>' -Argument '"<BACKUP>"' -WorkingDirectory '<PROJECT>'
$trigger = New-ScheduledTaskTrigger -Daily -At '<TIME>'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName 'GCOP daily backup' -Action $action -Trigger $trigger -Settings $settings -Description 'Backs up the GCOP database' -Force | Out-Null
"""


def main():
    common.database()  # stops here if this PC has no local database settings
    common.DATA.mkdir(parents=True, exist_ok=True)

    text = common.ENV_FILE.read_text(encoding="utf-8")
    if not common.dotenv_values(common.ENV_FILE).get("DJANGO_SECRET_KEY"):
        end = "" if text.endswith("\n") else "\n"
        common.ENV_FILE.write_text(
            f"{text}{end}DJANGO_SECRET_KEY={secrets.token_urlsafe(50)}\n", encoding="utf-8")

    from PIL import Image

    logo = Image.open(common.PROJECT / "GCOP_" / "static" / "images" / "logo.png").convert("RGBA")
    square = Image.new("RGBA", (max(logo.size),) * 2)
    square.paste(logo, tuple((square.width - side) // 2 for side in logo.size))
    icon = common.DATA / "gcop.ico"
    square.save(icon, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])

    script = SCRIPT
    for name, value in {"PYTHONW": common.PYTHONW, "LAUNCHER": LAUNCHER, "BACKUP": BACKUP,
                        "PROJECT": common.PROJECT, "ICON": icon, "TIME": BACKUP_TIME}.items():
        script = script.replace(f"<{name}>", str(value).replace("'", "''"))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True)

    print("Desktop icon, start at sign-in and daily backup are set up.")
    if not common.CLOUDFLARED.exists():
        print(f"Missing for Share online: put cloudflared.exe at {common.CLOUDFLARED}")


if __name__ == "__main__":
    try:
        main()
    except common.SetupError as exc:
        sys.exit(str(exc))
