# MISA Angular Frontend

This directory contains the MISA Angular 22 application.

## Features

- Sign-in and route-based session refresh
- Permission-gated landing and navigation (`WorkspaceAccess`, `7b7527ea`) — Admins land only on permitted pages; no new permissions added
- Three light styles (`Lavender`, `Peach`, `Cyan`), three dark styles (`Midnight`, `Graphite`, `Black`) and `System` theme mode
- Shared unsaved-changes guard (`leaveEditor` / `Unsaved`) across workspace editors and dialog exits
- Account-scoped questionnaire drafts (`AccountStorage`): kept for the same account after session expiry, cleared for a different account on sign-in and on explicit sign out
- Company Context library and detail workflows
- Competitor directory, profiles and discovery
- Opportunity Intelligence (with `OPPORTUNITY_BROWSER_ONLY` disabling **Verify & connect** while keeping **Disconnect** available)
- Post Recommendations, Style Guides, Our Posts and Brand Studio
- Geo Locator and Traffic Intelligence
- Chat conversations and citations
- Research Center, agent runs, findings and evidence
- Reports and private file downloads
- Administration, API Keys, notifications and profile settings
- Responsive navigation and mobile layouts

## Development

Use Node.js 22.22.3 or a compatible supported Node 22 release.

```powershell
npm ci
npm start
```

The default development UI is available at `http://localhost:4200` and calls `/api/v1` on `http://localhost:8000`.

For a hosted UI, set `globalThis.__MISA_API_URL__` before the Angular bundle loads. The value must end in `/api/v1`.

## Commands

```powershell
npm test -- --watch=false
npm run build
npm run build -- --configuration development
```

The API base URL is configured in [src/app/core/api.service.ts](src/app/core/api.service.ts).

## Status and budgets

See [docs/PROGRESS.md](../docs/PROGRESS.md) for current verification status, UI Steps 1–7 completion and open items (including browser draft check, build-tool `npm audit` findings, bundle warning and stacked old styles).

Production budgets in [angular.json](angular.json):

- Initial bundle: `650kB` warning, `700kB` error (latest reported: `656.85 kB`)
- Component styles: `14kB` warning, `16kB` error
