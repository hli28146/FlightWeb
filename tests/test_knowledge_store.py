"""本地资源切换、请求隔离和真实 HermiT 的回归测试。"""

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rdflib import OWL, RDF, BNode, Graph, Namespace
from rdflib.collection import Collection

import knowledge_store as store
from domain import SWRL
from inference import infer


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name in ("ontology.owl", "templates.json", "business_rules.json"):
            shutil.copyfile(store.DIRECTORY / name, self.folder / name)
        defaults = patch.object(store, "defaults", return_value=dict(store.SEND_SELECTION))
        defaults.start()
        self.addCleanup(defaults.stop)
        override = patch.object(store, "DIRECTORY", self.folder)
        override.start()
        self.addCleanup(override.stop)
        business = json.loads((self.folder / "business_rules.json").read_text("utf8"))
        business["rules"] = [row for row in business["rules"] if row["id"] == "P02"]
        self.business = business
        self.selection = {"rules": "接收端.json"}
        self.save_rules()

    def save_rules(self):
        (self.folder / self.selection["rules"]).write_text(
            json.dumps(self.business, ensure_ascii=False), "utf8"
        )

    def case(self, kb):
        sample = kb.TEMPLATE["examples"][0]
        spans, _ = kb.evidence(sample["text"], {})
        graph, req, _ = kb.make_instance(sample["text"], spans, sample["context"])
        return graph, req, spans

    def test_refresh_keeps_previous_run_isolated(self):
        self.assertIn(
            {"kind": "rules", "name": "接收端.json"}, store.catalog()["files"]
        )
        original = store.load(self.selection)
        self.business["rules"][0]["conditions"]["不满足"] = "false"
        self.save_rules()
        updated = store.load(self.selection)
        self.assertNotEqual(original.revision, updated.revision)
        graph, req, spans = self.case(original)
        args = (graph, req, spans)
        self.assertEqual(
            original.check_business(*args, rule_ids=["P02"])[0]["status"], "不满足"
        )
        self.assertEqual(updated.check_business(*args)[0]["status"], "满足")
        self.assertEqual(updated.check_business(*args, rule_ids=[]), [])
        with self.assertRaisesRegex(ValueError, "未知业务规则"):
            original.check_business(*args, rule_ids=["P01"])
        description = original.describe()
        description["template"]["slots"].clear()
        self.assertEqual(len(original.SLOTS), 19)
        self.assertIn(
            "MissingWrittenReceiverPort(?r)", description["swrl"][1]["formula"]
        )

    def test_local_module_is_loaded_and_used_for_classification(self):
        ns = Namespace(self.business["namespace"])
        auxiliary = Namespace("https://example.org/extension/")
        graph = Graph()
        graph.add((ns.DemoModule, RDF.type, OWL.Ontology))
        graph.add((auxiliary.SelectedModuleWorked, RDF.type, OWL.Class))
        graph.add((ns.extraRule, RDF.type, SWRL.Imp))
        graph.add((ns.x, RDF.type, SWRL.Variable))
        for side, predicate in (
            (SWRL.body, ns.SendRequirement),
            (SWRL.head, auxiliary.SelectedModuleWorked),
        ):
            atom, elements = BNode(), BNode()
            graph.add((atom, RDF.type, SWRL.ClassAtom))
            graph.add((atom, SWRL.classPredicate, predicate))
            graph.add((atom, SWRL.argument1, ns.x))
            Collection(graph, elements, [atom])
            graph.add((ns.extraRule, side, elements))
        module = self.folder / "附加规则.owl"
        graph.serialize(module, format="xml")
        kb = store.load({**self.selection, "modules": [module.name]})
        module.unlink()  # 当前快照在磁盘变更后仍要可推理。
        self.assertEqual(len(kb.describe()["swrl"]), 4)
        self.assertEqual(
            next(rule["source"] for rule in kb.swrl if rule["id"] == "extraRule"),
            module.name,
        )
        self.assertIn("SelectedModuleWorked", kb.SWRL_HEADS)
        facts, req, _ = self.case(kb)
        output = infer(facts, req, ontology=kb.ONTOLOGY)
        self.assertEqual(output["status"], "consistent", output)
        self.assertIn("SelectedModuleWorked", output["classes"])
        self.assertNotIn("SelectedModuleWorked", store.load(self.selection).SWRL_HEADS)

    def test_bad_paths_shapes_and_duplicate_modules(self):
        for chosen in (
            {"template": "../config.json"},
            {"rules": "templates.json"},
            {"ontology": "templates.json"},
            {"modules": ["ontology.owl"]},
            {"modules": "ontology.owl"},
            {"rules": None},
            {"unsupported": "path"},
        ):
            with self.subTest(chosen=chosen), self.assertRaises(store.KnowledgeError):
                store.load(chosen)

    def test_reject_remote_lookups_before_execution(self):
        ns = Namespace(self.business["namespace"])
        graph = Graph()
        graph.add((ns.Demo, OWL.imports, ns.RemoteOntology))
        module = self.folder / "imports.owl"
        graph.serialize(module, format="xml")
        with self.assertRaisesRegex(store.KnowledgeError, "imports"):
            store.load({**self.selection, "modules": [module.name]})
        self.business["rules"][0]["conditions"]["不满足"] = (
            "EXISTS { SERVICE <https://example.invalid/> { ?s ?p ?o } }"
        )
        self.save_rules()
        with self.assertRaisesRegex(store.KnowledgeError, "SERVICE"):
            store.load(self.selection)


if __name__ == "__main__":
    unittest.main()
