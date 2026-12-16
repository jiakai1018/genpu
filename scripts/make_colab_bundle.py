"""make_colab_bundle.py — 把 Colab 展示需要的程式與資產打包成 genpu_bundle.zip

只包含 genpu 套件（辨識流程、譜面、曲庫網頁）和譜面頁需要的檔案，
不含 tools/ 的評分工具、tests。

用法：python scripts/make_colab_bundle.py [--out genpu_bundle.zip]
"""
import argparse
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PACKAGE_DIR = "genpu"
ASSETS = [
    "genpu/sheet/sheet_template.html",
    "genpu/sheet/sheet_tokens.css",
    "vendor/soundtouch.js",
    "vendor/SOUNDTOUCH_LICENSE.txt",
]


def python_modules():
    """genpu 套件裡所有 .py（含 __init__.py），不含快取；評分工具在 tools/，不打包。"""
    found = []
    for folder, dirs, names in os.walk(os.path.join(ROOT, PACKAGE_DIR)):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith(".py"):
                found.append(os.path.relpath(os.path.join(folder, name), ROOT).replace(os.sep, "/"))
    return found


FILES = python_modules() + ASSETS


def build(out):
    missing = [name for name in FILES if not os.path.exists(os.path.join(ROOT, name))]
    if missing:
        raise FileNotFoundError("找不到要打包的檔案：" + "、".join(missing))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in FILES:
            bundle.write(os.path.join(ROOT, name), name)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="genpu_bundle.zip")
    args = parser.parse_args(argv)
    print(build(args.out))
    print("包含：", *FILES, sep="\n  ")


if __name__ == "__main__":
    main()
