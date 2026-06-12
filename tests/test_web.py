"""Web frontend tests — verify build artifacts and basic structure."""
from __future__ import annotations

import json
from pathlib import Path

WEB_DIR = Path(__file__).parent.parent / "src" / "web"
DIST_DIR = WEB_DIR / "dist"
SRC_DIR = WEB_DIR / "src"


def test_vite_build_exists() -> None:
    """Vite production build must produce dist/index.html and assets."""
    assert DIST_DIR.exists(), "dist/ directory missing — run: npm run build"
    index_html = DIST_DIR / "index.html"
    assert index_html.exists(), "dist/index.html missing"
    content = index_html.read_text(encoding="utf-8")
    assert 'id="root"' in content, "index.html must mount #root div"
    assert "RuleRedTeam" in content, "index.html should contain app title"

    assets_dir = DIST_DIR / "assets"
    assert assets_dir.exists(), "dist/assets/ missing"
    js_files = list(assets_dir.glob("*.js"))
    css_files = list(assets_dir.glob("*.css"))
    assert len(js_files) >= 1, "Expected at least one JS bundle"
    assert len(css_files) >= 1, "Expected at least one CSS bundle"


def test_package_json_valid() -> None:
    """package.json must be valid JSON with required frontend dependencies."""
    pkg_file = WEB_DIR / "package.json"
    assert pkg_file.exists()
    pkg = json.loads(pkg_file.read_text(encoding="utf-8"))
    assert pkg["type"] == "module"
    deps = pkg.get("dependencies", {})
    assert "react" in deps, "React is required dependency"
    assert "axios" in deps, "axios is required for API calls"
    dev_deps = pkg.get("devDependencies", {})
    assert "vite" in dev_deps, "Vite is required devDependency"
    assert "@vitejs/plugin-react" in dev_deps, "@vitejs/plugin-react is required"


def test_typescript_config_valid() -> None:
    """tsconfig.json must be valid and include JSX settings."""
    tsconfig_file = WEB_DIR / "tsconfig.json"
    assert tsconfig_file.exists()
    import json
    cfg = json.loads(tsconfig_file.read_text(encoding="utf-8"))
    assert cfg["compilerOptions"]["jsx"] == "react-jsx"
    assert cfg["compilerOptions"]["moduleResolution"] == "bundler"


def test_vite_config_exists() -> None:
    """vite.config.ts must exist and proxy /api to backend."""
    cfg_file = WEB_DIR / "vite.config.ts"
    assert cfg_file.exists(), "vite.config.ts missing"
    content = cfg_file.read_text(encoding="utf-8")
    assert 'proxy' in content, "vite.config.ts should configure proxy"
    assert '/api' in content, "proxy should route /api"


def test_src_components_exist() -> None:
    """Required source files must exist."""
    required = [
        SRC_DIR / "main.tsx",
        SRC_DIR / "App.tsx",
        SRC_DIR / "App.css",
        SRC_DIR / "index.css",
        SRC_DIR / "components" / "ReportList.tsx",
        SRC_DIR / "components" / "ReportDetail.tsx",
        SRC_DIR / "components" / "Theme.tsx",
        SRC_DIR / "components" / "Theme.css",
    ]
    for path in required:
        assert path.exists(), f"Required file missing: {path}"


def test_index_html_entry_point() -> None:
    """index.html must reference the correct module entry point."""
    html_file = WEB_DIR / "index.html"
    content = html_file.read_text(encoding="utf-8")
    assert '/src/main.tsx' in content, "index.html should load main.tsx module"
    assert 'RuleRedTeam' in content, "index.html should have page title"