"""Template-grounded evidence, declarative RDF projection and JSON business rules."""

import hashlib
import json
import re
import uuid
from decimal import Decimal
from rdflib import Graph, Literal, Namespace, RDF, RDFS, OWL, URIRef
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue
from settings import asset, template_with_options

SWRL = Namespace("http://www.w3.org/2003/11/swrl#")


def identifiers(node, ns):
    if isinstance(node, URIRef) and str(node).startswith(str(ns)):
        yield node
    elif isinstance(node, CompValue):
        for value in node.values():
            yield from identifiers(value, ns)
    elif isinstance(node, (list, tuple, set)):
        for value in node:
            yield from identifiers(value, ns)
    elif node.__class__.__module__ == "rdflib.paths":
        for value in vars(node).values():
            yield from identifiers(value, ns)


def applicable_rules(business, ontology, ns, requirement_class):
    parents = set(ontology.transitive_objects(ns[requirement_class], RDFS.subClassOf))
    if "ruleSets" not in business:
        applicable = business.get("requirementClass", "SendRequirement")
        if ns[applicable] not in parents:
            raise ValueError(f"规则适用类 {applicable} 与模板需求类 {requirement_class} 不兼容")
        return business["rules"]

    groups = business["ruleSets"]
    if not isinstance(groups, dict):
        raise ValueError("ruleSets 必须是按 OWL 需求类分组的对象")
    rules = []
    for class_name, rows in groups.items():
        if ns[class_name] not in parents:
            continue
        if not isinstance(rows, list):
            raise ValueError(f"需求类 {class_name} 的规则组必须是数组")
        rules.extend(rows)
    if not rules:
        raise ValueError(f"需求类 {requirement_class} 没有已配置的适用规则")
    return rules


