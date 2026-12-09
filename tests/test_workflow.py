"""隔离模型随机性，真实调用 LangGraph、Deep Agents 的 task、write_todos 及业务工具。"""

import json
import unittest
from unittest.mock import patch

from app import app, examples
import knowledge_store


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        defaults = patch.object(
            knowledge_store, "defaults", return_value=dict(knowledge_store.SEND_SELECTION)
        )
        defaults.start()
        self.addCleanup(defaults.stop)
        self.http = app.test_client()

    def stream(self, body):
        with self.http.post("/api/analyze/stream", json=body) as response:
            self.assertEqual(response.status_code, 200)
            return [json.loads(line) for line in response.data.splitlines()]

    def test_agent_plans_parallel_join_and_split_ontology(self):
        # 规划模型可以改变优先顺序，也可以漏掉必做动作。框架必须保证规则覆盖。
        with (
            patch(
                "agents.choose_steps",
                side_effect=[["find_parties"], ["check_timings"], ["suggest_fixes"]],
            ),
            patch("llm.extract", return_value={}),
        ):
            events = self.stream(
                {
                    **examples[2],
                    "selection": {
                        "ontology": "send-core.owl",
                        "modules": ["send-swrl.owl"],
                    },
                }
            )
        result = events[-1]["result"]
        self.assertEqual(
            result["plans"]["extractor"]["completed"],
            ["find_parties", "extract_fields"],
        )
        self.assertEqual(result["plans"]["reviewer"]["completed"][0], "check_timings")
        self.assertEqual(result["plans"]["advisor"]["completed"], ["suggest_fixes"])
        self.assertEqual(len(result["rules"]), 15)
        self.assertIn("MissingWrittenSenderPort", result["owl"]["classes"])
        self.assertEqual(
            [r["id"] for r in result["rules"] if r["status"] == "不满足"],
            ["Q01", "P01"],
        )
        seq = [(e["node"], e["status"]) for e in events if e["type"] == "node"]
        for name in ("infer", "review"):
            self.assertLess(seq.index((name, "done")), seq.index(("report", "running")))
        self.assertEqual(len([e for e in events if e["type"] == "plan"]), 3)
        self.assertEqual(
            len([e for e in events if e["type"] == "tool" and e["status"] == "done"]), 6
        )

    def test_skip_and_reject_version_change(self):
        with patch("llm.extract", return_value={}) as extract:
            stale = self.stream({"text": "发送信息", "revision": "stale"})
            self.assertEqual(stale[-1]["error"]["type"], "CONFIG")
            extract.assert_not_called()
            skipped = self.stream({"text": "设备不得发送状态报文。", "mode": "direct"})
        self.assertEqual(skipped[-1]["result"]["overall"], "待复核")
        self.assertEqual({e["node"] for e in skipped if e.get("status") == "skipped"},
                         {"instance", "review", "infer", "report", "generate"})

    def test_out_of_contract_plan_does_not_execute(self):
        with patch("llm.structured", return_value={"steps": ["execute"]}):
            events = self.stream(examples[0])
        self.assertEqual(events[-1]["error"]["type"], "PLANNING_FAILED")
        self.assertFalse(any(e["type"] == "tool" for e in events))

    def test_agent_extraction_error_propagates(self):
        import llm

        with (
            patch("agents.choose_steps", return_value=["extract_fields"]),
            patch("llm.extract", side_effect=llm.ModelError("模拟模型离线")),
        ):
            events = self.stream(examples[1])
        self.assertEqual(events[-1]["error"]["type"], "EXTRACTION_FAILED")
        self.assertTrue(
            any(
                e.get("node") == "extract" and e.get("status") == "error"
                for e in events
            )
        )


if __name__ == "__main__":
    unittest.main()
