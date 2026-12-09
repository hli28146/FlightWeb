"""用 LangGraph 管理审查的硬依赖，用 Deep Agents 安排节点内的工作。"""

import hashlib
import json
import re
from functools import partial
from time import monotonic
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver

from langgraph.config import get_stream_writer
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from rdflib import RDF, RDFS, OWL, URIRef

from agents import AgentTeam, PlanningError
from domain import local_name
import knowledge_store
import llm
from settings import asset


class WorkflowError(ValueError):
    pass


class ReviewState(TypedDict, total=False):
    text: str
    ctx: dict
    spans: dict
    field_types: dict
    extracted: dict
    scope: str
    key: str
    rules: list
    owl: dict
    result: dict


def read_workflow():
    """每轮从配置重建图。核对工具边界、必经节点及合流点，防止漏检。"""
    try:
        raw = asset("workflow").read_bytes()
        cfg = json.loads(raw)
        nodes = {n["id"]: n for n in cfg["nodes"]}
        stages = {"load", "extract", "confirm", "instance", "review", "infer", "report", "generate"}
        if set(nodes) != stages or len(cfg["nodes"]) != len(stages):
            raise ValueError("节点缺失或重名")
        expected = {"load": [], "extract": ["load"], "confirm": ["extract"],
                    "instance": ["confirm"], "generate": ["report"]}
        for name, parents in expected.items():
            if nodes[name]["after"] != parents:
                raise ValueError("抽取和实例构造必须依次执行")
        checks = {"review", "infer"}
        first = {k for k in checks if nodes[k]["after"] == ["instance"]}
        if not first or any(set(nodes[k]["after"]) != first for k in checks - first):
            raise ValueError("业务校验与本体推理必须在构造实例后执行")
        if set(nodes["report"]["after"]) != (checks - first or checks):
            raise ValueError("生成报告前须等待两项检查")
        roles = {a["id"]: a for a in cfg["agents"]}
        if len(roles) != 3 or len(cfg["agents"]) != 3:
            raise ValueError("需要三个具有独立标识的审查角色")
        allowed = {
            "extract": set(cfg["hintGroups"]) | {"extract_fields"},
            "review": set(cfg["ruleGroups"]),
            "report": {"suggest_fixes", "request_context", "explain_inference"},
        }
        if {nodes[k]["agent"] for k in allowed} != set(roles):
            raise ValueError("请为三个智能体节点分别分配角色")
        for node, actions in allowed.items():
            role = roles[nodes[node]["agent"]]
            tools = set(role["tools"])
            required = set(role["required"])
            if (
                not tools
                or not required <= tools <= actions
                or not tools <= set(cfg["tools"])
            ):
                raise ValueError("工具范围与角色不匹配")
            if node == "review" and required != actions:
                raise ValueError("所有检查组须列入必做任务")
            if node == "extract" and "extract_fields" not in required:
                raise ValueError("缺少抽取工具")
            if not all(
                isinstance(role[k], str) and role[k].strip()
                for k in ("name", "id", "instructions", "description")
            ):
                raise ValueError("子智能体说明不完整")
        grouped = [i for ids in cfg["ruleGroups"].values() for i in ids]
        if (
            len(grouped) != len(set(grouped))
            or "check_content" not in cfg["ruleGroups"]
        ):
            raise ValueError("请核对规则分组")
        cfg["revision"] = hashlib.sha256(raw).hexdigest()[:12]
        return cfg
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise WorkflowError(f"请核对 workflow.json。{exc}") from exc


