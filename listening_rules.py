"""Feishu conversation selection and message eligibility shared by the listener and console."""
from __future__ import annotations

from typing import Any


def policy_key(cfg: dict[str, Any]) -> tuple:
    return (
        cfg.get("poll_enabled", True), cfg.get("poll_chat_limit"),
        cfg.get("group_scope"), cfg.get("sender_scope"), cfg.get("direct_scope"),
        frozenset(cfg.get("exclude_chat_ids") or []),
        frozenset(item["id"] for item in cfg["watch_groups"]),
        frozenset((item["id"], item.get("chat_id")) for item in cfg["watch_people"]),
        frozenset(item["id"] for item in cfg["ignore_groups"]),
        frozenset((item["id"], item.get("chat_id")) for item in cfg["ignore_people"]),
    )


def needs_recent_chats(cfg: dict[str, Any]) -> bool:
    return (
        cfg["group_scope"] != "selected"
        or cfg["direct_scope"] in ("recent", "except")
        or (cfg["direct_scope"] == "selected" and any(not person.get("chat_id") for person in cfg["watch_people"]))
    )


def select_chats(cfg: dict[str, Any], recent: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups = {item["id"]: item for item in cfg["watch_groups"]}
    people = {item["id"]: item for item in cfg["watch_people"]}
    ignored_people = {item["id"] for item in cfg["ignore_people"]}
    excluded = set(cfg.get("exclude_chat_ids") or [])
    if cfg["group_scope"] == "except":
        excluded.update(item["id"] for item in cfg["ignore_groups"])
    if cfg["direct_scope"] == "except":
        excluded.update(item["chat_id"] for item in cfg["ignore_people"] if item.get("chat_id"))
    selected = {}
    for chat in recent:
        chat_id = chat.get("chat_id")
        if not chat_id:
            continue
        if chat.get("chat_mode") == "p2p":
            target = chat.get("p2p_target_id")
            if (
                cfg["direct_scope"] == "recent"
                or (cfg["direct_scope"] == "selected" and target in people)
                or (cfg["direct_scope"] == "except" and target not in ignored_people)
            ):
                selected[chat_id] = chat
        elif cfg["group_scope"] != "selected" or chat_id in groups:
            selected[chat_id] = chat
    if cfg["group_scope"] == "selected":
        for chat_id, group in groups.items():
            selected.setdefault(chat_id, {"chat_id": chat_id, "chat_mode": "group", "name": group["name"]})
    if cfg["direct_scope"] == "selected":
        for person in people.values():
            chat_id = person.get("chat_id")
            if chat_id:
                selected.setdefault(chat_id, {
                    "chat_id": chat_id, "chat_mode": "p2p", "name": person["name"], "p2p_target_id": person["id"],
                })
    return [chat for chat_id, chat in selected.items() if chat_id not in excluded]


def sender_allowed(cfg: dict[str, Any], chat_mode: str, sender_id: str) -> bool:
    scope = cfg["direct_scope"] if chat_mode == "p2p" else cfg["sender_scope"]
    if scope == "off":
        return False
    if scope == "except":
        return not any(person["id"] == sender_id for person in cfg["ignore_people"])
    return scope != "selected" or any(person["id"] == sender_id for person in cfg["watch_people"])
