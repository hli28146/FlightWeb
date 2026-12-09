import unittest
from unittest.mock import patch

from app import app
from knowledge_store import catalog


class OperationTests(unittest.TestCase):
    selection = {
        "ontology": "requirements_metamodel.owl",
        "template": "operation_templates.json",
        "rules": "operation_rules.json",
    }
    sample = "设备应以100ms（±2ms）为周期采样设备表面温度，误差不超过5℃。"

    def setUp(self):
        self.client = app.test_client()

    def examine(self, text, template, context=None, mode="direct"):
        response = self.client.post("/api/analyze", json={
            "selection": {**self.selection, "templateId": template},
            "context": context or {}, "text": text, "mode": mode,
        })
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def test_catalog_discovers_grouped_rules_and_configured_templates(self):
        files = catalog()["files"]
        self.assertIn({"kind": "rules", "name": "operation_rules.json"}, files)
        response = self.client.post("/api/meta", json={"selection": self.selection})
        self.assertEqual(response.status_code, 200, response.json)
        templates = response.json["knowledge"]["templates"]
        self.assertEqual({item["id"] for item in templates if item["enabled"]},
                         {"T_Sampling", "T_ControlOutput", "T_Computation"})
        self.assertFalse(next(item for item in templates if item["id"] == "T_CommandStorage")["enabled"])

    def test_sampling_missing_accuracy_and_linked_evidence_gate_generation(self):
        fake_inference = {"status": "consistent", "classes": []}
        with patch("llm.extract", return_value={}), patch("app.infer", return_value=fake_inference):
            missing = self.examine(self.sample.replace("，误差不超过5℃", ""), "T_Sampling")
            self.assertEqual(self.client.post(missing["exportUrl"].replace("/export/", "/generate/")).status_code, 409)
            right = self.examine(self.sample, "T_Sampling", {
                "followupFor": "设备表面温度", "followupSource": "REQ-18", "followupDefinition": "更新温度状态位",
            })
        self.assertEqual({r["id"]: r["status"] for r in missing["rules"]}["S03"], "不满足")
        self.assertEqual({r["id"]: r["status"] for r in missing["rules"]}["S06"], "待判定")
        self.assertEqual(right["overall"], "满足")
        result = self.client.post(right["generationUrl"])
        self.assertEqual(result.status_code, 200)
        self.assertIn("5℃", result.json["sentence"])

    def test_auto_selects_operation_before_agent_tools(self):
        with (
            patch("llm.select_template", return_value=("single", ["T_Computation"])) as select,
            patch("agents.choose_steps", side_effect=[["extract_fields"], ["check_content"], ["suggest_fixes"]]),
            patch("llm.extract", return_value={}),
            patch("app.infer", return_value={"status": "consistent", "classes": []}),
        ):
            result = self.examine("设备应根据公式T=V×100计算目标温度，结果误差不超过2%。", "auto", mode="agents")
        self.assertEqual(result["templateId"], "T_Computation")
        self.assertIn("reviewer", result["plans"])
        self.assertEqual({r["id"]: r["status"] for r in result["rules"]}["P05"], "不满足")
        self.assertEqual(set(select.call_args.args[1][0]), {"id", "label", "description"})

    def test_compatibility_api_reports_a_file_mismatch_before_analysis(self):
        with patch("llm.extract", side_effect=AssertionError("Validation must not call the model")):
            aligned = self.client.post("/api/knowledge/validate", json={"selection": self.selection})
            mismatched = self.client.post("/api/knowledge/validate", json={
                "selection": {**self.selection, "rules": "business_rules.json", "templateId": "T_Sampling"},
            })
        self.assertEqual(aligned.status_code, 200)
        self.assertTrue(aligned.json["compatible"])
        self.assertEqual(mismatched.status_code, 200)
        self.assertFalse(mismatched.json["compatible"])
        self.assertEqual(mismatched.json["issues"][0]["templateId"], "T_Sampling")
        self.assertIn("business_rules.json", mismatched.json["issues"][0]["files"])

    def test_control_signal_type_checks_do_not_conflict_with_the_new_owl(self):
        text = "设备应以100ms（±2ms）为周期发送调节电压至飞控计算机，误差不超过0.5V。"
        with patch("llm.extract", return_value={}):
            result = self.examine(text, "T_ControlOutput")
        self.assertEqual(result["owl"]["status"], "consistent", result["owl"])
        self.assertEqual({r["id"]: r["status"] for r in result["rules"]}["C03"], "满足")
