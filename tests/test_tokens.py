"""sheet_tokens.css 的測試：模板內嵌後變數不變，且前端程式碼不寫死色碼。"""
import glob
import os
import re

import sheet_builder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ORIGINAL_DECLARATIONS = [
    "--bg: #ffffff; --ink: #111827; --muted: #6b7280; --faint: #9ca3af; --line: #e5e7eb; --soft: #f9fafb;",
    "--accent: #2563eb; --accent-soft: #eff6ff; --accent-ink: #1d4ed8; --accent-line: #bfdbfe;",
    "--sec: #db2777; --bor: #7c3aed; --minv: #059669; --out: #d97706;",
    "--glass: rgba(255,255,255,.92); --rule: #cbd5e1; --time: #c0c4cc; --switch-off: #d1d5db; --hover: #cbd5e1;",
    "--bg: #0f1115; --ink: #e5e7eb; --muted: #9ca3af; --faint: #6b7280; --line: #262a33; --soft: #171a21;",
    "--accent: #60a5fa; --accent-soft: #16213a; --accent-ink: #93c5fd; --accent-line: #1e3a8a;",
    "--sec: #f472b6; --bor: #a78bfa; --minv: #34d399; --out: #fbbf24;",
    "--glass: rgba(15,17,21,.9); --rule: #3f4552; --time: #4b5260; --switch-off: #3f4552; --hover: #3f4552;",
]


def test_write_page_inlines_tokens(tmp_path):
    data = {"title": "T", "artist": "A", "lines": []}
    out = tmp_path / "p.html"
    sheet_builder.write_page(data, "", str(out))
    html = out.read_text(encoding="utf-8")
    assert "/*__TOKENS__*/" not in html
    assert ":root[data-theme=dark]" in html
    assert "@media (prefers-color-scheme: dark)" in html
    for decl in ORIGINAL_DECLARATIONS:
        assert decl in html


def test_tokens_is_source_file():
    assert sheet_builder.TOKENS in sheet_builder.source_files("S001", "data")


def test_no_hex_colors_in_web_src():
    pattern = re.compile(r"#[0-9a-fA-F]{3,8}\b")
    files = [f for ext in ("ts", "tsx", "css")
             for f in glob.glob(os.path.join(ROOT, "web", "src", "**", f"*.{ext}"), recursive=True)]
    bad = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if pattern.search(line):
                    bad.append(f"{f}:{n}")
    assert not bad, bad
