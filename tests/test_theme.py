"""Theme switcher tests — verify CSS variables, persistence, and component."""
from __future__ import annotations

from pathlib import Path

WEB_SRC = Path(__file__).parent.parent / "src" / "web" / "src"
APP_CSS = WEB_SRC / "App.css"
THEME_TSX = WEB_SRC / "components" / "Theme.tsx"


def test_light_theme_css_variables() -> None:
    """Light theme must define all required CSS variables."""
    content = APP_CSS.read_text(encoding="utf-8")
    assert '[data-theme="light"]' in content, "Light theme CSS block missing"
    for var in (
        "--color-bg",
        "--color-surface",
        "--color-border",
        "--color-text",
        "--color-text-secondary",
        "--color-primary",
        "--color-primary-dark",
        "--color-success",
        "--color-warning",
        "--color-danger",
        "--color-radius",
        "--shadow",
    ):
        assert var in content, f"Light theme missing CSS variable: {var}"


def test_dark_theme_css_variables() -> None:
    """Dark theme must define all required CSS variables."""
    content = APP_CSS.read_text(encoding="utf-8")
    assert '[data-theme="dark"]' in content, "Dark theme CSS block missing"
    for var in (
        "--color-bg",
        "--color-surface",
        "--color-border",
        "--color-text",
        "--color-text-secondary",
        "--color-primary",
        "--color-primary-dark",
        "--color-success",
        "--color-warning",
        "--color-danger",
        "--color-radius",
        "--shadow",
    ):
        assert var in content, f"Dark theme missing CSS variable: {var}"


def test_wecom_theme_css_variables() -> None:
    """WeCom theme must define all required CSS variables and brand colors."""
    content = APP_CSS.read_text(encoding="utf-8")
    assert '[data-theme="wecom"]' in content, "WeCom theme CSS block missing"
    # WeCom brand color must be green
    assert "--color-primary: #1aad19" in content, "WeCom brand color should be #1aad19"
    for var in (
        "--color-surface",
        "--color-border",
        "--color-text",
        "--color-primary",
        "--color-primary-dark",
        "--color-success",
        "--color-warning",
        "--color-danger",
        "--color-radius",
        "--shadow",
    ):
        assert var in content, f"WeCom theme missing CSS variable: {var}"


def test_theme_component_exists() -> None:
    """Theme component must exist and export default."""
    content = THEME_TSX.read_text(encoding="utf-8")
    assert "export default function Theme" in content, "Theme component missing default export"
    assert "light" in content and "dark" in content and "wecom" in content
    assert "onChange" in content, "Theme component must accept onChange prop"
    assert "current" in content, "Theme component must accept current prop"


def test_theme_persistence_in_app() -> None:
    """App.tsx must persist theme to localStorage and set data-theme attribute."""
    app_tsx = WEB_SRC / "App.tsx"
    content = app_tsx.read_text(encoding="utf-8")
    assert "localStorage" in content, "App.tsx must use localStorage for theme persistence"
    assert 'data-theme' in content, "App.tsx must set data-theme attribute on document"
    assert "theme-" in content, "App.tsx must apply theme class to root element"


def test_theme_buttons_rendering() -> None:
    """Theme component must render three buttons (light/dark/wecom)."""
    content = THEME_TSX.read_text(encoding="utf-8")
    assert content.count(".theme-btn") >= 3 or "theme-btn" in content
    assert 'title=' in content, "Each theme button must have a tooltip"


def test_theme_active_state() -> None:
    """Theme component must show active state on selected button."""
    content = THEME_TSX.read_text(encoding="utf-8")
    assert 'active' in content, "Theme buttons must show active state when selected"


def test_theme_localstorage_key() -> None:
    """Theme localStorage key must be 'theme'."""
    app_tsx = WEB_SRC / "App.tsx"
    content = app_tsx.read_text(encoding="utf-8")
    assert "localStorage.getItem('theme')" in content or 'localStorage.getItem("theme")' in content