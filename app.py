"""Flask HTTP API and static, same-origin workbench."""

from collections import OrderedDict
from threading import Lock, BoundedSemaphore
from time import monotonic
from urllib.parse import urlsplit
import os
import re

from flask import Flask, Response, jsonify, request, send_from_directory
from rdflib import RDF, RDFS, OWL, URIRef
from werkzeug.exceptions import HTTPException
import domain
import llm
import knowledge_selection as knowledge
from inference import infer
from settings import ROOT, CONFIG, PROJECT_KEY, BACKEND_VERSION, asset

app = Flask(__name__, static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=24_000)
app.json.ensure_ascii = False
slots = domain.SLOTS
runs = OrderedDict()
cache_lock = Lock()
analysis_capacity = BoundedSemaphore(1)
examples = domain.TEMPLATE["examples"]


def error(code, message, status):
    return jsonify({"error": {"type": code, "message": message}}), status


@app.before_request
def same_origin():
    host = urlsplit(request.host_url).hostname
    if host not in {"127.0.0.1", "localhost", "::1"}:
        return error("REQUEST", "仅允许本机访问。", 403)
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and origin != request.host_url.rstrip("/"):
        return error("REQUEST", "请求来源与本机工作台不一致。", 403)


@app.errorhandler(HTTPException)
def http_error(exc):
    return error("REQUEST", exc.description, exc.code)


@app.get("/")
def home():
    return send_from_directory(ROOT / "web", "index.html")


@app.get("/assets/<path:name>")
def static_asset(name):
    return send_from_directory(ROOT / "web", name)


def workspace_meta(workspace):
    return {
        "examples": workspace.TEMPLATE["examples"],
        "template": workspace.TEMPLATE["surface"],
        "variants": workspace.TEMPLATE["triggerVariants"],
        "notation": workspace.TEMPLATE["notation"],
        "fields": [
            {k: slot[k] for k in ("id", "label", "presence", "valueType", "definition")}
            for slot in workspace.SLOTS
        ],
        "rules": [{"id": row["id"], "title": row["title"]} for row, _ in workspace.CHECKS],
        "ruleCount": len(workspace.CHECKS),
        "swrlRules": knowledge.swrl_rules(workspace.ONTOLOGY),
    }


@app.get("/api/meta")
def meta():
    return jsonify(
        app="avsend-workbench", project=PROJECT_KEY, backendVersion=BACKEND_VERSION, pid=os.getpid(),
        model=llm.health(), provider=llm.PROVIDER,
        knowledgeFiles=knowledge.catalogue(), presets=knowledge.PRESETS,
        selection=knowledge.DEFAULTS, **workspace_meta(domain.DEFAULT),
    )


@app.post("/api/knowledge")
def knowledge_meta():
    payload = request.get_json()
    if not isinstance(payload, dict):
        return error("INPUT", "请选择知识文件。", 400)
    try:
        selected = knowledge.selection(payload)
        entries = knowledge.available(selected)
        enabled = [item for item in entries if item["enabled"]]
        choice = payload.get("templateId")
        if choice in (None, "auto"):
            choice = enabled[0]["id"] if enabled else None
        item = next((item for item in enabled if item["id"] == choice), None)
        details = workspace_meta(knowledge.resolve(selected, choice)) if item else None
        issues = [item["error"] for item in entries if "error" in item]
        return jsonify(selection=selected, catalog=entries, preview=details, issues=issues)
    except (ValueError, OSError) as exc:
        return error("KNOWLEDGE", str(exc), 422)


@app.get("/api/ontology")
def ontology():
    try:
        selected = knowledge.selection(request.args)
    except ValueError as exc:
        return error("KNOWLEDGE", str(exc), 422)
    path = knowledge.registered_path("ontology", selected["ontologyFileId"])
    return send_from_directory(path.parent, path.name, as_attachment=True)


@app.get("/api/export/<key>")
def export(key):
    with cache_lock:
        record = runs.get(key)
        content = record["owl"] if record else None
    if content is None:
        return error("EXPIRED", "结果已过期，请重新分析。", 404)
    return Response(
        content,
        content_type="application/rdf+xml",
        headers={"Content-Disposition": f'attachment; filename="{key}.owl"'},
    )


@app.post("/api/generate/<key>")
def generate(key):
    with cache_lock:
        record = runs.get(key)
    if record is None:
        return error("EXPIRED", "结果已过期，请重新分析。", 404)
    if request.get_json() != record["input"] or not record["eligible"]:
        return error("GENERATION_BLOCKED", "请先对当前输入完成检查并通过。", 409)
    if not record["sentence"]:
        return error("GENERATION_BLOCKED", "生成模板无法保留本次已核实的全部字段，请核对原句。", 409)
    return jsonify(sentence=record["sentence"])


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


