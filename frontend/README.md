# MISA Angular Frontend

This directory contains the MISA Angular 22 application.

## Features

- Sign-in and route-based session refresh
- Company Context library and detail workflows
- Competitor directory, profiles and discovery
- Chat conversations and citations
- Research Center, agent runs, findings and evidence
- Reports and private file downloads
- Administration, notifications and profile settings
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
