# 航电需求审查工作台

检查航电需求是否写清楚，定位原文中已经明确的要素，找出需要补充的信息，并在复查通过后生成规范表述。工作台使用 LangGraph 编排检查，多智能体模式由 DeepAgents 委派抽取、审查和修订建议。

[完整工作流、智能体配置、代码示例及实测过程](工作流与子智能体实战.md)

## 快速上手

先准备 Python 3.11 或 3.12 和可在命令行运行的 Java。

### 1. 配置 `config.json`

在项目根目录打开 PowerShell。首次使用时，从示例创建配置。

```powershell
if (-not (Test-Path .\config.json)) { Copy-Item .\config.example.json .\config.json }
```

打开 `config.json`，按所用模型修改 `llm`。

- **本地 Ollama**：可沿用示例配置。安装 Ollama 后，运行 `ollama pull deepseek-r1:1.5b`。
- **兼容 OpenAI 的接口**：把 `llm.provider` 改为 `openai_compatible`，将 `llm.base_url` 和 `llm.model` 填为服务提供的基地址和模型名。让 `llm.api_key_env` 指向保存密钥的环境变量，并将 `llm.api_key` 留空。配置示例见[切换为 OpenAI 风格接口](#切换为-openai-风格接口)。

### 2. 启动工作台

Windows 下双击 **启动工作台.cmd**，或在项目根目录运行 `py -3 -X utf8 launch.py`。启动器会在首次运行时创建虚拟环境并安装依赖，启动后自动打开 [本地工作台](http://127.0.0.1:8765/)。

默认端口为 8765，可在 `server.port` 修改。服务运行时，可按 Ctrl+C 停止，或在项目目录运行 `py -3 launch.py --stop`。修改配置后重新启动。

## 界面与技术配置

结果区提供字段抽取、业务规则、本体推理和实例数据。左栏用于新建对话和恢复本页已有的对话，可展开或收起。打开 [技术配置页](http://127.0.0.1:8765/?debug=1) 可查看子智能体和知识文件。下文涉及右栏的操作均在技术配置页使用。

## 首次使用与违规示例

1. 在右栏的「切换文件」中应用「使用发送配置」，再在输入框下方点击示例 **发送端口缺失**。表单会同时选中“同一总线多个设备”和“单次发送”。
2. 检查原句，保留 **多智能体**，点击蓝色发送箭头或按 Enter。

   > 设备级，记录模块应每隔200ms（±5ms）按CAN协议上报温度报文至监控设备的接收端口RX2，格式为16位无符号整数。

3. 在“字段抽取”中可以看到发送方“记录模块”、协议“CAN”、接收方“监控设备”和接收端口“RX2”。发送端口为空。点击“RX2”会在原句中标出它的位置。展开同一行的“本体实例”可查看端口个体的 IRI；发送内容一行还可看到 DataObject 或 PhysicalQuantity 等实际类型。
4. 在“业务规则”中，**Q01** 报告发送端口缺失，**P01** 提示写明记录模块本次使用的端口并核对归属。在“本体推理”中，HermiT 推得 **MissingWrittenSenderPort**。OWL 本体在此例中仍然一致。
5. 在“按CAN协议”前插入 **从发送端口TX2**，保留原上下文并重新提交。Q01、P01 均应满足；两端端口齐全时 SWRL 可推出 **NamedBothEndpoints**。TX2 是演示标识，实际修改时使用项目中的真实端口。

另两个内置示例可直接验证接收端规则。“接收端口缺失”只触发 P02，推得 MissingWrittenReceiverPort；“完整发送”没有违规或待判定项。对于自己的需求，可点击“工程上下文”指定已知事实。未知拓扑应保留“尚未确认”。

## 审查采样、控制输出和计算

普通界面默认自动判断需求类型。工作台默认加载操作需求配置。切换到其他文件后，可用右栏「切换文件」中的「恢复默认文件」返回。这组资源使用
`operation_templates.json`、`operation_rules.json` 和 `requirements_metamodel.owl`。
也可以独立选择三份文件，工作台会校验模板、规则与本体是否匹配。右栏的「需求模板」可以手动选择
采样、控制输出、计算或命令式存储，也可以选择自动识别。自动识别只接收可用模板的名称和简述，选中后再抽取字段。
当原句无法唯一匹配时，在结果中手动选模板后重新提交。命令式存储按 OWL 抽取接收的输入数据与存储实体，当前业务规则组为空，走本体检查与模板生成。

对采样例句，可点击结果中的「补充工程证据」，填写采样对象原文、关联需求编号和后续处理说明，
保存后重新提交。当前参与判定的业务规则均满足或不适用、HermiT 判定一致且模板能保留已定位字段时，
本轮结果会直接显示模板化需求，可与该轮 OWL 实例一起核对。

`operation_templates.json` 的 `templates` 数组定义多个模板。`operation_rules.json` 的
`ruleSets` 按 OWL 需求类分组，具体模板使用自身及父类的规则。旧发送文件仍可单独使用。
规则文件的 `workbenchEvidenceProperties` 可声明运行时用于检查的证据属性。控制信号的读写映射和 C03 据此使用其数据类别证据。
切换基础本体、模块、模板或规则后，下一轮使用新配置。

## 数据及执行顺序

| 阶段 | 实现 | 产生的证据 |
|---|---|---|
| 读取配置与知识库 | `settings.py`、`domain.py` | 读取外部 JSON 模板、JSON 规则和 RDF/XML 本体，检查模板槽位和映射用到的类、属性已声明 |
| 模型抽取 | `llm.py` | 根据模板现有字段动态构造请求、字段定义及 JSON Schema。模型返回逐字摘录的候选值。空字符串表示未抽到 |
| 原文定位 | `domain.py` 的 `evidence` | 按字段定义、模板中可编辑的短语模式和上下文定位原文；排除未出现的候选、占位符及相同文本位置的角色冲突 |
| 实例构造 | `domain.py` 的 `make_instance` | 为本次需求建立独立 IRI、发送方与端口等实例、数量与单位、原文提及和槽位关系。支持 T01 条件、T02 周期、T03 使能期间周期、T04 每次启动连续多次；T04 可与启动方式组合 |
| 业务校验 | `knowledge/business_rules.json` 和 RDFLib | 对本次显式实例执行配置的 SPARQL 条件，逐条给出满足、不满足、不适用或待判定，并显示对应建议 |
| OWL / SWRL 推理 | `inference.py` | 为每条需求创建独立 Owlready2 World，加载 `ontology.owl` 并加入本次实例，用 Java HermiT 分类并读取推得的类型 |
| 展示与导出 | `app.py`、`web/` | 展示原文、模型原始 JSON、定位来源、待补充字段、业务规则、本体结论、Turtle 实例断言，可下载 OWL |

模型必须成功返回结构化 JSON，本地短语规则用于定位和消歧。模型断线、超时或输出格式错误时，服务返回抽取错误。界面区分“模型抽取”“模型与原文定位”“原文定位”。原文定位自动接受的值仍需业务人员核对，尤其是生僻设备名、否定、复合义务和计时起止事件。系统对识别出的范围歧义返回“待复核”。部署的小模型适合验证流程，工程文本的抽取准确率需要用已标注的本项目语料另行测量。

每次运行只把当前需求的事实写入新 World，不更改磁盘上的基础本体。最近 16 份导出在当前服务进程内暂存。导出文件包含基础本体、SWRL 和本次**断言**；在 Protégé 对该文件启动推理可复现推得的类型。

## 切换为 OpenAI 风格接口

编辑 **config.json** 的 `llm` 对象。默认 `provider=ollama` 调用本机 `/api/chat`。换为 `openai_compatible` 后调用所配基地址下的 `/chat/completions`。本地 OpenAI 兼容服务的基地址通常形如 `http://127.0.0.1:8000/v1`。使用托管服务时可以配置如下。

```json
{
  "provider": "openai_compatible",
  "base_url": "https://api.openai.com/v1",
  "model": "填写账户可用且支持所选输出格式的模型标识",
  "api_key_env": "OPENAI_API_KEY",
  "api_key": "",
  "response_format": "json_schema",
  "timeout_seconds": 180
}
```

将密钥放在启动服务的环境变量 `OPENAI_API_KEY` 中。代码也接受 `api_key` 配置项。服务进程读取密钥，浏览器只访问本机 Flask。模型名称与基地址可分别用环境变量 `LLM_MODEL` 和 `LLM_BASE_URL` 覆盖。对于仅支持 JSON 对象的兼容服务，把 `response_format` 设为 `json_object`，其返回值仍需满足模板定义的全部键且每项为字符串。

Codex 客户端会话和本项目的模型调用分别认证。使用 OpenAI 托管模型时，需要自己的 API 凭据、模型访问权限和可用额度；请求将包含需求原文及模板说明。默认 Ollama 路径在本机完成抽取。[Chat Completions 文档](https://platform.openai.com/docs/api-reference/chat/create) · [Ollama 结构化输出](https://docs.ollama.com/capabilities/structured-outputs)

## 在 Protégé 编辑 OWL 和 SWRL

1. 在 Protégé Desktop 使用 **File → Open** 打开 `knowledge/ontology.owl`。它沿用项目原有发送本体的命名空间 `https://example.org/avsend#`。在 **Classes** 可查看 SendRequirement、Party、Port、Protocol、DataObject、PhysicalQuantity 等，在 **Individuals** 可查看 T_Send、T01 至 T04 及命名槽位。
2. 在 **Object properties** 查看 sender、senderPort、receiver、receiverPort、protocol、payload、portOf 等。一个需求的 sender 指向具体发送方，senderPort 指向本次选用的端口，端口的 portOf 指向所属主体。端口复用及所有权按本条需求及工程上下文核对。
3. 在 **Data properties** 查看 parseComplete、observedSender、observedSenderPort、observedReceiver 和 observedReceiverPort。它们是针对本轮文本抽取写入的布尔事实。parseComplete 记录这次映射是否完成并通过已有的上下文冲突检查；它不代表 NLP 经过人工确认。observedSenderPort=false 表示本轮未定位到发送端口，因此可以在开放世界的 OWL 中用一个肯定的布尔断言触发 SWRL。
4. 在 **Window → Tabs → SWRLTab** 查看 SWRL01、SWRL02、SWRL03。若未显示此页，可安装与该版本 Protégé 对应的 SWRLTab。以下为发送端规则的书写形式。

```text
SendRequirement(?r) ^ parseComplete(?r, true) ^
observedSender(?r, true) ^ observedSenderPort(?r, false)
-> MissingWrittenSenderPort(?r)
```

接收端规则将上述两个观察属性换为 observedReceiver 和 observedReceiverPort，结论换为 MissingWrittenReceiverPort。当四个观察属性都为 true 时，第三条规则推出 NamedBothEndpoints。已有的 OWL 存在量词公理描述概念必有的关系；“需求原文是否写出端口”由显式观察事实和业务规则检查。

5. 打开网页导出的带实例 OWL，选择 **Reasoner → HermiT → Start reasoner**，在推断类层次或对应类的实例列表检查该次运行 IRI。增加规则时，先声明结论类、属性和命名槽位，然后使用针对已命名个体的类原子、对象属性或数据属性原子编写规则，保存 RDF/XML 并在右栏刷新。当前应用验证的是上述命名个体分类规则。新增内建函数或更复杂规则需另行验证所用 HermiT 版本的支持。

[Owlready2 推理文档](https://owlready2.readthedocs.io/en/latest/reasoning.html) · [Owlready2 SWRL 文档](https://owlready2.readthedocs.io/en/latest/rule.html)

## 维护模板和自定义业务规则

**knowledge/templates.json** 的 `surface` 给出总体表达式，`[]` 表示必须明确，`{}` 表示默认可省略。条件规则命中时，可选槽位转为条件必填。例如多设备总线要求接收方，一旦明确接收方，即要求接收端口。三个关键配置项如下。

- `slots` 定义字段 id、中文名、类型、含义、出现条件，可附带定位模式 `patterns`（命名捕获组 `v`）、值校验 `validate` 和排除条件 `reject`。页面字段表、模型输出键与证据提及均从此处读取。
- `derivations` 定义如何从已定位词组和上下文识别内容类型、数量、单位及条件。`rdfPlan` 给出条件及三元组。`#` 指本次实例，`:` 指已有本体词汇，`@` 取已导出的值，`=` 表示常量文字。运行时只新增个体及其断言。
- 修改或增加槽位时，先在 Protégé 声明对应的 `slot_<id>` 个体及用到的类、属性，然后补写字段定义、必要的派生和实例映射。例如要新增一个工程参数，需要定义它的提取范围，同时指定它属于哪一个发送实例。完成后刷新运行配置，使用新增字段的正反例回归验证。

**knowledge/business_rules.json** 含 15 条可执行规则，Q01–Q10 对应发送描述要点，另含 T11、L01 和 P01–P03。每条包括规则编号、标题、相关字段列表、修订提示，以及按“不满足 → 待判定 → 不适用”顺序计算的 SPARQL 布尔条件，均未命中则为“满足”。运行时把这些条件编译为当前需求 IRI 上的 ASK 查询。条件用 `$this` 指当前需求，用 `:` 命名空间指发送本体。新增规则时应为三个状态均给出条件，无对应分支可填 `false`。以下是一条可独立添加的规则格式示例（已加载的 Q01 已涵盖协议必填）。

```json
{
  "id": "EX_PROTOCOL",
  "title": "本条明确通信协议",
  "slots": ["protocol"],
  "advice": "请写出本次发送采用的协议名称。",
  "conditions": {
    "不满足": "EXISTS { $this :parseComplete true } && NOT EXISTS { $this :protocol ?p }",
    "待判定": "NOT EXISTS { $this :parseComplete true }",
    "不适用": "false"
  }
}
```

取值范围及跨字段检查使用相同机制。例如 Q07 检查周期值大于零、容差非负且单位为时间单位；P01/P02 检查端口存在并指向相应主体；Q02 检查软件级发送内容是否被识别为物理量。原始专项包中使用的 SPARQL 判定条件已存入业务 JSON。当前请求的业务判定由 RDFLib 执行，OWL/SWRL 分类由 HermiT 执行。两者共用一组实例事实，各自的结论在不同页签中展示。

## 工程上下文

只知道文本时，有些问题仍缺少工程证据，例如总线上还有几个设备、被引用文档是否定义了该报文的格式。页面允许将已核实的信息和原文分开输入。下表对应“关联证据”里的可选 JSON 项。上下文不会成为原句中的高亮文字。

| 字段 | 用法 |
|---|---|
| portOwners | 键形如 `senderPort:TX1` 或 `receiverPort:RX1`，值为工程目录中的主体名。显式传 null 表示归属待核实。无目录覆盖时依据原句中“某方从某端口”等表达建立所述归属 |
| formatFor、formatSource、formatDefinition | 分别填本条发送内容的原文名称、关联来源和已核对的格式定义 |
| stateKind、stateFor、stateSource、stateDefinition | stateKind 取 internal 或 external；核对内部状态定义时给出相同条件原文、其他需求编号及定义 |
| responseFor、responseSource、responseDefinition | 分别填条件原文、关联来源、明确的响应上限。例如“当自检结束时”、REQ-18、“自条件满足至发送完成不超过20ms” |

对允许引用其他资料的规则，只有在已核查允许使用的资料后才选“本条允许引用的相关资料已审查完毕”。当前版本暂缓待判定项，这些结果不计入生成条件。总线设备数或端口所属设备的真实性需由工程目录或审查人员确认。

## 对话、工作流和智能体

「审查过程」位于每轮需求原句下方。抽取后先补充或修正字段，再点击「确认并继续检查」。确认前可以切换本页对话，刷新或重启服务后需重新提交。审查通过且模板能保留字段时，最后一步生成模板化需求。

工作台默认为多智能体模式。每轮检查一条完整需求，允许用“修改原句”回填当前原文与上下文后重新提交。右上角可新建对话或回看本页对话。对话记录仅保存在当前网页的内存里。

工作流的八个节点和三个子智能体写在 `workflow.json` 中。`workflow.py` 注册 LangGraph 节点、条件分支、并行校验和报告合流点。`agents.py` 用 Deep Agents 的 task 工具委派角色，由本地模型为每个角色独立返回任务计划，随后执行 write_todos 和角色工具。多智能体正常路径需要三次规划请求和一次字段抽取请求。可在输入框中切换到“直接审查”，以一次抽取调用运行所有确定性检查。

从右栏“知识库 → 切换文件”加载拆分版时，选择 send-core.owl 并勾选 send-swrl.owl。合并版本 ontology.owl 已内含三条 SWRL。每一轮都检查知识与工作流版本，所有文件名限制在本项目 knowledge 目录内。详见 [实战说明](工作流与子智能体实战.md)。

## 接口与测试

- `GET /api/catalog` 扫描工作目录中可供选择的本体、模板和业务规则。`POST /api/meta` 可传入 selection 预览并验证所选配置。`POST /api/knowledge/export` 根据 selection 和 revision 导出合并后的本体。
- `POST /api/knowledge/validate` 检查所选文件和模板的兼容性，返回可用模板和具体问题。该接口只读取知识文件，不执行抽取或推理。
- `POST /api/analyze/stream` 默认运行 agents 模式，逐行返回 NDJSON 事件。流已打开后通过 error 事件返回错误，其中 PLANNING_FAILED 表示规划错误，CONFIG 表示无效配置或版本有变化。`demo.py` 展示完整读取方式。


- `GET /api/meta` 返回服务、模型状态、模板、字段、规则目录和示例。
- `POST /api/analyze` 接收 `{"text":"一条需求","context":{}}`。默认使用直接审查，传入 `mode=agents` 可启用多智能体。成功响应包括 `fields`、`raw`、`rules`、`owl`、`overall` 等。实例构造完成时还包含 `iri`、`templates`、`turtle`、`exportUrl`。
- HTTP 400 表示输入错误；HTTP 502 的 `EXTRACTION_FAILED` 表示模型抽取失败；业务违规通过 HTTP 200 逐条返回；`owl.status` 表示 consistent、inconsistent 或 error。Java 出错时页面保留业务判定并标记“检查未完成”。服务一次受理一个分析，忙时返回 429。
- `GET /api/ontology` 下载基础本体。分析完成后的 `exportUrl` 下载可用 Protégé 打开的结果。URL 仅在当前服务保留该次分析期间有效。

在项目目录执行回归测试。新增测试覆盖外部知识切换、SWRL 独立模块、工作流版本、子智能体任务执行和错误传播。测试覆盖发送与接收端口、原文定位、多设备总线、端口归属、周期量纲、软件层物理量、连续发送、关联响应证据、抽取错误、真实 HermiT 推理和 OWL 导出。回归测试隔离了模型生成的波动。用上述网页示例可另外运行包含真实模型调用的端到端检查。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

