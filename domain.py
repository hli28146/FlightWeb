"""模板证据定位、RDF 实例投影和业务校验。每条工作流绑定自己的知识快照。"""

import hashlib
import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property, lru_cache
from threading import RLock

from rdflib import OWL, RDF, RDFS, Graph, Literal, Namespace, URIRef
from rdflib.paths import Path
from rdflib.namespace import split_uri
from rdflib.plugins.sparql import prepareQuery

SWRL = Namespace("http://www.w3.org/2003/11/swrl#")
LEVELS = {
    "SystemRequirement": "System",
    "DeviceRequirement": "Device",
    "SoftwareRequirement": "Software",
    "SoftwareHighLevelRequirement": "Software",
    "SoftwareLowLevelRequirement": "Software",
    "HardwareRequirement": "Hardware",
}
_PARSE_LOCK = RLock()


def local_name(iri):
    """Return the same class identifier for display and HermiT, including slash IRIs."""
    try:
        return str(split_uri(iri)[1])
    except ValueError:
        return str(iri)


def _local_expression(node, ontology, namespace):
    """Validate local SPARQL and the ontology terms it references."""
    if isinstance(node, URIRef) and str(node).startswith(namespace):
        if not any(ontology.triples((node, None, None))):
            raise ValueError(f"所选本体未声明 {node}")
    elif isinstance(node, dict):
        if getattr(node, "name", None) in {"ServiceGraphPattern", "DatasetClause"}:
            raise ValueError("业务规则仅支持本次实例图，禁止 SERVICE 或远程数据集")
        for item in node.values():
            _local_expression(item, ontology, namespace)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _local_expression(item, ontology, namespace)
    elif isinstance(node, Path):
        _local_expression(list(vars(node).values()), ontology, namespace)


def test(cond, env):
    if isinstance(cond, bool):
        return cond
    if isinstance(cond, str):
        value = env.get(cond)
        if isinstance(value, bool):
            return value
        return value is not None and value != ""
    op, args = next(iter(cond.items()))
    if op == "all":
        return all(test(c, env) for c in args)
    if op == "any":
        return any(test(c, env) for c in args)
    if op == "not":
        return not test(args, env)
    if op == "eq":
        return env.get(args[0]) == args[1]
    if op == "same":
        return bool(env.get(args[0])) and env.get(args[0]) == env.get(args[1])
    if op == "matches":
        return bool(re.search(args[1], str(env.get(args[0], ""))))
    raise ValueError("未知模板条件 " + op)


