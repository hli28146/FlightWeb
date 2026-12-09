"""回归检查可脱离 LLM 运行；其中推理与 OWL 导出测试实际启动 HermiT。"""

import json
import unittest
from unittest.mock import patch

from rdflib import Graph, RDF, OWL, URIRef
from app import app, examples
import domain
import knowledge_selection as knowledge
import llm


def assess(text, ctx=None, model=None):
    slots, _ = domain.evidence(text, model or {})
    graph, req, env = domain.make_instance(text, slots, ctx or {})
    rules = domain.check_business(graph, req, slots)
    return {r["id"]: r["status"] for r in rules}, graph, req, env


class BusinessTests(unittest.TestCase):
    def test_examples_and_source(self):
        expected = ({"P02"}, set(), {"Q01", "P01"})
        for example, wrong in zip(examples, expected, strict=True):
            with self.subTest(example=example["name"]):
                # Deliberately let a model mistake the receiver's port for the sender's.
                proposal = {
                    "senderPort": "RX2",
                    "receiverPort": "TX1",
                    "period": "凭空生成",
                }
                rules, graph, req, _ = assess(
                    example["text"], example["context"], proposal
                )
                self.assertEqual({k for k, v in rules.items() if v == "不满足"}, wrong)
                self.assertNotIn("待判定", rules.values())
                self.assertEqual(len(rules), 15)
                self.assertFalse(list(graph.subjects(RDF.type, OWL.Class)))
                for m in graph.objects(req, domain.NS.hasMention):
                    start = int(graph.value(m, domain.NS.begin))
                    end = int(graph.value(m, domain.NS.end))
                    self.assertEqual(
                        example["text"][start:end],
                        str(graph.value(m, domain.NS.surface)),
                    )

    def test_port_ownership(self):
        good = examples[1]
        for owner, expected in (
            ("另一个应用", "不满足"),
            (None, "待判定"),
            ("导航应用", "满足"),
        ):
            rules, *_ = assess(
                good["text"],
                {**good["context"], "portOwners": {"senderPort:TX1": owner}},
            )
            self.assertEqual(rules["P01"], expected)

    def test_topology_makes_receiver_conditional(self):
        sentence = examples[1]["text"].replace("至显示设备的接收端口RX1", "")
        for topology, expected in (
            ("multi", "不满足"),
            ("single", "不适用"),
            ("", "待判定"),
        ):
            rules, *_ = assess(
                sentence, {"topology": topology, "multiplicity": "Single"}
            )
            self.assertEqual(rules["Q10"], expected)
            self.assertEqual(rules["P02"], "不适用")

    def test_temporal_and_physical_types(self):
        good = examples[1]
        rules, *_ = assess(good["text"].replace("500ms", "0ms"), good["context"])
        self.assertEqual(rules["Q07"], "不满足")
        rules, *_ = assess(
            good["text"].replace("航迹点数据", "电压为5V的电平"), good["context"]
        )
        self.assertEqual(rules["Q02"], "不满足")
        self.assertEqual(rules["Q03"], "不满足")

    def test_linked_response_evidence(self):
        text = "当自检结束时，软件级，导航应用应从发送端口TX1按SPI协议发送状态报文。"
        ctx = {
            "complete": True,
            "responseFor": "当自检结束时",
            "responseSource": "REQ-18",
            "responseDefinition": "自条件满足至发送完成不超过20ms",
        }
        wrong, *_ = assess(text, {**ctx, "responseFor": "当状态复位时"})
        right, *_ = assess(text, ctx)
        self.assertEqual(wrong["Q05"], "不满足")
        self.assertEqual(right["Q05"], "满足")

    def test_burst_parameters(self):
        text = (
            "当自检结束时，软件级，导航应用应从发送端口TX1按SPI协议发送状态报文，"
            "每次启动连续发送3次，相邻两次发送开始事件之间的间隔4ms（±0.5ms）。"
        )
        ctx = {"complete": True, "topology": "single"}
        rules, *_ = assess(text, ctx)
        self.assertEqual(rules["Q08"], "满足")
        self.assertEqual(rules["T11"], "满足")
        short, *_ = assess(text.replace("3次", "1次"), ctx)
        self.assertEqual(short["Q08"], "不满足")


