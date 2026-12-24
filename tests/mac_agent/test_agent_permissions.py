import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import agent_bridge as bridge


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(bridge.create_bridge(), base_url=f"http://127.0.0.1:{bridge.PORT}",
                                 client=("127.0.0.1", 1234),
                                 headers={"origin": bridge.ORIGIN, "content-type": "application/json"})

    @patch.object(bridge.agents, "_binary", return_value="/bin/test")
    @patch.object(bridge, "approve", return_value=True)
    def test_consent_scope_and_revocation(self, approve, binary):
        for headers in [{"origin": "https://example.com"}, {"x-forwarded-for": "127.0.0.1"},
                        {"host": "localhost"}, {"content-type": "text/plain"}]:
            self.assertEqual(self.client.post("/codex/connect", headers=headers).status_code, 403)
        approve.assert_not_called()
        token = self.client.post("/codex/connect").json()["token"]
        approve.assert_called_once_with("codex", bridge.ORIGIN)
        body = {"agent": "codex", "question": "question"}
        self.assertEqual(self.client.post("/codex/ask", json=body).status_code, 401)
        self.client.headers["authorization"] = "Bearer " + token
        self.assertEqual(self.client.post("/claude/ask", json=body).status_code, 401)
        for other in bridge.ORIGINS - {bridge.ORIGIN}:
            self.assertEqual(self.client.post("/codex/ask", json=body, headers={"origin": other}).status_code, 401)
        with patch.object(bridge.agents, "sse", return_value=iter([])) as sse:
            self.assertEqual(self.client.post("/codex/verify", json=body).status_code, 200)
            self.assertEqual(sse.call_args.args[2].question, "只回复 OK")
        self.assertEqual(self.client.post("/codex/disconnect", json=body).status_code, 204)
        self.assertEqual(self.client.post("/codex/ask", json=body).status_code, 401)

    @patch.object(bridge.agents, "_binary", return_value="/bin/test")
    @patch.object(bridge, "approve", return_value=False)
    def test_denial_and_expiry(self, approve, binary):
        self.assertEqual(self.client.post("/claude/connect").status_code, 403)
        approve.return_value = True
        token = self.client.post("/claude/connect").json()["token"]
        with patch.object(bridge.time, "monotonic", return_value=10**12):
            response = self.client.post("/claude/ask", headers={"authorization": "Bearer " + token},
                                        json={"agent": "claude", "question": "question"})
        self.assertEqual(response.status_code, 401)


class CatalogTest(unittest.TestCase):
    def test_catalog_returns_only_model_metadata(self):
        import json

        rows = [
            {
                "value": "default",
                "resolvedModel": "model-a",
                "supportedEffortLevels": ["low", "high", "unexpected"],
                "description": "private",
            },
            {"value": "--config"},
        ]
        raw = json.dumps(
            {
                "type": "control_response",
                "response": {
                    "request_id": "catalog",
                    "response": {"models": rows, "account": {"name": "private"}},
                },
            }
        ).encode()
        result = bridge.agents._catalog("claude", raw)
        self.assertEqual(
            result["models"], [dict(id="default", label="model-a", efforts=["low", "high"], images=True)]
        )
        self.assertNotIn("private", str(result))
        catalog = bridge.agents._catalog(
            "codex",
            json.dumps(
                {
                    "models": [
                        {"slug": "internal", "visibility": "hide"},
                        {
                            "slug": "test-a",
                            "visibility": "list",
                            "base_instructions": "private",
                            "supported_reasoning_levels": [{"effort": "medium"}],
                        },
                    ]
                }
            ),
        )
        self.assertEqual(catalog["models"][0]["id"], "test-a")
        self.assertNotIn("private", str(catalog))

    @patch.object(bridge, "approve", return_value=True)
    @patch.object(bridge.agents, "_binary", return_value="/bin/test")
    def test_catalog_controls_model_and_effort(self, binary, approve):
        client = TestClient(
            bridge.create_bridge(),
            base_url=f"http://127.0.0.1:{bridge.PORT}",
            client=("127.0.0.1", 4321),
            headers={"origin": bridge.ORIGIN, "content-type": "application/json"},
        )
        with patch.object(
            bridge.agents,
            "discover",
            return_value={"models": [{"id": "test", "efforts": ["high"]}], "default": "test", "effort": ""},
        ):
            session = client.post("/codex/connect").json()
        client.headers["authorization"] = "Bearer " + session["token"]
        body = {
            "agent": "codex",
            "question": "q",
            "model": "test",
            "effort": "high",
            "files": [{"name": "demo.txt", "data": "T0s="}],
        }
        for changes in ({"model": "unknown"}, {"effort": "low"}):
            self.assertEqual(client.post("/codex/ask", json={**body, **changes}).status_code, 400)
        with patch.object(bridge.agents, "sse", return_value=iter([])) as sse:
            self.assertEqual(client.post("/codex/ask", json=body).status_code, 200)
            request = sse.call_args.args[2]
            self.assertEqual(
                (request.model, request.effort, request.files[0].name), ("test", "high", "demo.txt")
            )
