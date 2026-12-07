"""Scan frontend/ for broken frontend rules (see CLAUDE.md). Each failure names the file and line.

These are simple text checks, not a full parser. Code review still matters; they catch the
common slips early.
"""
import re
import sys
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
ALLOWED_EXTERNAL = ("https://cdn.auth0.com/",)

HEX = r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?:[0-9a-fA-F]{2})?\b"
COLOR_LITERAL = re.compile(rf"{HEX}|\brgba?\(|\bhsla?\(")


def _lines(pattern: str):
    for path in sorted(FRONTEND.rglob(pattern)):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            yield f"{path.relative_to(FRONTEND)}:{n}", line


def _fail_on(hits: list[str], rule: str):
    assert not hits, f"{rule}:\n  " + "\n  ".join(hits)


def test_no_style_blocks_or_style_attributes():
    hits = [where for where, line in _lines("*.html")
            if re.search(r"<style\b|\sstyle\s*=", line, re.I)]
    _fail_on(hits, "Move styles to a .css file")


def test_no_inline_scripts_or_event_handler_attributes():
    hits = []
    for where, line in _lines("*.html"):
        if re.search(r"<script\b(?![^>]*\bsrc=)", line, re.I):
            hits.append(f"{where} inline <script>")
        if re.search(r"\son[a-z]+\s*=", line, re.I):
            hits.append(f"{where} on...= handler (use addEventListener in a .js file)")
    _fail_on(hits, "Scripts belong in .js files")


def test_only_allowed_external_scripts_and_styles():
    hits = []
    for where, line in _lines("*.html"):
        for url in re.findall(r"""(?:src|href)\s*=\s*["']((?:https?:)?//[^"']+)""", line, re.I):
            if not url.startswith(ALLOWED_EXTERNAL):
                hits.append(f"{where} {url}")
    _fail_on(hits, f"Only {ALLOWED_EXTERNAL} may be loaded from outside")


def test_local_css_and_js_have_cache_busting_version():
    hits = []
    for where, line in _lines("*.html"):
        for url in re.findall(r"""(?:src|href)\s*=\s*["']([^"':]+\.(?:css|js)[^"']*)""", line, re.I):
            if not re.search(r"\?v=\d+$", url):
                hits.append(f"{where} {url}")
    _fail_on(hits, "Add ?v=N to local .css/.js links")


def test_colors_only_as_css_variables():
    hits = []
    for where, line in _lines("*.css"):
        if COLOR_LITERAL.search(line) and not re.match(r"\s*--[\w-]+\s*:", line):
            hits.append(where)
    for pattern in ("*.html", "*.js"):
        for where, line in _lines(pattern):
            if re.search(rf"""["']\s*(?:{HEX}|rgba?\(|hsla?\()""", line):
                hits.append(where)
    _fail_on(hits, "Use var(--name) colors defined in app.css :root")


def test_js_does_not_set_visual_styles_directly():
    hits = [where for where, line in _lines("*.js")
            if re.search(r"\.style\.(?:color|background\w*|font\w*|border\w*|margin\w*|padding\w*)\b", line)
            or re.search(r"\.style\.cssText|setAttribute\(\s*['\"]style", line)]
    _fail_on(hits, "Toggle a CSS class instead of setting .style")


def test_data_in_html_strings_is_escaped():
    hits = []
    for where, line in _lines("*.js"):
        if re.search(r"\.innerHTML\s*\+?=|\.outerHTML\s*=|insertAdjacentHTML\(|document\.write\(", line):
            for expr in re.findall(r"\$\{([^}]*)\}", line):
                if not expr.strip().startswith("esc("):
                    hits.append(f"{where} ${{{expr}}}")
        if re.search(r"\beval\(|new Function\(", line):
            hits.append(f"{where} eval/new Function")
    _fail_on(hits, "Wrap data in esc(...) or use textContent")


def test_rules_catch_bad_examples(tmp_path, monkeypatch):
    """The checks above must actually catch violations."""
    (tmp_path / "bad.html").write_text(
        '<div style="color:red" onclick="x()"><style>p{}</style>\n'
        '<script>alert(1)</script><script src="https://evil.example/x.js"></script>\n'
        '<link rel="stylesheet" href="bad.css">\n', encoding="utf-8")
    (tmp_path / "bad.css").write_text("p { color: #ff0000; }\n", encoding="utf-8")
    (tmp_path / "bad.js").write_text(
        'el.innerHTML = `<b>${name}</b>`;\nel.style.color = "#fff";\n', encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "FRONTEND", tmp_path)

    checks = [test_no_style_blocks_or_style_attributes,
              test_no_inline_scripts_or_event_handler_attributes,
              test_only_allowed_external_scripts_and_styles,
              test_local_css_and_js_have_cache_busting_version,
              test_colors_only_as_css_variables,
              test_js_does_not_set_visual_styles_directly,
              test_data_in_html_strings_is_escaped]
    for check in checks:
        try:
            check()
        except AssertionError:
            continue
        raise AssertionError(f"{check.__name__} did not catch the bad example")
