"use strict";
const $ = (id) => document.getElementById(id);
const debugView = new URLSearchParams(location.search).get("debug") === "1";
document.body.classList.toggle("debug-view", debugView);
for (const id of ["panel", "openPanel", "modeControl", "debugFooter"])
  $(id).hidden = !debugView;
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
const iconPaths = {
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6L6 18",
  check: "M4 12l5 5L20 6",
  up: "M12 20V4M5 11l7-7 7 7",
  down: "M6 9l6 6 6-6",
  chevron: "M9 6l6 6-6 6",
  panel: "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M15 4v16",
  panelLeft: "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M9 4v16",
  chat: "M4 5h16v11H9l-5 4zM8 9h8M8 12h6",
  refresh: "M20 4v6h-6M20 10a8.5 8.5 0 1 0-.8 6",
  arrow: "M5 18 18 5M7 5h11v11",
  nodes: "M3 3h6v6H3zM15 3h6v6h-6zM9 15h6v6H9zM6 9v3h12V9M12 12v3",
  sliders:
    "M4 7h8m4 0h4M4 17h4m4 0h8M16 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9.5 9a2.5 2.5 0 1 1 4.4 1.7C13 11.7 12 11.8 12 14m0 3h.01",
  folder:
    "M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18",
  recv: "M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4",
  send: "M12 15V3m-5 5 5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4",
  shield:
    "M12 2c3 2 6 3 8 3v7c0 5-4 8-8 10-4-2-8-5-8-10V5c2 0 5-1 8-3M8 12l3 3 5-6",
  scan: "M8 3H4v5m12-5h4v5M4 16v5h4m12-5v5h-4M3 12h18M9 8h6M9 16h6",
  pen: "M5 16l12-12q1-1 2 0l1 1q1 1 0 2L8 19l-5 2 2-5m10-10 3 3M14 20h7",
  cube: "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5",
  formula: "M17 4h-4q-2 0-2.5 3l-3 11q-.5 2-3 2H3M6 10h9m-2 5 6 6m0-6-6 6",
  rules: "M3 6l2 2 3-4M11 6h10M3 13l2 2 3-4m3 2h10M3 20h5m3 0h10",
  template: "M5 3h10l4 4v14H5zM14 3v5h5M8 12h8m-8 4h5",
};
function icon(name) {
  const ns = "http://www.w3.org/2000/svg",
    svg = document.createElementNS(ns, "svg");
  for (const [k, v] of Object.entries({
    class: "ic",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "1.8",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "aria-hidden": "true",
  }))
    svg.setAttribute(k, v);
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", iconPaths[name]);
  svg.append(path);
  return svg;
}
document
  .querySelectorAll("[data-icon]")
  .forEach((n) => n.replaceWith(icon(n.dataset.icon)));
function button(label, fn, cls) {
  const b = el("button", label, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function tile(symbol, cls = "") {
  const t = el("span", undefined, "tile " + cls);
  t.append(icon(symbol));
  return t;
}
function paragraph(text) {
  return el("p", text);
}
function optionSelect(items, value) {
  const s = el("select");
  for (const [id, label] of items) s.add(new Option(label, id));
  s.value = value;
  if (s.selectedIndex < 0) s.selectedIndex = 0;
  return s;
}
function labelled(name, input) {
  const label = el("label", name);
  label.append(input);
  return label;
}
function dialog(title, ...content) {
  $("title").textContent = title;
  $("body").replaceChildren(...content);
  $("foot").replaceChildren();
  if (!$("dialog").open) $("dialog").showModal();
}
function closeDialog() {
  $("dialog").close();
}
$("close").onclick = closeDialog;
$("dialog").addEventListener("click", (e) => {
  if (e.target === $("dialog")) {
    const r = $("dialog").getBoundingClientRect();
    if (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
      closeDialog();
  }
});
function panel(open) {
  document.body.classList.toggle("showSide", open);
  document.body.classList.toggle("collapsed", !open);
}
$("closePanel").onclick = $("veil").onclick = () => panel(false);
$("openPanel").onclick = () => panel(true);
const mobileHistory = matchMedia("(max-width: 720px)");
let desktopHistoryOpen = true;
function showHistory(open, restoreFocus = false) {
  const onMobile = mobileHistory.matches;
  if (!onMobile) desktopHistoryOpen = open;
  const overlay = onMobile && open;
  document.body.classList.toggle("history-open", open);
  $("openHistory").setAttribute("aria-expanded", String(open));
  $("historyVeil").hidden = !overlay;
  $("chatSidebar").inert = !open;
  $("main").inert = overlay;
  if (restoreFocus) $(open ? "closeHistory" : "openHistory").focus();
}
$("openHistory").onclick = () => showHistory(true, true);
$("closeHistory").onclick = $("historyVeil").onclick = () => showHistory(false, true);
mobileHistory.addEventListener("change", () => showHistory(!mobileHistory.matches && desktopHistoryOpen));
showHistory(!mobileHistory.matches);
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || $("dialog").open) return;
  if (mobileHistory.matches && document.body.classList.contains("history-open")) showHistory(false, true);
  else if (document.body.classList.contains("showSide")) panel(false);
});
let meta = null,
  busy = false,
  loading = false,
  context = {},
  stages = {},
  plans = {},
  loadedAgents = [],
  conversation = [],
  past = [];
