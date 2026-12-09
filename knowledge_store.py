"""装载本地知识文件，并为本次审查固定模板、规则和有效本体。"""

import json
import re
from copy import deepcopy
from dataclasses import dataclass, replace
from hashlib import sha256

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef, Variable

from domain import SWRL, Domain, local_name
from settings import ROOT, asset, template_with_options

DIRECTORY = ROOT / "knowledge"
KINDS = ("ontology", "template", "rules")
SEND_SELECTION = {
    "ontology": "ontology.owl",
    "template": "templates.json",
    "rules": "business_rules.json",
    "modules": [],
}


class KnowledgeError(ValueError):
    """可在页面直接显示的本地知识配置错误。"""


def defaults():
    return {**{kind: asset(kind).name for kind in KINDS}, "modules": []}


def _path(name):
    # Only immediate children of knowledge/ are selectable. Reject Windows drive
    # paths, UNC paths, NTFS alternate streams and symlinks before opening.
    if (
        not isinstance(name, str)
        or not name
        or name in {".", ".."}
        or re.search(r"[/\\:\x00]", name)
    ):
        raise KnowledgeError("知识库选择只接受 knowledge 目录下的文件名。")
    file = DIRECTORY / name
    if (
        file.is_symlink()
        or file.resolve().parent != DIRECTORY.resolve()
        or not file.is_file()
    ):
        raise KnowledgeError(f"本地知识文件不可用，请刷新列表并重新选择。{name}")
    return file


