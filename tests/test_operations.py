import json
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
                         {"T_Sampling", "T_ControlOutput", "T_Computation", "T_CommandStorage"})

    def test_sampling_missing_accuracy_blocks_generation_but_deferred_rules_do_not(self):
        fake_inference = {"status": "consistent", "classes": []}
        with patch("llm.extract", return_value={}), patch("app.infer", return_value=fake_inference):
            missing = self.examine(self.sample.replace("，误差不超过5℃", ""), "T_Sampling")
            self.assertEqual(self.client.post(missing["exportUrl"].replace("/export/", "/generate/")).status_code, 409)
            right = self.examine(self.sample, "T_Sampling")
        self.assertEqual({r["id"]: r["status"] for r in missing["rules"]}["S03"], "不满足")
        self.assertNotIn("S06", {r["id"] for r in right["rules"]})
        self.assertNotIn("待判定", {r["status"] for r in right["rules"]})
        self.assertNotIn("operator", {f["id"] for f in right["fields"]})
        self.assertNotIn("slot_operator>", right["turtle"])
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
        statuses = {r["id"]: r["status"] for r in result["rules"]}
        self.assertEqual(statuses["P05"], "不满足")
        self.assertEqual(statuses["P02"], "不满足")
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

    def test_interactive_review_pauses_and_uses_corrected_fields(self):
        text = self.sample.replace("，误差不超过5℃", "")
        context = {
            "followupFor": "设备表面温度", "followupSource": "REQ-18", "followupDefinition": "更新温度状态位",
        }
        with (
            patch("llm.extract", return_value=(
                {"hasData": "设备表面温度"}, {"hasData": "DataObject"},
            )) as extract,
            patch("app.infer", return_value={"status": "consistent", "classes": []}) as infer,
        ):
            with self.client.post("/api/analyze/stream", json={
                "text": text, "context": context, "mode": "direct", "interactive": True,
                "selection": {**self.selection, "templateId": "T_Sampling"},
            }) as response:
                events = [json.loads(line) for line in response.data.splitlines()]
            self.assertEqual(events[-1]["type"], "field_review")
            data = next(f for f in events[-1]["fields"] if f["id"] == "hasData")
            self.assertEqual(data["suggestedType"], "DataObject")
            infer.assert_not_called()
            url = events[-1]["confirmUrl"]
            self.assertEqual(self.client.post(url, json={"fields": {"unknown": "5℃"}}).status_code, 422)
            self.assertEqual(self.client.post(url, json={"fields": {}}).status_code, 422)
            with self.client.post(url, json={
                "fields": {"hasAccuracy": "5℃"},
                "fieldTypes": {"hasData": "PhysicalQuantity"},
                "requirementLevel": "DeviceRequirement",
            }) as response:
                events = [json.loads(line) for line in response.data.splitlines()]
            extract.assert_called_once()
            infer.assert_called_once()
        result = events[-1]["result"]
        self.assertIn("5℃", result["sentence"])
        data = next(f for f in result["fields"] if f["id"] == "hasData")
        self.assertIn("PhysicalQuantity", data["individual"]["types"])
        self.assertNotIn("DataObject", data["individual"]["types"])
        field = next(f for f in result["fields"] if f["id"] == "hasAccuracy")
        self.assertEqual(field["evidence"]["source"], "人工补充")
        self.assertNotIn("start", field["evidence"])
        self.assertTrue(any(e.get("node") == "generate" and e["status"] == "done" for e in events))
        self.assertEqual(self.client.post(url, json={"fields": {}}).status_code, 404)

    def test_sampling_exposes_rule_formulas_even_without_new_requirement_types(self):
        with patch("llm.extract", return_value={}), patch("app.infer", return_value={
            "status": "consistent", "classes": ["AtomicRequirement", "Requirement"],
        }):
            complete = self.examine(self.sample, "T_Sampling")["owl"]
            missing = self.examine(self.sample.replace("，误差不超过5℃", ""), "T_Sampling")["owl"]
        self.assertEqual(complete["conclusions"], [])
        self.assertIn("R06", {rule["id"] for rule in complete["matchedRules"]})
        self.assertNotIn("R06", {rule["id"] for rule in missing["matchedRules"]})
        self.assertIn("hasAccuracy", next(rule["formula"] for rule in missing["rules"] if rule["id"] == "R06"))

    def test_owl_field_paths_and_storage_are_available(self):
        from rdflib import Graph, RDF, URIRef
        from knowledge_store import load

        kb = load(self.selection)
        self.assertEqual(set(kb.alternatives), {"T_Sampling", "T_ControlOutput", "T_Computation", "T_CommandStorage"})
        for model in kb.alternatives.values():
            slots = {slot["id"]: slot for slot in model.SLOTS if not slot.get("internal")}
            self.assertNotIn("hasObject", slots)
            self.assertEqual(slots["hasTrigger"]["path"], ["hasTrigger"])
            self.assertEqual(slots["hasPeriod"]["path"], ["hasTrigger", "hasPeriod"])
        text = "设备应以100ms（±2ms）为周期接收状态报文并存储状态记录。"
        with patch("llm.extract", return_value={}):
            result = self.examine(text, "T_CommandStorage")
        self.assertEqual(result["sentence"], text)
        graph = Graph().parse(data=result["turtle"], format="turtle")
        req = URIRef(result["iri"])
        self.assertEqual(result["requirement"]["level"]["id"], "DeviceRequirement")
        self.assertIn((req, RDF.type, kb.NS.CommandStorage), graph)
        self.assertIn((graph.value(req, kb.NS.receives), RDF.type, kb.NS.InputData), graph)
        self.assertIn((graph.value(req, kb.NS.stores), RDF.type, kb.NS.StoredEntity), graph)
