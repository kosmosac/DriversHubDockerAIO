# Frontend plugins

The AIO build can bundle independent React pages from `frontend_plugins/`.
Each directory contains an `index.jsx` whose plugin ID matches a backend entry
in `external_plugins/`. Routes use `/ext/<plugin>` so they do not replace Hub
pages. The frontend shows a plugin only when the matching backend external
plugin is loaded.

## Wrapped

The included `wrapped` plugin creates its own database tables when the backend
starts. Add `wrapped` to `external_plugins` in `config/config.json`, then build
and restart the backend and frontend.

The backend generates missing annual snapshots after startup and refreshes the
current preview daily during December. The previous year is finalized with the
scheduled run on January 2, after the year has ended in every time zone; the
new, nearly empty year remains hidden until December. Generation reads
deliveries in blocks and publishes the new driver
and VTC snapshots only after the complete year has been processed. Page
requests read these snapshots and do not aggregate the delivery table.

Every driver can make their complete Wrapped history public. The public link
uses a random token and stops working immediately when sharing is disabled.
