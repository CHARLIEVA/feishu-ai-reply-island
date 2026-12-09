"""Local HTTP + SSE backend server for Feishu Related-Knowledge Assistant."""
from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from config import PROJECT_DIR, get_openai_base_url, load_config, load_history, save_config
from console_settings import configure_model, discover_roster
from engine import KnowledgeEngine
from keychain import KeychainError
from listener import FeishuMessageListener, get_lark_auth_info
from llm_backends import LLMError, backend_status

UI_DIR = PROJECT_DIR / "ui"
CONSOLE_FILE = PROJECT_DIR / "docs" / "design" / "desktop-console.html"
LOG = logging.getLogger(__name__)
CONSOLE_SETTINGS = {
    "poll_enabled", "group_scope", "sender_scope", "direct_scope", "watch_groups", "watch_people",
    "ignore_groups", "ignore_people", "auto_popup", "hover_summary", "screen_preference",
}


class EventBroker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: list[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=50)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def publish(self, event_type: str, data: dict[str, Any]) -> None:
        payload = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        with self._lock:
            dead: list[queue.Queue[str]] = []
            for q in self._clients:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                if q in self._clients:
                    self._clients.remove(q)


class AssistantRuntime:
    def __init__(self) -> None:
        self.engine = KnowledgeEngine()
        self.broker = EventBroker()
        self._query_lock = threading.Lock()
        self.latest_card: dict[str, Any] | None = (load_history(limit=1) or [None])[0]
        self.listener = FeishuMessageListener(
            on_question=self._handle_incoming_question,
            on_status_change=lambda st: self.broker.publish("listener_status", st),
        )

    def start(self) -> None:
        self.listener.start()

    def stop(self) -> None:
        self.listener.stop()

    def _handle_incoming_question(self, incoming: dict[str, Any]) -> None:
        threading.Thread(
            target=self.run_query,
            kwargs={
                "question": incoming["question"],
                "sender_name": incoming.get("sender_name") or "同事",
                "chat_name": incoming.get("chat_name") or "",
                "chat_type": incoming.get("chat_type") or "",
                "message_link": incoming.get("message_link") or "",
                "exclude_message_id": incoming.get("message_id") or "",
                "trigger": "auto_feishu",
            },
            daemon=True,
        ).start()

    def run_query(
        self,
        *,
        question: str,
        sender_name: str = "手动查询",
        chat_name: str = "",
        chat_type: str = "",
        message_link: str = "",
        exclude_message_id: str = "",
        backend_override: str | None = None,
        sources_override: dict[str, bool] | None = None,
        trigger: str = "manual",
    ) -> dict[str, Any]:
        cfg = load_config()
        active_backend = backend_override or cfg.get("backend", "openai")
        auto_popup = trigger != "auto_feishu" or cfg["auto_popup"]
        self.broker.publish(
            "card_loading",
            {
                "question": question,
                "sender_name": sender_name,
                "chat_name": chat_name,
                "trigger": trigger,
                "backend": active_backend,
                "auto_popup": auto_popup,
            },
        )
        card = self.engine.answer(
            question,
            sender_name=sender_name,
            chat_name=chat_name,
            chat_type=chat_type,
            message_link=message_link,
            exclude_message_id=exclude_message_id,
            backend_override=backend_override,
            sources_override=sources_override,
            trigger=trigger,
        )
        self.latest_card = card
        self.broker.publish(
            "card_ready",
            {
                "card": card,
                "auto_popup": auto_popup,
            },
        )
        return card

    def status_payload(self) -> dict[str, Any]:
        cfg = load_config()
        return {
            "ok": True,
            "config": cfg,
            "llm": backend_status(cfg),
            "lark": get_lark_auth_info(),
            "listener": self.listener.status(),
            "latest_card": self.latest_card,
        }

    def console_status(self) -> dict[str, Any]:
        cfg = load_config()
        llm = backend_status(cfg)
        lark = get_lark_auth_info()
        card = self.latest_card or {}
        last_call = card.get("llm") or {}
        return {
            "ok": True,
            "config": {key: cfg[key] for key in CONSOLE_SETTINGS | {"exclude_chat_ids"}},
            "llm": {**llm, "base_url": get_openai_base_url(cfg)},
            "lark": {"ok": lark["ok"], "user_name": lark.get("user_name", "")},
            "listener": self.listener.status(),
            "last_call": {
                "status": card.get("status"),
                "model": last_call.get("model"),
                "elapsed_ms": last_call.get("elapsed_ms"),
            } if last_call and last_call.get("model") != "-" else None,
        }


