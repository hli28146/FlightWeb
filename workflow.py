"""用 LangGraph 管理审查的硬依赖，用 Deep Agents 安排节点内的工作。"""

import hashlib
import json
import re
from functools import partial
from time import monotonic
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from rdflib import RDF, RDFS, OWL, URIRef, Graph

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
    extracted: dict
    scope: str
    graph: Graph
    req: URIRef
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
        stages = {"load", "extract", "instance", "review", "infer", "report"}
        if set(nodes) != stages or len(cfg["nodes"]) != len(stages):
            raise ValueError("节点缺失或重名")
        expected = {"load": [], "extract": ["load"], "instance": ["extract"]}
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

        def locate(group):
            selected = {k: anchors[k]["text"] for k in group if k in anchors}
            hints.update(selected)
            return f"定位到 {len(selected)} 个原文候选"

        def extract_fields():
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
                "evidence": spans.get(s["id"]),
                "modelValue": proposals.get(s["id"], ""),
            }
            for s in kb.SLOTS
        ]
        output = {
            "fields": fields,
            "model": llm.MODEL,
            "raw": proposals,
            "rejected": rejected,
            "text": text,
        }
        scope = classify_scope(text, spans, kb.TEMPLATE["scope"], kb.TEMPLATE.get("label", "发送"))
        update = {"scope": scope, "extracted": output, "spans": spans}
        if scope:
            update["result"] = dict(
                output, scope=scope, rules=[], owl=None, overall="待复核"
            )
        return update

    def instance(self, state, emit):
        graph, req, env = self.kb.make_instance(
            state["text"], state["spans"], state["ctx"]
        )
        fields = [dict(f) for f in state["extracted"]["fields"]]
        individuals(self.kb, graph, req, fields)
        return {
            "graph": graph,
            "req": req,
            "key": env["key"],
            "extracted": {**state["extracted"], "fields": fields},
        }

    def review(self, state, emit):
        kb = self.kb
        args = (state["graph"], state["req"], state["spans"])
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
        owl = self.infer_fn(state["graph"], state["req"], kb.ONTOLOGY)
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
        rules, owl = state["rules"], state["owl"]
        failed = [r for r in rules if r["status"] == "不满足"]
        pending = [r for r in rules if r["status"] == "待判定"]
        overall = "不满足" if failed else "待判定" if pending else "满足"
        if owl["status"] == "inconsistent":
            overall = "不满足"
        elif owl["status"] == "error":
            overall = "检查未完成"
        notes = []

        def include(items):
            notes.extend(items)
            return f"整理 {len(items)} 条信息"

        if self.team:
            facts = {
                "审查结论": overall,
                "违规": [r["id"] + " " + r["title"] for r in failed],
                "待判定": [r["title"] for r in pending],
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
                "request_context": partial(include, [r["advice"] for r in pending]),
            }
            self.delegate("report", facts, actions, emit)
            # 无论建议角色挑选何种解释，违规时始终呈现可执行的修订建议。
            if repairs and not any(advice in notes for advice in repairs.values()):
                notes.insert(0, next(iter(repairs.values())))
        graph, req, key = state["graph"], state["req"], state["key"]
        candidates = sorted(
            str(v).split("#")[-1] for v in graph.objects(req, self.kb.NS.candidate)
        )
        sentence = render_requirement(self.kb, state["spans"]) if (
            overall == "满足" and owl["status"] == "consistent"
        ) else None
        self.save_export(
            key, (self.kb.ONTOLOGY + graph).serialize(format="xml", encoding="utf8"),
            sentence, self.kb.selection, self.kb.revision, self.cfg["revision"],
        )
        result = dict(
            state["extracted"],
            scope="",
            rules=rules,
            owl=owl,
            overall=overall,
            templates=candidates,
            notes=list(dict.fromkeys(notes)),
            iri=str(req),
            turtle=graph.serialize(format="turtle"),
            exportUrl="/api/export/" + key,
            generationUrl="/api/generate/" + key if sentence else None,
            generationIssue="当前模板无法保留全部已核实字段。" if overall == "满足" and not sentence else None,
            tripleCount=len(graph),
        )
        return {"result": result}

    def call_node(self, state, *, node):
        emit = get_stream_writer()
        begin = monotonic()
        event = {"type": "node", "node": node}
        emit({**event, "status": "running"})
        try:
            update = getattr(self, node)(state, emit)
            reasoner_failed = node == "infer" and update["owl"]["status"] == "error"
            emit(
                {
                    **event,
                    "status": "error" if reasoner_failed else "done",
                    "elapsed": round(monotonic() - begin, 2),
                }
            )
            if update.get("scope"):
                for key in self.nodes:
                    if key != "load" and (node == "load" or key != "extract"):
                        emit({"type": "node", "node": key, "status": "skipped"})
            return update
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
                    "extract",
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
        builder.add_edge("report", END)
        return builder.compile()

    def stream(self, text, ctx):
        last = {}
        for mode, part in self.compile().stream(
            {"text": text, "ctx": ctx}, stream_mode=["custom", "values"]
        ):
            if mode == "custom":
                yield part
            else:
                last = part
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