def render_requirement(workspace, spans):
    settings = workspace.TEMPLATE.get("generation", {})
    values = {key: item["text"] for key, item in spans.items()}
    if any(not values.get(key) for key in settings.get("required", [])):
        return None
    chunks = []
    for part in settings.get("segments", []):
        segment = part
        if isinstance(part, dict):
            if not all(values.get(k) for k in part.get("when", [])) or any(values.get(k) for k in part.get("unless", [])):
                continue
            segment = part["text"]
        required = re.findall(r"\{(\w+)\}", segment)
        if all(values.get(key) for key in required):
            chunks.append(segment.format_map(values))
    if not chunks:
        return None
    sentence = "".join(chunks)
    parsed, _ = workspace.evidence(sentence, values)
    ignored = set(settings.get("normalizedFields", []))
    if any(parsed.get(k, {}).get("text") != v for k, v in values.items() if k not in ignored):
        return None
    return sentence


def classify_scope(text, spans, scope, label):
    if scope["operator"] not in spans or re.search(scope["notSend"], text):
        return f"没有识别出本模板适用的肯定{label}义务。"
    if (
        re.search(scope["negative"] + "|" + scope["ambiguous"], text)
        or len(re.findall(r"(?:应当|必须|应(?!用|答|急|对|不超过))", text)) > 1
    ):
        return "本句涉及禁止、可选或多项义务，请先确认范围或拆成独立的肯定需求。"
    return ""


def individuals(kb, graph, req, fields):
    """把模板字段链接到原文提及和对应 OWL 个体，保留两者各自的 IRI。"""
    by_slot = {field["id"]: field for field in fields}
    for mention in graph.objects(req, kb.NS.hasMention):
        slot = graph.value(mention, kb.NS.fills)
        slot_id = str(slot).removeprefix(str(kb.NS) + "slot_")
        value = graph.value(mention, kb.NS.denotes)
        item = value if isinstance(value, URIRef) else mention
        types = set(graph.objects(item, RDF.type)) | set(
            kb.ONTOLOGY.objects(item, RDF.type)
        )
        by_slot[slot_id]["individual"] = {
            "iri": str(item),
            "mention": str(mention),
            "types": sorted(
                local_name(t)
                for t in types
                if t not in (OWL.NamedIndividual, OWL.Class)
            ),
        }