class Workspace:
    """An independently validated template, rules file and ontology."""

    def __init__(self, template, business, ontology):
        self.TEMPLATE = template
        self.ONTOLOGY = ontology
        self.NS = ns = Namespace(business["namespace"])
        self.SLOTS = template["slots"]
        self.requirement_class = template.get("requirementClass", "SendRequirement")
        if (ns[self.requirement_class], RDF.type, OWL.Class) not in ontology:
            raise ValueError(f"所选本体未声明模板需求类 {self.requirement_class}")
        rules = applicable_rules(business, ontology, ns, self.requirement_class)

        self.VOCAB = {}
        for slot in self.SLOTS:
            name = slot["id"]
            prop_range = ontology.value(ns[name], RDFS.range)
            self.VOCAB[name] = {
                "type": str(prop_range).split("#")[-1] if prop_range else slot["valueType"],
                "说明": slot["definition"],
            }
            if (ns["slot_" + name], RDF.type, ns.Slot) not in ontology:
                raise ValueError("请先在本体声明模板槽位 slot_" + name)

        properties = {
            term for kind in (OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty)
            for term in ontology.subjects(RDF.type, kind)
        }
        for projection in template["rdfPlan"]:
            for _, predicate, target in projection["triples"]:
                if predicate == "a":
                    if not target.startswith(":") or (ns[target[1:]], RDF.type, OWL.Class) not in ontology:
                        raise ValueError("rdfPlan 中使用了未声明的本体类 " + target)
                elif predicate != "label" and ns[predicate] not in properties:
                    raise ValueError("rdfPlan 中使用了未声明的本体属性 " + predicate)

        prefix = f"PREFIX : <{ns}>\nPREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"
        self.CHECKS = []
        seen_ids = set()
        for row in rules:
            rule_id = row["id"]
            if rule_id in seen_ids:
                raise ValueError(f"规则 {rule_id} 在当前模板适用的规则组中重复")
            seen_ids.add(rule_id)
            missing = set(row["slots"]) - self.VOCAB.keys()
            if missing:
                raise ValueError(f"规则 {row['id']} 引用了模板不存在的槽位 {', '.join(sorted(missing))}")
            queries = {}
            for state, clause in row["conditions"].items():
                try:
                    query = prepareQuery(
                        prefix + f"ASK WHERE {{ ?r a <{ns[self.requirement_class]}> . FILTER("
                        + clause.replace("$this", "?r") + ") }"
                    )
                except Exception as exc:
                    raise ValueError(f"规则 {row['id']} 的 {state} 查询无效") from exc
                for term in identifiers(query.algebra, ns):
                    if not any(ontology.triples((term, None, None))):
                        raise ValueError(f"规则 {row['id']} 引用了本体未声明的 {term.split('#')[-1]}")
                queries[state] = query
            self.CHECKS.append((row, queries))

    def add_context_evidence(self, graph, req, spans, ctx):
        if self.TEMPLATE["id"] != "T_Sampling":
            return
        target = spans.get("hasData", {}).get("text")
        trigger = spans.get("hasTrigger", {}).get("text")
        for prop, stem, expected in (
            ("followupEvidence", "followup", target),
            ("stateEvidence", "state", trigger),
        ):
            if stem == "state" and ctx.get("stateKind") != "internal":
                continue
            if expected and ctx.get(stem + "For") == expected and ctx.get(stem + "Source") and ctx.get(stem + "Definition"):
                graph.add((req, self.NS[prop], Literal(ctx[stem + "Source"] + " " + ctx[stem + "Definition"])))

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
                source = "模型与原文定位" if model_ok and candidate == value else "原文定位"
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
                        rejected.append({"field": key, "candidate": found.pop(key)["text"]})
        return found, rejected


    def acceptable(self, value, slot):
        return (
            bool(value)
            and value not in self.TEMPLATE["excludedValues"]
            and len(value) <= 180
            and (not slot.get("reject") or not re.search(slot["reject"], value))
            and (not slot.get("validate") or bool(re.search(slot["validate"], value)))
        )


    def test(self, cond, env):
        if isinstance(cond, bool):
            return cond
        if isinstance(cond, str):
            value = env.get(cond)
            if isinstance(value, bool):
                return value
            return value is not None and value != ""
        op, args = next(iter(cond.items()))
        if op == "all":
            return all(self.test(c, env) for c in args)
        if op == "any":
            return any(self.test(c, env) for c in args)
        if op == "not":
            return not self.test(args, env)
        if op == "eq":
            return env.get(args[0]) == args[1]
        if op == "same":
            return bool(env.get(args[0])) and env.get(args[0]) == env.get(args[1])
        if op == "matches":
            return bool(re.search(args[1], str(env.get(args[0], ""))))
        raise ValueError("未知模板条件 " + op)


    def enrich(self, env, ctx, spec):
        """Interpret extraction transformations stored with the template (never eval code)."""
        for dest, op, args in spec:
            if op == "condition":
                env[dest] = self.test(args, env)
            elif op == "choose":
                for cond, value in args:
                    if self.test(cond, env):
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
                            env[dest + ".u"] = self.TEMPLATE["units"].get(m["u"], m["u"])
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


    def make_instance(self, text, spans, ctx):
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
            if not self.test(step["when"], env):
                continue
            for subj, p, obj in step["triples"]:
                prop = {"a": RDF.type, "label": RDFS.label}.get(p, self.NS[p])
                g.add((resolve(subj), prop, resolve(obj)))
        req = resolve("#requirement")
        for k, item in spans.items():
            mention = self.NS[key + "_mention_" + k]
            g.add((mention, RDF.type, self.NS.Mention))
            g.add((req, self.NS.hasMention, mention))
            for p, v in [
                ("surface", Literal(item["text"])),
                ("begin", Literal(item["start"])),
                ("end", Literal(item["end"])),
                ("fills", self.NS["slot_" + k]),
            ]:
                g.add((mention, self.NS[p], v))
            obj = g.value(req, self.NS[k])
            if obj is None and (resolve("#" + k), RDF.type, None) in g:
                obj = resolve("#" + k)
            if obj is not None:
                g.add((mention, self.NS.denotes, obj))
        return g, req, env


    def check_business(self, graph, req, spans):
        results = []
        labels = {s["id"]: s["label"] for s in self.SLOTS}
        for rule, queries in self.CHECKS:
            status = "满足"
            for state in ("不满足", "待判定", "不适用"):
                if graph.query(queries[state], initBindings={"r": req}).askAnswer:
                    status = state
                    break
            missing = [labels.get(k, k) for k in rule["slots"] if k not in spans]
            advice = rule["advice"].replace("{missing}", "、".join(missing) or "发送要素")
            results.append(
                {
                    "id": rule["id"],
                    "title": rule["title"],
                    "status": status,
                    "fields": rule["slots"],
                    "advice": advice if status in ("不满足", "待判定") else "",
                }
            )
        return results


DEFAULT = Workspace(
    template_with_options(json.loads(asset("template").read_text("utf8"))),
    json.loads(asset("rules").read_text("utf8")),
    Graph().parse(asset("ontology")),
)
TEMPLATE, NS, ONTOLOGY = DEFAULT.TEMPLATE, DEFAULT.NS, DEFAULT.ONTOLOGY
SLOTS, CHECKS, VOCAB = DEFAULT.SLOTS, DEFAULT.CHECKS, DEFAULT.VOCAB
evidence, make_instance, check_business = DEFAULT.evidence, DEFAULT.make_instance, DEFAULT.check_business