def context_from(raw):
    if not isinstance(raw, dict):
        raise ValueError("上下文必须是 JSON 对象。")
    ctx = {}
    for k, vs in {
        "topology": {"", "multi", "single"},
        "multiplicity": {"", "Single", "Burst"},
        "stateKind": {"", "internal", "external"},
    }.items():
        v = raw.get(k, "")
        if not isinstance(v, str) or v not in vs:
            raise ValueError("未知的上下文选项：" + k)
        if v:
            ctx[k] = v
    if not isinstance(raw.get("complete", False), bool):
        raise ValueError("complete 须为布尔值。")
    ctx["complete"] = raw.get("complete", False)
    for k in (
        "formatSource",
        "formatDefinition",
        "formatFor",
        "stateSource",
        "stateDefinition",
        "stateFor",
        "responseSource",
        "responseDefinition",
        "responseFor",
        "followupSource",
        "followupFor",
        "followupDefinition",
    ):
        if k in raw:
            if not isinstance(raw[k], str) or len(raw[k]) > 500:
                raise ValueError("背景资料格式错误：" + k)
            ctx[k] = raw[k].strip()
    owners = raw.get("portOwners", {})
    if (
        not isinstance(owners, dict)
        or len(owners) > 30
        or any(
            not isinstance(k, str) or (v is not None and not isinstance(v, str))
            for k, v in owners.items()
        )
    ):
        raise ValueError("portOwners 应按 端口角色:标识 → 主体名称 填写。")
    ctx["portOwners"] = owners
    unknown = set(raw) - set(ctx) - {"multiplicity", "topology", "stateKind"}
    if unknown:
        raise ValueError("未识别的背景字段：" + "、".join(sorted(unknown)))
    return ctx


def analyze(text, ctx, workspace=domain.DEFAULT, selected=None, submitted=None):
    start = monotonic()
    hints, _ = workspace.evidence(text, {})
    proposals = llm.extract(
        text, workspace.TEMPLATE, workspace.VOCAB, {k: v["text"] for k, v in hints.items()}
    )
    spans, rejected = workspace.evidence(text, proposals)
    fields = [
        {
            "id": s["id"],
            "label": s["label"],
            "type": s["valueType"],
            "presence": s["presence"],
            "evidence": spans.get(s["id"]),
            "modelValue": proposals.get(s["id"], ""),
        }
        for s in workspace.SLOTS
    ]
    output = {
        "fields": fields,
        "model": llm.MODEL,
        "raw": proposals,
        "rejected": rejected,
        "text": text,
        "selection": selected or knowledge.DEFAULTS,
        "templateId": workspace.TEMPLATE["id"],
        "templateLabel": knowledge.template_info(workspace.TEMPLATE)["label"],
    }
    scope = workspace.TEMPLATE["scope"]
    warning = ""
    if scope["operator"] not in spans or re.search(scope["notSend"], text):
        warning = f"没有识别出本模板适用的肯定{output['templateLabel']}义务。"
    elif (
        re.search(scope["negative"] + "|" + scope["ambiguous"], text)
        or len(re.findall(r"(?:应当|必须|应(?!用|答|急|对|不超过))", text)) > 1
    ):
        warning = "本句涉及禁止、可选或多项义务，请先确认范围或拆成独立的肯定需求。"
    if warning:
        return dict(
            output,
            scope=warning,
            rules=[],
            owl=None,
            overall="待复核",
            elapsed=round(monotonic() - start, 1),
        )
    graph, req, env = workspace.make_instance(text, spans, ctx)
    # Connect each highlighted phrase to its individual, including phrases that
    # are stored solely as an instance of Mention (e.g. the chosen verb).
    by_slot = {field["id"]: field for field in fields}
    for mention in graph.objects(req, workspace.NS.hasMention):
        slot_iri = graph.value(mention, workspace.NS.fills)
        slot_id = str(slot_iri).removeprefix(str(workspace.NS) + "slot_")
        value = graph.value(mention, workspace.NS.denotes)
        individual = value if isinstance(value, URIRef) else mention
        types = set(graph.objects(individual, RDF.type)) | set(
            workspace.ONTOLOGY.objects(individual, RDF.type)
        )
        by_slot[slot_id]["individual"] = {
            "iri": str(individual),
            "mention": str(mention),
            "types": sorted(
                str(t).split("#")[-1] for t in types if t != OWL.NamedIndividual
            ),
        }
    # Business checks use explicit ABox facts. OWL existential entailments cannot fill text slots.
    if workspace.TEMPLATE["id"] == "T_Sampling":
        absent = set()
        if "hasPeriod" in spans and "hasTrigger" not in spans:
            absent.add("hasTrigger")
        if "hasTrigger" in spans and "hasPeriod" not in spans:
            absent.update(("hasPeriod", "hasTimeError"))
        if workspace.NS.DataObject in graph.objects(req, workspace.NS.hasData / RDF.type):
            absent.add("hasAccuracy")

        rejected_fields = {item["field"] for item in rejected}
        for field in fields:
            if field["evidence"]:
                continue
            name = field["id"]
            if name in rejected_fields:
                field["evidenceStatus"] = "候选未通过原文核对"
            elif name in absent:
                field["evidenceStatus"] = "本条不适用"
            elif field["presence"] == "optional":
                field["evidenceStatus"] = "原文未明确（选填）"
            else:
                field["evidenceStatus"] = "未定位到原文"
    workspace.add_context_evidence(graph, req, spans, ctx)
    rules = workspace.check_business(graph, req, spans)
    owl = (
        infer(graph, req) if workspace is domain.DEFAULT
        else infer(graph, req, workspace.ONTOLOGY.serialize(format="xml"))
    )
    swrl = knowledge.swrl_rules(workspace.ONTOLOGY)
    inferred = set(owl.get("classIris", []))
    related = {
        c: [rule["id"] for rule in swrl if any(
            iri in inferred and iri.rsplit("#", 1)[-1] == c for iri in rule["headIris"]
        )]
        for c in owl.get("classes", [])
    }
    labels = workspace.TEMPLATE["ruleConclusions"]
    owl["conclusions"] = [
        {
            "id": c,
            "label": labels.get(c)
            or str(workspace.ONTOLOGY.value(workspace.NS[c], RDFS.label) or c),
            "swrl": bool(related[c]),
            "relatedRules": related[c],
        }
        for c in owl.get("classes", [])
        if c in labels or related[c]
    ]
    candidates = sorted(
        str(v).split("#")[-1] for v in graph.objects(req, workspace.NS.candidate)
    )
    key = env["key"]
    bad = next(
        (
            state
            for state in ("不满足", "待判定")
            if any(r["status"] == state for r in rules)
        ),
        "满足",
    )
    overall = (
        "不满足"
        if owl["status"] == "inconsistent"
        else "检查未完成"
        if owl["status"] == "error"
        else bad
    )
    eligible = overall == "满足" and owl["status"] == "consistent"
    sentence = render_requirement(workspace, spans) if eligible else None
    with cache_lock:
        runs[key] = {
            "owl": (workspace.ONTOLOGY + graph).serialize(format="xml", encoding="utf8"),
            "input": submitted,
            "eligible": eligible and submitted is not None,
            "sentence": sentence,
        }
        while len(runs) > 16:
            runs.popitem(last=False)
    return dict(
        output,
        scope="",
        rules=rules,
        owl=owl,
        overall=overall,
        templates=candidates,
        iri=str(req),
        turtle=graph.serialize(format="turtle"),
        exportUrl="/api/export/" + key,
        generationUrl="/api/generate/" + key if eligible and sentence else None,
        generationIssue="生成模板无法保留全部已核实字段。" if eligible and not sentence else None,
        tripleCount=len(graph),
        elapsed=round(monotonic() - start, 1),
    )


