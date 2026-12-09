"""Resolve registered knowledge files and validate each selected combination."""
import json
import re
from functools import lru_cache

from rdflib import Graph, Namespace, OWL, RDF, RDFS, URIRef

from domain import Workspace, SWRL
from settings import ROOT, CONFIG, asset, template_with_options

KEYS = {"templateFileId": "template", "rulesFileId": "rules", "ontologyFileId": "ontology"}
DEFAULTS = dict.fromkeys(KEYS, "send")
PRESETS = [
    {"id": "send", "label": "原发送", **DEFAULTS},
    {"id": "sampling", "label": "采样", **dict.fromkeys(KEYS, "combined")},
]
COMBINED_NS = "https://example.org/avionics/combined-requirements#"
ALTERNATE_FILES = {
    "template": "operation_templates.json",
    "rules": "operation_rules.json",
    "ontology": "requirement_model.owl",
}
CATALOG = {
    kind: {
        "send": {"path": asset(kind)},
        "combined": {"path": ROOT / "knowledge" / filename},
        **{
            key: {"path": ROOT / item["path"]}
            for key, item in CONFIG.get("knowledgeFiles", {}).get(kind, {}).items()
        },
    }
    for kind, filename in ALTERNATE_FILES.items()
}


def catalogue():
    return {
        key: [{"id": id_, "label": item["path"].name} for id_, item in CATALOG[kind].items()]
        for key, kind in KEYS.items()
    }


def selection(payload):
    selected = {}
    for key, kind in KEYS.items():
        value = payload.get(key, DEFAULTS[key])
        if not isinstance(value, str) or value not in CATALOG[kind]:
            raise ValueError(f"{key} 指定的文件未登记。")
        selected[key] = value
    return selected


def registered_path(kind, id_):
    return CATALOG[kind][id_]["path"]


@lru_cache(maxsize=16)
def _read(path, changed):
    return json.loads(path.read_text(encoding="utf8"))


def read(path):
    return _read(path, path.stat().st_mtime_ns)


def templates_for(selected):
    doc = read(registered_path("template", selected["templateFileId"]))
    return doc.get("templates", [doc])


def template_info(template):
    return {
        "id": template["id"],
        "label": template.get("label", "发送"),
        "description": template.get("classification", "将数据或报文发送至接收方。" if template["id"] == "T_Send" else ""),
        "enabled": template.get("status") != "placeholder",
    }


def add_compatibility(graph, ns, slots):
    for kind, names in (
        (OWL.Class, ("Slot", "Mention")),
        (OWL.ObjectProperty, ("hasMention", "fills", "denotes")),
        (OWL.DatatypeProperty, ("surface", "begin", "end", "followupEvidence", "stateEvidence")),
    ):
        for name in names:
            graph.add((ns[name], RDF.type, kind))
    for slot in slots:
        graph.add((ns["slot_" + slot["id"]], RDF.type, ns.Slot))


@lru_cache(maxsize=24)
def _workspace(template_path, rules_path, owl_path, stamps, template_id):
    doc = read(template_path)
    template = next(t for t in doc.get("templates", [doc]) if t["id"] == template_id)
    business = read(rules_path)
    graph = Graph().parse(owl_path)
    if business["namespace"] == COMBINED_NS:
        add_compatibility(graph, Namespace(COMBINED_NS), template["slots"])
    return Workspace(template_with_options(template), business, graph)


def resolve(selected, template_id):
    paths = tuple(registered_path(kind, selected[key]) for key, kind in KEYS.items())
    try:
        return _workspace(*paths, tuple(p.stat().st_mtime_ns for p in paths), template_id)
    except (ValueError, KeyError, OSError) as exc:
        raise ValueError(f"{paths[0].name} / {paths[1].name} / {paths[2].name}：{exc}") from exc


def available(selected):
    entries = []
    for template in templates_for(selected):
        info = template_info(template)
        if info["enabled"]:
            try:
                resolve(selected, info["id"])
            except ValueError as exc:
                info.update(enabled=False, error=str(exc))
        entries.append(info)
    return entries


def swrl_rules(graph):
    def term(value):
        if isinstance(value, URIRef):
            if (value, RDF.type, SWRL.Variable) in graph:
                return "?" + re.split(r"[/#:]", str(value))[-1]
            return re.split(r"[/#]", str(value))[-1]
        return value.n3() if value is not None else "?"

    def expression(atom):
        for predicate in (SWRL.classPredicate, SWRL.propertyPredicate, SWRL.dataRange, SWRL.builtin):
            value = graph.value(atom, predicate)
            if value is not None:
                break
        else:
            value = next((v for v in graph.objects(atom, RDF.type)), None)
        args = graph.value(atom, SWRL.arguments)
        values = list(graph.items(args)) if args is not None else [
            v for p in (SWRL.argument1, SWRL.argument2) if (v := graph.value(atom, p)) is not None
        ]
        return f"{term(value)}({', '.join(map(term, values))})"

    result = []
    for rule in graph.subjects(RDF.type, SWRL.Imp, unique=True):
        body = list(graph.items(graph.value(rule, SWRL.body)))
        head = list(graph.items(graph.value(rule, SWRL.head)))
        result.append({
            "id": str(graph.value(rule, RDFS.label) or term(rule)),
            "expression": " ∧ ".join(map(expression, body)) + " → " + " ∧ ".join(map(expression, head)),
            "heads": [term(value) for atom in head if (value := graph.value(atom, SWRL.classPredicate)) is not None],
            "headIris": [str(value) for atom in head if (value := graph.value(atom, SWRL.classPredicate)) is not None],
        })
    return sorted(result, key=lambda row: row["id"])

