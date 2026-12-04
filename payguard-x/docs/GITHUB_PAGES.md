# GitHub Pages deployment

A Pages workflow is included at `.github/workflows/payguard-pages.yml`. It publishes only the static `payguard-x/` dashboard; it does not publish the local API, SQLite database, MCP server, reviewer secret, or TrueForge server.

## One-time repository setting
In GitHub, open **Settings → Pages → Build and deployment → Source** and select **GitHub Actions**. This repository setting cannot be changed by a code commit. Then run the **Deploy PayGuard X dashboard to GitHub Pages** workflow from Actions or push a change under `payguard-x/`.

## Important limitations
- The published dashboard's backend bridge defaults to `127.0.0.1:8000`, which means it works only when the viewer has started their own local API.
- Never publish secrets or backend environment files.
- GitHub Pages hosts static content only. It does not host the TrueForge runtime or API.
