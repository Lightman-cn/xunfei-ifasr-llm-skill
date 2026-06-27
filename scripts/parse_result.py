#!/usr/bin/env python3
"""把讯飞 Ifasr_llm 返回的完整响应解析成纯文本 / 时间戳文本 / 详细 JSON

设计原则:
- 严格按讯飞官方文档结构解析(orderResult.lattice[].json_1best.st.rt[].ws[].cw[].w)
- 对 json_1best 是字符串的情况先 json.loads(参考项目做法)
- 提供三种输出模式:纯文本 / 带时间戳 / 完整结构
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union


# ---------- 核心解析 ---------- #

def _ms_to_timestamp(ms: int) -> str:
    """毫秒 → HH:MM:SS.mmm 格式"""
    seconds, ms_part = divmod(int(ms), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms_part:03d}"


def _get_st_words(st: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    """从单个 st 节点提取 [(词, 起始帧, 结束帧), ...]"""
    result: List[Tuple[str, int, int]] = []
    rt_list = st.get("rt", [])
    if isinstance(rt_list, dict):
        rt_list = [rt_list]
    for rt in rt_list:
        ws_list = rt.get("ws", [])
        for ws in ws_list:
            wb = int(ws.get("wb", 0) or 0)   # 起始帧(1 帧 = 10ms)
            we = int(ws.get("we", 0) or 0)   # 结束帧
            for cw in ws.get("cw", []):
                w = cw.get("w", "")
                if w:
                    result.append((w, wb, we))
    return result


def parse_lattice(lattice_item: Dict[str, Any]) -> List[Tuple[str, int, int]]:
    """从单个 lattice 节点提取所有 [(词, 起始帧, 结束帧), ...]"""
    j1b_field = lattice_item.get("json_1best", {})
    if isinstance(j1b_field, str):
        try:
            j1b = json.loads(j1b_field)
        except json.JSONDecodeError:
            # 参考项目做法:清理转义字符
            cleaned = re.sub(r"\\\\", r"\\", j1b_field)
            try:
                j1b = json.loads(cleaned)
            except json.JSONDecodeError:
                return []
    else:
        j1b = j1b_field
    return _get_st_words(j1b.get("st", {}))


def extract_text_from_response(api_response: Dict[str, Any]) -> str:
    """从完整 API 响应里提取纯文本(所有 lattice 拼接)

    Args:
        api_response: /getResult 返回的完整 dict(含 content.orderResult)

    Returns:
        拼接后的文本
    """
    try:
        content = api_response.get("content", {})
        order_result_field = content.get("orderResult", "{}")
        if isinstance(order_result_field, str):
            cleaned = re.sub(r"\\\\", r"\\", order_result_field)
            try:
                order_result = json.loads(cleaned)
            except json.JSONDecodeError:
                return ""
        else:
            order_result = order_result_field
        if not order_result:
            return ""
        all_words: List[str] = []
        for lattice_item in order_result.get("lattice", []):
            for w, _, _ in parse_lattice(lattice_item):
                all_words.append(w)
        return "".join(all_words)
    except Exception as e:
        print(f"[extract_text_from_response] 解析失败: {e}")
        return ""


def extract_text_with_timestamps(api_response: Dict[str, Any]) -> List[Dict[str, Any]]:
    """从完整 API 响应提取带时间戳的句子列表

    Returns:
        [{"start_ms": 880, "end_ms": 1680, "text": "你好世界", "words": [...]}, ...]
    """
    content = api_response.get("content", {})
    order_result_field = content.get("orderResult", "{}")
    if isinstance(order_result_field, str):
        try:
            order_result = json.loads(re.sub(r"\\\\", r"\\", order_result_field))
        except json.JSONDecodeError:
            return []
    else:
        order_result = order_result_field or {}
    if not order_result:
        return []
    sentences: List[Dict[str, Any]] = []
    for lattice_item in order_result.get("lattice", []):
        j1b_field = lattice_item.get("json_1best", {})
        j1b = json.loads(j1b_field) if isinstance(j1b_field, str) else j1b_field
        st = j1b.get("st", {})
        # 句子级时间范围
        bg_ms = int(st.get("bg", 0) or 0) * 10  # bg 是帧,1 帧 = 10ms
        ed_ms = int(st.get("ed", 0) or 0) * 10
        role = st.get("rl", "")
        words = _get_st_words(st)
        if words:
            sentences.append({
                "start_ms": bg_ms,
                "end_ms": ed_ms,
                "start_ts": _ms_to_timestamp(bg_ms),
                "end_ts": _ms_to_timestamp(ed_ms),
                "role": role,
                "text": "".join(w for w, _, _ in words),
                "words": [
                    {"w": w, "start_ms": wb * 10, "end_ms": we * 10}
                    for w, wb, we in words
                ],
            })
    return sentences


def save_result(
    api_response: Dict[str, Any],
    output_path: Union[str, Path],
    include_lattice: bool = True,
) -> None:
    """把完整响应落盘到 JSON 文件(便于后续分析)"""
    sentences = extract_text_with_timestamps(api_response)
    content = api_response.get("content", {})
    order_info = content.get("orderInfo", {})
    payload = {
        "text": extract_text_from_response(api_response),
        "duration_ms": order_info.get("originalDuration"),
        "order_id": order_info.get("orderId"),
        "status": order_info.get("status"),
        "sentences": sentences,
    }
    if include_lattice:
        # 保留原始 lattice 字符串,用户可自行深挖
        payload["raw_order_result"] = content.get("orderResult", "")
    Path(output_path).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ---------- CLI ---------- #

def _main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="解析讯飞 Ifasr_llm 返回的 JSON")
    parser.add_argument("input", help="输入 JSON 文件路径(/getResult 返回的完整响应)")
    parser.add_argument("--mode", choices=["text", "timestamped", "json"],
                        default="text", help="输出模式")
    parser.add_argument("--output", "-o", help="输出文件路径(默认 stdout)")
    args = parser.parse_args()
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if args.mode == "text":
        out = extract_text_from_response(data)
    elif args.mode == "timestamped":
        sentences = extract_text_with_timestamps(data)
        out = "\n".join(
            f"[{s['start_ts']} -> {s['end_ts']}] {s['text']}"
            for s in sentences
        )
    else:  # json
        out = json.dumps({
            "text": extract_text_from_response(data),
            "sentences": extract_text_with_timestamps(data),
        }, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"已写入: {args.output}")
    else:
        print(out)


if __name__ == "__main__":
    _main()