RUNTIME = AssistantRuntime()


def _safe_open_link(url: str) -> tuple[bool, str]:
    cleaned = (url or "").strip()
    if not cleaned:
        return False, "空链接"
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme in ("http", "https"):
        host = (parsed.hostname or "").lower()
        if not (
            host.endswith("feishu.cn")
            or host.endswith("larksuite.com")
            or host.endswith("larkoffice.com")
        ):
            return False, "仅允许打开飞书链接或本地工作区文件"
        subprocess.Popen(["open", cleaned])
        return True, ""
    if parsed.scheme == "file":
        local_path = Path(urllib.parse.unquote(parsed.path)).resolve()
        cfg = load_config()
        allowed_roots = [Path(r).expanduser().resolve() for r in (cfg.get("local_roots") or [])]
        if not any(local_path.is_relative_to(root) for root in allowed_roots):
            return False, "文件路径不在已配置的本地工作区内"
        if not local_path.exists():
            return False, "本地文件不存在"
        subprocess.Popen(["open", "-R", str(local_path)])
        return True, ""
    return False, "不支持的链接协议"


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep stdout clean unless debugging
        if os.environ.get("FKA_DEBUG"):
            super().log_message(fmt, *args)

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, path: Path) -> None:
        if not path.is_file():
            self._send_json({"ok": False, "error": "UI file missing"}, HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 512_000:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    def _console_is_local(self, *, write: bool = False) -> bool:
        authority = f"127.0.0.1:{self.server.server_address[1]}"
        if self.headers.get("Host") != authority:
            return False
        if write:
            return (self.headers.get("Origin") == f"http://{authority}"
                    and self.headers.get_content_type() == "application/json")
        return True

    def _deny_console(self) -> None:
        self.close_connection = True
        self._send_json({"ok": False, "error": "只能从本机桌面控制台操作。"}, HTTPStatus.FORBIDDEN)

    def _is_local_request(self, *, write: bool = False) -> bool:
        port = self.server.server_address[1]
        authority = self.headers.get("Host")
        if authority not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        return not write or (
            origin in (None, f"http://{authority}") and self.headers.get_content_type() == "application/json"
        )

    def _console_get(self, route: str, query: str) -> None:
        if not self._console_is_local():
            self._deny_console()
            return
        if route == "/console":
            self._send_html(CONSOLE_FILE)
        elif route == "/api/console/status":
            self._send_json(RUNTIME.console_status())
        elif route == "/api/console/roster":
            params = urllib.parse.parse_qs(query)
            try:
                items, notice = discover_roster(
                    params.get("kind", [""])[0], params.get("q", [""])[0].strip(),
                    tuple(params.get("group", [])),
                )
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except RuntimeError as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            else:
                self._send_json({"ok": True, "items": items, "notice": notice})
        else:
            self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _console_post(self, route: str, body: dict[str, Any]) -> None:
        try:
            if route == "/api/console/model/test":
                result = configure_model(body, test=True)
                self._send_json({"ok": True, **result})
                return
            if route == "/api/console/model":
                configure_model(body, test=False)
            elif route == "/api/console/settings":
                save_config({key: value for key, value in body.items() if key in CONSOLE_SETTINGS})
                LOG.info(json.dumps({"event": "console_settings_saved", "fields": sorted(body.keys() & CONSOLE_SETTINGS)}))
            else:
                self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)
                return
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except KeychainError as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
        except (LLMError, OSError) as exc:
            LOG.warning(json.dumps({"event": "console_operation_failed", "route": route, "type": type(exc).__name__}))
            self._send_json({"ok": False, "error": "操作失败。请检查模型地址、密钥、模型权限或本机 CLI 后重试。"},
                            HTTPStatus.BAD_GATEWAY)
        else:
            RUNTIME.broker.publish("status", RUNTIME.status_payload())
            self._send_json(RUNTIME.console_status())

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        if not self._is_local_request():
            self._deny_console()
            return

        if route == "/console" or route.startswith("/api/console/"):
            self._console_get(route, parsed.query)
            return
        if route in ("/", "/overlay"):
            self._send_html(UI_DIR / "overlay.html")
            return
        if route == "/api/health":
            self._send_json({"ok": True})
            return
        if route == "/api/status":
            self._send_json(RUNTIME.status_payload())
            return
        if route == "/api/history":
            self._send_json({"ok": True, "items": load_history(limit=30)})
            return
        if route == "/api/events":
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = RUNTIME.broker.subscribe()
            try:
                init_msg = f"event: status\ndata: {json.dumps(RUNTIME.status_payload(), ensure_ascii=False)}\n\n"
                self.wfile.write(init_msg.encode("utf-8"))
                self.wfile.flush()
                while True:
                    try:
                        chunk = q.get(timeout=20)
                        self.wfile.write(chunk.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                RUNTIME.broker.unsubscribe(q)
            return

        self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        if not self._is_local_request(write=True):
            self._deny_console()
            return
        if route.startswith("/api/console/") and not self._console_is_local(write=True):
            self._deny_console()
            return
        try:
            body = self._read_json_body()
        except ValueError:
            self._send_json({"ok": False, "error": "请求 JSON 格式错误"}, HTTPStatus.BAD_REQUEST)
            return

        if route.startswith("/api/console/"):
            self._console_post(route, body)
            return

        if route == "/api/query":
            question = str(body.get("question") or "").strip()
            if not question:
                self._send_json({"ok": False, "error": "问题内容不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            async_mode = bool(body.get("async", False))
            kwargs = {
                "question": question,
                "sender_name": str(body.get("sender_name") or "手动查询"),
                "chat_name": str(body.get("chat_name") or ""),
                "chat_type": str(body.get("chat_type") or ""),
                "message_link": str(body.get("message_link") or ""),
                "exclude_message_id": str(body.get("exclude_message_id") or ""),
                "backend_override": body.get("backend") or None,
                "sources_override": body.get("sources") if isinstance(body.get("sources"), dict) else None,
                "trigger": str(body.get("trigger") or "manual"),
            }
            if async_mode:
                threading.Thread(target=RUNTIME.run_query, kwargs=kwargs, daemon=True).start()
                self._send_json({"ok": True, "queued": True})
                return
            card = RUNTIME.run_query(**kwargs)
            self._send_json({"ok": True, "card": card})
            return

        if route == "/api/config":
            try:
                updated = save_config({key: value for key, value in body.items()
                                       if key not in ("openai_console_url", "model_configured")})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            status = RUNTIME.status_payload()
            RUNTIME.broker.publish("status", status)
            self._send_json({"ok": True, "config": updated, "status": status})
            return

        if route == "/api/open-link":
            ok, err = _safe_open_link(str(body.get("url") or ""))
            if not ok:
                self._send_json({"ok": False, "error": err}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True})
            return

        self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Feishu Related-Knowledge Assistant Server")
    parser.add_argument("--port", type=int, default=0, help="Port to bind on 127.0.0.1")
    parser.add_argument("--no-listener", action="store_true", help="Disable background Feishu polling")
    parser.add_argument("--query", type=str, default="", help="Run a one-shot CLI query and print JSON")
    parser.add_argument("--backend", type=str, default="", help="Override backend for --query (openai|codex)")
    args = parser.parse_args()

    if args.query:
        card = KnowledgeEngine().answer(
            args.query,
            backend_override=args.backend or None,
            trigger="cli",
            save_to_history=False,
        )
        print(json.dumps(card, ensure_ascii=False, indent=2))
        return

    cfg = load_config()
    port = args.port or int(cfg.get("port", 18765))
    server = ThreadingHTTPServer(("127.0.0.1", port), RequestHandler)
    if not args.no_listener:
        RUNTIME.start()

    print(f"[FeishuKnowledgeAssistant] listening on http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        RUNTIME.stop()
        server.server_close()


if __name__ == "__main__":
    main()