class ReviewFlow:
    """与单条需求同寿命。两条并行分支只读同一份图，分别写 rules 和 owl。"""

    def __init__(self, options, infer, save_export):
        self.options = options
        self.infer_fn = infer
        self.save_export = save_export
        self.cfg = read_workflow()
        self.nodes = {n["id"]: n for n in self.cfg["nodes"]}
        self.team = None
        self.plans = {}
        self.started = monotonic()
        self.interactive = options.get("interactive", False)
        self.id = uuid4().hex if self.interactive else None
        self.config = {"configurable": {"thread_id": self.id}} if self.interactive else None
        self.compiled = self.compile()

    def load(self, state, emit):
        self.kb = knowledge_store.load(self.options.get("selection"))
        if self.options.get("revision") not in (
            None,
            self.kb.revision,
        ) or self.options.get("workflowRevision") not in (None, self.cfg["revision"]):
            raise WorkflowError(
                "知识文件或智能体配置已更新。请刷新右侧配置并重新提交。"
            )
        if self.kb.selection.get("templateId") == "auto":
            candidates = [
                {key: item[key] for key in ("id", "label", "description")}
                for item in self.kb.templates if item["enabled"]
            ]
            if len(candidates) == 1:
                self.kb = self.kb.activate(candidates[0]["id"])
            else:
                status, matched = llm.select_template(state["text"], candidates)
                if status != "single":
                    note = "识别到多项操作，请拆分需求或手动选择需求模板。" if status == "multiple" else "未能确定需求类型，请手动选择需求模板。"
                    return {
                        "scope": note, "result": {
                            "text": state["text"], "fields": [], "rules": [], "owl": None,
                            "overall": "待复核", "scope": note,
                            "classification": {"status": status, "ids": matched, "candidates": candidates},
                        },
                    }
                self.kb = self.kb.activate(matched[0])
        if self.options["mode"] == "agents":
            self.team = AgentTeam(self.cfg)
        emit(
            {
                "type": "loaded",
                "mode": self.options["mode"],
                "revision": self.kb.revision,
                "workflowRevision": self.cfg["revision"],
                "selection": self.kb.selection,
                "templateId": self.kb.TEMPLATE["id"],
                "templateLabel": self.kb.TEMPLATE.get("label", "发送"),
                "agents": list(self.team.jobs) if self.team else [],
            }
        )
        return {}

    def delegate(self, node, observation, actions, emit):
        role = self.nodes[node]["agent"]
        self.plans[role] = self.team.run(role, observation, actions, emit)

    def extract(self, state, emit):
        kb = self.kb
        text = state["text"]
        anchors, _ = kb.evidence(text, {})
        hints = {}
        proposals = {}
        model_types = {}
        type_choices = kb.field_type_choices if self.interactive else {}

        def locate(group):
            selected = {k: anchors[k]["text"] for k in group if k in anchors}
            hints.update(selected)
            return f"定位到 {len(selected)} 个原文候选"

        def extract_fields():
            if type_choices:
                values, types = llm.extract(text, kb.TEMPLATE, kb.VOCAB, hints, type_choices=type_choices)
                proposals.update(values)
                model_types.update(types)
            else:
                proposals.update(llm.extract(text, kb.TEMPLATE, kb.VOCAB, hints))
            return f"模型返回 {len(proposals)} 个槽位"

        if self.team:
            groups = {name: set(ids) for name, ids in self.cfg["hintGroups"].items()}
            remaining = set(anchors).difference(*groups.values())
            for slot in kb.SLOTS:
                if slot["id"] not in remaining:
                    continue
                kind = slot["valueType"]
                group = (
                    "find_parties" if kind in {"OperationSubject", "Device", "Port", "Protocol"}
                    else "find_timings" if any(term in kind for term in ("Trigger", "Period", "Time"))
                    else "find_content"
                )
                groups[group].add(slot["id"])
            actions = {name: partial(locate, ids) for name, ids in groups.items()}
            actions["extract_fields"] = extract_fields
            self.delegate(
                "extract", {"原句": text, "模板": kb.TEMPLATE["surface"]}, actions, emit
            )
        else:
            locate(anchors)
            extract_fields()
        spans, rejected = kb.evidence(text, proposals)
        fields = [
            {
                "id": s["id"],
                "label": s["label"],
                "type": s["valueType"],
                "presence": s["presence"],
                "path": s.get("path", []),
                "group": kb.field_group(s),
                "evidence": spans.get(s["id"]),
                "modelValue": proposals.get(s["id"], ""),
            }
            for s in kb.SLOTS if not s.get("internal")
        ]
        output = {
            "fields": fields,
            "model": llm.MODEL,
            "raw": proposals,
            "rejected": rejected,
            "text": text,
        }
        if kb.level_choices:
            level = state["ctx"].get("requirementLevel", kb.requirement_level(text, spans))
            output["requirement"] = self.requirement_detail(level)
        if type_choices:
            preview, req, _ = kb.make_instance(text, spans, state["ctx"])
            slots = {slot["id"]: slot for slot in kb.SLOTS}
            for field in fields:
                key = field["id"]
                choices = type_choices.get(key)
                if not choices:
                    continue
                nodes = kb.field_nodes(preview, req, slots[key])
                types = {
                    local_name(kind) for node in nodes
                    for kind in preview.objects(node, RDF.type)
                }
                field["typeChoices"] = choices
                model_type = model_types.get(key) if (
                    len(nodes) == 1 and field["evidence"] and field["evidence"]["text"] == proposals.get(key)
                ) else None
                if model_type:
                    field["modelType"] = model_type
                field["suggestedType"] = model_type or next(
                    (option["id"] for option in sorted(choices[1:], key=lambda item: -item["depth"])
                     if option["id"] in types),
                    "",
                )
        if self.interactive and not kb.level_choices and kb.TEMPLATE.get("levelValues"):
            for field in fields:
                if field["id"] == "level":
                    field["valueChoices"] = kb.TEMPLATE["levelValues"]
        return {"extracted": output, "spans": spans}

    def requirement_detail(self, level, req=None):
        kb = self.kb
        kind = kb.requirement_class
        return {
            "type": {"id": kind, "label": kb.owl_label(kb.NS[kind])},
            "level": next((item for item in kb.level_choices if item["id"] == level), None),
            "levels": kb.level_choices,
            "iri": str(req) if req is not None else None,
        }

    def prepare_confirmation(self, fields, requirement_level=None, field_types=None):
        if not isinstance(fields, dict):
            raise ValueError("需求要素须为字段和值的对象。")
        state = self.compiled.get_state(self.config).values
        slots = {slot["id"]: slot for slot in self.kb.SLOTS if not slot.get("internal")}
        if set(fields) - slots.keys():
            raise ValueError("存在当前模板未定义的字段。")
        spans = dict(state["spans"])
        text = state["text"]
        for key, value in fields.items():
            if not isinstance(value, str):
                raise ValueError("需求要素须填写文字。")
            slot = slots[key]
            value = value.strip()
            if not value:
                spans.pop(key, None)
                continue
            if spans.get(key, {}).get("text") == value:
                continue
            if len(value) > 180 or not self.kb.acceptable(value, slot):
                raise ValueError(f"请检查「{slot['label']}」的填写格式。")
            start = text.find(value)
            if start >= 0 and text.find(value, start + 1) == -1:
                spans[key] = {"text": value, "source": "人工核对", "start": start, "end": start + len(value)}
            else:
                spans[key] = {"text": value, "source": "人工补充"}
        for left, right in self.kb.TEMPLATE.get("disjointEvidence", []):
            a, b = spans.get(left, {}), spans.get(right, {})
            if "start" in a and "start" in b and max(a["start"], b["start"]) < min(a["end"], b["end"]):
                raise ValueError(f"「{slots[left]['label']}」和「{slots[right]['label']}」需要分别定位。")
        if self.kb.level_choices:
            if requirement_level not in [item["id"] for item in self.kb.level_choices]:
                raise ValueError("请选择需求层级后再确认。")
        else:
            levels = self.kb.TEMPLATE.get("levelValues", [])
            level = spans.get("level", {}).get("text", "")
            if levels and not any(level in (item, item + "级", item + "层") for item in levels):
                raise ValueError("请选择需求层级后再确认。")
        if not isinstance(field_types, dict):
            raise ValueError("字段类型须按字段提交。")
        field_types = {
            **{
                field["id"]: field["modelType"]
                for field in state["extracted"]["fields"]
                if field.get("modelType")
                and spans.get(field["id"]) == field["evidence"]
            },
            **field_types,
        }
        for key, choice in field_types.items():
            options = self.kb.field_type_choices.get(key, [])
            if key not in spans or choice not in [item["id"] for item in options]:
                raise ValueError("请核对字段取值，并选择当前本体提供的字段类型。")
        if field_types:
            ctx = {**state["ctx"]}
            if self.kb.level_choices:
                ctx["requirementLevel"] = requirement_level
            self.kb.make_instance(text, spans, ctx, field_types)
        return {"spans": spans, "requirementLevel": requirement_level, "fieldTypes": field_types}

    def confirm(self, state, emit):
        edited = interrupt(state["extracted"]) if self.interactive else {"spans": state["spans"]}
        spans = edited["spans"]
        ctx = dict(state["ctx"])
        if edited.get("requirementLevel") is not None:
            ctx["requirementLevel"] = edited["requirementLevel"]
        output = {**state["extracted"], "fields": [
            {**field, "evidence": spans.get(field["id"])}
            for field in state["extracted"]["fields"]
        ]}
        kb = self.kb
        scope = classify_scope(state["text"], spans, kb.TEMPLATE["scope"], kb.TEMPLATE.get("label", "发送"))
        if kb.level_choices:
            level = ctx.get("requirementLevel", kb.requirement_level(state["text"], spans))
            output["requirement"] = self.requirement_detail(level)
        update = {
            "scope": scope, "extracted": output, "spans": spans, "ctx": ctx,
            "field_types": edited.get("fieldTypes", {}),
        }
        if scope:
            update["result"] = dict(output, scope=scope, rules=[], owl=None, overall="待复核")
        return update

    def instance(self, state, emit):
        graph, req, env = self.kb.make_instance(
            state["text"], state["spans"], state["ctx"], state.get("field_types"),
        )
        fields = [dict(f) for f in state["extracted"]["fields"]]
        individuals(self.kb, graph, req, fields)
        output = {**state["extracted"], "fields": fields}
        if self.kb.level_choices:
            level = state["ctx"].get("requirementLevel", self.kb.requirement_level(state["text"], state["spans"]))
            output["requirement"] = self.requirement_detail(level, req)
        for slot in self.kb.TEMPLATE.get("derivedFields", []):
            nodes = [req]
            for prop in slot["path"]:
                nodes = [item for node in nodes for item in graph.objects(node, self.kb.NS[prop])]
            for node in nodes:
                label = graph.value(node, RDFS.label)
                if label is not None:
                    fields.append({
                        "id": slot["id"], "label": slot["label"], "type": slot["valueType"],
                        "path": slot["path"], "group": self.kb.field_group(slot),
                        "evidence": {"text": str(label), "source": "从周期时间解析"},
                        "individual": {"iri": str(node), "types": sorted(local_name(t) for t in graph.objects(node, RDF.type))},
                    })
        self.graph, self.req = graph, req
        return {"key": env["key"], "extracted": output}

    def review(self, state, emit):
        kb = self.kb
        args = (self.graph, self.req, state["spans"])
        if not self.team:
            return {"rules": kb.check_business(*args)}
        ordered = [row["id"] for row, _ in kb.CHECKS]
        remaining = set(ordered)
        groups = {}
        for name, ids in self.cfg["ruleGroups"].items():
            # Numbering can repeat across independent rule files.
            groups[name] = remaining.intersection(ids) if kb.requirement_class == "SendRequirement" else set()
            remaining.difference_update(groups[name])
        # 新增的外部业务规则也必须进入检查，避免依赖代码内固定编号。
        fields_by_group = {
            "check_parties": {"OperationSubject", "Device", "Port", "Protocol"},
            "check_timings": {"ResponsiveTrigger", "Trigger", "Period", "TimeError"},
        }
        slot_types = {slot["id"]: slot["valueType"] for slot in kb.SLOTS}
        for row, _ in kb.CHECKS:
            if row["id"] not in remaining:
                continue
            kinds = {slot_types[key] for key in row["slots"]}
            group = next((name for name, types in fields_by_group.items() if kinds and kinds <= types), "check_content")
            groups[group].add(row["id"])
        checked = {}

        def check(group):
            rows = kb.check_business(*args, rule_ids=group)
            checked.update({r["id"]: r for r in rows})
            failed = sum(r["status"] == "不满足" for r in rows)
            return f"检查 {len(rows)} 条，{failed} 条不满足"

        observation = {
            "已提取": {
                f["label"]: f["evidence"]["text"]
                for f in state["extracted"]["fields"]
                if f["evidence"]
            },
            "未定位": [
                f["label"] for f in state["extracted"]["fields"] if not f["evidence"]
            ],
        }
        self.delegate(
            "review",
            observation,
            {k: partial(check, v) for k, v in groups.items()},
            emit,
        )
        if set(checked) != set(ordered):
            raise PlanningError("规则覆盖不完整，请检查智能体的工具分组。")
        return {"rules": [checked[k] for k in ordered]}

    def infer(self, state, emit):
        kb = self.kb
        owl = self.infer_fn(self.graph, self.req, kb.ONTOLOGY)
        owl["rules"] = list(kb.swrl)
        owl["matchedRules"] = kb.matched_swrl(self.graph)
        owl["conflicts"] = [
            {"id": rule["id"], "iri": rule["iri"], "comment": rule["comment"]}
            for rule in owl["matchedRules"] if rule["rejects"]
        ] if owl["status"] == "inconsistent" else []
        labels = kb.TEMPLATE["ruleConclusions"]
        owl["conclusions"] = [
            {
                "id": c,
                "label": labels.get(c)
                or str(kb.ONTOLOGY.value(kb.NS[c], RDFS.label) or c),
                "swrl": c in kb.SWRL_HEADS,
            }
            for c in owl.get("classes", [])
            if c in labels or c in kb.SWRL_HEADS
        ]
        return {"owl": owl}

    def report(self, state, emit):
        owl = state["owl"]
        # Deferred checks remain in the rule definitions for a later release.
        rules = [r for r in state["rules"] if r["status"] != "待判定"]
        failed = [r for r in rules if r["status"] == "不满足"]
        overall = "不满足" if failed else "满足"
        if owl["status"] == "inconsistent":
            overall = "不满足"
        elif owl["status"] == "error":
            overall = "检查未完成"
        conflicts = {rule["iri"]: rule for rule in owl["conflicts"] if rule["iri"]}
        covered = set()
        findings = []
        for row in failed:
            matched = {iri: message for iri, message in row.get("overlaps", {}).items() if iri in conflicts}
            covered.update(matched)
            findings.append({
                "issue": " ".join(dict.fromkeys(matched.values())) if matched else row["title"],
                "advice": row["advice"],
            })
        if owl["status"] == "inconsistent":
            for rule in owl["conflicts"]:
                if rule["iri"] not in covered:
                    findings.append({
                        "issue": rule["comment"] or f"本次确认的字段与规则 {rule['id']} 冲突。",
                        "advice": "请根据规则说明核对需求层级、字段取值和字段类型，再提交检查。",
                    })
        notes = []

        def include(items):
            notes.extend(items)
            return f"整理 {len(items)} 条信息"

        if self.team and (rules or owl["conclusions"]):
            facts = {
                "审查结论": overall,
                "违规": [r["id"] + " " + r["title"] for r in failed],
                "推理状态": owl["status"],
            }
            # 合并针对相同缺项的提示，完整判定仍逐条保留在业务规则页签中。
            repairs = {}
            for row in failed:
                missing = frozenset(k for k in row["fields"] if k not in state["spans"])
                repairs[missing or row["id"]] = row["advice"]
            actions = {
                "suggest_fixes": partial(include, list(repairs.values())),
                "explain_inference": partial(
                    include, [r["label"] for r in owl["conclusions"] if r["swrl"]]
                ),
                "request_context": partial(include, []),
            }
            self.delegate("report", facts, actions, emit)
            # 无论建议角色挑选何种解释，违规时始终呈现可执行的修订建议。
            if repairs and not any(advice in notes for advice in repairs.values()):
                notes.insert(0, next(iter(repairs.values())))
        graph, req, key = self.graph, self.req, state["key"]
        candidates = sorted(
            str(v).split("#")[-1] for v in graph.objects(req, self.kb.NS.candidate)
        )
        result = dict(
            state["extracted"],
            scope="",
            rules=rules,
            owl=owl,
            overall=overall,
            findings=findings,
            templates=candidates,
            notes=list(dict.fromkeys(notes)),
            iri=str(req),
            turtle=graph.serialize(format="turtle"),
            exportUrl="/api/export/" + key,
            tripleCount=len(graph),
        )
        return {"result": result}

    def generate(self, state, emit):
        result = state["result"]
        eligible = result["overall"] == "满足" and state["owl"]["status"] == "consistent"
        missing_owner = next((
            field["label"] for field in result["fields"]
            if field.get("evidence") and not field.get("individual")
            and len(field.get("path", [])) > 1 and field["path"][0] in {"samples", "sendsTo"}
        ), None)
        sentence = render_requirement(self.kb, state["spans"]) if eligible and not missing_owner else None
        key = state["key"]
        self.save_export(
            key, (self.kb.ONTOLOGY + self.graph).serialize(format="xml", encoding="utf8"),
            sentence, self.kb.selection, self.kb.revision, self.cfg["revision"],
        )
        issue = None
        if eligible and not sentence:
            issue = f"请先明确「{missing_owner}」所属设备。" if missing_owner else "当前模板无法保留全部已核实字段。"
        return {"result": {
            **result, "sentence": sentence,
            "generationUrl": "/api/generate/" + key if sentence else None,
            "generationIssue": issue,
        }}

    def call_node(self, state, *, node):
        emit = get_stream_writer()
        begin = monotonic()
        event = {"type": "node", "node": node}
        emit({**event, "status": "running"})
        try:
            update = getattr(self, node)(state, emit)
            reasoner_failed = node == "infer" and update["owl"]["status"] == "error"
            generated = node != "generate" or update["result"].get("sentence")
            emit(
                {
                    **event,
                    "status": "error" if reasoner_failed else "done" if generated else "skipped",
                    "elapsed": round(monotonic() - begin, 2),
                }
            )
            if update.get("scope"):
                for key in self.nodes:
                    if key not in {"load", node} and (
                        node == "load" or key != "extract"
                    ):
                        emit({"type": "node", "node": key, "status": "skipped"})
            return update
        except GraphInterrupt:
            raise
        except Exception:
            emit({**event, "status": "error"})
            raise

    def compile(self):
        builder = StateGraph(ReviewState)
        for key in self.nodes:
            builder.add_node(key, partial(self.call_node, node=key))
        for key, node in self.nodes.items():
            parents = node["after"]
            if key == "instance":
                builder.add_conditional_edges(
                    "confirm",
                    lambda state: END if state["scope"] else "instance",
                    {"instance": "instance", END: END},
                )
            elif key == "extract":
                builder.add_conditional_edges(
                    "load", lambda state: END if state.get("scope") else "extract",
                    {"extract": "extract", END: END},
                )
            elif not parents:
                builder.add_edge(START, key)
            else:
                builder.add_edge(parents if len(parents) > 1 else parents[0], key)
        builder.add_edge("generate", END)
        return builder.compile(checkpointer=InMemorySaver() if self.interactive else None)

    def stream(self, text=None, ctx=None, *, confirmed=None):
        last = {}
        if confirmed is None:
            inputs = {"text": text, "ctx": ctx}
        else:
            self.started += monotonic() - self.paused_at
            inputs = Command(resume=confirmed)
        for mode, part in self.compiled.stream(
            inputs, self.config, stream_mode=["custom", "values"]
        ):
            if mode == "custom":
                yield part
            else:
                last = part
        if "__interrupt__" in last:
            self.paused_at = monotonic()
            yield {"type": "node", "node": "confirm", "status": "confirming"}
            yield {
                "type": "field_review", "confirmUrl": f"/api/analyze/confirm/{self.id}",
                **last["extracted"], "templateLabel": self.kb.TEMPLATE.get("label", "发送"),
            }
            return
        result = last["result"]
        result.update(
            mode=self.options["mode"],
            revision=self.kb.revision,
            selection=self.kb.selection,
            templateId=self.kb.TEMPLATE["id"] if not result.get("classification") else None,
            templateLabel=self.kb.TEMPLATE.get("label", "发送") if not result.get("classification") else None,
            workflowRevision=self.cfg["revision"],
            plans=self.plans,
            elapsed=round(monotonic() - self.started, 1),
        )
        yield {"type": "result", "result": result}
