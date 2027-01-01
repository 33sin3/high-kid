# HIGH KID

Single-file terminal app for generating and checking Discord usernames.

- 60 fps waterfall / reveal / zoom startup, matching shutdown
- presets: 4L, 4C, 5C, 6C, 7C, 8C, custom (2-32)
- direct, paced availability checks that honour HTTP 429 `Retry-After`
- `Q` or `Ctrl+C` stops a run and keeps partial results
- settings live in memory only — no config files, no logs, no result files

## Run

```powershell
python main.py
```

`requests` is installed automatically if missing. When started from the VS Code
integrated terminal the app reopens itself in its own console window.

## Defaults

| Setting | Value |
| --- | --- |
| Preset | 4C |
| Count | 125 |
| Delay | 0.5 - 0.7 s |
| Timeout | 5 s |
| Retries | 2 |

Everything is editable from `[3] Settings` in the main menu.

## Getting your Discord token (browser)

The checker needs your own Discord user token. Grab it from the browser session
you are already logged into:

1. Open `https://discord.com/app` in a desktop browser and log in.
2. Press `F12` to open DevTools and go to the **Network** tab.
3. Reload the page (`Ctrl+R`) so requests start showing up.
4. Click the request named `@me` (full name `users/@me`).
5. Open the **Headers** tab in the panel that appears.
6. Scroll down to **Request Headers**.
7. Find the `authorization` header (this is what some guides call "authority")
   and copy its value.
8. Paste it into HIGH KID: `[3] Settings` -> `[1] edit token`. Input is hidden.
   It stays in memory for this session only.

Notes:

- It is a **user** token, not a bot token. A bot token returns `401/403`.
- The token changes if you log out, change your password, or Discord rotates
  the session. If checks start failing with `auth rejected`, copy a fresh one.
- Alternatively set the `DISCORD_TOKEN` environment variable before launching;
  the app reads it at startup as the default token.

## Is this legit? Does it steal my token?

Short answer: no. Here is exactly what the code does with the token:

- It is stored in one in-memory dictionary (`cfg["token"]`) and used only as
  the `Authorization` header on requests sent to `discord.com`.
- It is never written to disk. HIGH KID creates no config files, no logs, no
  result files, no folders and no cache.
- The only network destinations in the file are the two `discord.com` API
  endpoints listed in `ENDPOINTS`:
  - `https://discord.com/api/v9/unique-username/username-attempt`
  - `https://discord.com/api/v9/users/@me/pomelo-attempt`
- There is no analytics, no telemetry, no third-party server, no webhook and no
  proxy support in the code.
- `requests` is the only dependency and is used solely for those two endpoints.

You do not have to take that on faith — `main.py` is plain readable Python.
Search it for `requests`, `http`, `socket` or `webhook` and you will only find
the Discord endpoints above. If you got the file from somewhere else, read it
before running it, as with any script that touches an account.

Your token is a full account credential. Treat it like a password: never paste
it into a random website, a Discord message, or a fork you have not read.

## Controls

- Main menu: `1` start run, `2` length preset, `3` settings, `4` quit.
- During a run: `Q` or `Ctrl+C` stops and keeps partial results.
- Startup/shutdown animation: any key skips it.