const statuses = {
  running: "执行中",
  done: "已完成",
  error: "出错",
  skipped: "已跳过",
  waiting: "等待中",
  confirming: "待你确认",
};
function feedback(message, error = false) {
  $("feedback").textContent = message;
  $("feedback").classList.toggle("error", error);
}
function updateControls() {
  const lock = busy || loading;
  for (const id of [
    "refresh",
    "mode",
    "newChat",
    "context",
    "switch",
  ])
    $(id).disabled = lock;
  for (const item of $("history").querySelectorAll("button")) item.disabled = lock;
  $("send").disabled = lock || !meta;
  if ($("templateSelector")) $("templateSelector").disabled = lock;
  $("sentence").readOnly = busy;
  $("modeLabel").textContent = $("mode").selectedOptions[0].text;
  $("refresh").classList.toggle("loading", loading);
  const count = Object.values(context).filter(Boolean).length;
  $("ctxNumber").textContent = count ? String(count) : "";
}
function resize() {
  const box = $("sentence");
  box.style.height = "auto";
  box.style.height = Math.min(218, box.scrollHeight) + "px";
  $("count").textContent = box.value.length ? box.value.length + " / 1600" : "";
}
$("sentence").addEventListener("input", resize);
function draft(text, ctx) {
  if (busy) return;
  context = { ...ctx };
  $("sentence").value = text;
  resize();
  $("sentence").focus();
  updateControls();
  feedback("");
}
function showExamples() {
  $("examples").replaceChildren();
  meta.examples.forEach((ex, i) => {
    const card = button("", () => draft(ex.text, ex.context), "example");
    const row = el("div", undefined, "row");
    const kind = ex.name?.includes("接收")
      ? "recv"
      : ex.name?.includes("完整")
        ? "shield"
        : "send";
    row.append(
      tile(kind, { recv: "", shield: "green", send: "purple" }[kind]),
      icon("arrow"),
    );
    const excerpt =
      ex.text.split(/[，。]/).find((part) => part.includes("协议")) || ex.text;
    const preview = excerpt.includes("协议")
      ? "…" + excerpt.slice(Math.max(0, excerpt.indexOf("协议") - 4)) + "…"
      : excerpt;
    card.append(
      row,
      el("strong", ex.name || "示例 " + (i + 1)),
      paragraph(preview),
    );
    card.title = ex.text;
    $("examples").append(card);
  });
}
function updatePanel() {
  if (!meta || !debugView) return;
  const wf = meta.workflow;

  const expanded = new Set(
    [...$("agents").querySelectorAll("details[open]")].map(
      (n) => n.dataset.agent,
    ),
  );
  $("agents").replaceChildren();
  const multi = $("mode").value === "agents";
  $("agentCount").textContent = multi
    ? loadedAgents.length
      ? loadedAgents.length + " 个已加载"
      : wf.agents.length + " 个已配置"
    : "直接审查";
  wf.agents.forEach((agent, i) => {
    const d = el("details", undefined, "agent");
    d.dataset.agent = agent.id;
    d.open = expanded.has(agent.id);
    const s = el("summary"),
      node = wf.nodes.find((n) => n.agent === agent.id);
    const phase = stages[node.id]?.status,
      plan = plans[agent.id];
    let state = loadedAgents.includes(agent.id) ? "已加载" : "已配置";
    if (phase)
      state = phase === "running" && !plan ? "规划中" : statuses[phase];
    s.append(
      tile(["scan", "shield", "pen"][i], ["", "purple", "green"][i]),
      el("span", agent.name),
      el("small", multi ? state : "未启用"),
      icon("chevron"),
    );
    const b = el("div", undefined, "agentBody");
    b.append(paragraph(agent.description));
    if (plan) {
      b.append(el("strong", "本轮任务计划"));
      const list = el("ul");
      for (const name of plan.steps) {
        const step = plan.tools[name] || { status: "waiting" };
        const label =
          wf.tools[name] +
          (plan.suggested.includes(name) ? "" : "（必做补入）");
        list.append(
          el(
            "li",
            label + " · " + (step.detail || statuses[step.status]),
            step.status,
          ),
        );
      }
      b.append(list);
    }
    b.append(
      el("strong", "规划指令"),
      paragraph(agent.instructions),
      el("strong", "可用工具"),
      paragraph(agent.tools.map((k) => wf.tools[k]).join("、")),
      paragraph("模型 · " + meta.model.model),
    );
    d.append(s, b);
    $("agents").append(d);
  });
}
function resetStages() {
  stages = {};
  plans = {};
  loadedAgents = [];
  updatePanel();
}
$("mode").onchange = () => {
  resetStages();
  updateControls();
};
function handleProgress(e) {
  if (e.type === "node") stages[e.node] = e;
  if (e.type === "plan") plans[e.agent] = { ...e, tools: {} };
  if (e.type === "loaded") loadedAgents = e.agents;
  if (e.type === "tool" && plans[e.agent]) plans[e.agent].tools[e.tool] = e;
  updatePanel();
}
function chatMode(enabled) {
  $("workspace").classList.toggle("active", enabled);
  $("home").hidden = $("presets").hidden = enabled;
  $("thread").hidden = !enabled;
  $("sentence").placeholder = enabled
    ? "继续输入需求，或在这里修改原句…"
    : "输入需求，或从下方选择示例…";
  $("sentence").rows = enabled ? 2 : 3;
}
function mount(turn) {
  const msg = el("div", turn.text, "question"),
    answer = el("div", undefined, "answer");
  const area = el("div", undefined, "answerArea");
  const progress = el("details", undefined, "turn-flow");
  progress.append(el("summary", "审查过程"), el("ol"));
  const content = el("div");
  content.setAttribute("aria-live", "polite");
  area.append(progress, content);
  answer.append(el("i", undefined, "brandmark"), area);
  $("thread").append(msg, answer);
  if (turn.result || turn.error) finishTurn(turn, content);
  if (turn.fieldReview) {
    turn.artifacts ??= window.renderAnalysisArtifacts(turn.fieldReview);
    renderFieldReview(turn, content);
  }
  renderTurnFlow(turn, progress);
  return content;
}

