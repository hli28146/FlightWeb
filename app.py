"""Flask HTTP API and static, same-origin workbench."""

from collections import OrderedDict
from threading import Lock, BoundedSemaphore
from urllib.parse import urlsplit
import os
import json

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
import knowledge_store
from agents import PlanningError
from workflow import ReviewFlow, WorkflowError, read_workflow
import llm
from inference import infer
from settings import ROOT, CONFIG, PROJECT_KEY, asset

app = Flask(__name__, static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=24_000)
app.json.ensure_ascii = False
runs = OrderedDict()
pending_reviews = OrderedDict()
cache_lock = Lock()
analysis_capacity = BoundedSemaphore(1)


def __getattr__(name):
    # 兼容已有测试脚本按模块属性读取默认模板示例。
    if name == "examples":
        return knowledge_store.load(knowledge_store.SEND_SELECTION).TEMPLATE["examples"]
    raise AttributeError(name)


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


def health():
    return {
        "app": "avsend-workbench",
        "project": PROJECT_KEY,
        "pid": os.getpid(),
        "provider": llm.PROVIDER,
        "model": llm.health(),
    }


@app.get("/api/health")
def status():
    return jsonify(health())


@app.get("/api/catalog")
def catalog():
    return jsonify(knowledge_store.catalog())


@app.post("/api/knowledge/validate")
def validate_knowledge():
    payload = request.get_json()
    if not isinstance(payload, dict):
        return error("INPUT", "请选择知识配置。", 400)
    selection = payload.get("selection")
    try:
        return jsonify(knowledge_store.load(selection, validate_only=True))
    except knowledge_store.KnowledgeError as exc:
        return jsonify(
            compatible=False, templates=[], selectedTemplateId=None, revision=None,
            issues=[{"templateId": None, "message": str(exc)}],
        )


@app.route("/api/meta", methods=["GET", "POST"])
def meta():
    payload = request.get_json() if request.method == "POST" else {}
    if not isinstance(payload, dict):
        return error("INPUT", "请选择知识配置。", 400)
    try:
        kb = knowledge_store.load(payload.get("selection"))
        config = read_workflow()
    except (knowledge_store.KnowledgeError, WorkflowError) as exc:
        return error("CONFIG", str(exc), 422)
    template = kb.TEMPLATE
    return jsonify(
        {
            **health(),
            "workflow": config,
            "knowledge": kb.describe(),
            "catalog": knowledge_store.catalog(),
            "examples": template.get("examples", []),
            "template": template["surface"],
            "variants": template["triggerVariants"],
            "notation": template["notation"],
            "fields": [
                {
                    k: s[k]
                    for k in ("id", "label", "presence", "valueType", "definition")
                }
                for s in kb.SLOTS
            ],
            "rules": [{"id": r["id"], "title": r["title"]} for r, _ in kb.CHECKS],
            "ruleCount": len(kb.CHECKS),
        }
    )


@app.post("/api/knowledge/export")
def selected_ontology():
    payload = request.get_json()
    if not isinstance(payload, dict):
        return error("INPUT", "请选择知识配置。", 400)
    try:
        kb = knowledge_store.load(payload.get("selection"))
    except knowledge_store.KnowledgeError as exc:
        return error("CONFIG", str(exc), 422)
    if payload.get("revision") != kb.revision:
        return error("CONFIG", "文件已变动，请刷新右侧配置。", 409)
    return Response(
        kb.ONTOLOGY.serialize(format="xml", encoding="utf8"),
        content_type="application/rdf+xml",
        headers={"Content-Disposition": 'attachment; filename="selected-ontology.owl"'},
    )


@app.get("/api/ontology")
def ontology():
    return send_from_directory(
        asset("ontology").parent, asset("ontology").name, as_attachment=True
    )


@app.get("/api/export/<key>")
def export(key):
    with cache_lock:
        row = runs.get(key)
        content = row["content"] if row else None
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
        row = runs.get(key)
    if row is None:
        return error("EXPIRED", "结果已过期，请重新分析。", 404)
    if not row["sentence"]:
        return error("GENERATION_BLOCKED", "请先完成检查并通过。", 409)
    try:
        kb = knowledge_store.load(row["selection"])
        config = read_workflow()
    except (knowledge_store.KnowledgeError, WorkflowError) as exc:
        return error("CONFIG", str(exc), 409)
    if kb.revision != row["revision"] or config["revision"] != row["workflowRevision"]:
        return error("CONFIG", "知识文件或工作流已变更，请重新检查。", 409)
    return jsonify(sentence=row["sentence"])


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
    if "requirementLevel" in raw:
        if not isinstance(raw["requirementLevel"], str):
            raise ValueError("需求层级应为 OWL 类名。")
        ctx["requirementLevel"] = raw["requirementLevel"]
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
        "followupDefinition",
        "followupFor",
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


