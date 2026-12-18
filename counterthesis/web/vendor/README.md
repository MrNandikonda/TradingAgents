# Vendored browser libraries

Counterthesis ships its front-end dependencies in the repository so a
self-hosted install makes no third-party network requests.

| File | Package | Version | Licence |
| --- | --- | --- | --- |
| `preact.module.js` | preact | 10.29.8 | MIT |
| `preact-hooks.module.js` | preact/hooks | 10.29.8 | MIT |
| `htm.module.js` | htm | 3.1.1 | Apache-2.0 |
| `marked.esm.js` | marked | 18.4.2 | MIT |
| `purify.es.mjs` | dompurify | 3.5.1 | Apache-2.0 OR MPL-2.0 |

The files are the unmodified ES-module builds from the npm packages, with two
mechanical changes: the bare `"preact"` import in `preact-hooks.module.js` was
rewritten to `"./preact.module.js"`, and source-map comments were removed.
Licence texts are in `licenses/`. The IBM Plex fonts in `../fonts/` are
licensed under the SIL Open Font License 1.1 (`../fonts/OFL-IBM-Plex.txt`).
