"""pytest 設定：把 repo 根目錄加進 sys.path，讓測試可以直接 import 專案模組。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
