"use strict";
const $ = (id) => document.getElementById(id);
let meta,
  result,
  busy = false,
  previewVersion = 0,
  inputVersion = 0,
  currentInput,
  ready = false,
  activeTurn;
const fileKeys = ["templateFileId", "rulesFileId", "ontologyFileId"];
const evidenceKeys = ["stateKind", "followupFor", "followupSource", "followupDefinition",
  "stateFor", "stateSource", "stateDefinition"];

function selectedFiles() {
  return Object.fromEntries(fileKeys.map((key) => [key, $(key).value]));
}
function invalidate() {
  inputVersion++;
  currentInput = undefined;
  if (!activeTurn) return;
  $("generate").disabled = true;
  $("generationStatus").textContent = "输入已变更，请重新分析后生成。";
  if (busy && !result) turnStatus("输入已变更，请重新分析。");
}
function setSubmit() {
  $("analyze").disabled = busy || !ready;
}
function preview(data) {
  Object.assign(meta, data);
  $("examples").replaceChildren(new Option("载入示例", ""));
  const cards = meta.examples.map((ex, i) => {
    $("examples").add(new Option(ex.name, String(i)));
    const button = el("button", undefined, "sample-card");
    button.append(el("strong", ex.name), el("span", ex.text));
    button.onclick = () => loadExample(i);
    return button;
  });
  $("sampleCards").replaceChildren(...cards);
  $("samplePanel").hidden = !cards.length;
  showLibrary();
}
function knowledgeStatus(message) {
  $("knowledgeStatus").textContent = message;
  $("knowledgeStatus").classList.toggle("error", Boolean(message));
  feedback(message, Boolean(message));
}
async function updateKnowledge() {
  const version = ++previewVersion;
  invalidate();
  ready = false;
  setSubmit();
  $("selectionSummary").textContent = "正在核对知识文件";
  knowledgeStatus("");
  const files = selectedFiles();
  const preferred = $("templateId").value;
  $("downloadOntology").href = "/api/ontology?" + new URLSearchParams(files);
  try {
    const response = await fetch("/api/knowledge", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...files, templateId: preferred || undefined}),
    });
    const data = await response.json();
    if (version !== previewVersion) return;
    if (!response.ok) throw Error(data.error.message);
    const select = $("templateId");
    select.replaceChildren();
    const enabled = data.catalog.filter((item) => item.enabled);
    if (enabled.length) select.add(new Option("自动识别", "auto"));
    data.catalog.forEach((item) => {
      const option = new Option(item.label + (item.enabled ? "" : "（不可用）"), item.id);
      option.disabled = !item.enabled;
      select.add(option);
    });
    select.value = enabled.some((item) => item.id === preferred) || (enabled.length && preferred === "auto")
      ? preferred : (enabled[0]?.id || "");
    if (!data.preview && enabled.length) {
      await updateKnowledge();
      return;
    }
    ready = Boolean(data.preview);
    const item = enabled.find((option) => option.id === select.value) || enabled[0];
    const label = item?.label;
    const mode = select.value === "auto" ? "自动识别" : label;
    $("analysisTitle").textContent = mode ? mode + "需求分析" : "航电需求分析";
    $("selectionSummary").textContent = mode ? "需求模板  " + mode : "请选择兼容的知识文件";
    $("templateCardTitle").textContent = label ? label + "模板" : "需求模板";
    $("templateCardId").textContent = item?.id || "";
    $("templateCardSummary").textContent = data.preview?.template || "请选择兼容的知识文件。";
    $("samplingEvidence").hidden = item?.id !== "T_Sampling";
    $("sendContext").hidden = item?.id !== "T_Send";
    if (ready) {
      preview(data.preview);
    } else {
      $("examples").replaceChildren(new Option("载入示例", ""));
      $("samplePanel").hidden = true;
      $("libraryBody").replaceChildren(el("p", "请选择兼容的知识文件。"));
      knowledgeStatus(data.issues.join("；") || "当前组合没有可用模板。");
    }
  } catch (err) {
    if (version === previewVersion) {
      $("selectionSummary").textContent = "知识文件未加载";
      $("samplePanel").hidden = true;
      knowledgeStatus(err.message);
    }
  } finally {
    if (version === previewVersion) setSubmit();
  }
}

