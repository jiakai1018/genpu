"""make_colab_bundle.py — 把 Colab 展示需要的程式與資產打包成 genpu_bundle.zip

只包含辨識流程（pipeline.process_song 與其匯入的模組）和譜面頁需要的檔案，
不含測試工具、tests、site/、Gradio 介面（app.py）。

用法：python scripts/make_colab_bundle.py [--out genpu_bundle.zip]
"""
import argparse
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PYTHON_MODULES = [
    "pipeline.py", "library.py", "lyrics_processor.py", "lyrics_fetcher.py", "lrc_anchor.py",
    "chord_recognition.py", "chord_tools.py", "chord_postprocess.py",
    "sheet_builder.py", "sheet_pdf.py", "whisper_opts.py",
]
ASSETS = [
    "sheet_template.html",
    "sheet_tokens.css",
    "vendor/soundtouch.js",
    "vendor/SOUNDTOUCH_LICENSE.txt",
]
FILES = PYTHON_MODULES + ASSETS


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
