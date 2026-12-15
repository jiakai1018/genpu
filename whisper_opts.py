"""whisper_opts.py — Whisper / stable-ts 的共用設定：一律 fp32，顯示卡記憶體不足時退回小模型。

本模組載入時不 import torch。判斷記憶體不足時，只從 sys.modules 取已載入的 torch
（沒載入過 torch 就不可能發生 CUDA 記憶體不足）。測試時可以用
monkeypatch.setitem(sys.modules, "torch", 假的物件) 注入假的 torch.cuda.OutOfMemoryError。
"""
import gc
import sys
from typing import Callable, TypeVar

T = TypeVar("T")

FALLBACK_SIZE = {"medium": "small"}


def transcribe_kwargs():
    """轉錄與對齊時帶入的參數。fp16 一律關閉（fp32 比較穩，沒有半精度的數值問題）。"""
    return {"fp16": False}


def _oom_type():
    torch = sys.modules.get("torch")
    cuda = getattr(torch, "cuda", None)
    return getattr(cuda, "OutOfMemoryError", None)


def _empty_cuda_cache():
    cuda = getattr(sys.modules.get("torch"), "cuda", None)
    empty = getattr(cuda, "empty_cache", None)
    if empty is not None:
        empty()


def with_size_fallback(fn: Callable[[str], T], size: str, on_fallback: Callable[[str], None] = None) -> T:
    """呼叫 fn(size)；size 是 medium 且顯示卡記憶體不足時，清空 CUDA 快取後改用 small 重跑。
    其他錯誤原樣拋出。
    on_fallback(失敗的 size) 會先被呼叫，讓呼叫端丟掉快取的模型；之後 gc.collect() 再清 CUDA 快取，
    這樣失敗那個模型的權重才真的放得掉。"""
    try:
        return fn(size)
    except Exception as error:
        oom = _oom_type()
        smaller = FALLBACK_SIZE.get(size)
        if oom is None or not isinstance(error, oom) or smaller is None:
            raise
    if on_fallback is not None:
        on_fallback(size)
    gc.collect()
    _empty_cuda_cache()
    print(f"[Whisper] {size} 顯示卡記憶體不足，改用 {smaller}")
    return fn(smaller)
