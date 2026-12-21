import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from hexed.providers import choose_model
from hexed.server import Handler, HexedServer
from hexed.credentials import CredentialStore
from hexed import providers
from hexed.store import Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.temp.name, "hexed.sqlite3"))

    def tearDown(self):
        self.temp.cleanup()

    def test_tasks_memories_and_activity_persist(self):
        task = self.store.add_task("Review the project")
        memory = self.store.add_memory("Prefer concise status reports")

        self.assertEqual(self.store.list_tasks()[0]["id"], task["id"])
        self.assertEqual(self.store.list_memories()[0]["id"], memory["id"])
        self.assertTrue(self.store.delete_memory(memory["id"]))
        self.assertEqual(self.store.list_memories(), [])
        self.assertEqual(
            [entry["action"] for entry in self.store.list_activity()],
            ["memory_deleted", "memory_saved", "task_created"],
        )

    def test_rejects_empty_or_oversized_content(self):
        with self.assertRaises(ValueError):
            self.store.add_task(" ")
        with self.assertRaises(ValueError):
            self.store.add_memory("x" * 4001)

    def test_task_status_changes_are_validated_and_logged(self):
        task = self.store.add_task("Prepare a report")
        self.assertTrue(self.store.set_task_status(task["id"], "done"))
        self.assertEqual(self.store.list_tasks()[0]["status"], "done")
        self.assertFalse(self.store.set_task_status("missing", "done"))
        with self.assertRaises(ValueError):
            self.store.set_task_status(task["id"], "deleted")

    def test_selected_provider_persists_without_credentials(self):
        self.store.set_provider("ollama")
        self.assertEqual(self.store.get_provider(), "ollama")

    def test_recent_conversation_is_chronological_and_bounded(self):
        for index in range(14):
            self.store.add_message("user", f"message {index}")

        recent = self.store.recent_messages()
        self.assertEqual(len(recent), 12)
        self.assertEqual(recent[0]["content"], "message 2")
        self.assertEqual(recent[-1]["content"], "message 13")


class ProviderRoutingTests(unittest.TestCase):
    def test_configured_model_overrides_provider_default(self):
        with patch.dict(os.environ, {"HEXED_MODEL": "custom-model"}, clear=True):
            self.assertEqual(choose_model([{"content": "hello"}], "gemini"), "custom-model")

    def test_long_context_uses_reasoning_model_override(self):
        with patch.dict(os.environ, {"HEXED_REASONING_MODEL": "reasoner"}, clear=True):
            self.assertEqual(
                choose_model([{"content": "x" * 1201}], "openai"),
                "reasoner",
            )

    def test_provider_has_a_real_default_model(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(choose_model([{"content": "hello"}], "gemini"), "gemini-2.0-flash")

    def test_explicit_api_key_is_used_without_environment_variable(self):
        response = {"choices": [{"message": {"content": "ready"}}]}
        with patch.dict(os.environ, {}, clear=True), patch(
            "hexed.providers._request", return_value=response
        ) as send:
            answer = providers.complete(
                [{"role": "user", "content": "hello"}],
                "openai",
                "key-from-desktop",
            )
        self.assertEqual(answer["text"], "ready")
        self.assertEqual(send.call_args.args[2]["Authorization"], "Bearer key-from-desktop")


class CredentialStoreTests(unittest.TestCase):
    def test_provider_key_can_be_saved_and_retrieved_in_session(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CredentialStore(os.path.join(directory, "credentials.bin"))
            store.set("openai", "test-key")
            self.assertEqual(store.get("openai"), "test-key")
            self.assertTrue(store.has("openai"))
            store.set("openai", "")
            self.assertFalse(store.has("openai"))


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.previous_store = Handler.store
        Handler.store = Store(os.path.join(cls.temp.name, "api.sqlite3"))
        cls.server = HexedServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        Handler.store = cls.previous_store
        cls.temp.cleanup()

    def test_local_api_creates_task_and_serves_interface(self):
        request = urllib.request.Request(
            f"{self.url}/api/tasks",
            data=b'{"title":"Test safe local task"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request) as response:
            self.assertEqual(response.status, 201)
        with urllib.request.urlopen(f"{self.url}/api/state") as response:
            state = json.loads(response.read())
        self.assertEqual(state["tasks"][0]["title"], "Test safe local task")
        with urllib.request.urlopen(self.url) as response:
            self.assertIn(b"HEXED", response.read())

    def test_provider_selection_is_allowlisted(self):
        request = urllib.request.Request(
            f"{self.url}/api/provider",
            data=b'{"provider":"ollama"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request) as response:
            self.assertEqual(json.loads(response.read())["provider"], "ollama")
        invalid = urllib.request.Request(
            f"{self.url}/api/provider",
            data=b'{"provider":"custom"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(invalid)
        self.assertEqual(error.exception.code, 400)

    def test_rejects_cross_origin_mutation(self):
        for origin in ("https://attacker.example", "http://127.0.0.1:9999"):
            request = urllib.request.Request(
                f"{self.url}/api/tasks",
                data=b'{"title":"Should not be stored"}',
                headers={
                    "Content-Type": "application/json",
                    "Origin": origin,
                },
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request)
            self.assertEqual(error.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