function workflowSteps(nodes) {
  const checks = nodes.filter(node => ["review", "infer"].includes(node.id));
  return nodes.flatMap(node => {
    if (node === checks[0]) return [{ id: "validation", label: "需求校验", nodes: checks }];
    return checks.includes(node) ? [] : [{ ...node, nodes: [node] }];
  });
}

function stepStatus(step, timing) {
  const states = step.nodes.map(node => timing[node.id]?.status || "waiting");
  if (states.includes("running")) return "running";
  if (states.includes("error")) return "error";
  if (states.every(status => status === "done")) return "done";
  if (states.every(status => status === "skipped")) return "skipped";
  if (states.includes("confirming")) return "confirming";
  return "waiting";
}

function stepDuration(step, timing, now) {
  const events = step.nodes.map(node => timing[node.id]).filter(event => event?.startedAt != null);
  if (!events.length) return null;
  if (step.nodes.length === 1 && Number.isFinite(events[0].elapsed)) return events[0].elapsed;
  const start = Math.min(...events.map(event => event.startedAt));
  const end = Math.max(...events.map(event => event.endedAt ?? now));
  return Math.max((end - start) / 1000, ...events.map(event => event.elapsed ?? 0));
}

function visitedSteps(turn) {
  return turn.steps.filter(step => step.nodes.some(node =>
    turn.timing[node.id] && turn.timing[node.id].status !== "skipped"
  ));
}

