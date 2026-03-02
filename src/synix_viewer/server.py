"""Flask application for browsing Synix build output."""

import json
import logging
import sqlite3
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

log = logging.getLogger(__name__)


def load_build_dir(build_path: Path) -> dict:
    """Load all indexes from a Synix build directory. Returns a state dict."""
    required = ["manifest.json", "provenance.json", "search.db"]
    missing = [f for f in required if not (build_path / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing required files: {', '.join(missing)}")

    log.info("Loading manifest (%s)...", build_path / "manifest.json")
    with open(build_path / "manifest.json") as f:
        manifest: dict[str, dict] = json.load(f)
    log.info("Manifest loaded: %d artifacts", len(manifest))

    log.info("Loading provenance (%s)...", build_path / "provenance.json")
    with open(build_path / "provenance.json") as f:
        provenance: dict[str, dict] = json.load(f)
    log.info("Provenance loaded: %d entries", len(provenance))

    # Build reverse children index
    children: dict[str, list[str]] = {}
    for label, prov in provenance.items():
        for parent in prov.get("parent_labels", []):
            children.setdefault(parent, []).append(label)

    # Build metadata cache
    log.info("Building metadata cache...")
    metadata_cache: dict[str, dict] = {}
    for label, info in manifest.items():
        artifact_path = build_path / info["path"]
        try:
            with open(artifact_path) as f:
                data = json.load(f)
            meta = data.get("metadata", {})
            metadata_cache[label] = {
                "label": label,
                "title": meta.get("title", label),
                "date": meta.get("date") or meta.get("month", ""),
                "message_count": meta.get("message_count"),
                "source": meta.get("source"),
                "artifact_type": data.get("artifact_type"),
                "layer": info["layer"],
                "level": info["level"],
            }
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("Failed to read artifact %s: %s", label, exc)
            metadata_cache[label] = {
                "label": label,
                "title": label,
                "date": "",
                "message_count": None,
                "source": None,
                "artifact_type": None,
                "layer": info["layer"],
                "level": info["level"],
            }
    log.info("Metadata cache built: %d entries", len(metadata_cache))

    search_db_path = build_path / "search.db"
    search_conn = sqlite3.connect(f"file:{search_db_path}?mode=ro", uri=True, check_same_thread=False)
    search_conn.row_factory = sqlite3.Row

    return {
        "build_dir": build_path,
        "manifest": manifest,
        "provenance": provenance,
        "children": children,
        "metadata_cache": metadata_cache,
        "search_conn": search_conn,
    }


def create_app(build_dir: Path | None, static_dir: Path) -> Flask:
    """Create the Flask app. build_dir may be None (no data loaded yet)."""
    app = Flask(__name__, static_folder=None)

    # Mutable state container — routes read from this, /api/load swaps it
    store: dict = {}
    if build_dir:
        store.update(load_build_dir(build_dir))

    def require_loaded():
        if "manifest" not in store:
            abort(503, description="No build directory loaded. POST to /api/load first.")

    # --- Static file serving ---

    @app.route("/")
    def index():
        return send_from_directory(static_dir, "index.html")

    @app.route("/static/<path:filename>")
    def static_files(filename):
        return send_from_directory(static_dir, filename)

    # --- Build directory management ---

    @app.route("/api/status")
    def api_status():
        if "build_dir" in store:
            return jsonify({
                "loaded": True,
                "build_dir": str(store["build_dir"]),
                "artifact_count": len(store["manifest"]),
            })
        return jsonify({"loaded": False, "build_dir": None, "artifact_count": 0})

    @app.route("/api/load", methods=["POST"])
    def api_load():
        body = request.get_json(silent=True) or {}
        path_str = body.get("path", "").strip()
        if not path_str:
            abort(400, description="path is required")

        build_path = Path(path_str).expanduser().resolve()
        if not build_path.is_dir():
            abort(400, description=f"Not a directory: {build_path}")

        # Close old search connection if any
        old_conn = store.get("search_conn")
        if old_conn:
            try:
                old_conn.close()
            except Exception:
                pass

        try:
            new_state = load_build_dir(build_path)
        except FileNotFoundError as exc:
            abort(400, description=str(exc))

        store.clear()
        store.update(new_state)

        return jsonify({
            "loaded": True,
            "build_dir": str(build_path),
            "artifact_count": len(store["manifest"]),
        })

    # --- Data API routes ---

    @app.route("/api/layers")
    def api_layers():
        require_loaded()
        layers: dict[str, dict] = {}
        for info in store["manifest"].values():
            layer_name = info["layer"]
            if layer_name not in layers:
                layers[layer_name] = {"name": layer_name, "level": info["level"], "count": 0}
            layers[layer_name]["count"] += 1
        result = sorted(layers.values(), key=lambda x: x["level"])
        return jsonify(result)

    @app.route("/api/artifacts")
    def api_artifacts():
        require_loaded()
        layer = request.args.get("layer")
        if not layer:
            abort(400, description="layer parameter required")

        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 50))
        sort_field = request.args.get("sort", "date")
        order = request.args.get("order", "desc")

        items = [m for m in store["metadata_cache"].values() if m["layer"] == layer]

        reverse = order == "desc"
        if sort_field == "date":
            items.sort(key=lambda x: x.get("date") or "", reverse=reverse)
        elif sort_field == "title":
            items.sort(key=lambda x: (x.get("title") or "").lower(), reverse=reverse)
        elif sort_field == "message_count":
            items.sort(key=lambda x: x.get("message_count") or 0, reverse=reverse)

        total = len(items)
        start = (page - 1) * per_page
        items = items[start : start + per_page]

        return jsonify({"items": items, "total": total, "page": page, "per_page": per_page})

    @app.route("/api/artifact/<path:label>")
    def api_artifact(label):
        require_loaded()
        info = store["manifest"].get(label)
        if not info:
            abort(404, description=f"Artifact not found: {label}")

        artifact_path = store["build_dir"] / info["path"]
        try:
            with open(artifact_path) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            abort(500, description=f"Failed to read artifact: {exc}")

        return jsonify(data)

    @app.route("/api/lineage/<path:label>")
    def api_lineage(label):
        require_loaded()
        prov = store["provenance"].get(label, {})
        parent_labels = prov.get("parent_labels", [])
        child_labels = store["children"].get(label, [])

        parents = [store["metadata_cache"][lbl] for lbl in parent_labels if lbl in store["metadata_cache"]]
        childs = [store["metadata_cache"][lbl] for lbl in child_labels if lbl in store["metadata_cache"]]

        return jsonify({
            "parents": parents,
            "children": childs,
            "prompt_id": prov.get("prompt_id"),
            "model_config": prov.get("model_config"),
        })

    @app.route("/api/search")
    def api_search():
        require_loaded()
        q = request.args.get("q", "").strip()
        if not q:
            return jsonify({"items": [], "total": 0, "page": 1, "per_page": 20})

        layer = request.args.get("layer", "")
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 20))

        where_clauses = ["search_index MATCH ?"]
        params: list = [q]
        if layer:
            where_clauses.append("layer_name = ?")
            params.append(layer)

        where = " AND ".join(where_clauses)

        count_sql = f"SELECT COUNT(*) FROM search_index WHERE {where}"
        try:
            total = store["search_conn"].execute(count_sql, params).fetchone()[0]
        except sqlite3.OperationalError as exc:
            log.warning("Search error: %s", exc)
            return jsonify({"items": [], "total": 0, "page": page, "per_page": per_page, "error": str(exc)})

        fetch_sql = f"""
            SELECT label, layer_name, layer_level, metadata,
                   snippet(search_index, 0, '<mark>', '</mark>', '...', 40) as snippet
            FROM search_index
            WHERE {where}
            LIMIT ? OFFSET ?
        """
        fetch_params = params + [per_page, (page - 1) * per_page]
        rows = store["search_conn"].execute(fetch_sql, fetch_params).fetchall()

        items = []
        for row in rows:
            meta = {}
            try:
                meta = json.loads(row["metadata"]) if row["metadata"] else {}
            except json.JSONDecodeError:
                pass
            items.append({
                "label": row["label"],
                "layer_name": row["layer_name"],
                "layer_level": row["layer_level"],
                "title": meta.get("title", row["label"]),
                "date": meta.get("date") or meta.get("month", ""),
                "snippet": row["snippet"],
            })

        return jsonify({"items": items, "total": total, "page": page, "per_page": per_page})

    return app
