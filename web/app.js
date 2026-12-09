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
function showHistory(open, restoreFocus = false) {
  const visible = open && mobileHistory.matches;
  document.body.classList.toggle("history-open", visible);
  $("openHistory").setAttribute("aria-expanded", String(visible));
  $("historyVeil").hidden = !visible;
  $("chatSidebar").inert = mobileHistory.matches && !visible;
  $("main").inert = visible;
  if (visible) $("closeHistory").focus();
  else if (restoreFocus) $("openHistory").focus();
}
$("openHistory").onclick = () => showHistory(true);
$("closeHistory").onclick = $("historyVeil").onclick = () => showHistory(false, true);
mobileHistory.addEventListener("change", () => showHistory(false));
showHistory(false);
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || $("dialog").open) return;
  if (document.body.classList.contains("history-open")) showHistory(false, true);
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
  const count = wf.nodes.filter((n) => stages[n.id]?.status === "done").length;
  const skipped = Object.values(stages).filter(
    (s) => s.status === "skipped",
  ).length;
  $("progress").textContent = skipped
    ? count + " 已完成 · " + skipped + " 已跳过"
    : Object.keys(stages).length
      ? count + " / " + wf.nodes.length + " 已完成"
      : "等待审查";
  $("tracker").replaceChildren();
  for (const n of wf.nodes) {
    const current = stages[n.id] || { status: "waiting" };
    const row = el("div", undefined, "stage " + current.status);
    row.dataset.node = n.id;
    const dot = el("span", undefined, "dot");
    if (["done", "error"].includes(current.status))
      dot.append(icon(current.status === "done" ? "check" : "close"));
    row.append(dot, el("span", n.label));
    if (
      n.after.length &&
      wf.nodes.some(
        (other) => other !== n && other.after.join() === n.after.join(),
      )
    )
      row.append(el("span", "并行", "parallel"));
    row.append(
      el(
        "em",
        current.status === "error"
          ? "出错"
          : current.elapsed != null
            ? current.elapsed + " s"
            : current.status === "waiting"
              ? ""
              : statuses[current.status],
      ),
    );
    $("tracker").append(row);
  }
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
  area.setAttribute("aria-live", "polite");
  answer.append(el("i", undefined, "brandmark"), area);
  $("thread").append(msg, answer);
  if (turn.result || turn.error) finishTurn(turn, area);
  return area;
}
function finishTurn(turn, area) {
  area.replaceChildren();
  if (turn.result) {
    area.append(
      window.renderAnalysis(
        turn.result,
        () => reviseTurn(turn),
        () => reviseTurn(turn, true),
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
    area.append(button("查看本轮执行记录", () => showEvents(turn), "logline"));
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
  showHistory(false);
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
async function reviseTurn(turn, openContext = false) {
  if (busy || loading) return;
  const selection = turn.result.selection;
  if (selection && JSON.stringify(selection) !== JSON.stringify(meta.knowledge.selection)) {
    const ok = await loadMeta(selection);
    if (!ok) return;
  }
  draft(turn.text, turn.context);
  if (openContext) showContext(turn.result.templateId);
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
      ["followupFor", "采样对象原文"],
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
    labels: { ...wf.tools },
  };
  for (const n of wf.nodes) turn.labels[n.id] = n.label;
  for (const a of wf.agents) turn.labels[a.id] = a.name;
  busy = true;
  conversation.push(turn);
  renderHistory();
  updateControls();
  resetStages();
  feedback("");
  chatMode(true);
  $("sentence").value = "";
  resize();
  const area = mount(turn),
    line = el("div", undefined, "working"),
    current = el("span", "正在准备检查…"),
    clock = el("small");
  line.append(current, clock);
  area.append(line);
  $("workspace").scrollTop = $("workspace").scrollHeight;
  const start = Date.now(),
    timer = setInterval(() => {
      clock.textContent = Math.floor((Date.now() - start) / 1000) + " 秒";
    }, 1000);
  try {
    const res = await request("/api/analyze/stream", {
      text,
      context: turn.context,
      mode: $("mode").value,
      selection: meta.knowledge.selection,
      revision: meta.knowledge.revision,
      workflowRevision: wf.revision,
    });
    for await (const e of readEvents(res)) {
      if (e.type === "error") {
        const label =
          {
            CONFIG: "配置有误",
            PLANNING_FAILED: "规划失败",
            EXTRACTION_FAILED: "抽取失败",
            PROCESSING_FAILED: "处理失败",
          }[e.error.type] || "审查中断";
        throw Error(debugView ? label + " · " + e.error.message :
          "这次检查未能完成，请重新提交。");
      }
      if (e.type === "result") {
        turn.result = e.result;
        continue;
      }
      turn.events.push(e);
      handleProgress(e);
      const active = wf.nodes
        .filter((n) => stages[n.id]?.status === "running")
        .map((n) => n.label);
      if (debugView && active.length) current.textContent = active.join("、") + "…";
      if (!debugView && e.type === "node" && e.status === "running") {
        const messages = {
          extract: "正在识别需求内容…",
          review: "正在检查需要补充的信息…",
          infer: "正在检查需求是否一致…",
          report: "正在整理检查建议…",
        };
        if (messages[e.node]) current.textContent = messages[e.node];
      }
      if (debugView && e.type === "tool" && e.status === "running")
        current.textContent =
          turn.labels[e.agent] + " · " + turn.labels[e.tool] + "…";
    }
    if (!turn.result) throw Error("连接中断，请重试。");
  } catch (err) {
    turn.error = debugView ? err.message : "这次检查未能完成，请重新提交。";
    for (const n of Object.values(stages))
      if (n.status === "running") n.status = "error";
    updatePanel();
  } finally {
    clearInterval(timer);
    busy = false;
    updateControls();
    finishTurn(turn, area);
    $("workspace").scrollTop +=
      area.getBoundingClientRect().top -
      $("workspace").getBoundingClientRect().top -
      42;
  }
};
$("sentence").onkeydown = (event) => {
  if (event.key === "Enter" && !event.isComposing && !event.shiftKey) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
};
