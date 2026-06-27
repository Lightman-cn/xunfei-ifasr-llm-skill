#!/usr/bin/env python3
"""讯飞录音文件转写大模型版 API 客户端 — 一条命令完成 转写

支持 mp3 / m4a / wav / aac / flac / ogg / amr / opus 等(基于 mutagen 读取时长)
凭证来源(优先级从高到低):
  1. --appid/--api-key/--api-secret 命令行参数
  2. 环境变量 XUNFEI_APP_ID / XUNFEI_LLM_API_KEY / XUNFEI_LLM_API_SECRET

参考实现:讯飞官方 Ifasr_llm.html 文档 + 老猎项目 Ifasr.py(参考用)
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import hmac
import json
import os
import random
import re
import string
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
import uuid
import warnings
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Union

# 抑制 urllib3 的 SSL 警告(用 stdlib urllib,理论上不触发,但保留兼容)
warnings.filterwarnings("ignore")

# 解析结果逻辑放独立模块,便于复用
from parse_result import extract_text_from_response, extract_text_with_timestamps, save_result


# ---------- 讯飞 API 端点 ---------- #

LFASR_HOST = "https://office-api-ist-dx.iflyaisol.com"
API_UPLOAD = "/v2/upload"
API_GET_RESULT = "/v2/getResult"


# ---------- 签名 / 时间工具 ---------- #

def _generate_random_str(length: int = 16) -> str:
    """生成 16 位随机字符串(讯飞要求)"""
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def _get_local_time_with_tz() -> str:
    """生成带时区偏移的本地时间(格式 yyyy-MM-dd'T'HH:mm:ss±HHmm)"""
    now = datetime.datetime.now().astimezone()
    return f"{now.strftime('%Y-%m-%dT%H:%M:%S')}{now.strftime('%z')}"


def _generate_signature(access_key_secret: str, params: Dict[str, str]) -> str:
    """生成讯飞签名(HMAC-SHA1 + Base64)

    步骤:
      1. 排除 signature 字段
      2. 按 key 自然排序
      3. 对 key 和 value 都做 URL 编码(UTF-8),空字符串不参与
      4. 拼成 key1=v1&key2=v2&... → baseString
      5. HMAC-SHA1(access_key_secret, baseString) → Base64
    """
    sign_params = {k: v for k, v in params.items() if k != "signature"}
    sorted_params = sorted(sign_params.items(), key=lambda x: x[0])
    base_parts: list[str] = []
    for k, v in sorted_params:
        if v is not None and str(v).strip() != "":
            encoded_key = urllib.parse.quote(str(k), safe="")
            encoded_value = urllib.parse.quote(str(v), safe="")
            base_parts.append(f"{encoded_key}={encoded_value}")
    base_string = "&".join(base_parts)
    hmac_obj = hmac.new(
        access_key_secret.encode("utf-8"),
        base_string.encode("utf-8"),
        digestmod="sha1",
    )
    return base64.b64encode(hmac_obj.digest()).decode("utf-8")


def _build_url_with_params(base_url: str, path: str, params: Dict[str, str]) -> str:
    """构造带 URL 编码 query 的完整 URL"""
    encoded = [
        f"{urllib.parse.quote(str(k), safe='')}={urllib.parse.quote(str(v), safe='')}"
        for k, v in params.items()
    ]
    return f"{base_url}{path}?{'&'.join(encoded)}"


# ---------- 时长读取(支持多格式) ---------- #

def _get_audio_duration_ms(audio_path: str) -> int:
    """读取音频时长(毫秒)

    优先用 mutagen(支持 mp3/m4a/aac/flac/ogg/amr/opus/wav 等)
    fallback 到 wave(仅 wav);再不行返回 0
    """
    p = Path(audio_path)
    if not p.exists():
        raise FileNotFoundError(f"音频文件不存在: {audio_path}")
    # 优先 mutagen
    try:
        import mutagen  # type: ignore
        mf = mutagen.File(str(p))
        if mf is not None and hasattr(mf.info, "length"):
            return int(round(mf.info.length * 1000))
    except ImportError:
        pass
    except Exception as e:
        print(f"[duration] mutagen 读取失败,fallback: {e}")
    # fallback: wave(只对 wav 有效)
    if p.suffix.lower() == ".wav":
        try:
            import wave
            with wave.open(str(p), "rb") as wav:
                n_frames = wav.getnframes()
                sample_rate = wav.getframerate()
                if sample_rate > 0:
                    return int(round(n_frames / sample_rate * 1000))
        except Exception as e:
            print(f"[duration] wave 读取失败: {e}")
    return 0


# ---------- 主客户端 ---------- #

class XunfeiLlmAsrClient:
    """讯飞录音文件转写大模型版客户端

    用法:
        client = XunfeiLlmAsrClient(appid, api_key, api_secret, audio_path)
        result = client.transcribe(language="autodialect", max_wait_seconds=600)
        text = result["text"]
    """

    def __init__(
        self,
        appid: str,
        api_key: str,
        api_secret: str,
        audio_path: str,
    ):
        if not all([appid, api_key, api_secret]):
            raise ValueError("appid / api_key / api_secret 必须都提供")
        self.appid = appid
        self.api_key = api_key                # 讯飞控制台 APIKey,作为 accessKeyId
        self.api_secret = api_secret          # 讯飞控制台 APISecret,作为 accessKeySecret
        self.audio_path = str(Path(audio_path).resolve())
        if not Path(self.audio_path).exists():
            raise FileNotFoundError(f"音频文件不存在: {self.audio_path}")
        self.audio_duration_ms = _get_audio_duration_ms(self.audio_path)
        self.order_id: Optional[str] = None
        self.signature_random = _generate_random_str()

    # ---- HTTP ---- #

    def _post(
        self,
        url: str,
        headers: Dict[str, str],
        body: Union[bytes, str],
        timeout: int = 60,
    ) -> Dict[str, Any]:
        """POST 请求,返回 JSON dict(失败抛 RuntimeError)"""
        if isinstance(body, str):
            body = body.encode("utf-8")
        req = urllib.request.Request(
            url, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:500]
            except Exception:
                err_body = "(无响应体)"
            raise RuntimeError(f"HTTP {e.code}: {err_body}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"网络异常: {e}") from e
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"响应非 JSON: {raw[:200]!r}") from e

    # ---- upload ---- #

    def upload(self, language: str = "autodialect") -> str:
        """上传音频,返回 orderId

        必传参数:
          appId, accessKeyId, dateTime, signatureRandom,
          fileSize, fileName, language, duration
        """
        file_size = str(os.path.getsize(self.audio_path))
        file_name = os.path.basename(self.audio_path)
        url_params: Dict[str, str] = {
            "appId": self.appid,
            "accessKeyId": self.api_key,
            "dateTime": _get_local_time_with_tz(),
            "signatureRandom": self.signature_random,
            "fileSize": file_size,
            "fileName": file_name,
            "language": language,
            "duration": str(self.audio_duration_ms),  # 毫秒整数
        }
        signature = _generate_signature(self.api_secret, url_params)
        url = _build_url_with_params(LFASR_HOST, API_UPLOAD, url_params)
        headers = {
            "Content-Type": "application/octet-stream",
            "signature": signature,
        }
        with open(self.audio_path, "rb") as f:
            audio_data = f.read()
        result = self._post(url, headers, audio_data, timeout=120)
        if result.get("code") != "000000":
            raise RuntimeError(
                f"上传失败: code={result.get('code')} "
                f"descInfo={result.get('descInfo', '未知错误')} "
                f"url={url}"
            )
        self.order_id = result["content"]["orderId"]
        return self.order_id

    # ---- getResult ---- #

    def get_result(self) -> Dict[str, Any]:
        """查询转写结果(单次,不轮询)

        Returns:
            {"status": 0|3|4|-1, "raw": content 字段}
        """
        if not self.order_id:
            raise RuntimeError("未上传,order_id 为空")
        query_params: Dict[str, str] = {
            "appId": self.appid,
            "accessKeyId": self.api_key,
            "dateTime": _get_local_time_with_tz(),
            "ts": str(int(time.time())),     # 秒级时间戳(必需)
            "orderId": self.order_id,
            "signatureRandom": self.signature_random,
        }
        signature = _generate_signature(self.api_secret, query_params)
        url = _build_url_with_params(LFASR_HOST, API_GET_RESULT, query_params)
        headers = {
            "Content-Type": "application/json",
            "signature": signature,
        }
        result = self._post(url, headers, "{}", timeout=30)
        if result.get("code") != "000000":
            raise RuntimeError(
                f"查询失败: code={result.get('code')} "
                f"descInfo={result.get('descInfo', '未知错误')}"
            )
        content = result.get("content", {})
        order_info = content.get("orderInfo", {})
        return {
            "status": order_info.get("status"),
            "raw": content,
        }

    # ---- 端到端 ---- #

    def transcribe(
        self,
        language: str = "autodialect",
        max_wait_seconds: int = 600,
        poll_interval: int = 10,
        on_progress: Optional[Callable[[int, int, int], None]] = None,
    ) -> Dict[str, Any]:
        """上传 + 轮询 + 返回完整 API 响应

        Args:
            language: autodialect(默认,自动判别方言) / autominor(中英 + 小语种)
            max_wait_seconds: 最大等待秒数,默认 600(10 分钟)
            poll_interval: 轮询间隔秒数,默认 10
            on_progress: 进度回调 (status, elapsed_seconds, poll_count)

        Returns:
            {
              "text": 完整文本,
              "sentences": 带时间戳的句子列表,
              "duration_ms": 原始时长,
              "order_id": 订单 ID,
              "raw": 完整 API content
            }
        """
        print(f"[1/2] 上传 {os.path.basename(self.audio_path)}({os.path.getsize(self.audio_path)/1024/1024:.2f} MB, {self.audio_duration_ms} ms)...")
        order_id = self.upload(language=language)
        print(f"      上传成功 orderId={order_id}")
        print(f"[2/2] 轮询转写结果(每 {poll_interval}s 一次,最多 {max_wait_seconds}s)...")
        elapsed = 0
        poll_count = 0
        while elapsed < max_wait_seconds:
            poll_count += 1
            try:
                r = self.get_result()
            except RuntimeError as e:
                print(f"      查询异常: {e}")
                time.sleep(poll_interval)
                elapsed += poll_interval
                continue
            status = r["status"]
            if on_progress:
                on_progress(status, elapsed, poll_count)
            if status == 4:
                text = extract_text_from_response({"content": r["raw"]})
                sentences = extract_text_with_timestamps({"content": r["raw"]})
                duration = r["raw"].get("orderInfo", {}).get("originalDuration")
                print(f"      完成! 共 {poll_count} 次轮询 / {elapsed}s / {len(text)} 字")
                return {
                    "text": text,
                    "sentences": sentences,
                    "duration_ms": duration,
                    "order_id": order_id,
                    "raw": r["raw"],
                }
            if status == -1:
                raise RuntimeError(f"转写失败 status=-1: {r['raw']}")
            time.sleep(poll_interval)
            elapsed += poll_interval
        raise TimeoutError(f"轮询超时 {max_wait_seconds} 秒,orderId={order_id}")


# ---------- CLI ---------- #

def _resolve_credentials(args: argparse.Namespace) -> tuple[str, str, str]:
    """从命令行 / 环境变量读三件套"""
    appid = args.appid or os.environ.get("XUNFEI_APP_ID", "")
    api_key = args.api_key or os.environ.get("XUNFEI_LLM_API_KEY", "")
    api_secret = args.api_secret or os.environ.get("XUNFEI_LLM_API_SECRET", "")
    missing = []
    if not appid:
        missing.append("XUNFEI_APP_ID")
    if not api_key:
        missing.append("XUNFEI_LLM_API_KEY")
    if not api_secret:
        missing.append("XUNFEI_LLM_API_SECRET")
    if missing:
        raise SystemExit(
            f"缺少凭证: {', '.join(missing)}\n"
            f"请通过以下任一方式提供:\n"
            f"  1. 命令行参数: --appid / --api-key / --api-secret\n"
            f"  2. 环境变量: export XUNFEI_APP_ID=... 等\n"
            f"凭证来源:https://console.xfyun.cn/ → 我的应用"
        )
    return appid, api_key, api_secret


def _print_progress(status: int, elapsed: int, count: int) -> None:
    text = {0: "已创建", 3: "处理中", 4: "完成", -1: "失败"}.get(status, f"未知({status})")
    print(f"      [{count}次 / {elapsed}s] {text}", flush=True)


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="讯飞录音文件转写大模型版 CLI(支持 mp3/m4a/wav/aac/flac/ogg 等)"
    )
    parser.add_argument("audio", help="音频文件路径")
    parser.add_argument("--appid", help="讯飞 APPID(默认从 XUNFEI_APP_ID 读)")
    parser.add_argument("--api-key", help="讯飞 APIKey(默认从 XUNFEI_LLM_API_KEY 读)")
    parser.add_argument("--api-secret", help="讯飞 APISecret(默认从 XUNFEI_LLM_API_SECRET 读)")
    parser.add_argument("--language", default="autodialect",
                        choices=["autodialect", "autominor"],
                        help="语种:autodialect(自动判方言)/autominor(中英+小语种)")
    parser.add_argument("--max-wait", type=int, default=600,
                        help="最大等待秒数(默认 600 = 10 分钟)")
    parser.add_argument("--poll-interval", type=int, default=10,
                        help="轮询间隔秒数(默认 10)")
    parser.add_argument("--output", "-o", help="结果保存路径(JSON)")
    parser.add_argument("--text-only", action="store_true",
                        help="只输出纯文本到 stdout")
    parser.add_argument("--with-timestamps", action="store_true",
                        help="输出带时间戳的句子列表")
    args = parser.parse_args()

    appid, api_key, api_secret = _resolve_credentials(args)
    client = XunfeiLlmAsrClient(appid, api_key, api_secret, args.audio)
    result = client.transcribe(
        language=args.language,
        max_wait_seconds=args.max_wait,
        poll_interval=args.poll_interval,
        on_progress=_print_progress,
    )

    if args.output:
        save_result(
            {"content": result["raw"]},
            args.output,
            include_lattice=True,
        )
        print(f"[保存] 完整结果 → {args.output}")

    if args.text_only:
        print(result["text"])
    elif args.with_timestamps:
        print("\n=== 转写结果(带时间戳) ===")
        for s in result["sentences"]:
            print(f"[{s['start_ts']} -> {s['end_ts']}] {s['text']}")
        print(f"\n总字数:{len(result['text'])} / 句子数:{len(result['sentences'])}")
    else:
        # 默认输出摘要 + 前 500 字预览
        print("\n" + "=" * 60)
        print("=== 转写完成 ===")
        print(f"音频时长:{(result['duration_ms'] or 0)/1000:.1f}s")
        print(f"总字数:{len(result['text'])}")
        print(f"句子数:{len(result['sentences'])}")
        print(f"Order ID:{result['order_id']}")
        print("=" * 60)
        print("\n--- 文本预览(前 500 字) ---")
        print(result["text"][:500])
        if len(result["text"]) > 500:
            print(f"\n... 省略 {len(result['text'])-500} 字(用 --text-only 看完整)")
        print("\n--- 前 3 句带时间戳 ---")
        for s in result["sentences"][:3]:
            print(f"[{s['start_ts']}] {s['text']}")


if __name__ == "__main__":
    _main()