@app.post("/api/analyze")
def run():
    payload = request.get_json()
    if not isinstance(payload, dict):
        return error("INPUT", "请提交需求文本。", 400)
    text = payload.get("text")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1600:
        return error("INPUT", "请输入 1～1600 字的需求。", 400)
    try:
        ctx = context_from(payload.get("context", {}))
    except ValueError as exc:
        return error("INPUT", str(exc), 400)
    if not analysis_capacity.acquire(blocking=False):
        return error("BUSY", "本机正在分析另一条需求，请稍后重试。", 429)
    try:
        selected = knowledge.selection(payload)
        options = knowledge.available(selected)
        enabled = [item for item in options if item["enabled"]]
        if not enabled:
            raise ValueError("；".join(item["error"] for item in options if "error" in item) or "没有已配置的模板。")
        template_id = payload.get("templateId")
        if template_id == "auto":
            status, ids = llm.select_template(text.strip(), enabled)
            if status != "single":
                return jsonify(selection=selected, classification={"status": status, "ids": ids})
            template_id = ids[0]
        elif template_id is None:
            template_id = enabled[0]["id"]
        if not any(item["id"] == template_id for item in enabled):
            entry = next((item for item in options if item["id"] == template_id), {})
            raise ValueError(entry.get("error", "所选模板未配置或不属于当前文件。"))
        workspace = (
            domain.DEFAULT if selected == knowledge.DEFAULTS and template_id == domain.TEMPLATE["id"]
            else knowledge.resolve(selected, template_id)
        )
        return jsonify(analyze(text.strip(), ctx, workspace, selected, payload))
    except (ValueError, OSError) as exc:
        return error("KNOWLEDGE", str(exc), 422)
    except llm.ModelError as exc:
        return error("EXTRACTION_FAILED", str(exc), 502)
    except Exception:
        app.logger.exception("Requirement processing failed")
        return error(
            "PROCESSING_FAILED", "实例构造或规则检查出错，请查看服务终端。", 500
        )
    finally:
        analysis_capacity.release()


if __name__ == "__main__":
    from waitress import serve

    serve(app, host=CONFIG["server"]["host"], port=CONFIG["server"]["port"], threads=4)
