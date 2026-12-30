# GCOP launcher

Runs the app on the central PC. Other people only need a browser and the link.

## Everyday use
1. Double-click **GCOP Membership System** on the desktop. It also opens when this Windows user signs in.
2. Wait for **Database** and **App** to turn green.
3. Click **Share online**, then **Copy link**, and send it to people who have an account.

**Online now** shows how many people are logged in with the app open. Administrators can see their names on the dashboard.

Keep the window open (minimised is fine) and the PC on. The temporary link changes each time you share.

## Using your own domain
1. In Cloudflare, create a tunnel (type: Cloudflared) and copy its key. Do **not** run the install command it shows.
2. Give the tunnel a public hostname, such as `members.example.org`, with the service `http://localhost:8765`.
3. In the launcher, stop sharing, click **Web address…**, and paste the address and the key.
4. Click **Share online**. From then on it shares by itself whenever the app starts, until someone clicks **Stop sharing**.

The key is stored in `%LOCALAPPDATA%\GCOP\config.json`. Treat it like a password.

## Backups
- Every day at 18:00, or as soon as possible if the PC was off. The Windows user must be signed in.
- Saved in `Documents\GCOP Backups`. The newest 30 are kept.
- Click **Second backup folder…** to also copy each one to a USB drive or a private cloud folder.
- Backups contain members' personal details and are not encrypted. Keep them private.

## For the technical person
Set up a PC (needs Python, PostgreSQL and `venv`):

```powershell
venv\Scripts\python -m pip install -r requirements-local.txt
venv\Scripts\python setup_local_db.py
venv\Scripts\python launcher\install.py
```

Put `cloudflared.exe` in `%LOCALAPPDATA%\GCOP`. Logs are in `%LOCALAPPDATA%\GCOP\logs`.

After updating the code, stop the app, run `venv\Scripts\python manage.py migrate`, then start it.

Restore a backup into a **new** database, check it, then point the app to it with `setup_local_db.py`:

```powershell
$pg = "C:\Program Files\PostgreSQL\16\bin"
& "$pg\createdb.exe" -h localhost -U postgres gcop_restored
& "$pg\pg_restore.exe" -h localhost -U postgres --no-owner -d gcop_restored "path\to\file.backup"
```
