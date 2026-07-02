# Vendored front-end libraries

Committed third-party assets so the running app has zero network
dependencies (required for offline/packaged use; the rest of the UI is
buildless first-party JS).

| File | Package | Version | Source |
| --- | --- | --- | --- |
| `chart.umd.js` | [chart.js](https://www.npmjs.com/package/chart.js) (MIT) | 4.4.7 | `package/dist/chart.umd.js` from the npm tarball |

To update: download the new tarball from
`https://registry.npmjs.org/chart.js/-/chart.js-<version>.tgz`, copy
`package/dist/chart.umd.js` here byte-for-byte, and update this table.
