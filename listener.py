"""Background Feishu incoming-question monitor using official user-identity lark-cli APIs."""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable

from config import lark_cli_path, load_config
from listening_rules import needs_recent_chats, policy_key, select_chats, sender_allowed
from retrievers import _extract_message_text, _parse_feishu_time, _run_lark_json

SMALLTALK_RE = re.compile(
    r"^(好的|好滴|收到|谢谢|感谢|辛苦|辛苦了|嗯+|哦+|ok|okay|roger|哈哈+|嘿嘿|赞|👍|👌|🙏|没问题|可以|行|了解|明白|知道了)[!！。.~～]*$",
    re.IGNORECASE,
)

QUESTION_SIGNALS = (
    "?",
    "？",
    "哪个",
    "哪些",
    "哪里",
    "在哪",
    "哪儿",
    "哪张",
    "哪份",
    "哪位",
    "哪种",
    "哪类",
    "哪款",
    "哪天",
    "怎么",
    "咋",
    "什么",
    "啥",
    "多少",
    "几个",
    "几号",
    "几点",
    "何时",
    "什么时候",
    "谁负责",
    "谁知道",
    "找谁",
    "问谁",
    "有没有",
    "有吗",
    "能否",
    "能不能",
    "是不是",
    "对不对",
    "可不可以",
    "请问",
    "麻烦",
    "帮我看",
    "帮我查",
    "查一下",
    "看下",
    "确认下",
    "发一下",
    "发我",
    "口径",
    "逻辑",
    "规则",
    "文档",
    "链接",
    "地址",
    "哪个表",
    "什么表",
    "记在",
    "存在哪",
    "字段",
    "数据库",
    "数据表",
    "审批",
    "流程",
    "原因",
    "为什么",
    "为啥",
    "如何",
    "推荐",
)


def is_knowledge_question(text: str) -> bool:
    cleaned = (text or "").strip()
    if len(cleaned) < 5:
        return False
    if SMALLTALK_RE.match(cleaned):
        return False
    low = cleaned.lower()
    if any(sig in low for sig in QUESTION_SIGNALS):
        return True
    # Also trigger on concise business lookup requests like "报销流程发我一下"
    if len(cleaned) >= 8 and any(k in low for k in ("表", "sql", "配置", "权限", "prd", "方案", "接口", "账号", "数据")):
        return True
    return False