function updateTurnTiming(turn, progress) {
  const now = performance.now();
  const steps = visitedSteps(turn);
  const done = steps.filter(step => stepStatus(step, turn.timing) === "done").length;
  const running = steps.find(step => stepStatus(step, turn.timing) === "running");
  const state = turn.timing.confirm?.status === "confirming"
    ? "待确认需求要素" : running ? running.label + "中" : done + " 步已完成";
  const seconds = turn.result?.elapsed ?? (turn.activeMs + (turn.activeSince == null ? 0 : now - turn.activeSince)) / 1000;
  progress.firstElementChild.textContent = "审查过程 · " + state + " · " + seconds.toFixed(1) + " 秒";
  const clocks = progress.querySelectorAll(".step-clock");
  steps.forEach((step, index) => {
    const status = stepStatus(step, turn.timing);
    const duration = stepDuration(step, turn.timing, now);
    const label = status === "skipped" && step.id === "generate" ? "未生成" : statuses[status];
    clocks[index].textContent = duration == null || ["waiting", "confirming", "skipped"].includes(status)
      ? label : (status === "done" ? "" : label + " · ") + duration.toFixed(2) + " 秒";
  });
}

function renderTurnFlow(turn, progress) {
  const list = progress.querySelector(":scope > ol");
  list.replaceChildren(...visitedSteps(turn).map(step => {
    const status = stepStatus(step, turn.timing);
    const item = el("li", undefined, "turn-flow-step");
    item.dataset.step = step.id;
    const row = el("div", undefined, "stage " + status);
    const dot = el("span", undefined, "dot");
    dot.setAttribute("aria-hidden", "true");
    if (status === "done" || status === "error")
      dot.append(icon(status === "done" ? "check" : "close"));
    row.append(dot, el("span", step.label), el("em", undefined, "step-clock"));
    item.append(row);
    const outputs = turn.artifacts?.[step.id] || [];
    const agents = step.nodes.map(node => node.agent).filter(Boolean);
    const tools = debugView && turn.events.filter(event =>
      event.type === "tool" && agents.includes(event.agent) && event.status === "done"
    );
    if (outputs.length || tools?.length) {
      const content = el("div", undefined, "analysis-result step-artifacts");
      content.append(...outputs);
      if (tools?.length) {
        const log = el("details", undefined, "turn-flow-tools");
        log.append(el("summary", "执行明细"));
        for (const tool of tools) log.append(paragraph(turn.labels[tool.tool] + " · " + tool.detail));
        content.append(log);
      }
      item.append(content);
    }
    return item;
  }));
  updateTurnTiming(turn, progress);
}

function recordStep(turn, event) {
  if (event.type !== "node") return;
  const now = performance.now();
  const previous = turn.timing[event.node];
  turn.timing[event.node] = {
    ...event,
    startedAt: event.status === "running" ? now : previous?.startedAt,
    endedAt: event.status === "running" ? null : now,
  };
}

