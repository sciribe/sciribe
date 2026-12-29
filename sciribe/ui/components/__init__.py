"""Browser components, bundled by Vite (see package.json). Build them with:

cd sciribe/ui/components && npm install && npm run build
"""

from pathlib import Path

DIST = Path(__file__).parent / "dist"

if not (DIST / "index.js").exists():
    raise RuntimeError(
        "The browser components are not built. Run: "
        "cd sciribe/ui/components && npm install && npm run build"
    )
