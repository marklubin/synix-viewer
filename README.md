# Synix Viewer

Web-based browser for [Synix](https://github.com/marklubin/synix) build output. Explore transcripts, episodes, rollups, and core memory documents with full-text search and provenance navigation.

## Features

- **Layer navigation** — browse artifacts by pipeline layer with counts
- **Paginated, sortable lists** — sort by date, title, or message count
- **Chat-style transcripts** — user/assistant messages rendered as conversation bubbles with source-colored accents (green for ChatGPT, amber for Claude)
- **Markdown reader** — episodes, rollups, and core memory rendered with full markdown support
- **Full-text search** — query across all layers with highlighted snippets
- **Provenance lineage** — navigate parent/child artifact relationships
- **Metadata inspector** — collapsible panel showing raw artifact JSON, prompt IDs, and model config
- **Hot-swappable build directory** — load any Synix build folder from the UI without restarting

## Install

```bash
# From PyPI
uv tool install synix-viewer

# Or from source
git clone https://github.com/marklubin/synix-viewer.git
cd synix-viewer
uv sync
```

## Usage

```bash
# Point at a Synix build directory
synix-viewer /path/to/build

# Custom port and host
synix-viewer /path/to/build --port 8080 --host 0.0.0.0

# Start without a build dir — pick one from the UI
synix-viewer

# Development mode with auto-reload
synix-viewer /path/to/build --debug
```

Then open [http://127.0.0.1:9471](http://127.0.0.1:9471).

## Build Directory Requirements

Synix Viewer expects a Synix build directory containing:

- `manifest.json` — artifact registry
- `provenance.json` — lineage graph
- `search.db` — FTS5 search index
- `layer*/` — artifact data files

Generate these with `synix build`:

```bash
uvx synix build pipeline_monthly.py
```

## Screenshots

_Coming soon._

## License

MIT