def save_export(key, content, sentence, selection, revision, workflow_revision):
    with cache_lock:
        runs[key] = {
            "content": content, "sentence": sentence, "selection": selection,
            "revision": revision, "workflowRevision": workflow_revision,
        }
        while len(runs) > 16:
            runs.popitem(last=False)


def events(text=None, ctx=None, options=None, *, flow=None, confirmed=None):
    try:
        flow = flow or ReviewFlow(options, infer, save_export)
        for item in flow.stream(text, ctx, confirmed=confirmed):
            if item["type"] == "field_review":
                with cache_lock:
                    pending_reviews[flow.id] = flow
                    while len(pending_reviews) > 16:
                        pending_reviews.popitem(last=False)
            yield item
    except (WorkflowError, knowledge_store.KnowledgeError) as exc:
        yield {
            "type": "error",
            "error": {"type": "CONFIG", "message": str(exc)},
            "http": 422,
        }
    except PlanningError as exc:
        yield {
            "type": "error",
            "error": {"type": "PLANNING_FAILED", "message": str(exc)},
            "http": 502,
        }
    except llm.ModelError as exc:
        yield {
            "type": "error",
            "error": {"type": "EXTRACTION_FAILED", "message": str(exc)},
            "http": 502,
        }
    except Exception:
        app.logger.exception("Requirement workflow failed")
        yield {
            "type": "error",
            "error": {
                "type": "PROCESSING_FAILED",
                "message": "工作流执行出错，请检查服务终端和配置。",
            },
            "http": 500,
        }


def analyze(text, ctx):
    """保留 Python 调用方的单次审查接口。"""
    for item in ReviewFlow({"mode": "direct"}, infer, save_export).stream(text, ctx):
        if item["type"] == "result":
            return item["result"]


def stream_response(items):
    response = Response(
        (json.dumps(item, ensure_ascii=False) + "\n" for item in items),
        content_type="application/x-ndjson; charset=utf-8",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
    response.call_on_close(analysis_capacity.release)
    return response


@app.post("/api/analyze/confirm/<key>")
def confirm_analysis(key):
    payload = request.get_json()
    if not isinstance(payload, dict):
        return error("INPUT", "请提交已核对的需求要素。", 400)
    if not analysis_capacity.acquire(blocking=False):
        return error("BUSY", "本机正在分析另一条需求，请稍后重试。", 429)
    streaming = False
    try:
        with cache_lock:
            flow = pending_reviews.get(key)
        if flow is None:
            return error("EXPIRED", "这次核对已结束或过期，请重新提交原句。", 404)
        try:
            confirmed = flow.prepare_confirmation(
                payload.get("fields", {}), payload.get("requirementLevel"), payload.get("fieldTypes", {}),
            )
            kb = knowledge_store.load(flow.kb.selection)
            if kb.revision != flow.kb.revision or read_workflow()["revision"] != flow.cfg["revision"]:
                return error("CONFIG", "审查配置已更新，请重新提交原句。", 409)
        except (ValueError, WorkflowError) as exc:
            return error("INPUT", str(exc), 422)
        with cache_lock:
            pending_reviews.pop(key)
        response = stream_response(events(flow=flow, confirmed=confirmed))
        streaming = True
        return response
    finally:
        if not streaming:
            analysis_capacity.release()


@app.post("/api/analyze")
@app.post("/api/analyze/stream")
def run():
    payload = request.get_json()
    streaming = request.path.endswith("/stream")
    if not isinstance(payload, dict):
        return error("INPUT", "请提交需求文本。", 400)
    text = payload.get("text")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1600:
        return error("INPUT", "请输入 1～1600 字的需求。", 400)
    try:
        ctx = context_from(payload.get("context", {}))
    except ValueError as exc:
        return error("INPUT", str(exc), 400)
    mode = payload.get("mode", "agents" if streaming else "direct")
    if mode not in ("agents", "direct"):
        return error("INPUT", "未知的运行模式。", 400)
    options = {k: payload.get(k) for k in ("selection", "revision", "workflowRevision")}
    options["mode"] = mode
    options["interactive"] = streaming and payload.get("interactive") is True
    if not analysis_capacity.acquire(blocking=False):
        return error("BUSY", "本机正在分析另一条需求，请稍后重试。", 429)

    if streaming:
        return stream_response(events(text.strip(), ctx, options))
    try:
        for item in events(text.strip(), ctx, options):
            if item["type"] == "result":
                return jsonify(item["result"])
            if item["type"] == "error":
                return jsonify({"error": item["error"]}), item["http"]
        return error("PROCESSING_FAILED", "工作流缺少最终结果。", 500)
    finally:
        analysis_capacity.release()


if __name__ == "__main__":
    from waitress import serve

    serve(app, host=CONFIG["server"]["host"], port=CONFIG["server"]["port"], threads=4)
