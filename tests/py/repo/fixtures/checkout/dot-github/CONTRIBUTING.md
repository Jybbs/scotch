# Contributing

## Checks

| **Check** | **Runs Locally** | **Fails When** |
|---|---|---|
| `CI / Lockfiles` | `mise lockfile` | A lockfile drifts |
| `CI / Coverage` | `mise run py:coverage` | A test fails |
| `CI / Site / Links` | `mise run site:links` | A link leads nowhere |
| `CI / Site / Press` | `mise run site:press` | A page fails to build |