def get_lark_auth_info() -> dict[str, Any]:
    binary = lark_cli_path()
    if not binary:
        return {"ok": False, "error": "未找到 lark-cli"}
    env = os.environ.copy()
    local_bin = os.path.expanduser("~/.local/bin")
    env["PATH"] = f"{local_bin}:/opt/homebrew/bin:/usr/local/bin:{env.get('PATH', '')}"
    env["LARK_CLI_NO_PROXY_WARN"] = "1"
    try:
        proc = subprocess.run(
            [binary, "auth", "status"],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return {"ok": False, "error": (proc.stderr or proc.stdout or "认证检查失败")[:200]}
        data = json.loads(proc.stdout)
        user = (data.get("identities") or {}).get("user") or {}
        return {
            "ok": user.get("status") == "ready",
            "user_name": user.get("userName") or "",
            "open_id": user.get("openId") or "",
            "token_status": user.get("tokenStatus") or "",
            "expires_at": user.get("expiresAt") or "",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


class FeishuMessageListener:
    def __init__(
        self,
        on_question: Callable[[dict[str, Any]], None],
        on_status_change: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._on_question = on_question
        self._on_status_change = on_status_change
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._seen_msg_ids: dict[str, str] = {}
        self._unseeded_chats: set[str] = set()
        self._processed_ids: set[str] = set()
        self._seeded = False
        self._policy = None
        self._started_at = datetime.now()
        self._my_open_id = ""
        self._my_name = ""
        self._stats: dict[str, Any] = {
            "running": False,
            "seeded": False,
            "last_poll_at": "",
            "last_error": "",
            "monitored_chats": 0,
            "detected_questions": 0,
            "user_name": "",
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._stats)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name="feishu-listener", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._stats["running"] = False

    def _refresh_identity(self) -> bool:
        info = get_lark_auth_info()
        if info.get("ok") and info.get("open_id"):
            self._my_open_id = str(info["open_id"])
            self._my_name = str(info.get("user_name") or "")
            with self._lock:
                self._stats["user_name"] = self._my_name
                self._stats["last_error"] = ""
            return True
        with self._lock:
            self._stats["last_error"] = str(info.get("error") or "飞书用户登录已过期，请重新执行 lark-cli auth login")
        return False

    def _poll_once(self, cfg: dict[str, Any]) -> None:
        if not self._my_open_id and not self._refresh_identity():
            return

        current_policy = policy_key(cfg)
        if self._policy != current_policy:
            self._seen_msg_ids.clear()
            self._unseeded_chats.clear()
            self._processed_ids.clear()
            self._seeded = False
            self._started_at = datetime.now()
            self._policy = current_policy

        limit = max(1, min(25, int(cfg.get("poll_chat_limit", 8))))
        chat_res = _run_lark_json(
            [
                "im",
                "+chat-list",
                "--as",
                "user",
                "--types",
                "p2p,group",
                "--sort",
                "active_time",
                "--page-size",
                str(limit),
                "--format",
                "json",
            ],
            timeout=15,
        ) if needs_recent_chats(cfg) else {"data": {"chats": []}}
        if not chat_res or chat_res.get("ok") is False:
            with self._lock:
                self._stats["last_error"] = "拉取飞书会话列表失败，将自动重试"
            return

        recent = [chat for chat in (chat_res.get("data") or {}).get("chats", []) if isinstance(chat, dict)]
        chats = select_chats(cfg, recent)

        def _fetch_latest(chat: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]] | None]:
            cid = str(chat["chat_id"])
            res = _run_lark_json(
                [
                    "im",
                    "+chat-messages-list",
                    "--as",
                    "user",
                    "--chat-id",
                    cid,
                    "--page-size",
                    "3",
                    "--order",
                    "desc",
                    "--no-reactions",
                    "--format",
                    "json",
                ],
                timeout=12,
            )
            if not res or res.get("ok") is False:
                return chat, None
            msgs = (res.get("data") or {}).get("messages") or []
            return chat, [m for m in msgs if isinstance(m, dict)]

        chat_batches: list[tuple[dict[str, Any], list[dict[str, Any]] | None]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for res_pair in pool.map(_fetch_latest, chats):
                chat_batches.append(res_pair)

        if current_policy != policy_key(load_config()) or self._stop.is_set():
            return
        new_questions: list[dict[str, Any]] = []
        for chat, msgs in chat_batches:
            cid = str(chat["chat_id"])
            if msgs is None:
                if not self._seeded:
                    self._unseeded_chats.add(cid)
                continue
            if not msgs:
                self._unseeded_chats.discard(cid)
                continue
            latest_id = str(msgs[0].get("message_id") or "")
            prev_id = self._seen_msg_ids.get(cid)
            chat_mode = str(chat.get("chat_mode") or "")
            is_self_chat = chat_mode == "p2p" and str(chat.get("p2p_target_id") or "") == self._my_open_id

            if not self._seeded or cid in self._unseeded_chats:
                # Seed initial baseline on startup without triggering popups on historical messages
                self._seen_msg_ids[cid] = latest_id
                self._unseeded_chats.discard(cid)
                for m in msgs:
                    mid = str(m.get("message_id") or "")
                    if mid:
                        self._processed_ids.add(mid)
                continue

            if latest_id == prev_id:
                continue

            # Collect newly arrived messages in chronological order.
            # If this chat just entered the top active list after startup (prev_id is None),
            # still accept messages created after listener startup so first-time incoming chats trigger!
            arrived: list[dict[str, Any]] = []
            cutoff = self._started_at - timedelta(seconds=60)
            for m in msgs:
                mid = str(m.get("message_id") or "")
                if not mid or mid == prev_id or mid in self._processed_ids:
                    break
                if prev_id is None:
                    msg_dt = _parse_feishu_time(str(m.get("create_time") or ""))
                    if msg_dt is not None and msg_dt.replace(tzinfo=None) < cutoff:
                        break
                arrived.append(m)
            self._seen_msg_ids[cid] = latest_id

            for m in reversed(arrived):
                mid = str(m.get("message_id") or "")
                if mid:
                    self._processed_ids.add(mid)
                if m.get("deleted"):
                    continue
                sender = m.get("sender") if isinstance(m.get("sender"), dict) else {}
                sender_id = str(sender.get("id") or "")
                sender_type = str(sender.get("sender_type") or "user")
                if sender_type != "user":
                    continue
                if sender_id == self._my_open_id and not is_self_chat:
                    continue
                if not sender_allowed(cfg, chat_mode, sender_id):
                    continue
                if str(m.get("msg_type") or "") not in ("text", "post"):
                    continue
                text = _extract_message_text(m)
                # Detect @me mentions and strip leading @mention tags before question check & search
                mentions = m.get("mentions") if isinstance(m.get("mentions"), list) else []
                mentioned_me = any(
                    isinstance(mt, dict) and str(mt.get("id") or "") == self._my_open_id
                    for mt in mentions
                )
                clean_text = re.sub(r"@[^\s@]{1,30}\s*", "", text).strip()
                if not clean_text:
                    continue
                if is_self_chat or mentioned_me:
                    if len(clean_text) < 3 or SMALLTALK_RE.match(clean_text):
                        continue
                elif not is_knowledge_question(clean_text):
                    continue
                text = clean_text
                sender_name = "自己" if is_self_chat else str(sender.get("name") or chat.get("name") or "同事")
                chat_name = str(chat.get("name") or "")
                if is_self_chat:
                    chat_name = "私聊 · 自己"
                elif not chat_name:
                    chat_name = f"私聊 · {sender_name}" if chat_mode == "p2p" else "群聊"
                elif chat_mode == "p2p":
                    chat_name = f"私聊 · {chat_name}"
                new_questions.append(
                    {
                        "question": text,
                        "message_id": mid,
                        "chat_id": cid,
                        "chat_name": chat_name,
                        "chat_type": chat_mode,
                        "sender_name": sender_name,
                        "message_link": str(m.get("message_app_link") or ""),
                        "create_time": str(m.get("create_time") or ""),
                    }
                )

        if not self._seeded:
            self._seeded = True

        with self._lock:
            self._stats["seeded"] = self._seeded
            self._stats["monitored_chats"] = len(chats)
            self._stats["last_poll_at"] = datetime.now().strftime("%H:%M:%S")
            failed = sum(msgs is None for _, msgs in chat_batches)
            self._stats["last_error"] = f"{failed} 个会话读取失败，将自动重试" if failed else ""
            self._stats["detected_questions"] += len(new_questions)

        if self._on_status_change:
            try:
                self._on_status_change(self.status())
            except Exception:
                pass

        for q in new_questions:
            try:
                self._on_question(q)
            except Exception:
                pass

    def _run_loop(self) -> None:
        with self._lock:
            self._stats["running"] = True
        self._refresh_identity()
        while not self._stop.is_set():
            cfg = load_config()
            interval = max(2, min(120, int(cfg.get("poll_interval_seconds", 3))))
            if cfg.get("poll_enabled", True):
                try:
                    self._poll_once(cfg)
                except Exception as exc:
                    with self._lock:
                        self._stats["last_error"] = str(exc)[:180]
            else:
                self._policy = None
            self._stop.wait(interval)
        with self._lock:
            self._stats["running"] = False
