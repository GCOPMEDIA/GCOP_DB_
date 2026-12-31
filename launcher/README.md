# GCOP launcher

Runs the app on the central PC. Other people only need a browser and the link.

## Everyday use
1. Double-click **GCOP Membership System** on the desktop. It also opens when this Windows user signs in.
2. Wait for **Database** and **App** to turn green.
3. Click **Share online**, then **Copy link**, and send it to people who have an account.

**Online now** shows how many people are logged in with the app open. Administrators can see their names on the dashboard.

Click **Restart** if the app misbehaves or after its code was updated. It takes about half a minute, nobody is logged out, and the public link stays the same.

Click **View logs** to see who opened which page, what the launcher did, problems in the app, the public link and the backups. It updates by itself. **Save a copy…** puts everything in one text file to send to the technical person. Logs can contain members' names, so share them with care.

Every button is also in the menus at the top. Shortcuts: **Ctrl+O** opens the app, **Ctrl+R** restarts it, **Ctrl+L** copies the link, **Ctrl+G** shows the logs and **Ctrl+B** makes a backup. The window follows the light, dark or contrast theme and the text size set in Windows.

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

Put `cloudflared.exe` in `%LOCALAPPDATA%\GCOP`. Logs are in `%LOCALAPPDATA%\GCOP\logs`. They are kept when the app restarts: about 1 MB of each, plus three older files.

After updating the code, click **Restart**. If the launcher says the database needs an update, run `venv\Scripts\python manage.py migrate`, then click **Start**. Changes to the launcher itself need it closed and opened again.

Restore a backup into a **new** database, check it, then point the app to it with `setup_local_db.py`:

```powershell
$pg = "C:\Program Files\PostgreSQL\16\bin"
& "$pg\createdb.exe" -h localhost -U postgres gcop_restored
& "$pg\pg_restore.exe" -h localhost -U postgres --no-owner -d gcop_restored "path\to\file.backup"
```
