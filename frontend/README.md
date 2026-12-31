# Sentinel frontend

The findings dashboard uses Next.js App Router, React, TypeScript and Tailwind CSS.
See the [dashboard design](../docs/architecture/findings-dashboard.md) for component
behavior and field presentation.

## Run locally

Install Node.js 24 with npm. From the repository root, run:

```sh
cd frontend
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000) to try the sample report, filters and
review actions. The demo runs without an API, database or environment variables.
Review decisions are stored in memory and reset on reload.

## Validate changes

Run these commands from `frontend/`. The pull request CI workflow runs the same
checks after `npm ci`.

```sh
npm run lint
npm run typecheck
npm run build
```

Run `npm start` to serve the production build locally. Commit `package-lock.json`
with any dependency changes.

| Path | Purpose |
| --- | --- |
| `src/app/` | App Router layout and mock findings page |
| `src/components/findings/` | Reusable findings and review components |
| `src/lib/` | Formatting and review helpers |
| `src/types/` | Backend schema mirrors and proposed review decision types |
