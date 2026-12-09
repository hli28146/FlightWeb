// 每条回复持有自己的页签、证据定位和下载状态，切换会话时可复用这个节点。
(() => {
  "use strict";

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function button(label, className, action) {
    const node = element("button", label, className);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }

  function disclosure(label, className, open = false) {
    const node = element("details", null, className);
    node.append(element("summary", label));
    node.open = open;
    return node;
  }

  function statusLabel(status) {
    const label = element("strong", status, "result-state");
    label.dataset.status = status;
    return label;
  }

  function dataTable(columns, rows) {
    const frame = element("div", null, "result-table");
    const table = element("table");
    const heading = table.createTHead().insertRow();
    for (const label of columns) {
      const th = element("th", label);
      th.scope = "col";
      heading.append(th);
    }
    const body = table.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      for (const cell of row) tr.insertCell().append(cell || "—");
    }
    frame.append(table);
    return frame;
  }

  function showFields(result) {
    const panel = element("div");
    const sentence = element("p", result.text, "result-source");
    const fields = result.fields || [];
    // Python 给出的偏移量按 Unicode 码点计数，不能直接用 JS UTF-16 索引切片。
    const chars = Array.from(result.text || "");
    const rows = fields.map((field) => {
      const evidence = field.evidence;
      let value = "—";
      if (evidence) {
        value = button(evidence.text, "fieldpick", () => {
          sentence.replaceChildren(
            chars.slice(0, evidence.start).join(""),
            element("mark", chars.slice(evidence.start, evidence.end).join("")),
            chars.slice(evidence.end).join(""),
          );
          sentence.querySelector("mark").scrollIntoView({ block: "nearest" });
        });
        value.title = "在原文定位「" + field.label + "」";
      }
      let instance = "—";
      if (field.individual) {
        const types = field.individual.types || [];
        instance = disclosure(types.join(" / ") || "查看个体", "instance");
        instance.append(element("code", field.individual.iri));
      }
      const name = element("span", field.label);
      if (field.type) name.append(element("small", field.type));
      return [name, value, instance, evidence?.source || "未提取"];
    });
    panel.append(sentence);
    if (rows.length) {
      panel.append(
        dataTable(["模板字段", "原文取值", "本体实例", "证据来源"], rows),
      );
    }
    if (result.rejected?.length) {
      const labels = new Map(fields.map((field) => [field.id, field.label]));
      const rejected = disclosure(
        "查看未采用的模型候选值（" + result.rejected.length + "）",
        "result-fold",
      );
      for (const item of result.rejected) {
        rejected.append(
          element(
            "p",
            (labels.get(item.field) || item.field) + " · " + item.candidate,
          ),
        );
      }
      panel.append(rejected);
    }
    return panel;
  }

  function showRules(rules) {
    const panel = element("div");
    const hasIssue = rules.some((r) => ["不满足", "待判定"].includes(r.status));
    for (const status of ["不满足", "待判定", "满足", "不适用"]) {
      const group = rules.filter((rule) => rule.status === status);
      if (!group.length) continue;
      const open = hasIssue
        ? ["不满足", "待判定"].includes(status)
        : status === "满足";
      const fold = disclosure(
        status + " · " + group.length + " 项",
        "result-fold",
        open,
      );
      fold.dataset.status = status;
      for (const rule of group) {
        const row = element("div", null, "result-rule");
        row.append(element("code", rule.id), element("span", rule.title));
        if (rule.advice) row.append(element("p", rule.advice));
        fold.append(row);
      }
      panel.append(fold);
    }
    return panel;
  }

  function showReasoning(owl) {
    const panel = element("div");
    const labels = {
      consistent: "OWL 本体一致",
      inconsistent: "OWL 本体不一致",
      error: "本体推理未完成",
    };
    panel.append(element("strong", labels[owl.status] || "本体推理结果"));
    if (owl.message) panel.append(element("p", owl.message, "result-muted"));
    if (owl.conclusions?.length) {
      const rows = owl.conclusions.map((item) => {
        const name = element("span", item.label);
        if (item.id !== item.label) name.append(element("small", item.id));
        return [element("code", item.swrl ? "SWRL" : "OWL"), name];
      });
      panel.append(dataTable(["类型", "HermiT 推理结论"], rows));
    }
    return panel;
  }

  function exportControl(path) {
    const block = element("div", null, "result-export-area");
    const feedback = element("span", null, "result-muted");
    feedback.setAttribute("role", "status");
    const download = button("导出 OWL", "result-export", async () => {
      download.disabled = true;
      feedback.textContent = "正在准备文件…";
      try {
        const url = new URL(path, location.href);
        if (
          url.origin !== location.origin ||
          !url.pathname.startsWith("/api/export/")
        ) {
          throw new Error("无效的实例地址");
        }
        const response = await fetch(url, { redirect: "error" });
        if (response.status === 404 || response.status === 410) {
          feedback.textContent = "该实例已过期，请重新分析原句后导出。";
          return;
        }
        if (!response.ok) throw new Error("下载失败");
        const file = URL.createObjectURL(await response.blob());
        const link = element("a");
        link.href = file;
        link.download = url.pathname.split("/").pop() + ".owl";
        link.click();
        setTimeout(() => URL.revokeObjectURL(file), 30000);
        feedback.textContent = "";
      } catch {
        feedback.textContent = "导出失败，请检查本机服务后重试。";
      }
      download.disabled = false;
    });
    block.append(download, feedback);
    return block;
  }

  function showData(result) {
    const panel = element("div");
    if (result.exportUrl) panel.append(exportControl(result.exportUrl));
    if (result.turtle) {
      const title =
        "实例断言 · Turtle" +
        (result.tripleCount ? " · " + result.tripleCount + " 条" : "");
      const details = disclosure(title, "result-fold", true);
      if (result.iri) details.append(element("code", result.iri));
      details.append(element("pre", result.turtle));
      panel.append(details);
    }
    const raw = disclosure("模型原始 JSON", "result-fold", !result.turtle);
    raw.append(element("pre", JSON.stringify(result.raw || {}, null, 2)));
    panel.append(raw);
    return panel;
  }

  window.renderAnalysis = function renderAnalysis(result, onRevise, onContext, onTemplate) {
    const root = element("section", null, "analysis-result");
    const rules = result.rules || [];
    const failed = rules.filter((row) => row.status === "不满足");
    const pending = rules.filter((row) => row.status === "待判定");
    const summary = element("div", null, "result-summary");
    summary.append(statusLabel(result.overall));
    if (rules.length) {
      summary.append(
        element(
          "span",
          "业务规则 " + failed.length + " 项不满足，" + pending.length + " 项待判定",
        ),
      );
    }
    const actions = element("div", null, "result-actions");
    if (typeof onRevise === "function") {
      actions.append(button("修改原句", "result-revise", () => onRevise(result.text)));
    }
    if (pending.length && typeof onContext === "function") {
      actions.append(button("补充背景", "result-revise", onContext));
    }
    if (actions.childElementCount) summary.append(actions);
    root.append(summary);
    if (result.classification) {
      const choices = element("div", null, "result-tabs");
      for (const template of result.classification.candidates)
        choices.append(button(template.label, "result-tab", () => onTemplate(template.id)));
      root.append(choices);
    }
    const notes = new Set();
    if (result.scope) notes.add(result.scope);
    if (["error", "inconsistent"].includes(result.owl?.status)) {
      notes.add(result.owl.message || "请查看本体推理详情。");
    }
    for (const note of result.notes || []) {
      if (typeof note === "string" && note.trim()) notes.add(note.trim());
    }
    if (!result.notes?.length && (failed.length || pending.length)) {
      const first = failed[0] || pending[0];
      if (first.advice) notes.add(first.advice);
    }
    for (const note of notes) root.append(element("p", note, "result-note"));

    // 切页后保留已选的原文位置和各规则组的展开状态。
    const navigation = element("div", null, "result-tabs");
    navigation.setAttribute("aria-label", "查看分析详情");
    navigation.setAttribute("role", "group");
    const body = element("div", null, "result-body");
    const pages = [
      ["fields", "字段抽取", () => showFields(result)],
      ["rules", "业务规则", () => showRules(rules)],
      ["owl", "本体推理", () => showReasoning(result.owl)],
      ["rdf", result.turtle ? "实例数据" : "模型输出", () => showData(result)],
    ];
    for (const [key, label, render] of pages) {
      if (key === "rules" && !rules.length) continue;
      if (key === "owl" && !result.owl) continue;
      let page;
      const control = button(label, "result-tab", () => {
        for (const sibling of navigation.children) {
          sibling.setAttribute("aria-pressed", String(sibling === control));
        }
        page ??= render();
        body.replaceChildren(page);
      });
      control.dataset.tab = key;
      navigation.append(control);
    }
    navigation.firstElementChild.click();
    root.append(navigation, body);
    if (result.generationUrl) {
      const block = element("div", null, "result-export-area");
      const output = element("p", null, "result-source");
      output.hidden = true;
      output.setAttribute("role", "status");
      const action = button("生成规范需求", "result-export", async () => {
        action.disabled = true;
        try {
          const response = await fetch(result.generationUrl, { method: "POST" });
          const data = await response.json();
          if (!response.ok) throw Error(data.error.message);
          output.textContent = data.sentence;
        } catch (error) {
          output.textContent = debugView ? error.message : "暂时无法生成表述，请重新检查后再试。";
        } finally {
          output.hidden = false;
          action.disabled = false;
        }
      });
      block.append(action, output);
      root.append(block);
    } else if (result.generationIssue) {
      root.append(element("p", debugView ? result.generationIssue : "当前需求暂时无法生成规范表述。", "result-note"));
    }
    const metadata = [
      result.templateLabel,
      result.templates?.join(" / "),
      result.revision && "知识版本 " + result.revision.slice(0, 12),
      Number.isFinite(result.elapsed) && result.elapsed + " 秒",
    ].filter(Boolean);
    if (metadata.length)
      root.append(element("small", metadata.join("　·　"), "result-meta"));
    return root;
  };
})();