function renderFieldReview(turn, content, { open = false } = {}) {
  const review = turn.fieldReview;
  const edits = turn.fieldEdits;
  const typeEdits = (turn.fieldTypeEdits ??= {});
  let levelPicker;
  const title = "确认需求要素";
  const modal = el("dialog", undefined, "field-review-dialog");
  modal.setAttribute("aria-label", title);
  const form = el("form", undefined, "field-review");
  const heading = el("h3", title);
  heading.tabIndex = -1;
  heading.setAttribute("autofocus", "");
  const header = el("header", undefined, "field-review-header");
  const close = button("", () => modal.close(), "field-review-close");
  close.append(icon("close"));
  close.setAttribute("aria-label", "稍后确认");
  close.title = "稍后确认";
  header.append(heading, close);
  const fields = el("div", undefined, "field-review-body");
  form.append(header, fields);
  const source = el("div", undefined, "field-review-source");
  source.append(el("span", "原文"), el("p", review.text));
  fields.append(source);
  const requirement = el("div", undefined, "requirement-review");
  requirement.append(el("span", review.requirement?.type.label || review.templateLabel, "field-review-kind"));
  fields.append(requirement);
  const columns = el("div", undefined, "field-review-columns");
  const inputs = el("div", undefined, "field-review-inputs field-review-main");
  inputs.append(el("h4", "需求要素"));
  columns.append(inputs);
  if (review.requirement) {
    const { level, levels } = review.requirement;
    levelPicker = optionSelect(
      [["", "请选择需求层级"], ...levels.map(item => [item.id, item.label])],
      turn.requirementLevel ?? level?.id ?? "",
    );
    levelPicker.addEventListener("change", () => { turn.requirementLevel = levelPicker.value; });
    requirement.append(labelled("需求层级（必填）", levelPicker));
  }
  const groups = new Map();
  const ownerGroups = new Map(review.fields
    .filter(field => field.group && ["samples", "sendsTo"].includes(field.path?.[0]))
    .map(field => [field.path[0], field.group]));
  const shortTypes = new Set(["Period", "TimeError", "SamplingAccuracy", "ResponseTime",
    "Tolerance", "ResultDeviation", "TimeQuantity", "QuantityTolerance", "Integer",
    "Port", "Protocol", "Unit"]);
  for (const field of review.fields) {
    if (field.valueChoices) {
      const value = edits[field.id] ?? field.evidence?.text ?? "";
      const selected = field.valueChoices.find(choice => [choice, choice + "级", choice + "层"].includes(value));
      levelPicker = optionSelect(
        [["", "请选择需求层级"], ...field.valueChoices.map(choice => [choice, choice + "级"])],
        selected ?? "",
      );
      levelPicker.addEventListener("change", () => { edits[field.id] = levelPicker.value; });
      requirement.append(labelled("需求层级（必填）", levelPicker));
      continue;
    }
    const input = el("input");
    input.maxLength = 180;
    input.value = edits[field.id] ?? field.evidence?.text ?? "";
    input.placeholder = "未填写";
    const label = labelled(field.label, input);
    const value = field.evidence;
    const cell = el("div", undefined, "field-review-cell");
    if (shortTypes.has(field.type)) cell.classList.add("short-value");
    cell.append(label);
    const choices = field.typeChoices;
    if (choices?.length) {
      const initialType = () => input.value.trim() === value?.text ? field.suggestedType || "" : "";
      const picker = optionSelect(
        [["", "请选择类型"], ...choices.map(option => [
          option.id, option.depth ? "　".repeat(option.depth) + "↳ " + option.label : option.label,
        ])],
        typeEdits[field.id] ?? initialType(),
      );
      picker.options[0].disabled = true;
      picker.options[0].hidden = true;
      picker.setAttribute("aria-label", field.label + "类型");
      picker.title = field.label + "类型";
      const updatePicker = () => {
        picker.disabled = !input.value.trim();
        picker.options[0].text = picker.disabled ? "请先填写取值" : "请选择类型";
      };
      updatePicker();
      picker.addEventListener("change", () => { typeEdits[field.id] = picker.value; });
      input.addEventListener("input", () => {
        picker.value = initialType();
        delete typeEdits[field.id];
        updatePicker();
      });
      cell.classList.add("has-type");
      cell.append(picker);
    }
    if (value) {
      const original = "原文「" + value.text + "」";
      input.title = original;
      const evidence = el("small", original, "field-review-evidence");
      const showEvidence = () => { evidence.hidden = input.value === value.text; };
      showEvidence();
      input.addEventListener("input", showEvidence);
      cell.append(evidence);
    }
    input.addEventListener("input", () => { edits[field.id] = input.value; });
    const groupName = field.group || ownerGroups.get(field.id);
    if (groupName) {
      if (!groups.has(groupName)) {
        const group = el("fieldset", undefined, "field-review-inputs");
        group.append(el("legend", groupName));
        groups.set(groupName, group);
      }
      groups.get(groupName).append(cell);
    } else inputs.append(cell);
  }
  if (groups.size) {
    const grouped = el("div", undefined, "field-review-groups");
    grouped.append(...groups.values());
    columns.append(grouped);
  } else columns.classList.add("without-groups");
  const footer = el("div", undefined, "field-review-actions");
  const message = el("p", undefined, "error");
  message.setAttribute("role", "status");
  const apply = el("button", "确认并继续检查", "primary");
  apply.type = "submit";
  if (levelPicker) {
    levelPicker.required = true;
    const requireLevel = () => { apply.disabled = !levelPicker.value; };
    levelPicker.addEventListener("change", requireLevel);
    requireLevel();
  }
  footer.append(
    button("修改原句", () => {
      modal.close();
      draft(turn.text, turn.context);
    }, "link"),
    apply,
  );
  fields.append(columns);
  form.append(message, footer);
  modal.append(form);
  modal.addEventListener("cancel", event => {
    if (busy) event.preventDefault();
  });
  const entry = el("div", undefined, "field-review-prompt");
  const reopen = button(title, () => modal.showModal(), "primary");
  reopen.setAttribute("aria-haspopup", "dialog");
  entry.append(el("span", "确认后继续检查"), reopen);
  form.onsubmit = async event => {
    event.preventDefault();
    if (busy || loading || apply.disabled) return;
    const payload = {
      fields: edits,
      fieldTypes: typeEdits,
    };
    if (review.requirement) payload.requirementLevel = levelPicker.value;
    await runTurn(turn, content, review.confirmUrl, payload);
  };
  content.replaceChildren(entry, modal);
  if (open) {
    reopen.focus({ preventScroll: true });
    modal.showModal();
  }
}
function finishTurn(turn, area) {
  area.replaceChildren();
  const progress = area.previousElementSibling;
  if (turn.result) {
    turn.artifacts = window.renderAnalysisArtifacts(turn.result);
    area.append(
      window.renderAnalysis(
        turn.result,
        () => reviseTurn(turn),
        async templateId => {
          const ok = await loadMeta({ ...turn.result.selection, templateId }, "已选择模板，请重新提交。");
          if (ok) draft(turn.text, turn.context);
        },
      ),
    );
  } else {
    area.append(
      el("p", turn.error, "error"),
      button("重新编辑", () => draft(turn.text, turn.context), "link"),
    );
  }
  if (debugView && turn.events?.length)
    progress.append(button("查看本轮执行记录", () => showEvents(turn), "logline"));
}
function showEvents(turn) {
  const rows = [];
  for (const e of turn.events) {
    if (e.type === "loaded")
      rows.push(
        paragraph(
          (e.mode === "agents" ? "多智能体" : "直接审查") +
            " · 知识版本 " +
            e.revision +
            " · 工作流 " +
            e.workflowRevision,
        ),
        paragraph(
          [
            e.selection.ontology,
            ...e.selection.modules,
            e.selection.rules,
            e.selection.template,
          ].join(" / "),
        ),
      );
    if (e.type === "node")
      rows.push(
        el(
          "h3",
          turn.labels[e.node] +
            " · " +
            statuses[e.status] +
            (e.elapsed != null ? " · " + e.elapsed + " 秒" : ""),
        ),
      );
    if (e.type === "plan")
      rows.push(
        paragraph(
          turn.labels[e.agent] +
            "计划 · " +
            e.steps
              .map(
                (k) =>
                  turn.labels[k] +
                  (e.suggested.includes(k) ? "" : "（必做补入）"),
              )
              .join(" → "),
        ),
      );
    if (e.type === "tool" && e.status === "done")
      rows.push(paragraph(turn.labels[e.tool] + " · " + e.detail));
  }
  dialog("本轮执行记录", ...rows);
}
function changeChat(next) {
  if (busy || loading) return;
  if (mobileHistory.matches) showHistory(false);
  if (conversation === next) {
    $("sentence").focus();
    return;
  }
  if (
    conversation.length &&
    conversation !== next &&
    !past.includes(conversation)
  )
    past.unshift(conversation);
  past = past.filter((item) => item !== next);
  conversation = next;
  $("thread").replaceChildren();
  chatMode(!!next.length);
  resetStages();
  renderHistory();
  draft("", {});
  next.forEach(mount);
  $("workspace").scrollTop = $("workspace").scrollHeight;
}
$("newChat").onclick = () => changeChat([]);
function renderHistory() {
  const all = [conversation, ...past].filter((t) => t.length);
  $("historyEmpty").hidden = all.length > 0;
  $("history").replaceChildren(...all.map((thread) => {
    const item = el("li");
    const title = thread[0].text.replace(/\s+/g, " ");
    const link = button("", () => changeChat(thread), "historyItem");
    link.append(icon("chat"), el("span", title));
    link.title = title;
    link.disabled = busy || loading;
    if (thread === conversation) link.setAttribute("aria-current", "true");
    item.append(link);
    return item;
  }));
}
async function reviseTurn(turn) {
  if (busy || loading) return;
  const selection = turn.result.selection;
  if (selection && JSON.stringify(selection) !== JSON.stringify(meta.knowledge.selection)) {
    const ok = await loadMeta(selection);
    if (!ok) return;
  }
  draft(turn.text, turn.context);
}

