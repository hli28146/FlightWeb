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
    const label = element("strong", statusText(status), "result-state");
    label.dataset.status = status;
    return label;
  }

  function statusText(status) {
    return { "满足": "符合", "不满足": "不符合" }[status] || status;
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
    if (result.requirement) {
      const { type, level, iri } = result.requirement;
      const header = element("div", null, "result-requirement");
      header.append(
        element("strong", "需求原文"),
        element("small", "需求类型 " + type.label),
        element("small", "需求层级 " + (level?.label || "未指定")),
      );
      if (iri) {
        const identity = disclosure("查看需求个体", "instance");
        identity.append(element("code", iri));
        header.append(identity);
      }
      panel.append(header);
    }
    const fields = result.fields || [];
    // Python 给出的偏移量按 Unicode 码点计数，不能直接用 JS UTF-16 索引切片。
    const chars = Array.from(result.text || "");
    const rows = fields.map((field) => {
      const evidence = field.evidence;
      let value = "—";
      if (Number.isInteger(evidence?.start) && Number.isInteger(evidence.end)) {
        value = button(evidence.text, "fieldpick", () => {
          sentence.replaceChildren(
            chars.slice(0, evidence.start).join(""),
            element("mark", chars.slice(evidence.start, evidence.end).join("")),
            chars.slice(evidence.end).join(""),
          );
          sentence.querySelector("mark").scrollIntoView({ block: "nearest" });
        });
        value.title = "在原文定位「" + field.label + "」";
      } else if (evidence) value = evidence.text;
      let instance = "—";
      if (field.individual) {
        const types = field.individual.types || [];
        instance = disclosure(types.join(" / ") || "查看个体", "instance");
        instance.append(element("code", field.individual.iri));
      }
      const name = element("span", field.label);
      if (field.group) name.append(element("small", field.group));
      if (field.type) name.append(element("small", field.type));
      if (debugView && field.path?.length) name.title = field.path.join(" / ");
      return [name, value, instance, evidence?.source || "未提取"];
    });
    panel.append(sentence);
    if (rows.length) {
      const table = dataTable(["模板字段", "原文取值", "本体实例", "证据来源"], rows);
      table.classList.add("result-field-table");
      panel.append(table);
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
    const hasIssue = rules.some((rule) => rule.status === "不满足");
    for (const status of ["不满足", "满足", "不适用"]) {
      const group = rules.filter((rule) => rule.status === status);
      if (!group.length) continue;
      const open = status === (hasIssue ? "不满足" : "满足");
      const fold = disclosure(
        statusText(status) + " · " + group.length + " 项",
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
      consistent: "规则一致性检查通过",
      inconsistent: "发现规则冲突",
      error: "规则一致性检查未完成",
    };
    panel.append(element("strong", labels[owl.status] || "规则一致性检查结果"));
    for (const rule of owl.conflicts || []) {
      panel.append(element("p", rule.comment || "本次确认的字段与规则 " + rule.id + " 冲突。", "result-note"));
    }
    if (owl.status === "error" && debugView && owl.message)
      panel.append(element("p", owl.message, "result-muted"));
    if (owl.conclusions?.length) {
      const rows = owl.conclusions.map((item) => {
        const name = element("span", item.label);
        if (item.id !== item.label) name.append(element("small", item.id));
        return [element("code", item.swrl ? "SWRL" : "OWL"), name];
      });
      panel.append(dataTable(["类型", "检查结论"], rows));
    }
    else if (owl.status === "consistent") {
      panel.append(element("p", "本轮没有新增的需求个体分类。", "result-muted"));
    }

    const ruleTable = rules => {
      const table = dataTable(
        ["规则", "SWRL 公式", "说明"],
        rules.map(rule => [
          element("code", rule.id),
          element("code", rule.formula),
          element("span", rule.comment || "—", "swrl-comment"),
        ]),
      );
      table.classList.add("swrl-rule-table");
      return table;
    };
    const matched = owl.matchedRules || [];
    if (matched.length) {
      panel.append(element("h4", "匹配本次显式事实的规则", "result-subheading"));
      panel.append(ruleTable(matched));
    }
    if (owl.rules?.length) {
      const available = disclosure("查看所选本体的全部规则（" + owl.rules.length + " 条）", "result-fold");
      available.append(ruleTable(owl.rules));
      panel.append(available);
      panel.append(element("p", "规则匹配依据是本轮实例中的显式事实，与上方 HermiT 推理结论分别展示。", "result-muted"));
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

  window.renderAnalysisArtifacts = function renderAnalysisArtifacts(result) {
    const make = (label, render) => {
      const content = disclosure(label, "node-artifact");
      content.addEventListener("toggle", () => {
        if (content.open && content.childElementCount === 1) content.append(render());
      });
      return content;
    };
    return {
      extract: result.fields?.length ? [make("字段抽取", () => showFields(result))] : [],
      instance: result.turtle ? [make("实例数据", () => showData(result))] : [],
      validation: [
        ...(result.rules?.length ? [make("业务规则", () => showRules(result.rules))] : []),
        ...(result.owl ? [make("本体推理", () => showReasoning(result.owl))] : []),
      ],
    };
  };

  window.renderAnalysis = function renderAnalysis(result, onRevise, onTemplate) {
    const root = element("section", null, "analysis-result");
    const findings = result.findings || [];
    const summary = element("div", null, "result-summary");
    summary.append(statusLabel(result.overall));
    if (findings.length) summary.append(element("span", "发现 " + findings.length + " 项问题"));
    const actions = element("div", null, "result-actions");
    if (typeof onRevise === "function") {
      actions.append(button("修改原句", "result-revise", () => onRevise(result.text)));
    }
    if (actions.childElementCount) summary.append(actions);
    root.append(element("h3", "审查结论", "result-heading"), summary);
    if (result.classification) {
      const choices = element("div", null, "result-tabs");
      for (const template of result.classification.candidates)
        choices.append(button(template.label, "result-tab", () => onTemplate(template.id)));
      root.append(choices);
    }
    if (result.scope) root.append(element("p", result.scope, "result-note"));
    if (findings.length) {
      const issues = findings.map(item => item.issue);
      const advice = new Set(findings.map(item => item.advice).filter(Boolean));
      for (const [heading, items] of [["发现的问题", issues], ["修改建议", advice]]) {
        const list = element("ul", null, "result-findings");
        for (const item of items) list.append(element("li", item));
        root.append(element("h4", heading, "result-subheading"), list);
      }
    }
    if (result.owl?.status === "error") {
      root.append(element("p", "规则一致性检查未完成，请稍后重新提交。", "result-note"));
    }

    if (result.sentence) {
      const generated = element("section", null, "result-generated");
      generated.append(element("h3", "模板化需求"), element("p", result.sentence, "result-source"));
      root.append(generated);
    } else if (result.generationUrl) {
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
      root.append(element("p", result.generationIssue, "result-note"));
    }
    return root;
  };
})();
