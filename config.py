"""Configuration management for Feishu Knowledge Assistant."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any

from keychain import read_api_key

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_DIR = Path(os.environ.get("FKA_CONFIG_DIR") or Path.home() / ".config" / "feishu-knowledge-assistant")
CONFIG_FILE = CONFIG_DIR / "config.json"
HISTORY_FILE = CONFIG_DIR / "history.json"
CONFIG_LOCK = RLock()

DEFAULT_CONFIG: dict[str, Any] = {
    "backend": "openai",
    "openai_model": "gpt-4.1-mini",
    "openai_base_url": "https://api.openai.com/v1",
    "codex_model": "",
    "poll_enabled": True,
    "poll_interval_seconds": 3,
    "poll_chat_limit": 10,
    "auto_popup": True,
    "hover_summary": True,
    "screen_preference": "follow_feishu",
    "group_scope": "recent",
    "sender_scope": "all",
    "direct_scope": "recent",
    "watch_groups": [],
    "watch_people": [],
    "ignore_groups": [],
    "ignore_people": [],
    "sources": {
        "feishu_messages": True,
        "feishu_docs": True,
        "local_workspace": True,
    },
    "local_roots": [],
    "custom_synonyms": {},
    "exclude_chat_ids": [],
    "port": 18765,
}


def find_binary(name: str, extra_paths: tuple[str, ...] = ()) -> str:
    found = shutil.which(name)
    if found:
        return found
    for candidate in extra_paths:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return ""


def lark_cli_path() -> str:
    return find_binary(
        "lark-cli",
        (
            str(Path.home() / ".local" / "bin" / "lark-cli"),
            "/opt/homebrew/bin/lark-cli",
            "/usr/local/bin/lark-cli",
        ),
    )


def codex_cli_path() -> str:
    return find_binary(
        "codex",
        (
            str(Path.home() / ".local" / "bin" / "codex"),
            "/opt/homebrew/bin/codex",
            "/usr/local/bin/codex",
        ),
    )


def _read_env_key(path: Path, key_name: str) -> str:
    if path.is_symlink() or not path.is_file():
        return ""
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if line.startswith(f"{key_name}="):
                val = line.partition("=")[2].strip().strip('"').strip("'")
                if val:
                    return val
    except OSError:
        return ""
    return ""


def _env_candidate_files() -> list[Path]:
    return [CONFIG_DIR / ".env", PROJECT_DIR / ".env"]


def get_openai_api_key(cfg: dict[str, Any] | None = None) -> str:
    if cfg and cfg.get("openai_console_url"):
        endpoint = get_openai_base_url(cfg)
        key = read_api_key(endpoint)
        if key or endpoint != _legacy_base_url(cfg):
            return key
    env_val = os.environ.get("OPENAI_API_KEY", "").strip()
    if env_val:
        return env_val
    for candidate in _env_candidate_files():
        val = _read_env_key(candidate, "OPENAI_API_KEY")
        if val and re.fullmatch(r"sk-[A-Za-z0-9_-]{12,300}", val):
            return val
    return ""


def get_openai_base_url(cfg: dict[str, Any] | None = None) -> str:
    if cfg and cfg.get("openai_console_url"):
        return str(cfg["openai_console_url"]).rstrip("/")
    return _legacy_base_url(cfg)


def _legacy_base_url(cfg: dict[str, Any] | None = None) -> str:
    env_val = os.environ.get("OPENAI_BASE_URL", "").strip()
    if env_val:
        return env_val.rstrip("/")
    for candidate in _env_candidate_files():
        val = _read_env_key(candidate, "OPENAI_BASE_URL")
        if val:
            return val.rstrip("/")
    if cfg and isinstance(cfg.get("openai_base_url"), str) and cfg["openai_base_url"].strip():
        return cfg["openai_base_url"].strip().rstrip("/")
    return "https://api.openai.com/v1"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _stored_config() -> dict[str, Any]:
    cfg = deepcopy(DEFAULT_CONFIG)
    if CONFIG_FILE.is_file():
        try:
            stored = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                cfg = _deep_merge(cfg, stored)
        except (OSError, ValueError):
            pass
    return cfg


def load_config() -> dict[str, Any]:
    cfg = _stored_config()
    if cfg.get("backend") == "openai" and not cfg.get("model_configured") and not get_openai_api_key(cfg) and codex_cli_path():
        cfg["backend"] = "codex"
    return cfg


def save_config(updates: dict[str, Any]) -> dict[str, Any]:
    with CONFIG_LOCK:
        return _save_config(updates)


def _save_config(updates: dict[str, Any]) -> dict[str, Any]:
    current = _stored_config()
    allowed_top = {
        "backend",
        "openai_model",
        "openai_base_url",
        "openai_console_url",
        "model_configured",
        "codex_model",
        "poll_enabled",
        "poll_interval_seconds",
        "poll_chat_limit",
        "auto_popup",
        "hover_summary",
        "screen_preference",
        "group_scope",
        "sender_scope",
        "direct_scope",
        "watch_groups",
        "watch_people",
        "ignore_groups",
        "ignore_people",
        "sources",
        "local_roots",
        "custom_synonyms",
        "exclude_chat_ids",
        "port",
    }
    choices = {
        "backend": ("openai", "codex"),
        "screen_preference": ("follow_feishu", "notch", "external"),
        "group_scope": ("recent", "selected", "except"),
        "sender_scope": ("all", "selected", "except"),
        "direct_scope": ("off", "recent", "selected", "except"),
    }
    filtered: dict[str, Any] = {}
    for k, v in updates.items():
        if k not in allowed_top:
            continue
        if k in choices and v not in choices[k]:
            raise ValueError(f"无效的设置项 {k}")
        if k in ("auto_popup", "hover_summary", "poll_enabled", "model_configured") and not isinstance(v, bool):
            raise ValueError(f"无效的设置项 {k}")
        if k in ("watch_groups", "watch_people", "ignore_groups", "ignore_people"):
            v = _normalize_roster(v, people=k.endswith("_people"))
        if k == "poll_interval_seconds":
            v = max(2, min(120, int(v)))
        if k == "poll_chat_limit":
            v = max(1, min(30, int(v)))
        if k == "sources" and isinstance(v, dict):
            v = {
                sk: bool(sv)
                for sk, sv in v.items()
                if sk in ("feishu_messages", "feishu_docs", "local_workspace")
            }
        filtered[k] = v

    merged = _deep_merge(current, filtered)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".cfg-", dir=CONFIG_DIR)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(merged, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, CONFIG_FILE)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return merged


def _normalize_roster(value: Any, *, people: bool) -> list[dict[str, str]]:
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("每份监听名单最多可添加 100 项。")
    pattern = r"ou_[A-Za-z0-9_-]+" if people else r"oc_[A-Za-z0-9_-]+"
    entries = {}
    for item in value:
        if not isinstance(item, dict) or not re.fullmatch(pattern, str(item.get("id") or "")):
            raise ValueError("监听名单中有无效的飞书 ID。")
        member_id = item["id"]
        entry = {"id": member_id, "name": str(item.get("name") or member_id)[:200]}
        if people and re.fullmatch(r"oc_[A-Za-z0-9_-]+", str(item.get("chat_id") or "")):
            entry["chat_id"] = item["chat_id"]
        entries[member_id] = entry
    return list(entries.values())


def load_history(limit: int = 30) -> list[dict[str, Any]]:
    if not HISTORY_FILE.is_file():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data[:limit]
    except (OSError, ValueError):
        pass
    return []


def append_history(card: dict[str, Any], max_items: int = 40) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    items = load_history(limit=max_items)
    card_id = card.get("id")
    items = [it for it in items if it.get("id") != card_id]
    items.insert(0, card)
    items = items[:max_items]
    fd, tmp_name = tempfile.mkstemp(prefix=".hist-", dir=CONFIG_DIR)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, HISTORY_FILE)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