$("context").onclick = () => showContext(meta?.knowledge.template.id);

function showContext(templateId) {
  const topology = optionSelect(
    [
      ["", "尚未确认"],
      ["single", "直连单个外部对象"],
      ["multi", "同一总线多个设备"],
    ],
    context.topology || "",
  );
  const times = optionSelect(
    [
      ["", "尚未确认"],
      ["Single", "单次发送"],
      ["Burst", "连续多次发送"],
    ],
    context.multiplicity || "",
  );
  const complete = el("input");
  complete.type = "checkbox";
  complete.checked = !!context.complete;
  const label = el("label");
  label.append(
    complete,
    document.createTextNode(" 本条允许引用的相关资料已审查完毕"),
  );
  const extra = el("textarea");
  extra.rows = 4;
  extra.placeholder = '例如 {"portOwners":{"senderPort:TX1":"导航应用"}}';
  const others = { ...context };
  for (const k of ["topology", "multiplicity", "complete"]) delete others[k];
  const message = el("p", "", "error");
  const stateKind = optionSelect([
    ["", "尚未确认"], ["internal", "内部变量或状态"], ["external", "外部事件"],
  ], context.stateKind || "");
  const fields = [
    ["stateFor", "触发条件原文"],
    ["stateSource", "状态变化需求编号"],
    ["stateDefinition", "状态变化说明"],
  ];
  if (templateId === "T_Sampling") {
    fields.push(
      ["followupFor", "采样数据原文"],
      ["followupSource", "后续处理需求编号"],
      ["followupDefinition", "后续处理或状态位更新说明"],
    );
  }
  const evidenceControls = fields.map(([key, caption]) => {
    const field = el("input");
    field.maxLength = 500;
    field.value = context[key] || "";
    delete others[key];
    return { key, field, label: labelled(caption, field) };
  });
  delete others.stateKind;
  extra.value = Object.keys(others).length ? JSON.stringify(others, null, 2) : "";
  dialog(
    "补充需求背景",
    paragraph("填写有助于检查的已确认信息，保存后重新提交。"),
    ...(templateId === "T_Send" ? [labelled("连接拓扑", topology), labelled("每次启动", times), label] : []),
    labelled("触发来源", stateKind),
    ...evidenceControls.map(item => item.label),
    ...(debugView ? [labelled("关联证据（可选 JSON）", extra)] : []),
    message,
  );
  $("foot").append(
    button("清空", () => {
      context = {};
      updateControls();
      closeDialog();
    }),
    button(
      "应用",
      () => {
        try {
          const obj = JSON.parse(extra.value.trim() || "{}");
          if (!obj || typeof obj !== "object" || Array.isArray(obj))
            throw Error();
          context = {
            ...obj,
            ...Object.fromEntries(evidenceControls.map(({ key, field }) => [key, field.value])),
            stateKind: stateKind.value,
            topology: topology.value,
            multiplicity: times.value,
            complete: complete.checked,
          };
          updateControls();
          closeDialog();
        } catch {
          message.textContent = "请输入有效的 JSON 对象。";
        }
      },
      "primary",
    ),
  );
}
$("help").onclick = () =>
  dialog(
    "使用说明",
    el("h3", "提交需求"),
    paragraph(
      "输入需求或选择示例，按 Enter 提交检查。使用 Shift + Enter 换行。",
    ),
    el("h3", "查看结果并修改"),
    paragraph(
      "在检查结果里查看需要补充的信息。可以修改原句、补充背景，再检查一次。",
    ),
    el("h3", "生成规范表述"),
    paragraph(
      "检查通过后，如果当前需求支持生成，结果中会出现“生成规范表述”。",
    ),
    paragraph("当前页面的历史对话可从左栏打开，刷新页面后会清空。"),
  );
