"""
Windows 多模拟器 NPC 对话中控程序
"""

from __future__ import annotations

import io
import json
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import requests

RUNTIME_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
BUNDLED_PYTHON_DIR = RUNTIME_DIR / "python"
if BUNDLED_PYTHON_DIR.exists():
    os.environ.setdefault("TCL_LIBRARY", str(BUNDLED_PYTHON_DIR / "tcl" / "tcl8.6"))
    os.environ.setdefault("TK_LIBRARY", str(BUNDLED_PYTHON_DIR / "tcl" / "tk8.6"))

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from PIL import Image
except Exception:  # pragma: no cover - 启动时会在 GUI 中提示
    Image = None


# =============================================================================
# 小白配置区：常用参数都放在这里。GUI 修改后会自动保存到 config.json。
# =============================================================================

DEFAULT_CONFIG: dict[str, Any] = {
    # ADB 路径：如果 adb 已加入 PATH，保持 "adb" 即可；否则填完整路径。
    "adb_path": "adb",

    # DeepSeek 配置：请填入自己的 API Key。
    "deepseek_api_key": "请在这里填写 DeepSeek API Key",
    "deepseek_api_url": "https://api.deepseek.com/chat/completions",
    "deepseek_model": "deepseek-chat",
    "api_timeout_seconds": 15,
    "api_retry_times": 2,

    # OCR 截图区域：left/top/right/bottom，按模拟器屏幕像素填写。
    "ocr_crop_box": [0, 180, 720, 1080],
    "ocr_interval_seconds": 4,

    # OCR 后端：auto 会优先用 PaddleOCR，失败后自动尝试 rapidocr。
    # 多电脑绿色分发时，rapidocr-onnxruntime 通常比 PaddlePaddle 更容易打包。
    "ocr_backend": "auto",

    # PaddleOCR 配置：网络差时建议提前下载模型并填写本地目录。
    "paddleocr_offline_mode": False,
    "paddleocr_det_model_dir": "",
    "paddleocr_rec_model_dir": "",
    "paddleocr_cls_model_dir": "",

    # ADB 点击坐标：可在 GUI 中按设备单独覆盖。
    "default_input_x": 180,
    "default_input_y": 1210,
    "default_send_x": 660,
    "default_send_y": 1210,

    # 中文输入：推荐在每个模拟器中安装并启用 ADBKeyBoard。
    "send_method": "adb_ime",
    "auto_switch_input_method": True,
    "adb_ime_service": "com.android.adbkeyboard/.AdbIME",
    "adb_ime_broadcast_action": "ADB_INPUT_TEXT",
    "adb_ime_text_extra": "msg",

    # 消息池与去重规则。
    "message_pool_size": 30,
    "duplicate_window_seconds": 5,
    "message_similarity_threshold": 0.85,
    "min_ocr_text_length": 2,

    # 发言规则。
    "max_accounts_per_message": 2,
    "silence_probability": 0.35,
    "account_min_trigger_seconds": 30,
    "reply_interval_min_seconds": 35,
    "reply_interval_max_seconds": 90,

    # AI 回复过滤规则。
    "reply_min_length": 5,
    "reply_max_length": 30,
    "reply_similarity_threshold": 0.70,
    "sensitive_words": ["广告", "外挂", "充值", "微信", "QQ", "群", "http", "www"],

    # 默认账号信息。设备首次出现时会使用这些值。
    "default_account_name_prefix": "NPC",
    "default_persona": "你是游戏中的友善 NPC，语气自然简短，回答贴近当前聊天内容。",
    "persona_pool": [
        "你是爽快直接的战士 NPC，说话短促、有行动感，常用组队、打怪、爆装相关语气。",
        "你是温和细心的药师 NPC，语气稳重，会提醒补给、回血、注意安全。",
        "你是爱开玩笑的商人 NPC，语气轻松，常围绕交易、装备、材料闲聊。",
        "你是冷静观察型的弓手 NPC，回复简短克制，像在看局势和地图动向。",
        "你是热心带队的老玩家 NPC，语气可靠，会自然接话并推动任务节奏。",
        "你是活泼的新人 NPC，语气好奇，常问玩法、活动、队伍情况。",
        "你是沉稳的行会管事 NPC，语气规整，关注行会、集合、协作和秩序。",
        "你是豪爽的矿区 NPC，语气接地气，常聊材料、打宝、地图和收益。",
    ],

    # 每台设备的持久化配置由程序自动写入。
    "devices": {},
}


APP_DIR = RUNTIME_DIR
CONFIG_PATH = APP_DIR / "config.json"
SCREENSHOT_DIR = APP_DIR / "screenshots"


def resolve_adb_path(configured_path: str) -> str:
    raw_path = str(configured_path or "").strip()
    local_candidates = [
        APP_DIR / "platform-tools" / "adb.exe",
        APP_DIR / "adb" / "adb.exe",
        APP_DIR / "adb.exe",
    ]

    if raw_path and raw_path.lower() != "adb":
        candidate = Path(raw_path)
        if candidate.exists():
            return str(candidate)

    for candidate in local_candidates:
        if candidate.exists():
            return str(candidate)

    found = shutil.which(raw_path or "adb")
    return found or (raw_path or "adb")


