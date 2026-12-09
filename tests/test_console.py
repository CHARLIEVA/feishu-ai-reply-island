"""Regressions for saving console settings and applying them to live listeners."""
import hashlib
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import config
import console_settings
import listener
import server
from listening_rules import select_chats, sender_allowed


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory)
        self.enterContext(patch.multiple(config, CONFIG_DIR=path, CONFIG_FILE=path / "config.json"))
        self.enterContext(patch.object(config, "_env_candidate_files", return_value=[]))
        self.enterContext(patch.dict(config.os.environ, {"OPENAI_API_KEY": "", "OPENAI_BASE_URL": ""}))

    def test_old_configuration_keeps_recent_groups_and_direct_chats(self):
        cfg = config.load_config()
        chats = [{"chat_id": "oc_group", "chat_mode": "group"}, {"chat_id": "oc_dm", "chat_mode": "p2p"}]
        self.assertEqual(select_chats(cfg, chats), chats)
        self.assertTrue(sender_allowed(cfg, "group", "ou_any"))

    def test_fixed_groups_and_private_chats_use_stored_ids(self):
        cfg = config.save_config({
            "group_scope": "selected", "sender_scope": "selected", "direct_scope": "selected",
            "watch_groups": [{"id": "oc_fixed", "name": "Test group"}],
            "watch_people": [{"id": "ou_member", "name": "Test person", "chat_id": "oc_direct"}],
        })
        chats = select_chats(cfg, [{"chat_id": "oc_recent", "chat_mode": "group"}])
        self.assertEqual([chat["chat_id"] for chat in chats], ["oc_fixed", "oc_direct"])
        self.assertTrue(sender_allowed(cfg, "group", "ou_member"))
        self.assertFalse(sender_allowed(cfg, "group", "ou_other"))
        self.assertTrue(sender_allowed(cfg, "p2p", "ou_member"))
        cfg = config.save_config({"watch_groups": [], "direct_scope": "off"})
        self.assertEqual(select_chats(cfg, chats), [])

    def test_excluded_groups_and_people_never_trigger(self):
        cfg = config.save_config({
            "group_scope": "except", "sender_scope": "except", "direct_scope": "except",
            "ignore_groups": [{"id": "oc_muted", "name": "Excluded group"}],
            "ignore_people": [{"id": "ou_muted", "name": "Excluded person", "chat_id": "oc_muted_dm"}],
        })
        recent = [
            {"chat_id": "oc_muted", "chat_mode": "group"},
            {"chat_id": "oc_open", "chat_mode": "group"},
            {"chat_id": "oc_muted_dm", "chat_mode": "p2p"},
            {"chat_id": "oc_other_dm", "chat_mode": "p2p", "p2p_target_id": "ou_muted"},
            {"chat_id": "oc_open_dm", "chat_mode": "p2p", "p2p_target_id": "ou_open"},
        ]
        self.assertEqual([chat["chat_id"] for chat in select_chats(cfg, recent)], ["oc_open", "oc_open_dm"])
        self.assertFalse(sender_allowed(cfg, "group", "ou_muted"))
        self.assertFalse(sender_allowed(cfg, "p2p", "ou_muted"))
        self.assertTrue(sender_allowed(cfg, "group", "ou_open"))

    def test_listener_rebaselines_when_policy_changes(self):
        cfg = config.save_config({
            "group_scope": "selected", "sender_scope": "selected", "direct_scope": "off",
            "watch_groups": [{"id": "oc_fixed", "name": "Test group"}],
            "watch_people": [{"id": "ou_member", "name": "Test person"}],
        })
        observed = []
        worker = listener.FeishuMessageListener(observed.append)
        worker._my_open_id = "ou_self"

        def message(mid, sender):
            return {"message_id": mid, "sender": {"id": sender}, "msg_type": "text",
                    "content": json.dumps({"text": "配置文档在哪里？"}, ensure_ascii=False)}

        read = self.enterContext(patch.object(listener, "_run_lark_json"))
        old = message("om_before", "ou_member")
        read.return_value = {"data": {"messages": [old]}}
        worker._poll_once(cfg)
        self.assertEqual(observed, [])
        new = message("om_trigger", "ou_member")
        ignored = message("om_ignored", "ou_other")
        read.return_value = {"data": {"messages": [new, ignored, old]}}
        worker._poll_once(cfg)
        self.assertEqual([item["message_id"] for item in observed], ["om_trigger"])
        self.assertIn("oc_fixed", read.call_args.args[0])

        cfg = config.save_config({"watch_people": [{"id": "ou_other", "name": "Test other"}]})
        worker._poll_once(cfg)
        self.assertEqual(len(observed), 1)
        read.return_value = {"data": {"messages": [message("om_next", "ou_other"), new]}}
        worker._poll_once(cfg)
        self.assertEqual([item["message_id"] for item in observed], ["om_trigger", "om_next"])

    def test_model_test_uses_exact_draft_without_saving(self):
        call = self.enterContext(patch.object(console_settings, "call_structured",
                                              return_value=({"ok": True}, {"elapsed_ms": 17})))
        store = self.enterContext(patch.object(console_settings, "write_api_key"))
        fake_key = hashlib.sha256(b"test-only").hexdigest()
        result = console_settings.configure_model({
            "backend": "openai", "base_url": "https://models.example/v1",
            "model": "draft-model", "api_key": fake_key,
        }, test=True)
        self.assertEqual(result, {"model": "draft-model", "elapsed_ms": 17})
        self.assertEqual(call.call_args.kwargs["cfg"]["openai_model"], "draft-model")
        self.assertEqual(call.call_args.kwargs["api_key"], fake_key)
        self.assertFalse(config.CONFIG_FILE.exists())
        store.assert_not_called()

    def test_model_apply_does_not_store_or_reuse_key_at_another_endpoint(self):
        store = self.enterContext(patch.object(console_settings, "write_api_key"))
        self.enterContext(patch.object(config, "read_api_key", return_value=""))
        self.enterContext(patch.dict(config.os.environ, {"OPENAI_API_KEY": hashlib.sha256(b"legacy-test").hexdigest()}))
        candidate = {"backend": "openai", "base_url": "https://models.example/v1", "model": "sample-model"}
        with self.assertRaisesRegex(ValueError, "对应的 API Key"):
            console_settings.configure_model(candidate, test=False)
        fake_key = hashlib.sha256(b"replacement-test").hexdigest()
        console_settings.configure_model({**candidate, "api_key": fake_key}, test=False)
        store.assert_called_once_with(candidate["base_url"], fake_key)
        self.assertNotIn(fake_key, config.CONFIG_FILE.read_text())
        self.assertEqual(config.get_openai_base_url(config.load_config()), candidate["base_url"])

    def test_roster_search_falls_back_to_feishu_conversations(self):
        def cli(args, **kwargs):
            if "+search-user" in args:
                return None
            if "+chat-list" in args:
                return {"data": {"chats": [{"chat_id": "oc_dm", "p2p_target_id": "ou_direct", "name": "Test direct"}]}}
            return {"data": {"messages": [{"sender": {"id": "ou_group", "name": "Test group", "sender_type": "user"}}]}}

        with patch.object(console_settings, "_run_lark_json", side_effect=cli):
            people, notice = console_settings.discover_roster("people", "test", ("oc_fixed",))
        self.assertEqual([person["id"] for person in people], ["ou_direct", "ou_group"])
        self.assertEqual(people[0]["chat_id"], "oc_dm")
        self.assertIn("通讯录不可用", notice)

    def test_console_request_origin_and_display_persistence(self):
        self.enterContext(patch.object(server, "get_lark_auth_info", return_value={"ok": False}))
        with ThreadingHTTPServer(("127.0.0.1", 0), server.RequestHandler) as service:
            thread = threading.Thread(target=service.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(thread.join)
            try:
                address = f"127.0.0.1:{service.server_port}"
                conn = http.client.HTTPConnection(address, timeout=3)
                try:
                    payload = json.dumps({"hover_summary": False, "screen_preference": "external"})
                    headers = {"Content-Type": "application/json"}
                    conn.request("POST", "/api/console/settings", payload, {**headers, "Origin": "https://example.org"})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 403)
                    response.read()
                    self.assertFalse(config.CONFIG_FILE.exists())
                    conn.request("POST", "/api/console/settings", payload, {**headers, "Origin": f"http://{address}"})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    cfg = json.load(response)["config"]
                    self.assertFalse(cfg["hover_summary"])
                    self.assertEqual(config.load_config()["screen_preference"], "external")
                finally:
                    conn.close()
            finally:
                service.shutdown()


if __name__ == "__main__":
    unittest.main()