async function request(path, body) {
  const resp = await fetch(
    path,
    body == null
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw Error(err.error?.message || "服务返回 " + resp.status);
  }
  return resp;
}
async function* readEvents(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) if (line.trim()) yield JSON.parse(line);
    }
    if (buffer.trim()) yield JSON.parse(buffer);
  } finally {
    reader.releaseLock();
  }
}
async function runTurn(turn, area, path, payload) {
  busy = true;
  updateControls();
  const progress = area.previousElementSibling;
  turn.activeSince = performance.now();
  const timer = setInterval(() => updateTurnTiming(turn, progress), 100);
  const current = el("p", "正在处理…", "working");
  const reviewModal = area.querySelector(".field-review-dialog");
  const reviewForm = reviewModal?.querySelector("form");
  const enabledControls = reviewForm ? [...reviewForm.elements].filter(control => !control.disabled) : [];
  if (reviewForm) {
    for (const control of enabledControls) control.disabled = true;
    reviewForm.querySelector(".error").textContent = "";
  } else area.replaceChildren(current);
  let accepted = false;
  try {
    const response = await request(path, payload);
    accepted = true;
    turn.fieldReview = null;
    reviewModal?.close();
    area.replaceChildren(current);
    for await (const event of readEvents(response)) {
      if (event.type === "error") throw Error(event.error.message);
      if (event.type === "result") turn.result = event.result;
      else if (event.type === "field_review") turn.fieldReview = event;
      else {
        turn.events.push(event);
        recordStep(turn, event);
        handleProgress(event);
        if (event.type === "node" && event.status === "running")
          current.textContent = (["review", "infer"].includes(event.node)
            ? "需求校验" : turn.labels[event.node] || "正在处理") + "…";
        renderTurnFlow(turn, progress);
      }
    }
    if (!turn.fieldReview && !turn.result) throw Error("连接中断，请重试。");
    if (turn.fieldReview) {
      turn.artifacts = window.renderAnalysisArtifacts(turn.fieldReview);
      renderFieldReview(turn, area, { open: true });
    } else {
      finishTurn(turn, area);
    }
  } catch (err) {
    if (!accepted && reviewForm) {
      const message = reviewForm.querySelector(".error");
      message.textContent = err.message;
      for (const control of enabledControls) control.disabled = false;
    } else {
      turn.error = debugView ? err.message : "这次检查未能完成，请重新提交。";
      const latest = new Map(turn.events.filter(e => e.type === "node").map(e => [e.node, e]));
      for (const node of latest.values()) {
        if (node.status !== "running" && node.status !== "confirming") continue;
        const failed = { ...node, status: "error" };
        turn.events.push(failed);
        recordStep(turn, failed);
        handleProgress(failed);
      }
      finishTurn(turn, area);
    }
  } finally {
    clearInterval(timer);
    turn.activeMs += performance.now() - turn.activeSince;
    turn.activeSince = null;
    renderTurnFlow(turn, progress);
    busy = false;
    updateControls();
    const workspace = $("workspace");
    workspace.scrollTop += (turn.fieldReview ? area : progress).getBoundingClientRect().top -
      workspace.getBoundingClientRect().top - 24;
  }
}

