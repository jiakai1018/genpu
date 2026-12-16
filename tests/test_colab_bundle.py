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
    """回傳這個檔案匯入的專案內模組（相對 repo 根目錄的 .py 路徑）。"""
    found = set()
    for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 and node.module.split(".")[0] == "genpu":
            base = node.module.replace(".", "/")
            if os.path.exists(os.path.join(ROOT, base + ".py")):
                found.add(base + ".py")
            for alias in node.names:
                if os.path.exists(os.path.join(ROOT, base, alias.name + ".py")):
                    found.add(f"{base}/{alias.name}.py")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                rel = alias.name.replace(".", "/") + ".py"
                if alias.name.split(".")[0] == "genpu" and os.path.exists(os.path.join(ROOT, rel)):
                    found.add(rel)
    return found


def test_bundle_covers_import_closure():
    seen, todo = set(), ["genpu/core/pipeline.py", "genpu/app/colab_app.py"]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        todo += local_imports(os.path.join(ROOT, name))
    missing = seen - set(make_colab_bundle.FILES)
    assert not missing


def test_bundle_excludes_unwanted():
    for name in make_colab_bundle.FILES:
        top = name.split("/")[0]
        assert top not in {"tests", "site", "app.py", "answers", "results", "test_audio", "tools"}


def test_bundle_imports_in_isolation(tmp_path):
    out = make_colab_bundle.build(str(tmp_path / "genpu_bundle.zip"))
    target = tmp_path / "unzipped"
    with zipfile.ZipFile(out) as bundle:
        assert sorted(bundle.namelist()) == sorted(make_colab_bundle.FILES)
        bundle.extractall(target)
    code = ("import sys; sys.path.insert(0, sys.argv[1]);"
            "from genpu.core import pipeline; from genpu.sheet import sheet_builder, sheet_pdf; from genpu.app import colab_app; import os;"
            "assert os.path.abspath(pipeline.__file__).startswith(sys.argv[1]);"
            "assert os.path.exists(sheet_builder.SOUNDTOUCH) and os.path.exists(sheet_builder.TEMPLATE) and os.path.exists(sheet_builder.TOKENS)")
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


def test_notebook_預設從GitHub取得程式且保留zip備案():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    sources = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    lines = [line for src in sources for line in src.splitlines()]
    assert any(line.startswith('MODE = "git"') for line in lines)
    assert any(line.startswith('REPO_URL = "https://github.com/jiakai1018/genpu.git"') for line in lines)
    assert any("bundle.extractall" in line for line in lines)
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
    setup = next("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code" and "zip_name = " in "".join(c["source"]))
    assert 'zip_name = "/content/genpu_bundle.zip"' in setup
    assert setup.index("os.path.exists(zip_name)") < setup.index("files.upload()")


def test_bundle_含曲庫網頁模組():
    assert "genpu/app/colab_app.py" in make_colab_bundle.FILES


def test_notebook_網頁啟動格在上傳與辨識之前():
    with open(NOTEBOOK, encoding="utf-8") as f:
        nb = json.load(f)
    codes = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    launch = next(i for i, s in enumerate(codes) if "colab_app.launch" in s)
    upload = next(i for i, s in enumerate(codes) if "add_song" in s)
    process = next(i for i, s in enumerate(codes) if "process_song" in s)
    assert launch < upload < process
