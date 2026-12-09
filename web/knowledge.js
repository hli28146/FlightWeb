"use strict";
function details(label, ...nodes) {
  const d = el("details");
  d.append(el("summary", label), ...nodes);
  return d;
}
function renderKnowledge() {
  const kb = meta.knowledge,
    choice = kb.selection;
  const active = $(debugView ? "activeTemplate" : "publicTemplate");
  active.replaceChildren();
  if (kb.templates.length > 1) {
    const control = optionSelect(
      [["auto", "自动判断类型"], ...kb.templates.filter(item => debugView || item.enabled).map(item => [
        item.id, item.label + (item.enabled ? "" : item.error ? "（组合不兼容）" : "（待配置）"),
      ])],
      choice.templateId || kb.template.id,
    );
    for (const option of control.options) {
      const item = kb.templates.find(t => t.id === option.value);
      option.disabled = item?.enabled === false;
      if (item?.error) option.title = item.error;
    }
    control.id = "templateSelector";
    control.onchange = async () => {
      const ok = await loadMeta({ ...choice, templateId: control.value }, debugView ? "已更新需求模板。" : "");
      if (!ok) control.value = choice.templateId || kb.template.id;
    };
    if (debugView) {
      active.append(labelled("需求模板", control));
    } else {
      control.setAttribute("aria-label", "需求类型");
      active.append(control);
    }
  }
  if (!debugView) return;
  const templateName = (kb.template.label || "发送") + "模板";
  const data = [
    [
      "cube",
      "本体模型",
      kb.classes.length + " 个类",
      () => {
        const sections = [
          ["类", kb.classes],
          ["对象属性", kb.objectProperties],
          ["数据属性", kb.dataProperties],
        ];
        dialog(
          "本体模型",
          paragraph([choice.ontology, ...choice.modules].join(" + ")),
          ...sections.map(([title, terms]) =>
            details(title + " · " + terms.length, el("pre", terms.join("\n"))),
          ),
        );
        $("body").querySelector("details").open = true;
        const download = button(
          "导出当前 OWL",
          async () => {
            download.disabled = true;
            try {
              const res = await request("/api/knowledge/export", {
                selection: choice,
                revision: kb.revision,
              });
              const link = el("a");
              link.href = URL.createObjectURL(await res.blob());
              link.download = "selected-ontology.owl";
              link.click();
              setTimeout(() => URL.revokeObjectURL(link.href), 30000);
            } catch (err) {
              $("body").append(el("p", err.message, "error"));
            } finally {
              download.disabled = false;
            }
          },
          "primary",
        );
        $("foot").append(download);
      },
    ],
    [
      "formula",
      "SWRL 规则",
      kb.swrl.length + " 条",
      () => {
        dialog(
          "SWRL 规则",
          paragraph(
            kb.swrl.length
              ? "规则读取自当前 OWL 文件。"
              : "本次所选文件中未发现 SWRL 规则。",
          ),
          ...kb.swrl.flatMap((r) => [
            el("h3", r.id + " · " + r.source),
            el("pre", r.formula),
            ...(r.comment ? [paragraph(r.comment)] : []),
          ]),
        );
      },
    ],
    [
      "rules",
      "业务规则",
      kb.rules.length + " 条",
      () => {
        dialog(
          "业务规则",
          paragraph(choice.rules + " · SPARQL 条件"),
          ...kb.rules.map((r) =>
            details(
              r.id + "　" + r.title,
              paragraph(r.advice),
              ...Object.entries(r.conditions).flatMap(([label, expr]) => [
                el("strong", label),
                el("pre", expr),
              ]),
            ),
          ),
        );
      },
    ],
    [
      "template",
      templateName,
      kb.template.slots.filter(slot => !slot.internal).length + " 个字段",
      () => {
        const t = kb.template;
        dialog(
          templateName,
          paragraph(choice.template),
          el("pre", t.surface),
          ...Object.entries(t.notation).map(([mark, meaning]) =>
            paragraph(mark + " " + meaning),
          ),
          el("h3", "触发场景"),
          ...t.triggerVariants.map((v) => paragraph(v.id + "　" + v.surface)),
          el("h3", "字段定义"),
          ...t.slots.filter(slot => !slot.internal).map((s) =>
            details(
              s.label + " · " + s.valueType,
              paragraph(s.definition),
              paragraph(
                "出现条件　" +
                  ({
                    required: "必填",
                    optional: "可选",
                    conditional: "条件必填",
                  }[s.presence] || s.presence),
              ),
              el("pre", s.id),
            ),
          ),
        );
      },
    ],
  ];
  $("knowledge").replaceChildren();
  const sources = {
    cube: choice.ontology,
    formula:
      [...new Set(kb.swrl.map((r) => r.source))].join(" + ") ||
      "当前配置未加载",
    rules: choice.rules,
    template: choice.template,
  };
  for (const [symbol, name, count, fn] of data) {
    const row = button("", fn, "krow"),
      caption = el("span", name, "kname");
    caption.append(el("span", sources[symbol]));
    row.title = sources[symbol];
    row.append(icon(symbol), caption, el("small", count), icon("chevron"));
    $("knowledge").append(row);
  }
}
async function loadMeta(selection, notice = "") {
  if (busy || loading) return;
  loading = true;
  updateControls();
  feedback(debugView ? "正在加载配置…" : "正在准备检查…");
  try {
    const res = await request("/api/meta", selection ? { selection } : null);
    const fresh = await res.json();
    meta = fresh;
    resetStages();
    renderKnowledge();
    showExamples();
    $("model").textContent =
      (meta.model.local ? "本地模型 · " : "模型 · ") + meta.model.model;
    $("model").className =
      meta.model.ready === false ? "error" : meta.model.ready ? "ready" : "";
    $("model").title = meta.model.message;
    feedback(
      meta.model.ready === false
        ? debugView ? meta.model.message : "暂时无法开始检查，请稍后刷新重试。"
        : notice,
      meta.model.ready === false,
    );
    return true;
  } catch (err) {
    feedback(debugView ? "配置加载失败 · " + err.message : "暂时无法开始检查，请稍后刷新重试。", true);
    if (!meta) $("model").textContent = "等待配置";
    return false;
  } finally {
    loading = false;
    updateControls();
  }
}
$("refresh").onclick = () =>
  loadMeta(meta?.knowledge.selection, "已重新读取工作流、智能体和知识文件。");