class RuleSetTests(unittest.TestCase):
    def test_selects_rules_by_template_class(self):
        selection = dict.fromkeys(knowledge.KEYS, "combined")
        sampling = knowledge.resolve(selection, "T_Sampling")
        sampling_rule = sampling.CHECKS[0][0]
        output_rule = {
            "id": "TEST_OUTPUT",
            "title": "测试控制输出规则",
            "slots": ["hasSubject"],
            "advice": "请填写主体。",
            "conditions": {
                "不满足": "NOT EXISTS { $this :hasSubject ?subject }",
                "待判定": "1 = 0",
                "不适用": "1 = 0",
            },
        }
        rule_file = {
            "namespace": str(sampling.NS),
            "ruleSets": {
                "SamplingRequirement": [sampling_rule],
                "ControlOutput": [output_rule],
            },
        }
        for template, expected in (
            (sampling.TEMPLATE, "S01"),
            ({
                "id": "T_TestControlOutput",
                "requirementClass": "ControlOutput",
                "slots": [sampling.SLOTS[0]],
                "rdfPlan": [],
            }, "TEST_OUTPUT"),
        ):
            with self.subTest(template=template["id"]):
                workspace = domain.Workspace(template, rule_file, sampling.ONTOLOGY)
                req = workspace.NS.TestRequirement
                graph = Graph()
                graph.add((req, RDF.type, workspace.NS[workspace.requirement_class]))
                results = workspace.check_business(graph, req, {})
                self.assertEqual([(r["id"], r["status"]) for r in results], [(expected, "不满足")])
        with self.assertRaisesRegex(ValueError, "Calculation.*规则"):
            domain.Workspace(
                {"id": "T_TestCalculation", "requirementClass": "Calculation", "slots": [], "rdfPlan": []},
                rule_file,
                sampling.ONTOLOGY,
            )


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.http = app.test_client()
        self.blank = {s["id"]: "" for s in domain.SLOTS}

    def test_different_error_paths(self):
        self.assertEqual(
            self.http.post("/api/analyze", json={"text": ""}).status_code, 400
        )
        with patch("llm.extract", side_effect=llm.ModelError("模型离线")):
            response = self.http.post("/api/analyze", json=examples[0])
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json["error"]["type"], "EXTRACTION_FAILED")
        with patch("llm.extract", return_value=self.blank):
            data = self.http.post(
                "/api/analyze", json={"text": "设备不得发送状态报文。"}
            ).json
        self.assertEqual(data["overall"], "待复核")
        self.assertIsNone(data["owl"])

    def test_hermit_and_export(self):
        # Only the language model is isolated in this test. The JVM and reasoner run.
        with patch("llm.extract", return_value=self.blank):
            data = self.http.post("/api/analyze", json=examples[0]).json
        self.assertEqual(data["owl"]["status"], "consistent")
        fields = {field["id"]: field for field in data["fields"]}
        self.assertIn("DataObject", fields["payload"]["individual"]["types"])
        self.assertIn("Port", fields["senderPort"]["individual"]["types"])
        self.assertNotIn("individual", fields["receiverPort"])
        self.assertIn("MissingWrittenReceiverPort", data["owl"]["classes"])
        self.assertEqual(
            next(r for r in data["rules"] if r["id"] == "P02")["status"], "不满足"
        )
        xml = self.http.get(data["exportUrl"])
        g = Graph().parse(data=xml.data, format="xml")
        self.assertIn((URIRef(data["iri"]), RDF.type, domain.NS.SendRequirement), g)
        self.assertEqual(len(list(g.subjects(RDF.type, domain.SWRL.Imp))), 3)

    def test_reasoner_failure_does_not_turn_green(self):
        with (
            patch("llm.extract", return_value=self.blank),
            patch(
                "app.infer", return_value={"status": "error", "message": "Java 超时"}
            ),
        ):
            data = self.http.post("/api/analyze", json=examples[1]).json
        self.assertEqual(data["overall"], "检查未完成")
        self.assertEqual(len(data["rules"]), 15)

if __name__ == "__main__":
    unittest.main()