const el = (tag, text, cls) => {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
function badge(state) {
  return el(
    "span",
    state,
    "badge " +
      ({
        不满足: "bad",
        待判定: "wait",
        不适用: "na",
        未提取: "na",
        检查未完成: "bad",
      }[state] || ""),
  );
}
function table(headers, rows) {
  const t = el("table"),
    h = el("thead"),
    tr = el("tr"),
    b = el("tbody");
  headers.forEach((v) => tr.append(el("th", v)));
  h.append(tr);
  t.append(h, b);
  rows.forEach((cols) => {
    const row = el("tr");
    for (const v of cols) {
      const td = el("td");
      typeof v === "object" ? td.append(v) : (td.textContent = v);
      row.append(td);
    }
    b.append(row);
  });
  const wrapper = el("div", undefined, "table-wrap");
  wrapper.append(t);
  return wrapper;
}
function feedback(text, error = false) {
  $("feedback").textContent = text;
  $("feedback").className = error ? "error" : "";
}
function work(show) {
  $("work").hidden = !show;
  $("library").hidden = show;
  $("workNav").classList.toggle("selected", show);
  $("templateNav").classList.toggle("selected", !show);
  $("workNav").setAttribute("aria-current", show ? "page" : "false");
  $("templateNav").setAttribute("aria-current", show ? "false" : "page");
}
$("workNav").onclick = () => work(true);
$("templateNav").onclick = () => work(false);
$("openKnowledge").onclick = () => $("knowledge").showModal();
$("openContext").onclick = () => $("background").showModal();
$("viewTemplate").onclick = () => {
  $("knowledge").close();
  work(false);
  $("libraryTitle").setAttribute("tabindex", "-1");
  $("libraryTitle").focus();
};
function length() {
  const input = $("sentence");
  $("length").textContent = input.value.length + " / 1600";
  input.style.height = "";
  input.style.height = Math.min(input.scrollHeight, 144) + "px";
}
$("sentence").oninput = () => { length(); invalidate(); };
for (const key of ["topology", "multiplicity", "complete", "extra", ...evidenceKeys]) {
  $(key).addEventListener("input", invalidate);
}
for (const key of fileKeys) $(key).onchange = () => {
  $("preset").value = "";
  updateKnowledge();
};
$("templateId").onchange = updateKnowledge;
$("preset").onchange = () => {
  const preset = meta.presets.find((item) => item.id === $("preset").value);
  if (!preset) return;
  for (const key of fileKeys) $(key).value = preset[key];
  $("templateId").replaceChildren();
  updateKnowledge();
};
$("examples").onchange = () => {
  if ($("examples").value === "") return;
  loadExample(Number($("examples").value));
};
function resetContext(context = {}) {
  for (const key of ["topology", "multiplicity", ...evidenceKeys]) $(key).value = context[key] || "";
  $("complete").checked = Boolean(context.complete);
  const extra = Object.fromEntries(Object.entries(context).filter(([key]) =>
    !["topology", "multiplicity", "complete", ...evidenceKeys].includes(key)));
  $("extra").value = Object.keys(extra).length ? JSON.stringify(extra) : "";
}
function loadExample(index) {
  const ex = meta.examples[index];
  if (!ex) return;
  invalidate();
  $("sentence").value = ex.text;
  $("examples").value = "";
  resetContext(ex.context);
  length();
  feedback("已载入示例及其工程上下文。");
  $("sentence").focus();
}
function showLibrary() {
  const box = $("libraryBody");
  box.replaceChildren(
    el("h2", "需求模板"),
    el("div", meta.template, "quote"),
    el(
      "p",
      Object.entries(meta.notation)
        .map(([mark, meaning]) => mark + " " + meaning)
        .join("　"),
      "muted",
    ),
    el("h3", "触发场景"),
    table(
      ["场景模板", "表达方式"],
      meta.variants.map((v) => [v.id, v.surface]),
    ),
    el("h3", "模板要素"),
    table(
      ["字段", "类型", "出现条件", "填写要求"],
      meta.fields.map((f) => [
        f.label,
        f.valueType,
        { required: "必填", optional: "可选", conditional: "条件必填" }[
          f.presence
        ],
        f.definition,
      ]),
    ),
    el("h3", "已加载的业务规则"),
    table(
      ["编号", "检查内容"],
      meta.rules.map((r) => [r.id, r.title]),
    ),
    el("h3", "SWRL 规则"),
    table(["编号", "表达式"], meta.swrlRules.map((rule) => [rule.id, el("code", rule.expression)])),
  );
}
async function init() {
  try {
    const resp = await fetch("/api/meta");
    meta = await resp.json();
    if (!resp.ok) throw Error("服务不可用");
    $("health").textContent = [meta.model.model, meta.model.message].filter(Boolean).join(" / ");
    $("health").classList.toggle("off", meta.model.ready === false);
    for (const key of fileKeys) {
      for (const item of meta.knowledgeFiles[key]) $(key).add(new Option(item.label, item.id));
      $(key).value = meta.selection[key];
    }
    for (const preset of meta.presets) $("preset").add(new Option(preset.label, preset.id));
    $("preset").value = "send";
    await updateKnowledge();
  } catch (err) {
    $("health").textContent = "服务未连接";
    $("health").classList.add("off");
    $("selectionSummary").textContent = "知识文件未加载";
    feedback("加载工作台失败：" + err.message, true);
  }
}
function highlight(box, text, e) {
  const chars = Array.from(text);
  box.replaceChildren(
    document.createTextNode(chars.slice(0, e.start).join("")),
    el("mark", chars.slice(e.start, e.end).join("")),
    document.createTextNode(chars.slice(e.end).join("")),
  );
}
function groupRule(item) {
  const d = el("div", undefined, "rule"),
    line = el("div", undefined, "line"),
    label = el("strong");
  label.append(el("code", item.id), document.createTextNode(item.title));
  line.append(label, badge(item.status));
  d.append(line);
  if (item.advice) d.append(el("p", item.advice));
  return d;
}
function paint(box, data, tab) {
  const result = data;
  box.replaceChildren();
  if (tab === "fields") {
    const quote = el("div", result.text, "quote");
    box.append(quote);
    const rows = result.fields.map((f) => {
      const e = f.evidence;
      let val = "—";
      if (e) {
        val = el("button", e.text, "fieldpick");
        val.title = "定位原句 [" + e.start + ", " + e.end + ")";
        val.onclick = () => highlight(quote, result.text, e);
      }
      let instance = "—";
      if (f.individual) {
        instance = el("details", undefined, "instance");
        instance.append(
          el("summary", f.individual.types.join(" / ") || "个体"),
          el("code", f.individual.iri),
        );
      }
      return [f.label, val, f.type, instance, e ? e.source : (f.evidenceStatus || "未提取")];
    });
    box.append(table(["模板字段", "原文取值", "模板类型", "本体实例", "证据来源"], rows));
    if (result.rejected.length) {
      box.append(
        el(
          "p",
          "有 " +
            result.rejected.length +
            " 项模型候选因无法定位或与字段定义不符，未写入实例。",
          "muted",
        ),
      );
    }
  } else if (tab === "rules") {
    if (!result.rules.length) {
      box.append(el("p", result.scope));
      return;
    }
    const order = ["不满足", "待判定", "满足", "不适用"];
    for (const state of order) {
      const items = result.rules.filter((r) => r.status === state);
      if (!items.length) continue;
      const d = el("details");
      d.open =
        state === "不满足" || state === "待判定" || state === result.overall;
      d.append(el("summary", state + " · " + items.length + " 项"));
      items.forEach((r) => d.append(groupRule(r)));
      box.append(d);
    }
  } else if (tab === "owl") {
    if (!result.owl) {
      box.append(el("p", result.scope));
      return;
    }
    const o = result.owl;
    const label = {
      consistent: "OWL 一致性检查通过",
      inconsistent: "OWL 本体不一致",
      error: "本体推理未完成",
    }[o.status];
    box.append(
      el("h3", label),
      el(
        "p",
        o.message ||
          (result.rules.some((rule) => rule.status === "不满足")
            ? "HermiT 判定本体与当前实例的断言可以同时成立。原文仍有业务规则未通过，请查看「业务规则」。"
            : "HermiT 判定本体与当前实例的断言可以同时成立。原文字段是否写全，请查看「业务规则」。"),
        "muted",
      ),
    );
    if (o.conclusions?.length)
      box.append(
        table(
          ["推理类别", "推得的结论", "相关规则"],
          o.conclusions.map((c) => [
            c.swrl ? "SWRL" : "OWL",
            c.label + " · " + c.id,
            (c.relatedRules || []).join("、"),
          ]),
        ),
      );
  } else {
    box.append(
      el("h3", "模型原始 JSON"),
      el("pre", JSON.stringify(result.raw, null, 2)),
    );
    if (result.turtle) {
      const r = el("div", undefined, "toolrow");
      r.append(el("h3", "实例断言 · Turtle"));
      const a = el("a", "导出实例与本体 ↓", "subbutton");
      a.href = result.exportUrl;
      r.append(a);
      box.append(r, el("p", result.iri, "muted"), el("pre", result.turtle));
    }
  }
}
function prepareTabs(strip, box, data, key) {
  const buttons = [...strip.querySelectorAll("button")];
  box.id ||= key + "-content";
  function select(name) {
    for (const button of buttons) {
      const selected = button.dataset.tab === name;
      button.classList.toggle("on", selected);
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
      if (selected) box.setAttribute("aria-labelledby", button.id);
    }
    paint(box, data, name);
  }
  buttons.forEach((button, index) => {
    button.id = key + "-" + button.dataset.tab;
    button.setAttribute("aria-controls", box.id);
    button.onclick = () => select(button.dataset.tab);
    button.onkeydown = (event) => {
      const next = ({
        ArrowRight: (index + 1) % buttons.length,
        ArrowLeft: (index + buttons.length - 1) % buttons.length,
        Home: 0,
        End: buttons.length - 1,
      })[event.key];
      if (next === undefined) return;
      event.preventDefault();
      buttons[next].focus();
      select(buttons[next].dataset.tab);
    };
  });
  select("fields");
  return select;
}
function turnStatus(message = "", error = false) {
  const node = $("turnStatus");
  node.textContent = message;
  node.hidden = !message;
  node.classList.toggle("error", error);
}
function scrollToTurn(node) {
  node.scrollIntoView({
    block: "start",
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
  });
}
function archiveTurn() {
  if (!activeTurn) return;
  const article = el("article", undefined, "turn");
  const user = $("results").querySelector(".user-message").cloneNode(true);
  user.removeAttribute("id");
  user.querySelector("p").removeAttribute("id");
  user.querySelector("button").remove();
  const assistant = el("div", undefined, "assistant-message");
  const head = $("results").querySelector(".assistant-head").cloneNode(true);
  head.querySelector("small").removeAttribute("id");
  assistant.append(head);
  if (result) {
    const verdict = $("verdict").cloneNode(true);
    verdict.removeAttribute("id");
    verdict.classList.add("archived-verdict");
    const details = el("details", undefined, "archived-review");
    const tabs = $("review").querySelector(".tabs").cloneNode(true);
    const body = el("div", undefined, "resultbody");
    body.setAttribute("role", "tabpanel");
    body.tabIndex = 0;
    const select = prepareTabs(tabs, body, result, activeTurn.key);
    const suggestion = verdict.querySelector("button");
    if (suggestion) suggestion.onclick = () => { details.open = true; select("rules"); };
    details.append(el("summary", "查看分析明细"), tabs, body);
    assistant.append(verdict, details);
    if (!$("generated").hidden) {
      const generated = el("div", undefined, "archived-sentence");
      generated.append(el("strong", "生成的规范需求"), el("p", $("generated").value));
      assistant.append(generated);
    }
  } else {
    const status = $("turnStatus").cloneNode(true);
    status.removeAttribute("id");
    status.removeAttribute("role");
    assistant.append(status);
  }
  article.append(user, assistant);
  $("transcript").append(article);
  activeTurn.element = article;
}
function beginTurn(text) {
  archiveTurn();
  result = undefined;
  currentInput = undefined;
  const entry = {key: "turn-" + ($("turnList").children.length + 1), element: $("results")};
  const item = el("li");
  const button = el("button", text.replace(/\s+/g, " "));
  button.onclick = () => { work(true); scrollToTurn(entry.element); };
  item.append(button);
  $("turnList").append(item);
  $("history").hidden = false;
  activeTurn = entry;
  $("submittedText").textContent = text;
  $("runInfo").textContent = "";
  $("empty").hidden = true;
  $("results").hidden = false;
  $("output").hidden = true;
  $("generation").hidden = true;
  $("generated").value = "";
  $("generated").hidden = true;
  $("copyGenerated").hidden = true;
  scrollToTurn($("results"));
}
$("editSentence").onclick = () => {
  const input = $("sentence");
  if (input.value !== $("submittedText").textContent) {
    input.value = $("submittedText").textContent;
    length();
    invalidate();
  }
  input.focus();
  input.select();
};
$("newChat").onclick = () => {
  activeTurn = undefined;
  invalidate();
  result = undefined;
  $("history").hidden = true;
  $("turnList").replaceChildren();
  $("transcript").replaceChildren();
  $("empty").hidden = false;
  $("results").hidden = true;
  $("sentence").value = "";
  $("examples").value = "";
  resetContext();
  feedback("");
  work(true);
  length();
  $("sentence").focus();
};
function draw() {
  turnStatus();
  $("output").hidden = false;
  $("runInfo").textContent =
    [result.templateLabel, ...(result.templates || [])].filter(Boolean).join(" / ") + "  ·  " + result.elapsed + " s";
  const v = $("verdict");
  v.replaceChildren();
  v.className =
    result.overall === "不满足"
      ? "issue"
      : result.overall === "满足"
        ? ""
        : "pending";
  v.append(el("strong", result.overall + "　"));
  const failures = result.rules.filter((x) => x.status === "不满足"),
    pending = result.rules.filter((x) => x.status === "待判定");
  v.append(
    document.createTextNode(
      result.scope ||
        "业务规则 " +
          failures.length +
          " 项不满足，" +
          pending.length +
          " 项待判定。",
    ),
  );
  const first = failures[0] || pending[0];
  const select = prepareTabs($("review").querySelector(".tabs"), $("content"), result, "current");
  if (first) {
    v.append(el("p", first.advice));
    const btn = el("button", "查看全部检查与补充建议", "linkText");
    btn.onclick = () => select("rules");
    v.append(btn);
  }
  if (result.owl?.status === "error") v.append(el("p", result.owl.message));
  $("generation").hidden = false;
  $("generate").disabled = !result.generationUrl;
  $("generationStatus").textContent = result.generationIssue ||
    (result.generationUrl ? "" : "复查通过后可生成规范需求。");
  scrollToTurn($("results"));
}
async function submit() {
  if (busy || !ready) return;
  const text = $("sentence").value.trim();
  if (!text) {
    feedback("请先输入一条需求。", true);
    $("sentence").focus();
    return;
  }
  let context = {};
  try {
    const extra = $("extra").value.trim();
    if (extra) {
      context = JSON.parse(extra);
      if (!context || Array.isArray(context) || typeof context !== "object")
        throw Error();
    }
  } catch {
    feedback("关联证据须为有效 JSON 对象。", true);
    return;
  }
  Object.assign(context, {
    topology: $("topology").value,
    multiplicity: $("multiplicity").value,
    complete: $("complete").checked,
  });
  if (!$("samplingEvidence").hidden) for (const key of evidenceKeys) {
    if ($(key).value.trim()) context[key] = $(key).value.trim();
  }
  const version = ++inputVersion;
  const submitted = {text, context, ...selectedFiles(), templateId: $("templateId").value};
  busy = true;
  setSubmit();
  $("analyzeLabel").textContent = "正在分析…";
  beginTurn(text);
  feedback("");
  let sec = 0;
  const status = () => {
    if (version === inputVersion) turnStatus("正在抽取字段并校验本体实例（" + sec + " 秒）");
  };
  status();
  const timer = setInterval(() => {
    sec++;
    status();
  }, 1000);
  try {
    const resp = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(submitted),
    });
    const data = await resp.json();
    if (version !== inputVersion) return;
    if (!resp.ok)
      throw Error(
        ({ EXTRACTION_FAILED: "抽取失败", INPUT: "输入有误", BUSY: "服务忙" }[
          data.error?.type
        ] || "处理失败") +
          " · " +
          (data.error?.message || resp.status),
      );
    if (data.classification) {
      turnStatus({
        multiple: "识别到多项操作，请拆分需求或手动选择模板。",
        none: "没有匹配的已配置模板。",
        uncertain: "无法确定需求类型，请手动选择模板。",
      }[data.classification.status] || "无法确定需求类型，请手动选择模板。", true);
      return;
    }
    result = data;
    currentInput = submitted;
    draw();
  } catch (err) {
    if (version === inputVersion) turnStatus(err.message, true);
  } finally {
    clearInterval(timer);
    busy = false;
    setSubmit();
    $("analyzeLabel").textContent = "分析需求";
  }
}
$("analyze").onclick = submit;
$("sentence").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing && ev.keyCode !== 229) {
    ev.preventDefault();
    submit();
  }
});
$("generate").onclick = async () => {
  if (!currentInput || !result?.generationUrl) return;
  const version = inputVersion;
  $("generate").disabled = true;
  try {
    const response = await fetch(result.generationUrl, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(currentInput),
    });
    const data = await response.json();
    if (version !== inputVersion) return;
    if (!response.ok) throw Error(data.error.message);
    $("generated").value = data.sentence;
    $("generated").hidden = false;
    $("copyGenerated").hidden = false;
  } catch (err) {
    if (version === inputVersion) $("generationStatus").textContent = err.message;
  } finally {
    if (version === inputVersion) $("generate").disabled = false;
  }
};
$("copyGenerated").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("generated").value);
    $("generationStatus").textContent = "已复制。";
  } catch {
    $("generated").select();
    $("generationStatus").textContent = "已选中生成语句，可手动复制。";
  }
};
init();