@dataclass(frozen=True)
class Domain:
    """Only request-owned objects are referenced. ABox construction never edits ONTOLOGY."""

    TEMPLATE: dict
    BUSINESS: dict
    ONTOLOGY: Graph

    @cached_property
    def NS(self):
        return Namespace(self.BUSINESS["namespace"])

    @cached_property
    def requirement_class(self):
        name = self.TEMPLATE.get("requirementClass", "SendRequirement")
        if not isinstance(name, str) or not re.fullmatch(r"[^\W\d][\w-]*", name):
            raise ValueError("需求类必须是有效的本体局部名称。")
        return name

    @cached_property
    def SLOTS(self):
        return self.TEMPLATE["slots"]

    @cached_property
    def PREFIX(self):
        return (
            f"PREFIX : <{self.NS}>\nPREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"
        )

    @cached_property
    def SWRL_HEADS(self):
        graph = self.ONTOLOGY
        return frozenset(
            local_name(c)
            for rule in graph.subjects(RDF.type, SWRL.Imp)
            for head in graph.objects(rule, SWRL.head)
            for atom in graph.items(head)
            for c in graph.objects(atom, SWRL.classPredicate)
        )

    @cached_property
    def level_choices(self):
        if not self.TEMPLATE.get("owlFieldModel"):
            return []
        return [
            {"id": key, "label": self.owl_label(self.NS[key])}
            for key in LEVELS
            if (self.NS[key], RDF.type, OWL.Class) in self.ONTOLOGY
        ]

    def owl_label(self, iri):
        return str(next(
            (label for label in self.ONTOLOGY.objects(iri, RDFS.label) if label.language == "zh"),
            local_name(iri),
        ))

    @cached_property
    def field_type_choices(self):
        choices = {}
        for slot in self.SLOTS:
            if slot.get("internal"):
                continue
            parents = [(self.NS[slot["valueType"]], 0)]
            seen = set()
            options = []
            while parents:
                term, depth = parents.pop()
                if term in seen:
                    continue
                seen.add(term)
                options.append({"id": local_name(term), "label": self.owl_label(term), "depth": depth})
                children = sorted(
                    child for child in self.ONTOLOGY.subjects(RDFS.subClassOf, term)
                    if isinstance(child, URIRef) and child != OWL.Nothing
                    and (child, RDF.type, OWL.Class) in self.ONTOLOGY
                    and child == self.NS[local_name(child)]
                )
                parents.extend((child, depth + 1) for child in reversed(children))
            if len(options) > 1:
                choices[slot["id"]] = options
        return choices

    def field_nodes(self, graph, req, slot):
        nodes = {req}
        for name in slot.get("path") or [slot["id"]]:
            nodes = {
                obj for node in nodes for obj in graph.objects(node, self.NS[name])
                if isinstance(obj, URIRef)
            }
        kinds = {self.NS[option["id"]] for option in self.field_type_choices.get(slot["id"], [])}
        if kinds:
            nodes = {node for node in nodes if any(kind in kinds for kind in graph.objects(node, RDF.type))}
        return nodes

    def requirement_level(self, text, spans):
        if not self.level_choices:
            return ""
        for choice in sorted(self.level_choices, key=lambda item: -len(item["label"])):
            label = re.escape(choice["label"])
            short = re.escape(choice["label"].removesuffix("需求"))
            if re.match(rf"^(?:{label}|{short}级(?:需求)?)\s*[：:，,]", text):
                return choice["id"]
        subject = spans.get("hasSubject", {}).get("text")
        return next(
            (key for key, kind in LEVELS.items() if self.owl_label(self.NS[kind]) == subject),
            "",
        )

    def field_group(self, field):
        path = field.get("path", [])
        if len(path) < 2:
            return ""
        if path[0] == "hasTrigger":
            return self.owl_label(self.NS.TimeTrigger)
        return next((slot["label"] for slot in self.SLOTS if slot["id"] == path[0]), "")

    @cached_property
    def VOCAB(self):
        vocab = {}
        for slot in self.SLOTS:
            key = slot["id"]
            if not all(
                isinstance(slot[name], str) and slot[name].strip()
                for name in ("id", "label", "valueType", "definition", "presence")
            ):
                raise ValueError("模板槽位需要名称、标识、类型、定义和出现条件")
            if key in vocab:
                raise ValueError(f"模板中重复的槽位编号 {key}")
            prop_range = self.ONTOLOGY.value(self.NS[key], RDFS.range)
            vocab[key] = {
                "type": local_name(prop_range) if prop_range else slot["valueType"],
                "说明": slot["definition"],
            }
            if not slot.get("internal") and (self.NS["slot_" + key], RDF.type, self.NS.Slot) not in self.ONTOLOGY:
                raise ValueError("请先在本体声明模板槽位 slot_" + key)
            for pattern in slot.get("patterns", []):
                if "v" not in re.compile(pattern).groupindex:
                    raise ValueError(f"槽位 {key} 的定位模式缺少命名捕获组 v")
            for field in ("reject", "validate", "contextPattern"):
                if slot.get(field):
                    re.compile(slot[field])
        return vocab

    @cached_property
    def CHECKS(self):
        checks = []
        ids = set()
        for row in self.BUSINESS["rules"]:
            rid = row["id"]
            if not isinstance(row.get("title"), str) or not isinstance(
                row.get("advice"), str
            ):
                raise TypeError(f"业务规则 {rid} 需要标题和修订提示")
            if rid in ids:
                raise ValueError(f"业务规则编号重复 {rid}")
            ids.add(rid)
            overlaps = row.get("overlaps", {})
            if not isinstance(overlaps, dict) or not all(
                isinstance(message, str) and message.strip()
                for message in overlaps.values()
            ):
                raise ValueError(f"规则 {rid} 的重合判定须使用本体规则标识和问题说明。")
            unknown = set(row["slots"]) - self.VOCAB.keys()
            if unknown:
                raise ValueError(
                    f"规则 {rid} 引用了未定义的槽位 " + ", ".join(sorted(unknown))
                )
            queries = {}
            for state in ("不满足", "待判定", "不适用"):
                try:
                    clause = row["conditions"][state]
                    # RDFLib 7.1 drops a bare FILTER(false) while translating its
                    # algebra. Keep a boolean expression even for constant branches.
                    statement = (
                        self.PREFIX
                        + f"ASK WHERE {{ ?r a :{self.requirement_class} . FILTER(("
                        + clause.replace("$this", "?r")
                        + ") && true) }"
                    )
                    # The RDFLib grammar is global. Evaluation uses freshly compiled,
                    # per-snapshot expressions because RDFLib stores mutable contexts.
                    with _PARSE_LOCK:
                        query = prepareQuery(statement)
                    _local_expression(query.algebra, self.ONTOLOGY, str(self.NS))
                    queries[state] = query
                except Exception as exc:
                    raise ValueError(
                        f"业务规则 {rid} 的“{state}”条件无效。{exc}"
                    ) from exc
            checks.append((row, queries))
        return tuple(checks)

    def validate(self):
        if (self.NS[self.requirement_class], RDF.type, OWL.Class) not in self.ONTOLOGY:
            raise ValueError(f"所选本体未声明需求类 {self.requirement_class}")
        for key, kind in {
            "surface": str,
            "notation": dict,
            "triggerVariants": list,
            "scope": dict,
            "ruleConclusions": dict,
            "nodeIdentity": dict,
            "derivations": list,
            "rdfPlan": list,
            "units": dict,
            "excludedValues": list,
        }.items():
            if not isinstance(self.TEMPLATE.get(key), kind):
                raise ValueError(f"需求模板中 {key} 缺失或类型错误")
        for example in self.TEMPLATE.get("examples", []):
            if not isinstance(example.get("text"), str) or not isinstance(
                example.get("context", {}), dict
            ):
                raise ValueError("模板示例需要原文及有效的上下文")
        for item in self.TEMPLATE["triggerVariants"]:
            if not item.get("id") or not item.get("surface"):
                raise ValueError("每个场景需要模板编号和表达式")
        for pattern in ("negative", "ambiguous", "notSend"):
            re.compile(self.TEMPLATE["scope"][pattern])
        if self.TEMPLATE["scope"]["operator"] not in self.VOCAB:
            raise ValueError("操作词未映射到已定义的模板槽位")
        if not self.VOCAB:
            raise ValueError("模板至少应包含一个槽位")
        for projection in self.TEMPLATE["rdfPlan"]:
            for _, predicate, target in projection["triples"]:
                if predicate == "a":
                    if (
                        not target.startswith(":")
                        or (self.NS[target[1:]], RDF.type, OWL.Class)
                        not in self.ONTOLOGY
                    ):
                        raise ValueError("rdfPlan 使用了未声明的本体类 " + target)
                elif predicate != "label" and not any(
                    (self.NS[predicate], RDF.type, kind) in self.ONTOLOGY
                    for kind in (
                        OWL.ObjectProperty,
                        OWL.DatatypeProperty,
                        OWL.AnnotationProperty,
                    )
                ):
                    raise ValueError("rdfPlan 使用了未声明的本体属性 " + predicate)
        if self.TEMPLATE.get("owlFieldModel"):
            for slot in (*self.SLOTS, *self.TEMPLATE.get("derivedFields", [])):
                if slot.get("internal"):
                    continue
                path = slot.get("path")
                if not isinstance(path, list) or not path or path[-1] != slot["id"]:
                    raise ValueError(f"字段 {slot['id']} 缺少 OWL 属性路径。")
                domain = self.NS[self.requirement_class]
                for name in path:
                    prop = self.NS[name]
                    parent = self.ONTOLOGY.value(prop, RDFS.domain)
                    if (
                        (prop, RDF.type, OWL.ObjectProperty) not in self.ONTOLOGY
                        or domain is None or parent is None
                        or (
                            parent not in self.ONTOLOGY.transitive_objects(domain, RDFS.subClassOf)
                            and domain not in self.ONTOLOGY.transitive_objects(parent, RDFS.subClassOf)
                        )
                    ):
                        raise ValueError(f"字段 {slot['id']} 的属性路径与 OWL 不兼容。")
                    domain = self.ONTOLOGY.value(prop, RDFS.range)
                kind = self.NS[slot["valueType"]]
                if domain not in self.ONTOLOGY.transitive_objects(kind, RDFS.subClassOf):
                    raise ValueError(f"字段 {slot['id']} 的类型和 OWL 值域不兼容。")
        if not self.CHECKS and self.requirement_class not in self.BUSINESS.get("ruleSets", {}):
            raise ValueError("业务规则文件中没有可执行的规则")

    def evidence(self, text, proposals):
        """Reject fabricated text. Known grammar anchors disambiguate repeated words."""
        found, rejected = {}, []
        for slot in self.SLOTS:
            key = slot["id"]
            candidate = proposals.get(key, "").strip()
            match = None
            for pattern in slot.get("patterns", []):
                for hit in re.finditer(pattern, text):
                    if self.acceptable(hit["v"], slot):
                        match = (hit["v"], hit.start("v"))
                        break
                if match:
                    break
            model_ok = candidate in text and self.acceptable(candidate, slot)
            if match:
                value, pos = match
                source = (
                    "模型与原文定位" if model_ok and candidate == value else "原文定位"
                )
            elif model_ok and text.count(candidate) == 1:
                value, pos, source = candidate, text.index(candidate), "模型抽取"
            else:
                if candidate and candidate not in self.TEMPLATE["excludedValues"]:
                    rejected.append({"field": key, "candidate": candidate})
                continue
            found[key] = {
                "text": value,
                "start": pos,
                "end": pos + len(value),
                "source": source,
            }
        # A shared numeric span cannot silently fill unrelated temporal parameters.
        for slot in self.SLOTS:
            key = slot["id"]
            if key in found and found[key]["source"] == "模型抽取":
                anchor = slot.get("contextPattern")
                if anchor and not re.search(anchor, text):
                    rejected.append({"field": key, "candidate": found.pop(key)["text"]})
        # A single text occurrence cannot witness both roles. Keep independent explicit
        # declarations, including identically named ports at different positions.
        for left, right in self.TEMPLATE.get("disjointEvidence", []):
            if left not in found or right not in found:
                continue
            a, b = found[left], found[right]
            if a["start"] < b["end"] and b["start"] < a["end"]:
                for key in (left, right):
                    if found[key]["source"] == "模型抽取":
                        rejected.append(
                            {"field": key, "candidate": found.pop(key)["text"]}
                        )
        return found, rejected

    def acceptable(self, value, slot):
        return (
            bool(value)
            and value not in self.TEMPLATE["excludedValues"]
            and len(value) <= 180
            and (not slot.get("reject") or not re.search(slot["reject"], value))
            and (not slot.get("validate") or bool(re.search(slot["validate"], value)))
        )

    def enrich(self, env, ctx, spec):
        """Interpret extraction transformations stored with the template (never eval code)."""
        for dest, op, args in spec:
            if op == "condition":
                env[dest] = test(args, env)
            elif op == "choose":
                for cond, value in args:
                    if test(cond, env):
                        env[dest] = (
                            env.get(value[1:])
                            if isinstance(value, str) and value.startswith("@")
                            else value
                        )
                        break
            elif op == "classify":
                for pat, label in args[1]:
                    if re.search(pat, str(env.get(args[0], ""))):
                        env[dest] = label
                        break
            elif op in ("quantity", "number", "capture"):
                for source, pattern in args:
                    m = re.search(pattern, str(env.get(source, "")))
                    if m:
                        if op == "quantity":
                            env[dest + ".n"] = Decimal(m["n"])
                            env[dest + ".u"] = self.TEMPLATE["units"].get(
                                m["u"], m["u"]
                            )
                        elif op == "number":
                            env[dest + ".n"] = int(m["n"])
                        else:
                            env[dest] = m["v"]
                        break
            elif op == "owner":
                port, party = args
                if env.get(port):
                    # Unknown owner is deliberately distinct from an omitted catalogue override.
                    env[dest] = ctx.get("portOwners", {}).get(
                        port + ":" + env[port], env.get(party)
                    )
            else:
                raise ValueError("未知模板变换 " + op)

    def make_instance(self, text, spans, ctx, field_types=None):
        key = "R_" + uuid.uuid4().hex[:10]
        env = {
            "key": key,
            "text": text,
            "completeParse": True,
            **{k: m["text"] for k, m in spans.items()},
        }
        env.update({"ctx." + k: v for k, v in ctx.items()})
        env.setdefault("ctx.complete", False)
        for slot in self.SLOTS:
            env["seen." + slot["id"]] = slot["id"] in spans
        self.enrich(env, ctx, self.TEMPLATE["derivations"])
        if (
            ctx.get("topology")
            and env.get("textTopology")
            and ctx["topology"] != env["textTopology"]
        ):
            env["completeParse"] = False
        g = Graph()
        g.bind("s", self.NS)

        def resolve(term):
            prefix, name = term[0], term[1:]
            if prefix == ":":
                return self.NS[name]
            if prefix == "=":
                return Literal(name)
            if prefix == "@":
                return Literal(env[name])
            if prefix != "#":
                raise ValueError(term)
            group = self.TEMPLATE["nodeIdentity"].get(name)
            if group and env.get(name):
                name = group + "_" + hashlib.sha256(env[name].encode()).hexdigest()[:12]
            return self.NS[key + "_" + name]

        for step in self.TEMPLATE["rdfPlan"]:
            if not test(step["when"], env):
                continue
            for subj, p, obj in step["triples"]:
                prop = {"a": RDF.type, "label": RDFS.label}.get(p, self.NS[p])
                g.add((resolve(subj), prop, resolve(obj)))
        req = resolve("#requirement")
        if self.level_choices:
            level = ctx.get("requirementLevel", self.requirement_level(text, spans))
            if level and level not in {item["id"] for item in self.level_choices}:
                raise ValueError("需求层级须使用当前 OWL 中定义的类。")
            if level:
                g.add((req, RDF.type, self.NS[level]))
                if level in {"SoftwareHighLevelRequirement", "SoftwareLowLevelRequirement"}:
                    g.add((req, RDF.type, self.NS.SoftwareRequirement))
        if field_types:
            slot_by_id = {slot["id"]: slot for slot in self.SLOTS}
            for key, choice in field_types.items():
                slot = slot_by_id[key]
                nodes = self.field_nodes(g, req, slot)
                if len(nodes) != 1:
                    raise ValueError(f"请先明确「{slot['label']}」对应的值，再选择其类型。")
                node = next(iter(nodes))
                selected = self.NS[choice]
                for option in self.field_type_choices[key][1:]:
                    kind = self.NS[option["id"]]
                    if kind not in self.ONTOLOGY.transitive_objects(selected, RDFS.subClassOf):
                        g.remove((node, RDF.type, kind))
                g.add((node, RDF.type, selected))
        for slot in self.SLOTS:
            k = slot["id"]
            if slot.get("internal") or k not in spans:
                continue
            item = spans[k]
            mention = self.NS[key + "_mention_" + k]
            g.add((mention, RDF.type, self.NS.Mention))
            g.add((req, self.NS.hasMention, mention))
            for p, v in [
                ("surface", Literal(item["text"])),
                ("fills", self.NS["slot_" + k]),
            ]:
                g.add((mention, self.NS[p], v))
            if "start" in item:
                g.add((mention, self.NS.begin, Literal(item["start"])))
                g.add((mention, self.NS.end, Literal(item["end"])))
            obj = g.value(req, self.NS[k])
            if obj is None and (resolve("#" + k), RDF.type, None) in g:
                obj = resolve("#" + k)
            if obj is not None:
                g.add((mention, self.NS.denotes, obj))
        for prop, stem, slot in (
            ("followupEvidence", "followup", "hasData"),
            ("stateEvidence", "state", "hasTrigger"),
        ):
            if (self.NS[prop], RDF.type, OWL.DatatypeProperty) not in self.ONTOLOGY:
                continue
            if stem == "state" and ctx.get("stateKind") != "internal":
                continue
            target = spans.get(slot, {}).get("text")
            source = ctx.get(stem + "Source")
            definition = ctx.get(stem + "Definition")
            if target and target == ctx.get(stem + "For") and source and definition:
                g.add((req, self.NS[prop], Literal(source + " " + definition)))
        return g, req, env

    def check_business(self, graph, req, spans, rule_ids=None):
        results = []
        labels = {s["id"]: s["label"] for s in self.SLOTS}
        selected = None if rule_ids is None else set(rule_ids)
        if selected is not None:
            unknown = selected - {r["id"] for r, _ in self.CHECKS}
            if unknown:
                raise ValueError("未知业务规则 " + "、".join(sorted(unknown)))
        for rule, queries in self.CHECKS:
            if selected is not None and rule["id"] not in selected:
                continue
            status = "满足"
            for state in ("不满足", "待判定", "不适用"):
                if graph.query(queries[state], initBindings={"r": req}).askAnswer:
                    status = state
                    break
            missing = [labels.get(k, k) for k in rule["slots"] if k not in spans]
            advice = rule["advice"].replace(
                "{missing}", "、".join(missing) or "发送要素"
            )
            results.append(
                {
                    "id": rule["id"],
                    "title": rule["title"],
                    "status": status,
                    "fields": rule["slots"],
                    "advice": advice if status in ("不满足", "待判定") else "",
                    **({"overlaps": rule["overlaps"]} if rule.get("overlaps") else {}),
                }
            )
        return results


# Older notebooks and callers imported the default vocabulary and functions directly.
# Dynamic requests instead resolve a selection explicitly through knowledge_store.load.
@lru_cache(maxsize=1)
def _default():
    from knowledge_store import SEND_SELECTION, load

    return load(SEND_SELECTION)


def __getattr__(name):
    if name in {
        "TEMPLATE",
        "BUSINESS",
        "NS",
        "ONTOLOGY",
        "SWRL_HEADS",
        "SLOTS",
        "PREFIX",
        "CHECKS",
        "VOCAB",
        "evidence",
        "acceptable",
        "enrich",
        "make_instance",
        "check_business",
    }:
        return getattr(_default(), name)
    raise AttributeError(name)