def deep_merge(default: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(default)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        config = dict(DEFAULT_CONFIG)
        config["adb_path"] = resolve_adb_path(str(config.get("adb_path", "adb")))
        return config
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        config = deep_merge(DEFAULT_CONFIG, data)
        config["adb_path"] = resolve_adb_path(str(config.get("adb_path", "adb")))
        return config
    except Exception:
        config = dict(DEFAULT_CONFIG)
        config["adb_path"] = resolve_adb_path(str(config.get("adb_path", "adb")))
        return config


def save_config(config: dict[str, Any]) -> None:
    try:
        with CONFIG_PATH.open("w", encoding="utf-8") as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[配置保存失败] {exc}")


def now_text() -> str:
    return time.strftime("%H:%M:%S")


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def clean_ocr_text(text: str) -> str:
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    return text.strip()


def clean_reply_text(text: str) -> str:
    text = re.sub(r"@\S+", "", text)
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    text = re.sub(r"[^\w\u4e00-\u9fff，。！？,.!?~～ ]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def summarize_persona(persona: str, max_len: int = 18) -> str:
    persona = re.sub(r"\s+", " ", persona).strip()
    if len(persona) <= max_len:
        return persona
    return persona[: max_len - 1] + "…"


@dataclass
class ChatMessage:
    text: str
    source_device: str
    created_at: float = field(default_factory=time.time)
    replied_accounts: set[str] = field(default_factory=set)


@dataclass
class DeviceState:
    device_id: str
    account_name: str
    persona: str
    input_x: int
    input_y: int
    send_x: int
    send_y: int
    enabled: bool = True
    online: bool = True
    last_speak_at: float = 0
    next_allowed_at: float = 0
    last_reply: str = ""


class NpcChatController:
    def __init__(self, config: dict[str, Any], ui_queue: queue.Queue[tuple[str, Any]]):
        self.config = config
        self.ui_queue = ui_queue
        self.devices: dict[str, DeviceState] = {}
        self.messages: deque[ChatMessage] = deque(maxlen=int(config["message_pool_size"]))
        self.running = threading.Event()
        self.worker: threading.Thread | None = None
        self.ocr_engine: Any = None
        self.ocr_backend: str = ""
        self.lock = threading.Lock()

    def log(self, message: str) -> None:
        self.ui_queue.put(("log", f"[{now_text()}] {message}"))

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        self.running.set()
        self.worker = threading.Thread(target=self.run_loop, daemon=True)
        self.worker.start()
        self.log("中控已启动。")

    def stop(self) -> None:
        self.running.clear()
        self.log("中控正在停止。")

    def run_loop(self) -> None:
        while self.running.is_set():
            try:
                self.refresh_devices()
                for device in list(self.devices.values()):
                    if not self.running.is_set():
                        break
                    if not device.online or not device.enabled:
                        continue
                    self.process_device(device)
                self.ui_queue.put(("devices", list(self.devices.values())))
                self.ui_queue.put(("messages", list(self.messages)))
            except Exception as exc:
                self.log(f"主循环异常已捕获，继续运行：{exc}")
            time.sleep(float(self.config["ocr_interval_seconds"]))

    def safe_adb_command(
        self,
        args: list[str],
        timeout: float = 8,
        binary: bool = False,
        device_id: str | None = None,
    ) -> tuple[bool, bytes | str]:
        summary = " ".join(args[:4])
        self.config["adb_path"] = resolve_adb_path(str(self.config.get("adb_path", "adb")))
        try:
            completed = subprocess.run(
                [str(self.config["adb_path"]), *args],
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            if completed.returncode != 0:
                stderr = completed.stderr.decode("utf-8", errors="ignore").strip()
                self.log(f"ADB 失败 device={device_id or '-'} cmd={summary} err={stderr}")
                return False, b"" if binary else ""
            return True, completed.stdout if binary else completed.stdout.decode("utf-8", errors="ignore")
        except FileNotFoundError:
            self.log("ADB 不存在：请把 platform-tools 放到软件目录，或在全局连接配置里选择 adb.exe。")
        except subprocess.TimeoutExpired:
            self.log(f"ADB 超时 device={device_id or '-'} cmd={summary}")
        except Exception as exc:
            self.log(f"ADB 异常 device={device_id or '-'} cmd={summary} err={exc}")
        return False, b"" if binary else ""

    def choose_persona_for_device(self, device_id: str, index: int) -> str:
        pool = [str(item).strip() for item in self.config.get("persona_pool", []) if str(item).strip()]
        if not pool:
            return str(self.config["default_persona"])

        used = {
            str(saved.get("persona", "")).strip()
            for saved in self.config.setdefault("devices", {}).values()
            if isinstance(saved, dict)
        }
        for persona in pool:
            if persona not in used:
                return persona
        return pool[(index - 1) % len(pool)]

    def refresh_devices(self) -> None:
        ok, output = self.safe_adb_command(["devices"], timeout=5)
        online_ids: set[str] = set()
        if not ok or not isinstance(output, str):
            return

        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                online_ids.add(parts[0])

        for dev in self.devices.values():
            dev.online = dev.device_id in online_ids

        for index, device_id in enumerate(sorted(online_ids), start=1):
            if device_id in self.devices:
                self.devices[device_id].online = True
                continue
            saved = self.config.setdefault("devices", {}).get(device_id, {})
            persona = saved.get("persona") or self.choose_persona_for_device(device_id, index)
            state = DeviceState(
                device_id=device_id,
                account_name=saved.get("account_name", f"{self.config['default_account_name_prefix']}{index}"),
                persona=persona,
                input_x=int(saved.get("input_x", self.config["default_input_x"])),
                input_y=int(saved.get("input_y", self.config["default_input_y"])),
                send_x=int(saved.get("send_x", self.config["default_send_x"])),
                send_y=int(saved.get("send_y", self.config["default_send_y"])),
                enabled=bool(saved.get("enabled", True)),
                online=True,
            )
            self.devices[device_id] = state
            self.config.setdefault("devices", {})[device_id] = {
                "account_name": state.account_name,
                "persona": state.persona,
                "input_x": state.input_x,
                "input_y": state.input_y,
                "send_x": state.send_x,
                "send_y": state.send_y,
                "enabled": state.enabled,
            }
            save_config(self.config)
            self.log(f"发现设备：{device_id}")

        if not online_ids:
            self.log("未发现在线 ADB 设备。")

    def process_device(self, device: DeviceState) -> None:
        image = self.capture_chat_image(device)
        if image is None:
            return
        texts = self.ocr_image(image, device.device_id)
        for text in texts:
            message = self.add_message(text, device.device_id)
            if message:
                self.log(f"OCR {device.device_id}: {message.text}")
                self.dispatch_replies(message)

    def capture_chat_image(self, device: DeviceState) -> Any | None:
        ok, data = self.safe_adb_command(
            ["-s", device.device_id, "exec-out", "screencap", "-p"],
            timeout=10,
            binary=True,
            device_id=device.device_id,
        )
        if not ok or not data or Image is None:
            if Image is None:
                self.log("Pillow 未安装，无法处理截图。")
            return None
        try:
            image = Image.open(io.BytesIO(data)).convert("RGB")
            left, top, right, bottom = [int(x) for x in self.config["ocr_crop_box"]]
            return image.crop((left, top, right, bottom))
        except Exception as exc:
            self.log(f"截图解析失败 device={device.device_id} err={exc}")
            return None

    def get_ocr_engine(self) -> Any | None:
        if self.ocr_engine is not None:
            return self.ocr_engine
        backend = str(self.config.get("ocr_backend", "auto")).lower()
        if backend in ("auto", "paddle", "paddleocr"):
            engine = self.init_paddleocr()
            if engine is not None:
                self.ocr_backend = "paddleocr"
                self.ocr_engine = engine
                return self.ocr_engine
            if backend in ("paddle", "paddleocr"):
                return None
        if backend in ("auto", "rapid", "rapidocr"):
            engine = self.init_rapidocr()
            if engine is not None:
                self.ocr_backend = "rapidocr"
                self.ocr_engine = engine
                return self.ocr_engine
        self.log("没有可用 OCR 后端，请安装 paddleocr 或 rapidocr-onnxruntime。")
        return None

    def init_paddleocr(self) -> Any | None:
        try:
            from paddleocr import PaddleOCR

            kwargs: dict[str, Any] = {"use_angle_cls": True, "lang": "ch"}
            for key, paddle_key in [
                ("paddleocr_det_model_dir", "det_model_dir"),
                ("paddleocr_rec_model_dir", "rec_model_dir"),
                ("paddleocr_cls_model_dir", "cls_model_dir"),
            ]:
                if self.config.get(key):
                    kwargs[paddle_key] = self.config[key]
            if self.config.get("paddleocr_offline_mode") and not any(
                self.config.get(k)
                for k in ("paddleocr_det_model_dir", "paddleocr_rec_model_dir", "paddleocr_cls_model_dir")
            ):
                self.log("已启用离线模式，但未配置 PaddleOCR 模型路径，初始化可能失败。")
            engine = PaddleOCR(**kwargs)
            self.log("PaddleOCR 初始化完成。")
            return engine
        except Exception as exc:
            self.log(f"PaddleOCR 初始化失败：{exc}")
            return None

    def init_rapidocr(self) -> Any | None:
        try:
            from rapidocr_onnxruntime import RapidOCR

            engine = RapidOCR()
            self.log("RapidOCR 初始化完成。")
            return engine
        except Exception as exc:
            self.log(f"RapidOCR 初始化失败：{exc}")
            return None

    def ocr_image(self, image: Any, device_id: str) -> list[str]:
        engine = self.get_ocr_engine()
        if engine is None:
            return []
        try:
            import numpy as np

            image_array = np.array(image)
            if self.ocr_backend == "rapidocr":
                result, _elapsed = engine(image_array)
            else:
                result = engine.ocr(image_array, cls=True)
            texts: list[str] = []

            def collect(obj: Any) -> None:
                if isinstance(obj, (list, tuple)):
                    if len(obj) >= 2 and isinstance(obj[1], str):
                        texts.append(obj[1])
                        return
                    if len(obj) >= 2 and isinstance(obj[0], str):
                        texts.append(obj[0])
                        return
                    for item in obj:
                        collect(item)

            collect(result)
            cleaned = [clean_ocr_text(t) for t in texts]
            min_len = int(self.config["min_ocr_text_length"])
            return [t for t in cleaned if len(t) >= min_len]
        except Exception as exc:
            self.log(f"OCR 失败 device={device_id} err={exc}")
            return []

    def add_message(self, text: str, source_device: str) -> ChatMessage | None:
        text = clean_ocr_text(text)
        if len(text) < int(self.config["min_ocr_text_length"]):
            return None
        now = time.time()
        duplicate_window = float(self.config["duplicate_window_seconds"])
        sim_threshold = float(self.config["message_similarity_threshold"])
        for old in list(self.messages):
            if now - old.created_at <= duplicate_window and old.text == text:
                return None
            if similarity(old.text, text) > sim_threshold:
                return None
        message = ChatMessage(text=text, source_device=source_device)
        self.messages.append(message)
        return message

    def dispatch_replies(self, message: ChatMessage) -> None:
        candidates = [d for d in self.devices.values() if d.enabled and d.online]
        random.shuffle(candidates)
        max_replies = int(self.config["max_accounts_per_message"])
        for device in candidates:
            if len(message.replied_accounts) >= max_replies:
                return
            if device.device_id in message.replied_accounts:
                continue
            if not self.can_device_reply(device):
                continue
            if random.random() < float(self.config["silence_probability"]):
                self.log(f"{device.account_name} 随机沉默。")
                continue
            reply = self.generate_reply(device, message)
            if not reply:
                continue
            filtered = self.filter_reply(reply, device)
            if not filtered:
                continue
            if self.send_reply(device, filtered):
                device.last_reply = filtered
                device.last_speak_at = time.time()
                interval = random.uniform(
                    float(self.config["reply_interval_min_seconds"]),
                    float(self.config["reply_interval_max_seconds"]),
                )
                device.next_allowed_at = device.last_speak_at + interval
                message.replied_accounts.add(device.device_id)
                self.log(f"发送 {device.account_name}: {filtered}")

    def can_device_reply(self, device: DeviceState) -> bool:
        now = time.time()
        min_gap = float(self.config["account_min_trigger_seconds"])
        return now - device.last_speak_at >= min_gap and now >= device.next_allowed_at

    def generate_reply(self, device: DeviceState, message: ChatMessage) -> str:
        api_key = str(self.config.get("deepseek_api_key", "")).strip()
        if not api_key or api_key.startswith("请在这里"):
            self.log("DeepSeek API Key 未配置，跳过 AI 请求。")
            return ""

        context = "\n".join(m.text for m in list(self.messages)[-10:])
        payload = {
            "model": self.config["deepseek_model"],
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是私有测试服中的游戏 NPC/机器人账号。"
                        "请明确遵守 NPC 身份，不冒充真人玩家。"
                        "回复必须自然、简短、贴合当前公屏上下文。"
                        f"账号人设：{device.persona}"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"最近公屏聊天：\n{context}\n\n"
                        f"最新消息：{message.text}\n"
                        "请生成一句 5 到 30 字的中文回复，不要包含 @、链接、emoji 或特殊符号。"
                    ),
                },
            ],
            "temperature": 0.8,
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        for attempt in range(1, int(self.config["api_retry_times"]) + 1):
            try:
                resp = requests.post(
                    self.config["deepseek_api_url"],
                    headers=headers,
                    json=payload,
                    timeout=float(self.config["api_timeout_seconds"]),
                )
                if resp.status_code >= 400:
                    self.log(f"DeepSeek 请求失败 status={resp.status_code}")
                    continue
                data = resp.json()
                return data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
            except requests.Timeout:
                self.log(f"DeepSeek 超时 attempt={attempt}")
            except Exception as exc:
                self.log(f"DeepSeek 异常 attempt={attempt} err={exc}")
        return ""

    def filter_reply(self, reply: str, device: DeviceState) -> str:
        reply = clean_reply_text(reply)
        min_len = int(self.config["reply_min_length"])
        max_len = int(self.config["reply_max_length"])
        if not (min_len <= len(reply) <= max_len):
            self.log(f"回复长度不合规，丢弃：{reply}")
            return ""
        for word in self.config.get("sensitive_words", []):
            if word and word.lower() in reply.lower():
                self.log(f"回复命中敏感词，丢弃：{reply}")
                return ""
        if similarity(reply, device.last_reply) > float(self.config["reply_similarity_threshold"]):
            self.log(f"回复与上一条过于相似，丢弃：{reply}")
            return ""
        return reply

    def send_reply(self, device: DeviceState, text: str) -> bool:
        if not self.tap_input_box(device):
            return False
        time.sleep(0.25)
        if not self.input_text(device, text):
            return False
        time.sleep(0.25)
        ok, _ = self.safe_adb_command(
            ["-s", device.device_id, "shell", "input", "tap", str(device.send_x), str(device.send_y)],
            timeout=8,
            device_id=device.device_id,
        )
        return ok

    def tap_input_box(self, device: DeviceState) -> bool:
        ok, _ = self.safe_adb_command(
            ["-s", device.device_id, "shell", "input", "tap", str(device.input_x), str(device.input_y)],
            timeout=8,
            device_id=device.device_id,
        )
        return ok

    def input_text(self, device: DeviceState, text: str) -> bool:
        if str(self.config.get("send_method", "adb_ime")).lower() == "adb_ime":
            return self.input_text_with_adb_ime(device, text)
        return self.input_text_with_android_input(device, text)

    def get_current_input_method(self, device_id: str) -> str:
        ok, output = self.safe_adb_command(
            ["-s", device_id, "shell", "settings", "get", "secure", "default_input_method"],
            timeout=5,
            device_id=device_id,
        )
        return str(output).strip() if ok else ""

    def ensure_adb_ime(self, device: DeviceState) -> bool:
        service = str(self.config.get("adb_ime_service", "")).strip()
        if not service:
            self.log("未配置 ADB 输入法服务名。")
            return False
        current = self.get_current_input_method(device.device_id)
        if current == service:
            return True
        if self.config.get("auto_switch_input_method", True):
            ok, _ = self.safe_adb_command(
                ["-s", device.device_id, "shell", "ime", "set", service],
                timeout=8,
                device_id=device.device_id,
            )
            if ok and self.get_current_input_method(device.device_id) == service:
                self.log(f"{device.account_name} 已切换中文输入法。")
                return True
        self.log(f"{device.account_name} 未启用中文输入法，请先安装/启用 ADBKeyBoard：{service}")
        return False

    def input_text_with_adb_ime(self, device: DeviceState, text: str) -> bool:
        if not self.ensure_adb_ime(device):
            return False
        action = str(self.config.get("adb_ime_broadcast_action", "ADB_INPUT_TEXT"))
        extra = str(self.config.get("adb_ime_text_extra", "msg"))
        ok, _ = self.safe_adb_command(
            ["-s", device.device_id, "shell", "am", "broadcast", "-a", action, "--es", extra, text],
            timeout=8,
            device_id=device.device_id,
        )
        if not ok:
            self.log(f"{device.account_name} 中文输入广播失败，请确认 ADBKeyBoard 已安装。")
        return ok

    def input_text_with_android_input(self, device: DeviceState, text: str) -> bool:
        if any("\u4e00" <= ch <= "\u9fff" for ch in text):
            self.log(f"{device.account_name} 当前发送方式不支持稳定中文，已取消发送：{text}")
            return False
        for args in [
            ["-s", device.device_id, "shell", "input", "text", text.replace(" ", "%s")],
        ]:
            ok, _ = self.safe_adb_command(args, timeout=8, device_id=device.device_id)
            if not ok:
                return False
        return True

    def check_input_method(self, device_id: str) -> str:
        current = self.get_current_input_method(device_id)
        service = str(self.config.get("adb_ime_service", "")).strip()
        if current == service:
            return f"当前输入法正常：{current}"
        return f"当前输入法：{current or '未知'}；建议切换到：{service}"

    def update_device_config(self, device_id: str, values: dict[str, Any]) -> None:
        if device_id not in self.devices:
            return
        dev = self.devices[device_id]
        dev.account_name = str(values["account_name"])
        dev.persona = str(values["persona"])
        dev.input_x = int(values["input_x"])
        dev.input_y = int(values["input_y"])
        dev.send_x = int(values["send_x"])
        dev.send_y = int(values["send_y"])
        dev.enabled = bool(values["enabled"])
        self.config.setdefault("devices", {})[device_id] = {
            "account_name": dev.account_name,
            "persona": dev.persona,
            "input_x": dev.input_x,
            "input_y": dev.input_y,
            "send_x": dev.send_x,
            "send_y": dev.send_y,
            "enabled": dev.enabled,
        }
        save_config(self.config)
        self.log(f"已保存设备配置：{device_id}")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("私有测试服 NPC 对话中控")
        self.geometry("1180x760")
        self.config_data = load_config()
        save_config(self.config_data)
        self.ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.controller = NpcChatController(self.config_data, self.ui_queue)
        self.selected_device_id: str | None = None
        self._build_ui()
        self.append_log(f"配置文件：{CONFIG_PATH}")
        self.append_log(f"ADB 路径：{self.config_data.get('adb_path', 'adb')}")
        self.after(200, self.drain_queue)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=8)
        top.pack(fill=tk.X)
        ttk.Button(top, text="启动", command=self.controller.start).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="停止", command=self.controller.stop).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="刷新设备", command=self.controller.refresh_devices).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="检测中文输入法", command=self.check_selected_input_method).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="切换中文输入法", command=self.switch_selected_input_method).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="打开软件文件夹", command=self.open_app_folder).pack(side=tk.LEFT, padx=4)

        main = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        left = ttk.Frame(main)
        right = ttk.Frame(main)
        main.add(left, weight=2)
        main.add(right, weight=3)

        self.device_tree = ttk.Treeview(
            left,
            columns=("online", "enabled", "account", "persona", "input", "send", "last"),
            show="headings",
            height=12,
        )
        for col, width, title in [
            ("online", 70, "在线"),
            ("enabled", 70, "启用"),
            ("account", 140, "账号"),
            ("persona", 180, "人设摘要"),
            ("input", 110, "输入坐标"),
            ("send", 110, "发送坐标"),
            ("last", 140, "最近发言"),
        ]:
            self.device_tree.heading(col, text=title)
            self.device_tree.column(col, width=width, anchor=tk.CENTER)
        self.device_tree.pack(fill=tk.BOTH, expand=True)
        self.device_tree.bind("<<TreeviewSelect>>", self.on_select_device)

        api = ttk.LabelFrame(left, text="全局连接配置", padding=8)
        api.pack(fill=tk.X, pady=8)
        self.adb_path_var = tk.StringVar(value=str(self.config_data.get("adb_path", "adb")))
        self.deepseek_key_var = tk.StringVar(value=str(self.config_data.get("deepseek_api_key", "")))
        self.deepseek_url_var = tk.StringVar(value=str(self.config_data.get("deepseek_api_url", "")))
        self.deepseek_model_var = tk.StringVar(value=str(self.config_data.get("deepseek_model", "deepseek-chat")))
        self.adb_ime_var = tk.StringVar(value=str(self.config_data.get("adb_ime_service", "com.android.adbkeyboard/.AdbIME")))
        self.ocr_crop_var = tk.StringVar(value=",".join(str(x) for x in self.config_data.get("ocr_crop_box", [0, 180, 720, 1080])))
        self.default_input_var = tk.StringVar(value=f"{self.config_data.get('default_input_x', 180)},{self.config_data.get('default_input_y', 1210)}")
        self.default_send_var = tk.StringVar(value=f"{self.config_data.get('default_send_x', 660)},{self.config_data.get('default_send_y', 1210)}")
        self.ocr_interval_var = tk.StringVar(value=str(self.config_data.get("ocr_interval_seconds", 4)))
        self.reply_interval_var = tk.StringVar(
            value=f"{self.config_data.get('reply_interval_min_seconds', 35)},{self.config_data.get('reply_interval_max_seconds', 90)}"
        )
        self.max_accounts_var = tk.StringVar(value=str(self.config_data.get("max_accounts_per_message", 2)))
        self.silence_var = tk.StringVar(value=str(self.config_data.get("silence_probability", 0.35)))
        self.default_persona_text = tk.Text(api, height=3, wrap=tk.WORD)
        self.default_persona_text.insert("1.0", str(self.config_data.get("default_persona", "")))
        self.sensitive_words_text = tk.Text(api, height=3, wrap=tk.WORD)
        self.sensitive_words_text.insert("1.0", "\n".join(str(x) for x in self.config_data.get("sensitive_words", [])))

        ttk.Label(api, text="ADB").grid(row=0, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.adb_path_var).grid(row=0, column=1, sticky="ew")
        ttk.Button(api, text="浏览", command=self.browse_adb).grid(row=0, column=2, padx=4)
        ttk.Button(api, text="测试 ADB", command=self.test_adb).grid(row=0, column=3, padx=4)
        ttk.Label(api, text="API Key").grid(row=1, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.deepseek_key_var, show="*").grid(row=1, column=1, columnspan=3, sticky="ew")
        ttk.Label(api, text="API 地址").grid(row=2, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.deepseek_url_var).grid(row=2, column=1, columnspan=3, sticky="ew")
        ttk.Label(api, text="模型").grid(row=3, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.deepseek_model_var).grid(row=3, column=1, sticky="ew")
        ttk.Button(api, text="保存全局配置", command=self.save_global_config).grid(row=3, column=2, padx=4)
        ttk.Button(api, text="测试 DeepSeek", command=self.test_deepseek).grid(row=3, column=3, padx=4)
        ttk.Label(api, text="中文输入法").grid(row=4, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.adb_ime_var).grid(row=4, column=1, columnspan=3, sticky="ew")
        ttk.Label(api, text="OCR 区域").grid(row=5, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.ocr_crop_var).grid(row=5, column=1, sticky="ew")
        ttk.Label(api, text="格式：左,上,右,下").grid(row=5, column=2, columnspan=2, sticky="w")
        ttk.Label(api, text="默认输入坐标").grid(row=6, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.default_input_var).grid(row=6, column=1, sticky="ew")
        ttk.Label(api, text="默认发送坐标").grid(row=6, column=2, sticky="w")
        ttk.Entry(api, textvariable=self.default_send_var).grid(row=6, column=3, sticky="ew")
        ttk.Label(api, text="OCR 间隔秒").grid(row=7, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.ocr_interval_var).grid(row=7, column=1, sticky="ew")
        ttk.Label(api, text="回复间隔秒").grid(row=7, column=2, sticky="w")
        ttk.Entry(api, textvariable=self.reply_interval_var).grid(row=7, column=3, sticky="ew")
        ttk.Label(api, text="最多回复账号").grid(row=8, column=0, sticky="w")
        ttk.Entry(api, textvariable=self.max_accounts_var).grid(row=8, column=1, sticky="ew")
        ttk.Label(api, text="随机沉默概率").grid(row=8, column=2, sticky="w")
        ttk.Entry(api, textvariable=self.silence_var).grid(row=8, column=3, sticky="ew")
        ttk.Label(api, text="默认人设").grid(row=9, column=0, sticky="nw")
        self.default_persona_text.grid(row=9, column=1, columnspan=3, sticky="ew")
        ttk.Label(api, text="敏感词").grid(row=10, column=0, sticky="nw")
        self.sensitive_words_text.grid(row=10, column=1, columnspan=3, sticky="ew")
        api.columnconfigure(1, weight=1)
        api.columnconfigure(3, weight=1)

        edit = ttk.LabelFrame(left, text="设备配置", padding=8)
        edit.pack(fill=tk.X, pady=8)
        self.enabled_var = tk.BooleanVar(value=True)
        self.account_var = tk.StringVar()
        self.input_x_var = tk.StringVar()
        self.input_y_var = tk.StringVar()
        self.send_x_var = tk.StringVar()
        self.send_y_var = tk.StringVar()
        self.persona_text = tk.Text(edit, height=4, wrap=tk.WORD)

        ttk.Checkbutton(edit, text="启用该设备", variable=self.enabled_var).grid(row=0, column=0, sticky="w")
        ttk.Label(edit, text="账号名").grid(row=1, column=0, sticky="w")
        ttk.Entry(edit, textvariable=self.account_var).grid(row=1, column=1, sticky="ew")
        ttk.Label(edit, text="输入 X/Y").grid(row=2, column=0, sticky="w")
        xy1 = ttk.Frame(edit)
        xy1.grid(row=2, column=1, sticky="ew")
        ttk.Entry(xy1, textvariable=self.input_x_var, width=8).pack(side=tk.LEFT)
        ttk.Entry(xy1, textvariable=self.input_y_var, width=8).pack(side=tk.LEFT, padx=4)
        ttk.Label(edit, text="发送 X/Y").grid(row=3, column=0, sticky="w")
        xy2 = ttk.Frame(edit)
        xy2.grid(row=3, column=1, sticky="ew")
        ttk.Entry(xy2, textvariable=self.send_x_var, width=8).pack(side=tk.LEFT)
        ttk.Entry(xy2, textvariable=self.send_y_var, width=8).pack(side=tk.LEFT, padx=4)
        ttk.Label(edit, text="人设").grid(row=4, column=0, sticky="nw")
        self.persona_text.grid(row=4, column=1, sticky="ew")
        ttk.Button(edit, text="保存设备配置", command=self.save_selected_device).grid(row=5, column=1, sticky="e", pady=6)
        edit.columnconfigure(1, weight=1)

        pool_frame = ttk.LabelFrame(right, text="全局消息池", padding=6)
        pool_frame.pack(fill=tk.BOTH, expand=True)
        self.message_list = tk.Listbox(pool_frame, height=8)
        self.message_list.pack(fill=tk.BOTH, expand=True)

        log_frame = ttk.LabelFrame(right, text="运行日志", padding=6)
        log_frame.pack(fill=tk.BOTH, expand=True, pady=8)
        self.log_text = tk.Text(log_frame, height=18, wrap=tk.WORD)
        self.log_text.pack(fill=tk.BOTH, expand=True)

    def drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self.append_log(str(payload))
                elif kind == "devices":
                    self.render_devices(payload)
                elif kind == "messages":
                    self.render_messages(payload)
        except queue.Empty:
            pass
        self.after(200, self.drain_queue)

    def append_log(self, message: str) -> None:
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)

    def render_devices(self, devices: list[DeviceState]) -> None:
        selected = self.selected_device_id
        self.device_tree.delete(*self.device_tree.get_children())
        for dev in devices:
            last = time.strftime("%H:%M:%S", time.localtime(dev.last_speak_at)) if dev.last_speak_at else "-"
            self.device_tree.insert(
                "",
                tk.END,
                iid=dev.device_id,
                values=(
                    "是" if dev.online else "否",
                    "是" if dev.enabled else "否",
                    dev.account_name,
                    summarize_persona(dev.persona),
                    f"{dev.input_x},{dev.input_y}",
                    f"{dev.send_x},{dev.send_y}",
                    last,
                ),
            )
        if selected and selected in self.device_tree.get_children():
            self.device_tree.selection_set(selected)

    def render_messages(self, messages: list[ChatMessage]) -> None:
        self.message_list.delete(0, tk.END)
        for msg in reversed(messages):
            self.message_list.insert(tk.END, f"{now_text()} [{msg.source_device}] {msg.text}")

    def open_app_folder(self) -> None:
        try:
            os.startfile(APP_DIR)
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))

    def browse_adb(self) -> None:
        path = filedialog.askopenfilename(
            title="选择 adb.exe",
            initialdir=str(APP_DIR),
            filetypes=[("adb.exe", "adb.exe"), ("可执行文件", "*.exe"), ("所有文件", "*.*")],
        )
        if path:
            self.adb_path_var.set(path)

    def parse_int_list(self, text: str, count: int, label: str) -> list[int]:
        try:
            values = [int(part.strip()) for part in text.replace("，", ",").split(",") if part.strip()]
        except ValueError as exc:
            raise ValueError(f"{label} 必须填写数字，并用逗号隔开。") from exc
        if len(values) != count:
            raise ValueError(f"{label} 需要 {count} 个数字。")
        return values

    def parse_float(self, text: str, label: str) -> float:
        try:
            return float(text.strip())
        except ValueError as exc:
            raise ValueError(f"{label} 必须是数字。") from exc

    def save_global_config(self) -> None:
        try:
            crop = self.parse_int_list(self.ocr_crop_var.get(), 4, "OCR 区域")
            input_xy = self.parse_int_list(self.default_input_var.get(), 2, "默认输入坐标")
            send_xy = self.parse_int_list(self.default_send_var.get(), 2, "默认发送坐标")
            reply_interval = self.parse_int_list(self.reply_interval_var.get(), 2, "回复间隔")
            ocr_interval = self.parse_float(self.ocr_interval_var.get(), "OCR 间隔")
            silence = self.parse_float(self.silence_var.get(), "随机沉默概率")
            max_accounts = int(self.max_accounts_var.get().strip())
        except ValueError as exc:
            messagebox.showerror("配置格式错误", str(exc))
            raise

        adb_path = resolve_adb_path(self.adb_path_var.get())
        self.config_data["adb_path"] = adb_path
        self.config_data["deepseek_api_key"] = self.deepseek_key_var.get().strip()
        self.config_data["deepseek_api_url"] = self.deepseek_url_var.get().strip()
        self.config_data["deepseek_model"] = self.deepseek_model_var.get().strip() or "deepseek-chat"
        self.config_data["ocr_crop_box"] = crop
        self.config_data["default_input_x"], self.config_data["default_input_y"] = input_xy
        self.config_data["default_send_x"], self.config_data["default_send_y"] = send_xy
        self.config_data["ocr_interval_seconds"] = ocr_interval
        self.config_data["reply_interval_min_seconds"], self.config_data["reply_interval_max_seconds"] = reply_interval
        self.config_data["max_accounts_per_message"] = max_accounts
        self.config_data["silence_probability"] = silence
        self.config_data["default_persona"] = self.default_persona_text.get("1.0", tk.END).strip()
        self.config_data["sensitive_words"] = [
            word.strip()
            for word in re.split(r"[\n,，]+", self.sensitive_words_text.get("1.0", tk.END))
            if word.strip()
        ]
        self.controller.config = self.config_data
        self.adb_path_var.set(adb_path)
        save_config(self.config_data)
        self.append_log("全局连接配置已保存。")

    def test_adb(self) -> None:
        try:
            self.save_global_config()
        except ValueError:
            return
        ok, output = self.controller.safe_adb_command(["devices"], timeout=5)
        if ok:
            self.append_log("ADB 测试成功：")
            self.append_log(str(output).strip() or "未发现设备。")
        else:
            self.append_log("ADB 测试失败，请确认 platform-tools 已放入软件目录，或手动选择 adb.exe。")

    def test_deepseek(self) -> None:
        try:
            self.save_global_config()
        except ValueError:
            return
        key = str(self.config_data.get("deepseek_api_key", "")).strip()
        if not key or key.startswith("请在这里"):
            messagebox.showwarning("缺少 API Key", "请先填写 DeepSeek API Key。")
            return

        def worker() -> None:
            try:
                response = requests.post(
                    str(self.config_data["deepseek_api_url"]),
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": self.config_data["deepseek_model"],
                        "messages": [{"role": "user", "content": "请回复：连接正常"}],
                        "temperature": 0.2,
                        "max_tokens": 20,
                    },
                    timeout=float(self.config_data["api_timeout_seconds"]),
                )
                if response.status_code == 200:
                    content = response.json()["choices"][0]["message"]["content"]
                    self.ui_queue.put(("log", f"DeepSeek 测试成功：{content}"))
                else:
                    self.ui_queue.put(("log", f"DeepSeek 测试失败 status={response.status_code} {response.text[:200]}"))
            except Exception as exc:
                self.ui_queue.put(("log", f"DeepSeek 测试异常：{exc}"))

        threading.Thread(target=worker, daemon=True).start()

    def on_select_device(self, _event: Any = None) -> None:
        selection = self.device_tree.selection()
        if not selection:
            return
        self.selected_device_id = selection[0]
        dev = self.controller.devices.get(self.selected_device_id)
        if not dev:
            return
        self.enabled_var.set(dev.enabled)
        self.account_var.set(dev.account_name)
        self.input_x_var.set(str(dev.input_x))
        self.input_y_var.set(str(dev.input_y))
        self.send_x_var.set(str(dev.send_x))
        self.send_y_var.set(str(dev.send_y))
        self.persona_text.delete("1.0", tk.END)
        self.persona_text.insert("1.0", dev.persona)

    def save_selected_device(self) -> None:
        if not self.selected_device_id:
            messagebox.showinfo("提示", "请先选择一个设备。")
            return
        try:
            values = {
                "enabled": self.enabled_var.get(),
                "account_name": self.account_var.get().strip() or "NPC",
                "input_x": int(self.input_x_var.get()),
                "input_y": int(self.input_y_var.get()),
                "send_x": int(self.send_x_var.get()),
                "send_y": int(self.send_y_var.get()),
                "persona": self.persona_text.get("1.0", tk.END).strip() or self.config_data["default_persona"],
            }
        except ValueError:
            messagebox.showerror("坐标错误", "坐标必须是整数。")
            return
        self.controller.update_device_config(self.selected_device_id, values)

    def on_close(self) -> None:
        self.controller.stop()
        save_config(self.config_data)
        self.destroy()


if __name__ == "__main__":
    app = App()
    app.mainloop()
