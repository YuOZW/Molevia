# Performance architecture overview

Molevia performance work is organized around four independent concerns:

1. **Startup/import cost** — keep empty startup and first window display lightweight.
2. **File-open/scene cost** — stage parsers and rendering so first visual response does not require every enrichment step.
3. **Interaction responsiveness** — coalesce redundant tree/render/UI work and measure semantic input latency separately from user wait.
4. **Numerical/isosurface cost** — use optional native kernels, caching, worker execution and VTK algorithms for expensive scalar-field workflows.

Current detailed documents:

- Startup: `docs/developer/performance/startup.md`
- General/UX tracing: `docs/developer/performance/tracing.md`
- Native acceleration: `docs/developer/performance/native_acceleration.md`
- MO/isosurface pipeline: `docs/developer/performance/mo_isosurface.md`

The release changelog records published changes to performance behavior.