$("composer").onsubmit = async (event) => {
  event.preventDefault();
  if (!meta || busy || loading) return;
  const text = $("sentence").value.trim();
  if (!text) {
    feedback("请先输入需求内容。", true);
    $("sentence").focus();
    return;
  }
  const wf = meta.workflow;
  const turn = {
    text,
    context: { ...context },
    events: [],
    fieldEdits: {},
    steps: workflowSteps(wf.nodes),
    timing: {},
    activeMs: 0,
    activeSince: null,
    labels: { ...wf.tools },
  };
  for (const n of wf.nodes) turn.labels[n.id] = n.label;
  for (const a of wf.agents) turn.labels[a.id] = a.name;
  conversation.push(turn);
  renderHistory();
  resetStages();
  feedback("");
  chatMode(true);
  $("sentence").value = "";
  resize();
  const area = mount(turn);
  $("workspace").scrollTop = $("workspace").scrollHeight;
  await runTurn(turn, area, "/api/analyze/stream", {
    text,
    context: turn.context,
    mode: $("mode").value,
    selection: meta.knowledge.selection,
    revision: meta.knowledge.revision,
    workflowRevision: wf.revision,
    interactive: true,
  });
};
$("sentence").onkeydown = (event) => {
  if (event.key === "Enter" && !event.isComposing && !event.shiftKey) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
};
