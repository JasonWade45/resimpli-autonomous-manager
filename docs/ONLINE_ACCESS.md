# Online Access (Free)

The dashboard is running locally on port 8765 and is exposed to the internet through a **free Cloudflare Quick Tunnel**. No paid service is involved.

## Live URL (current session)

```
https://themselves-hosts-walked-anniversary.trycloudflare.com
```

> Quick-tunnel URLs are **temporary** — they change every time the tunnel restarts and stop working when the process ends or the machine sleeps. For a stable URL, use a named Cloudflare tunnel (free account) or deploy to a free host.

## Login

All API endpoints require a dashboard token (only `/api/v1/health` is public). The frontend has a token field on the login screen.

- Token is stored **only** in `.env` as `RESIMPLI_AGENT_DASHBOARD_TOKEN` (gitignored, never committed).
- Paste the token into the dashboard's **Dashboard token** box to authenticate.
- Requests without a valid token receive `401 Unauthorized`.

## Security notes

- The token is a 43-character random secret. Treat it like a password.
- The default permission level is **read-only (Level 1)**. Sensitive operations need Level 3 + approval.
- The integration is still in **test mode** (`source: test`) — no live REsimpli connection. Write operations remain disabled.
- Do not share the token. Rotate it any time by editing `.env` and restarting the backend.

## Run it online on your own Windows machine

1. Complete the normal install (`scripts\\one_click_install.ps1`).
2. Download `cloudflared-windows-amd64.exe` from
   https://github.com/cloudflare/cloudflared/releases/latest/
   and save it as `scripts\\cloudflared.exe`.
3. Run `scripts\\start_online.bat`. It starts the backend, waits for health, then opens the tunnel and prints your public URL.

## Stable URL (optional, still free)

Create a free Cloudflare account, then:

```
cloudflared tunnel login
cloudflared tunnel create resimpli-agent
cloudflared tunnel route dns resimpli-agent dashboard.yourdomain.com
cloudflared tunnel --config config/tunnel.yml run
```

This gives a permanent URL. Keep the token protection enabled.
