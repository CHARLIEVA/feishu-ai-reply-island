"""Local desktop console operations for model credentials and Feishu roster discovery."""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

from config import CONFIG_LOCK, get_openai_api_key, get_openai_base_url, load_config, save_config
from keychain import write_api_key
from llm_backends import LLMError, call_structured
from retrievers import _run_lark_json

LOG = logging.getLogger(__name__)
_TEST_SCHEMA = {
    "type": "object", "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"], "additionalProperties": False,
}


def _model_settings(body: dict[str, Any]) -> tuple[dict[str, Any], str]:
    backend = body.get("backend")
    if backend not in ("openai", "codex"):
        raise ValueError("请选择模型调用方式。")
    updates = {"backend": backend, "model_configured": True}
    model = str(body.get("model") or "").strip()
    if model and not re.fullmatch(r"[A-Za-z0-9._:/@-]{1,200}", model):
        raise ValueError("模型 ID 包含无效字符。")
    if backend == "codex":
        return {**updates, "codex_model": model}, ""
    if not model:
        raise ValueError("请输入模型 ID。")
    endpoint = str(body.get("base_url") or "").strip().rstrip("/")
    try:
        url = urlsplit(endpoint)
        hostname, port = url.hostname, url.port
    except ValueError:
        raise ValueError("请输入有效的 Base URL。") from None
    if (
        not hostname or url.username is not None or url.password is not None
        or url.query or url.fragment or port == 0 or len(endpoint) > 2048
        or re.search(r"[\s\\?#]", endpoint)
        or (url.scheme != "https" and not (url.scheme == "http" and hostname in ("localhost", "127.0.0.1", "::1")))
    ):
        raise ValueError("Base URL 请使用 HTTPS。本机模型服务可使用 HTTP。")
    key = str(body.get("api_key") or "").strip()
    if key and not re.fullmatch(r"[!-~]{1,1024}", key):
        raise ValueError("API Key 包含无效字符。")
    return {**updates, "openai_console_url": endpoint, "openai_model": model}, key


def configure_model(body: dict[str, Any], *, test: bool) -> dict[str, Any]:
    updates, key = _model_settings(body)
    supplied_key = bool(key)
    with CONFIG_LOCK:
        current = load_config()
        desired = {**current, **updates}
        if desired["backend"] == "openai":
            endpoint = get_openai_base_url(desired)
            if not key:
                key = get_openai_api_key(desired)
                if not key:
                    raise ValueError("请输入此 Base URL 对应的 API Key。")
        if not test:
            if supplied_key:
                write_api_key(endpoint, key)
            save_config(updates)
            LOG.info(json.dumps({"event": "model_settings_saved", "backend": updates["backend"]}))
            return {}

    response, meta = call_structured(
        'Return only a JSON object with "ok" set to true.',
        "Connection check.",
        "connection_check",
        _TEST_SCHEMA,
        cfg=desired,
        max_output_tokens=256,
        timeout=30,
        api_key=key,
    )
    if response.get("ok") is not True:
        raise LLMError("模型已响应，但返回内容不符合结构化输出要求。")
    LOG.info(json.dumps({"event": "model_connection_tested", "backend": updates["backend"],
                         "elapsed_ms": meta["elapsed_ms"]}))
    return {"model": desired.get("openai_model") if desired["backend"] == "openai" else desired.get("codex_model"),
            "elapsed_ms": meta["elapsed_ms"]}


def discover_roster(kind: str, query: str, group_ids: tuple[str, ...] = ()) -> tuple[list[dict[str, str]], str]:
    if kind not in ("groups", "people") or len(query) > 50:
        raise ValueError("请输入 50 个字以内的群名或人名。")
    if query and kind == "groups":
        args = ["im", "+chat-search", "--query", query, "--search-types", "private,public_joined",
                "--disable-search-by-user"]
    elif query:
        args = ["contact", "+search-user", "--query", query]
    else:
        args = ["im", "+chat-list", "--types", "group" if kind == "groups" else "p2p", "--sort", "active_time"]
    result = _run_lark_json([*args, "--as", "user", "--page-size", "25", "--format", "json"], timeout=15)
    if not result or result.get("ok") is False:
        if kind == "people" and query:
            return _search_recent_people(query, group_ids)
        raise RuntimeError("无法读取飞书名单。请检查飞书授权或网络后重试。")
    data = result.get("data") or {}
    entries = []
    if kind == "people" and query:
        for user in data.get("users") or []:
            if user.get("open_id"):
                entries.append({"id": user["open_id"], "name": user.get("localized_name") or user["open_id"],
                                "chat_id": user.get("p2p_chat_id") or "", "detail": user.get("department") or ""})
        return entries, ""
    return _chat_entries(data, kind), ""


def _chat_entries(data: dict[str, Any], kind: str) -> list[dict[str, str]]:
    entries = []
    for chat in data.get("chats") or []:
        chat_id = chat.get("chat_id")
        member_id = chat_id if kind == "groups" else chat.get("p2p_target_id")
        if member_id:
            entry = {"id": member_id, "name": chat.get("name") or member_id}
            if kind == "people":
                entry["chat_id"] = chat_id or ""
            entries.append(entry)
    return entries


def _search_recent_people(query: str, group_ids: tuple[str, ...]) -> tuple[list[dict[str, str]], str]:
    valid_ids = tuple(sorted({value for value in group_ids if re.fullmatch(r"oc_[A-Za-z0-9_-]+", value)}))[:5]
    entries = _recent_people(valid_ids, int(monotonic() // 30))
    matches = [entry for entry in entries if query.casefold() in entry["name"].casefold()]
    return matches, "通讯录不可用，当前搜索最近私聊联系人及最多 5 个指定群的近期发言者。"


@lru_cache(maxsize=12)
def _recent_people(group_ids: tuple[str, ...], time_bucket: int) -> tuple[dict[str, str], ...]:
    direct = _run_lark_json([
        "im", "+chat-list", "--types", "p2p", "--sort", "active_time", "--as", "user",
        "--page-size", "100", "--format", "json",
    ], timeout=12)
    known = {entry["id"]: entry for entry in _chat_entries((direct or {}).get("data") or {}, "people")}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for messages in pool.map(_recent_senders, group_ids):
            for entry in messages:
                known.setdefault(entry["id"], entry)
    return tuple(known.values())


def _recent_senders(chat_id: str) -> list[dict[str, str]]:
    result = _run_lark_json([
        "im", "+chat-messages-list", "--chat-id", chat_id, "--page-size", "40", "--order", "desc",
        "--no-reactions", "--as", "user", "--format", "json",
    ], timeout=12)
    entries = []
    for message in ((result or {}).get("data") or {}).get("messages") or []:
        sender = message.get("sender") or {}
        sender_id, name = sender.get("id") or "", sender.get("name") or ""
        if sender_id.startswith("ou_") and name and sender.get("sender_type", "user") == "user":
            entries.append({"id": sender_id, "name": name, "detail": "指定群的近期发言者"})
    return entries
