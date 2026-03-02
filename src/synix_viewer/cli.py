"""CLI entry point for synix-viewer."""

import logging
import sys
from pathlib import Path

import click

from synix_viewer.server import create_app

log = logging.getLogger("synix_viewer")


@click.command()
@click.argument("build_dir", required=False, type=click.Path(exists=True, file_okay=False, resolve_path=True))
@click.option("--port", default=9471, type=int, help="Port to serve on (default: 9471)")
@click.option("--host", default="127.0.0.1", help="Host to bind to (default: 127.0.0.1)")
@click.option("--debug", is_flag=True, help="Enable Flask debug mode with auto-reload")
def cli(build_dir: str | None, port: int, host: str, debug: bool):
    """Browse a Synix build directory in the browser.

    BUILD_DIR is the path to a Synix build output directory.
    If omitted, starts with no data loaded — use the UI to pick a build folder.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")

    build_path = None
    if build_dir:
        build_path = Path(build_dir)
        required = ["manifest.json", "provenance.json", "search.db"]
        missing = [f for f in required if not (build_path / f).exists()]
        if missing:
            log.error("Build directory is missing required files: %s", ", ".join(missing))
            sys.exit(1)

    # Static files live alongside the package, up two levels from src/synix_viewer/
    static_dir = Path(__file__).resolve().parent.parent.parent / "static"
    if not static_dir.is_dir():
        log.error("Static directory not found at %s", static_dir)
        sys.exit(1)

    log.info("Synix Viewer starting...")
    if build_path:
        log.info("Build directory: %s", build_path)
    else:
        log.info("No build directory specified — use the UI to load one")
    log.info("Static files: %s", static_dir)

    app = create_app(build_path, static_dir)

    log.info("Serving at http://%s:%d", host, port)
    app.run(host=host, port=port, debug=debug)
