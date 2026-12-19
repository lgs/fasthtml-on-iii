# TaskFlow engineering diagrams

Luca approved the four About page figures on 2026-12-19. Their original PNGs are packaged with the UI in [static/diagrams](../../workers/ui/static/diagrams/). The three Graphviz DOT sources here accompany the command lifecycle, deployment topology and authenticated SSE replay figures. The application architecture figure was supplied as a PNG only.

These are logical, code-reviewed summaries. The cloud topology reflects the [documented deployment evidence](../deployment/III_CLOUD_MIGRATION_2026-12-17.md). Load, high availability, production restore and live dashboard activity remain separate validation work.

## Verify and render

From this directory, check the approved files with `sha256sum -c SHA256SUMS`. To render the DOT sources for review, install Graphviz and DejaVu Sans, then run `./render.sh`. The script renders at 170 DPI and prints a temporary output directory containing the three PNGs. Graphviz and font versions may affect the resulting bytes. The approved UI assets are retained verbatim; regenerated figures require review before replacing them.