def _read_json(content, name):
    try:
        value = json.loads(content.decode("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise KnowledgeError(f"{name} 不是有效的 UTF-8 JSON。{exc}") from exc
    if not isinstance(value, dict):
        raise KnowledgeError(f"{name} 的根元素须为 JSON 对象。")
    return value


def _kind(name, content):
    if name.lower().endswith(".owl"):
        return "ontology"
    if name.lower().endswith(".json"):
        obj = _read_json(content, name)
        if (isinstance(obj.get("slots"), list) or isinstance(obj.get("templates"), list)):
            return "template"
        if (isinstance(obj.get("rules"), list) or isinstance(obj.get("ruleSets"), dict)):
            return "rules"
    return None


def catalog():
    """发现可用文件。未选中的文件有误时，已加载的配置仍可使用。"""
    files, errors = [], []
    for entry in sorted(DIRECTORY.iterdir(), key=lambda p: p.name.casefold()):
        if entry.suffix.lower() not in {".owl", ".json"} or not entry.is_file():
            continue
        try:
            file = _path(entry.name)
            kind = _kind(
                file.name, file.read_bytes() if file.suffix.lower() == ".json" else b""
            )
            if kind:
                files.append({"kind": kind, "name": file.name})
        except (KnowledgeError, OSError) as exc:
            errors.append({"name": entry.name, "message": str(exc)})
    return {"defaults": defaults(), "send": dict(SEND_SELECTION), "files": files, "errors": errors}


def _selection(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or set(raw) - {*KINDS, "modules", "templateId"}:
        raise KnowledgeError("请选择本体、模板、规则和可选 OWL 模块。")
    if "templateId" in raw and (not isinstance(raw["templateId"], str) or not raw["templateId"]):
        raise KnowledgeError("请选择有效的需求模板编号。")
    chosen = {**defaults(), **deepcopy(raw)}
    modules = chosen["modules"]
    if not isinstance(modules, list) or not all(
        isinstance(name, str) for name in modules
    ):
        raise KnowledgeError("modules 应是附加 OWL 文件名的列表。")
    names = [chosen["ontology"], *modules]
    if not all(isinstance(name, str) for name in names):
        raise KnowledgeError("请选择有效的本体文件名。")
    if len({name.casefold() for name in names}) != len(names):
        raise KnowledgeError("基础本体和附加模块不能重复选择同一个文件。")
    return chosen


def _owl(content, path):
    # Parse RDF/XML from bytes only. Disable document type/external entities,
    # and block owl:imports before the graph ever reaches Owlready2.
    if re.search(
        rb"<!\s*(?:DOCTYPE|ENTITY)\b", content.replace(b"\0", b""), re.IGNORECASE
    ):
        raise KnowledgeError(f"{path.name} 包含 DTD 或实体声明，请另存为标准 RDF/XML。")
    try:
        graph = Graph().parse(data=content, format="xml", publicID=path.as_uri())
    except Exception as exc:
        raise KnowledgeError(
            f"{path.name} 无法解析，请用 Protégé 保存为 RDF/XML。{exc}"
        ) from exc
    if (None, OWL.imports, None) in graph:
        raise KnowledgeError(
            f"{path.name} 包含 owl:imports，请移除导入声明并在页面选择本地模块。"
        )
    return graph


def _argument(graph, term):
    if term is None:
        raise KnowledgeError("SWRL 原子缺少参数。")
    if (term, RDF.type, SWRL.Variable) in graph:
        name = local_name(term)
        # The original ontology declares its variable as :ruleVariableR.
        return "?" + (
            name.removeprefix("ruleVariable").lower()
            if name.startswith("ruleVariable")
            else name
        )
    if isinstance(term, Literal):
        if term.datatype in {
            XSD.boolean,
            XSD.integer,
            XSD.decimal,
            XSD.double,
            XSD.float,
        }:
            return str(term)
        return term.n3()
    return local_name(term)


def _atom(graph, atom):
    kind = graph.value(atom, RDF.type)
    predicate = None
    if kind in {SWRL.ClassAtom, SWRL.DataRangeAtom}:
        prop = SWRL.classPredicate if kind == SWRL.ClassAtom else SWRL.dataRange
        predicate = graph.value(atom, prop)
        args = [graph.value(atom, SWRL.argument1)]
    elif kind == SWRL.BuiltinAtom:
        predicate = graph.value(atom, SWRL.builtin)
        args = list(graph.items(graph.value(atom, SWRL.arguments)))
    else:
        if kind in {SWRL.IndividualPropertyAtom, SWRL.DatavaluedPropertyAtom}:
            predicate = graph.value(atom, SWRL.propertyPredicate)
        elif kind in {SWRL.SameIndividualAtom, SWRL.DifferentIndividualsAtom}:
            predicate = (
                OWL.sameAs if kind == SWRL.SameIndividualAtom else OWL.differentFrom
            )
        args = [graph.value(atom, SWRL.argument1), graph.value(atom, SWRL.argument2)]
    if not isinstance(predicate, URIRef):
        raise KnowledgeError(f"SWRL 原子的谓词缺失或类型无法解析。{kind}")
    return (
        f"{local_name(predicate)}("
        + ", ".join(_argument(graph, arg) for arg in args)
        + ")"
    )


def _formulas(graph, sources):
    rows = []
    for rule in graph.subjects(RDF.type, SWRL.Imp):
        sides = []
        for prop in (SWRL.body, SWRL.head):
            start = graph.value(rule, prop, any=False)
            if start is None:
                raise KnowledgeError("SWRL 规则缺少规则体或结论。")
            sides.append(" ^ ".join(_atom(graph, atom) for atom in graph.items(start)))
        formula = " -> ".join(sides)
        # RDF/XML may use anonymous rule nodes. A content ID survives reloads.
        label = graph.value(rule, RDFS.label)
        key = str(label) if label else (
            local_name(rule)
            if isinstance(rule, URIRef)
            else "SWRL-" + sha256(formula.encode()).hexdigest()[:8]
        )
        comments = [
            value for value in graph.objects(rule, RDFS.comment)
            if isinstance(value, Literal) and str(value).strip()
        ]
        preferred = [
            value for value in comments
            if (value.language or "").lower().split("-")[0] == "zh"
        ] or [value for value in comments if not value.language] or comments
        comment = "\n".join(sorted({str(value) for value in preferred}))
        rows.append(({
            "id": key, "formula": formula, "comment": comment, "source": sources[rule],
            "iri": str(rule) if isinstance(rule, URIRef) else None,
            "rejects": any(
                graph.value(atom, SWRL.classPredicate) == OWL.Nothing
                for atom in graph.items(graph.value(rule, SWRL.head))
            ),
        }, rule))
    return sorted(rows, key=lambda entry: entry[0]["id"])


def _body_pattern(ontology, rule):
    """Translate the supported SWRL atoms into an explicit RDF graph pattern."""
    triples = []
    for atom in ontology.items(ontology.value(rule, SWRL.body)):
        kind = ontology.value(atom, RDF.type)
        first = ontology.value(atom, SWRL.argument1)
        if kind == SWRL.ClassAtom:
            predicate, second = RDF.type, ontology.value(atom, SWRL.classPredicate)
        elif kind in {SWRL.IndividualPropertyAtom, SWRL.DatavaluedPropertyAtom}:
            predicate = ontology.value(atom, SWRL.propertyPredicate)
            second = ontology.value(atom, SWRL.argument2)
        else:
            return None
        if first is None or predicate is None or second is None:
            return None
        triples.append(tuple(
            Variable(str(term)) if (term, RDF.type, SWRL.Variable) in ontology else term
            for term in (first, predicate, second)
        ))
    return triples


def _matches_facts(facts, patterns, bindings):
    if not patterns:
        return True
    pattern, *remaining = patterns
    terms = tuple(bindings.get(term) if isinstance(term, Variable) else term for term in pattern)
    for triple in facts.triples(terms):
        updated = dict(bindings)
        if all(
            not isinstance(term, Variable) or updated.setdefault(term, value) == value
            for term, value in zip(pattern, triple)
        ) and _matches_facts(facts, remaining, updated):
            return True
    return False


def add_compatibility(graph, ns, slots, evidence_properties):
    """Declare application provenance terms in the effective graph only."""
    for kind, names in (
        (OWL.Class, ("Slot", "Mention")),
        (OWL.ObjectProperty, ("hasMention", "fills", "denotes")),
        (OWL.DatatypeProperty, ("surface", "begin", "end", "followupEvidence", "stateEvidence")),
    ):
        for name in names:
            graph.add((ns[name], RDF.type, kind))
    for slot in slots:
        if not slot.get("internal"):
            graph.add((ns["slot_" + slot["id"]], RDF.type, ns.Slot))
    if not isinstance(evidence_properties, list):
        raise ValueError("workbenchEvidenceProperties 须为数据属性名称列表。")
    for name in evidence_properties:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("工作台证据属性须使用本体局部名称。")
        term = ns[name]
        incompatible = (OWL.ObjectProperty, OWL.AnnotationProperty, OWL.Class)
        if any((term, RDF.type, kind) in graph for kind in incompatible):
            raise ValueError(f"工作台证据属性 {name} 与 OWL 中的声明类型冲突。")
        graph.add((term, RDF.type, OWL.DatatypeProperty))


def rules_for(document, graph, template):
    ns = Namespace(document["namespace"])
    requirement = template.get("requirementClass", "SendRequirement")
    if (ns[requirement], RDF.type, OWL.Class) not in graph:
        existing = sorted(
            str(term) for term in graph.subjects(RDF.type, OWL.Class)
            if isinstance(term, URIRef) and local_name(term) == requirement
        )
        if existing:
            raise ValueError(f"规则 namespace 指向 {ns[requirement]}，而 OWL 中声明的是 {'、'.join(existing)}。")
        raise ValueError(f"所选本体缺少模板需求类 {ns[requirement]}。")
    parents = set(graph.transitive_objects(ns[requirement], RDFS.subClassOf))
    if "ruleSets" in document:
        rows = [
            row for parent, rules in document["ruleSets"].items()
            if ns[parent] in parents for row in rules
        ]
    else:
        if ns[document.get("requirementClass", "SendRequirement")] not in parents:
            raise ValueError(f"所选规则文件不适用于需求类 {requirement}。")
        rows = document["rules"]
    return {**document, "rules": rows}


@dataclass(frozen=True)
class Snapshot(Domain):
    selection: dict
    revision: str
    swrl: tuple
    swrl_bodies: tuple
    templates: tuple
    alternatives: dict

    def activate(self, template_id):
        domain = self.alternatives[template_id]
        return replace(self, TEMPLATE=domain.TEMPLATE, BUSINESS=domain.BUSINESS, ONTOLOGY=domain.ONTOLOGY)

    def matched_swrl(self, facts):
        return [
            row for row, pattern in zip(self.swrl, self.swrl_bodies, strict=True)
            if pattern and _matches_facts(facts, pattern, {})
        ]

    def describe(self):
        def terms(kind):
            return sorted(
                {
                    local_name(iri)
                    for iri in self.ONTOLOGY.subjects(RDF.type, kind)
                    if isinstance(iri, URIRef)
                }
            )

        return {
            "selection": deepcopy(self.selection),
            "revision": self.revision,
            "classes": terms(OWL.Class),
            "objectProperties": terms(OWL.ObjectProperty),
            "dataProperties": terms(OWL.DatatypeProperty),
            "swrl": deepcopy(list(self.swrl)),
            "rules": deepcopy(self.BUSINESS["rules"]),
            "template": deepcopy(self.TEMPLATE),
            "templates": deepcopy(list(self.templates)),
        }


def load(selection=None, *, validate_only=False):
    """Read each file once. Revision and inference are derived from the same bytes."""
    chosen = _selection(selection)
    digest = sha256(json.dumps(chosen, sort_keys=True, ensure_ascii=False).encode())
    documents = {}
    sources = {}
    graph = Graph()
    try:
        resources = [(key, chosen[key]) for key in KINDS] + [
            ("ontology", name) for name in chosen["modules"]
        ]
        for kind, name in resources:
            path = _path(name)
            content = path.read_bytes()
            if _kind(name, content) != kind:
                raise KnowledgeError(f"{name} 的内容与所选资源类型 {kind} 不匹配。")
            digest.update(sha256(content).digest())
            if kind != "ontology":
                documents[kind] = _read_json(content, name)
                continue
            incoming = _owl(content, path)
            rules = set(incoming.subjects(RDF.type, SWRL.Imp))
            if name != chosen["ontology"]:
                if rules & sources.keys():
                    raise KnowledgeError(f"附加模块 {name} 含有重复的 SWRL 规则 IRI。")
                # HermiT receives one merged ontology with the primary document's header.
                for header in list(incoming.subjects(RDF.type, OWL.Ontology)):
                    incoming.remove((header, None, None))
            sources.update(dict.fromkeys(rules, name))
            graph += incoming
        doc = documents["template"]
        templates = doc.get("templates", [doc])
        alternatives = {}
        catalog_entries = []
        ids = set()
        for item in templates:
            template_id = item["id"]
            if not isinstance(template_id, str) or not template_id or template_id in ids or template_id == "auto":
                raise KnowledgeError("模板编号须为唯一且非空的字符串。")
            ids.add(template_id)
            info = {
                "id": template_id,
                "label": item.get("label", "发送"),
                "description": item.get("classification", ""),
                "enabled": False,
            }
            catalog_entries.append(info)
            if item.get("status") == "placeholder":
                continue
            try:
                template = template_with_options(item)
                business = rules_for(documents["rules"], graph, template)
                ontology = Graph() + graph
                add_compatibility(
                    ontology, Namespace(business["namespace"]), template["slots"],
                    business.get("workbenchEvidenceProperties", []),
                )
                domain = Domain(template, business, ontology)
                domain.validate()
                alternatives[template_id] = domain
                info["enabled"] = True
            except (ValueError, KeyError, TypeError) as exc:
                info["error"] = str(exc)
        selected = chosen.get("templateId")
        if selected in (None, "auto"):
            selected = next(iter(alternatives), None)
        formulas = tuple(_formulas(graph, sources))
        issues = [
            {"templateId": item["id"], "files": [chosen[key] for key in KINDS] + chosen["modules"],
             "message": item["error"]}
            for item in catalog_entries if item.get("error")
        ]
        available = selected in alternatives
        if not available and not any(item["templateId"] == selected for item in issues):
            issues.append({
                "templateId": selected, "files": [chosen["template"]],
                "message": "所选模板尚未配置、未登记或没有可用的规则组合。",
            })
        if validate_only:
            return {
                "compatible": available, "selection": chosen, "templates": catalog_entries,
                "selectedTemplateId": selected if available else None, "issues": issues,
                "revision": digest.hexdigest()[:16],
            }
        if not available:
            relevant = [item["message"] for item in issues if selected in (None, item["templateId"])]
            raise KnowledgeError("；".join(dict.fromkeys(relevant)))
        domain = alternatives[selected]
        return Snapshot(
            domain.TEMPLATE, domain.BUSINESS, domain.ONTOLOGY, chosen,
            digest.hexdigest()[:16], tuple(row for row, _ in formulas),
            tuple(_body_pattern(graph, rule) for _, rule in formulas),
            tuple(catalog_entries), alternatives,
        )
    except KnowledgeError:
        raise
    except Exception as exc:
        raise KnowledgeError(
            f"本体、需求模板或规则不兼容，请核对所选文件。{exc}"
        ) from exc
