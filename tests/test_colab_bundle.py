"""Colab 打包與筆記本的測試：匯入閉包、獨立匯入、筆記本格式與程式格可編譯。"""
import ast
import json
import os
import subprocess
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import make_colab_bundle  # noqa: E402


def local_imports(path):
    names = set()
    for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return {n for n in names if os.path.exists(os.path.join(ROOT, n + ".py"))}


def test_bundle_covers_import_closure():
    seen, todo = set(), ["pipeline"]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        todo += local_imports(os.path.join(ROOT, name + ".py"))
    missing = {n + ".py" for n in seen} - set(make_colab_bundle.FILES)
    assert not missing


def test_bundle_excludes_unwanted():
    for name in make_colab_bundle.FILES:
        top = name.split("/")[0]
        assert top not in {"tests", "site", "app.py", "answers", "results", "test_audio",
                           "evaluate_chords.py", "run_chord_tests.py", "fit_reference.py", "make_test_set.py"}


def test_bundle_imports_in_isolation(tmp_path):
    out = make_colab_bundle.build(str(tmp_path / "genpu_bundle.zip"))
    target = tmp_path / "unzipped"
    with zipfile.ZipFile(out) as bundle:
        assert sorted(bundle.namelist()) == sorted(make_colab_bundle.FILES)
        bundle.extractall(target)
    code = ("import sys; sys.path.insert(0, sys.argv[1]);"
            "import pipeline, sheet_builder, sheet_pdf, os;"
            "assert os.path.dirname(os.path.abspath(pipeline.__file__)) == sys.argv[1];"
            "assert os.path.exists(sheet_builder.SOUNDTOUCH) and os.path.exists(sheet_builder.TEMPLATE)")
    done = subprocess.run([sys.executable, "-I", "-c", code, str(target)], cwd=str(tmp_path),
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


NOTEBOOK = os.path.join(ROOT, "colab", "genpu_colab.ipynb")


def test_notebook_valid_and_cells_compile():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    assert nb["nbformat"] == 4 and nb["cells"]
    codes = 0
    for index, cell in enumerate(nb["cells"]):
        assert cell["cell_type"] in ("markdown", "code")
        assert isinstance(cell["source"], list)
        if cell["cell_type"] == "code":
            codes += 1
            lines = ["" if l.lstrip().startswith(("!", "%")) else l for l in "".join(cell["source"]).splitlines()]
            compile("\n".join(lines), f"cell{index}", "exec")
            assert cell["outputs"] == [] and cell["execution_count"] is None
    assert codes >= 5


def test_notebook_has_no_secrets():
    text = open(NOTEBOOK, encoding="utf-8").read().lower()
    for word in ("service_role", "supabase", "api_key", "secret"):
        assert word not in text


def test_notebook_defaults_to_zip_and_keeps_gradio_optional():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    sources = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    assert any(line.startswith('MODE = "zip"') for src in sources for line in src.splitlines())
    install = next(src for src in sources if "lv-chordia" in src)
    assert "gradio" not in install
    assert any("pip -q install gradio" in src for src in sources)


def test_notebook_has_no_youtube_download():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    code = "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code").lower()
    for word in ("yt-dlp", "yt_dlp", "youtube", "source ="):
        assert word not in code


def test_notebook_reuses_uploaded_zip():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    setup = next("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code" and 'MODE = "zip"' in "".join(c["source"]))
    assert 'zip_name = "/content/genpu_bundle.zip"' in setup
    assert setup.index("os.path.exists(zip_name)") < setup.index("files.upload()")


def test_bundle_含曲庫網頁模組():
    assert "colab_app.py" in make_colab_bundle.FILES


def test_notebook_網頁啟動格在上傳與辨識之前():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    codes = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    launch = next(i for i, s in enumerate(codes) if "colab_app.launch" in s)
    upload = next(i for i, s in enumerate(codes) if "add_song" in s)
    process = next(i for i, s in enumerate(codes) if "process_song" in s)
    assert launch < upload < process
