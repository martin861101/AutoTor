# Jellyfin library refresh

The **Refresh Jellyfin** button requests a scan of all Jellyfin libraries. Use it after downloads finish. Jellyfin must already have libraries pointing to the Movies and Series shares; the button does not create libraries or move files. New media may take a few minutes to appear.

## Configure

Create an API key for AutoTor in Jellyfin's administrator dashboard under **Advanced → API Keys**, then set these values in AutoTor's `.env`:

```dotenv
AUTOTOR_JELLYFIN_URL=http://your-jellyfin-server:8096
AUTOTOR_JELLYFIN_API_KEY=your-api-key
AUTOTOR_JELLYFIN_TIMEOUT_SECONDS=120
```

Use a URL reachable from the API container. If Jellyfin uses a base path, include it, for example `http://your-jellyfin-server:8096/jellyfin`. An address of `localhost` refers to the AutoTor API container.

Apply the configuration and button:

```bash
docker compose up -d --build --no-deps autotor-api autotor-web
```

The button is disabled until the server URL and API key are configured. The key remains in the backend environment and is never sent to the browser. Requests use Jellyfin's `POST /Library/Refresh` endpoint with an `Authorization: MediaBrowser Token="…"` header. The browser receives only whether configuration is present and the refresh result.

If a request times out, the scan may still be running on Jellyfin. Check Jellyfin before retrying; increase the timeout for large libraries if needed.
