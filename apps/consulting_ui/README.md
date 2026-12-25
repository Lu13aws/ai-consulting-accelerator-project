# Consulting Accelerator UI

Next.js (static export) for the flow from a request to a reviewed backlog. See the [project README](../../README.md).

```bash
npm install
npm run dev      # http://localhost:3000, API expected on http://localhost:8000
npm run build    # static files in out/, downloads the fonts from Google once
```

| Page | Content |
|---|---|
| `/` | New request, list of cases |
| `/vorhaben?id=` | The flow: clarification, backlog, handover |
| `/methodenfrage` | Questions answered from the indexed handbooks |
| `/vorgehen` | How it works, limits, introduction in a company |

Settings: see `.env.example`. Without a Cognito client id the app runs without a login.
