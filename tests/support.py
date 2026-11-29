# -*- coding: utf-8 -*-
"""并发小工具：把 N 个请求同时打出去"""

from concurrent.futures import ThreadPoolExecutor


def parallel(fn, items, workers: int = 20):
    """对 items 并发执行 fn，返回结果列表（顺序与 items 一致）"""
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, items))