$("switch").onclick = async () => {
  dialog("切换知识文件", paragraph("正在扫描本地 knowledge 文件夹…"));
  try {
    const catalog = await (await request("/api/catalog")).json();
    if (!$("dialog").open) return;
    const current = meta?.knowledge.selection || catalog.defaults;
    const names = (kind) =>
      catalog.files.filter((f) => f.kind === kind).map((f) => f.name);
    const choose = (kind) =>
      optionSelect(
        names(kind).map((name) => [name, name]),
        current[kind],
      );
    const ontology = choose("ontology"),
      template = choose("template"),
      rules = choose("rules");
    ontology.id = "ontologyChoice";
    template.id = "templateChoice";
    rules.id = "ruleChoice";
    const modules = el("div"),
      msg = el("p", "", "error");
    function moduleList(checked) {
      modules.replaceChildren();
      for (const name of names("ontology")) {
        if (name === ontology.value) continue;
        const box = el("input");
        box.type = "checkbox";
        box.checked = checked.includes(name);
        box.value = name;
        const line = el("label");
        line.append(box, document.createTextNode(" " + name));
        modules.append(line);
      }
      if (!modules.childElementCount)
        modules.append(paragraph("目录中没有其他 OWL 文件。"));
    }
    moduleList(current.modules);
    ontology.onchange = () => moduleList([]);
    const presets = el("div", undefined, "presets");
    if (names("ontology").includes("requirements_metamodel.owl") &&
        names("template").includes("operation_templates.json") &&
        names("rules").includes("operation_rules.json")) {
      presets.append(button("使用操作需求配置", () => {
        ontology.value = "requirements_metamodel.owl";
        template.value = "operation_templates.json";
        rules.value = "operation_rules.json";
        moduleList([]);
      }, "link"));
    }
    if (names("ontology").includes(catalog.send.ontology) &&
        names("template").includes(catalog.send.template) &&
        names("rules").includes(catalog.send.rules)) {
      presets.append(button("使用发送配置", () => {
        ontology.value = catalog.send.ontology;
        template.value = catalog.send.template;
        rules.value = catalog.send.rules;
        moduleList([]);
      }, "link"));
    }
    if (
      names("ontology").includes("send-core.owl") &&
      names("ontology").includes("send-swrl.owl")
    ) {
      presets.append(
        button(
          "使用拆分版",
          () => {
            ontology.value = "send-core.owl";
            template.value = catalog.send.template;
            rules.value = catalog.send.rules;
            moduleList(["send-swrl.owl"]);
          },
          "link",
        ),
      );
    }
    presets.append(
      button(
        "恢复默认文件",
        () => {
          for (const [name, control] of Object.entries({
            ontology,
            template,
            rules,
          }))
            control.value = catalog.defaults[name];
          moduleList(catalog.defaults.modules);
        },
        "link",
      ),
    );
    dialog(
      "切换知识文件",
      paragraph(
        "从 knowledge 文件夹选择基础本体、可选 OWL 模块、业务规则与模板。加载成功后从下一轮生效。",
      ),
      presets,
      labelled("基础本体 · OWL", ontology),
      el("h3", "附加模块 · OWL（可多选）"),
      modules,
      labelled("业务规则 · JSON", rules),
      labelled("需求模板 · JSON", template),
      ...catalog.errors.map((e) => el("p", e.message, "error")),
      msg,
    );
    const apply = button(
      "加载所选文件",
      async () => {
        const selection = {
          ontology: ontology.value,
          template: template.value,
          ...(template.value === current.template && rules.value === current.rules &&
              ontology.value === current.ontology && current.templateId
            ? { templateId: current.templateId } : {}),
          rules: rules.value,
          modules: [...modules.querySelectorAll("input:checked")].map(
            (box) => box.value,
          ),
        };
        apply.disabled = true;
        apply.textContent = "正在验证…";
        msg.replaceChildren();
        try {
          const report = await (await request("/api/knowledge/validate", { selection })).json();
          if (!report.compatible) {
            for (const issue of report.issues) {
              const entry = report.templates.find(item => item.id === issue.templateId);
              msg.append(paragraph([entry?.label || issue.templateId, issue.message].filter(Boolean).join(" · ")));
            }
            return;
          }
          const ok = await loadMeta(selection, "已加载所选知识文件。");
          if (ok) closeDialog();
          else msg.textContent = $("feedback").textContent;
        } catch (error) {
          msg.textContent = error.message;
        } finally {
          apply.disabled = false;
          apply.textContent = "加载所选文件";
        }
      },
      "primary",
    );
    $("foot").append(button("取消", closeDialog), apply);
  } catch (err) {
    dialog("切换知识文件", el("p", err.message, "error"));
  }
};
loadMeta(debugView ? undefined : { templateId: "auto" });
