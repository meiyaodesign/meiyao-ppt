# 决策、修订与有界执行

以下均由代理维护，不要求用户操作文件。只有用户实际确认才执行批准命令。

## 设计入口选择

工作台只传递视觉入口（自由设计或具体模板）与制作模式（`稳定生产` / `创意设计`），不确定文件用途时不创建正式项目记录。不要把启动指令里的“新建或美化”当作用户选择。直接上传同样有效，先结合真实需求识别文件角色，再详细摄取。保留原稿排版优化为 `beautify`，从主题、Word、PDF 或旧 PPT 重新组织为 `generate`；仅有用途不明的 PPTX 时只问它是原稿、内容来源还是模板。局部修改已存在的项目时沿用原决策，不重置入口。

确定任务后显式传 `--task-type generate` 或 `--task-type beautify`，不要依赖旧命令缺省值。严格套用内置模板走 `template_selector.py choose <ID>`，自带模板走 `external`。自由设计有明确参考对象时 `design-entry --mode reference`，否则 `--mode custom`；不另问这两个内部标签。没有指定套版的普通请求按自由设计执行，依据记录实际原话与文件角色，未主动点击入口的直接请求用 `--authority inherited`，不冒充用户点击。只借风格不锁槽位。明确指令优于旧选择，变更已确认项目仍按修订流程处理。

“不套模板、不指定参考”对应自定义入口，不等于不查参考库。所有新建和美化任务在自定义/参考借鉴模式下默认使用内置分类库；只有用户明确说“完全原创、不查参考库”才用 `--reference-policy none`。**模板入口默认 `--reference-policy template`，所选模板即主参考，不自动生成自动参考短名单；只有缺页型或用户明确要求补充参考时才显式用 `--reference-policy auto`。**

```bash
# 用户明确选择自定义一版；默认自动检索内置参考库
python3 "$SKILL/scripts/project_decisions.py" design-entry --deck decks/<slug> \
  --mode custom --target "本次选定的视觉方向" --workflow one-version \
  --task-type generate --reference-policy auto --authority user-choice --evidence "用户实际选择的原话"
# 美化已有 PPT：输入约束与验收重点不同，核心流程仍共用
python3 "$SKILL/scripts/project_decisions.py" design-entry --deck decks/<slug> \
  --mode custom --target "现有 PPT 的美化方向" --workflow one-version \
  --task-type beautify --reference-policy auto --authority user-choice --evidence "用户要求美化这份 PPT"
# 只有用户明确完全原创、不查参考库时才允许
python3 "$SKILL/scripts/project_decisions.py" design-entry --deck decks/<slug> \
  --mode custom --target "完全原创方向" --workflow one-version \
  --reference-policy none --authority user-choice --evidence "用户明确说完全原创、不查参考库的原话"
# 用户要求借鉴给定参考，不套用固定槽位
python3 "$SKILL/scripts/project_decisions.py" design-entry --deck decks/<slug> \
  --mode reference --target "/absolute/reference.png；借其模块造型与配色" \
  --authority inherited --evidence "用户明确指定借鉴方式的原话"
```

`authority` 为 user-choice（本轮实际选择）、inherited（继承此前明确选择）、delegated（用户明确委托入口由代理决定）。自定义比较三版时用 `--workflow three-directions`，不为模板自动加三版。

套用模板先选择具体文件，再记录入口。`template_selector.py external ... --note "用户原话"` 与内置模板 `choose` 都会同时写入模板选择和设计入口；美化任务追加 `--task-type beautify`，生成任务默认 `generate`。内置模板换选时入口绑定与下游过期状态自动更新。也可在大纲前调用 `design_directions.py --template-selection ... --note ...` 记录视觉入口，图片策略推迟至大纲确认后再调用。入口绑定具体模板选择，换模板后必须根据实际用户决定更新入口记录。自定义已选方向的 `design_directions.py --approve` 也会记录其真实选择。

`render_plan.py`、`build_deck.py`、图片策略和代表页批准会检查管理项目的入口，缺失/失效时阻止继续；仅有视觉选择但大纲未确认时仍不允许映射或正式渲染；`gate.py` 从首个 0-visual 阶段检查；摄取选择、容量记录及大纲批准同样先检查视觉入口。仅已确认大纲或有旧方向 MD 文件不能通行。手工原生 PPTX 同样先记录入口，交代表页前运行相同门禁；脚本不会判断用户原话真假，代理必须据实记录。

普通局部修改和不改变视觉方向的大纲变更保留已有入口；用户要求换整体方向时入口失效，重新选择后复核图片策略和代表页。纯文件转换等独立底层脚本兼容调用不等于允许在技能任务里跳过选择。

## 自动参考辅助与已有 PPT 盘点

大纲确认后、正式设计前完成风格锚点审阅。**`reference_policy=template` 或 `lite` 稳定生产路线直接跳过本节。** 创意设计优先走「单张选型墙风格锚点模式」（不再逐页跑 `reference_map.py` 凑 30% 散图配额）：用 `reference_sheets.py search --tone <dark|light> --color <主色> --out decks/<slug>/build/style-wall.jpg` 查看 1 张 Top-12 选型墙，选定 1–2 个风格锚点锁死 Design Tokens，写入 JSON（`{"mode":"style-anchor","sheet_reviewed":true,"sheet_path":"build/style-wall.jpg","anchors":[...],"design_tokens":{...}}`）并调用 `project_decisions.py reference-review` 记录；单页结构按 [layout-recipes.md](layout-recipes.md) 决策。仅需历史逐页短名单排查时才按需运行 `reference_map.py`。

```bash
python3 "$SKILL/scripts/project_decisions.py" reference-review --deck decks/<slug> \
  --review decks/<slug>/reference-review-input.json
```

已有 PPT 美化先建立并完成视觉盘点；自动候选只供缩小范围：

```bash
python3 "$SKILL/scripts/redesign_audit.py" init \
  --inventory decks/<slug>/ingest/pptx/inventory.json \
  --out decks/<slug>/plan/redesign-audit.json
# 逐页看截图，补 current_type/visual_checked/current_issues/preserve/change
# 每张原图补 image_actions：role/target_rect_px/fit/crop/reason；内容像素保持不变
python3 "$SKILL/scripts/redesign_audit.py" check \
  --inventory decks/<slug>/ingest/pptx/inventory.json \
  --audit decks/<slug>/plan/redesign-audit.json
```

渲染、构建、模板映射和代表页验证都会检查当前参考审阅；大纲或参考相关计划字段变化后旧记录失效。`gate.py --mode quick` 不跳过参考门禁。

## 读取内容、前期约束与大纲（视觉选定后）

```bash
python3 "$SKILL/scripts/project_decisions.py" intake --deck decks/<slug> \
  --focus "从本项目提取的重点" --audience "实际受众" --purpose "实际用途" \
  --depth "标准说明" --page-target 12-16 --rewrite preserve --notes "用户要求"
python3 "$SKILL/scripts/project_decisions.py" capacity --deck decks/<slug> \
  --status clear --note "表达单元初步分页后可读"
python3 "$SKILL/scripts/project_decisions.py" outline --deck decks/<slug> \
  --visuals yes --pages all --visuals-evidence "用户确认大纲与插图范围" --note "用户确认大纲与插图范围"
```

页数目标：`content-led`、正整数、范围；`rewrite` 为 preserve / polish / restructure。默认按内容安排且保留原文，不把默认值称为用户已明确授权。容量冲突用 `--status conflict --decision add-pages|appendix|authorize-trim|revise-units` 记录实际取舍。不插图用 `--visuals no --visuals-evidence "用户明确表示不插图"`。

批准大纲时为无 ID 的新页分配 `page_id`；移动页面时原 ID 不变。内容指纹只包含页序、ID、标题/正文/数据/表达关系等内容字段，排版字段不触发重确认。新增自定义内容字段时同时维护 `workflow_state.CONTENT_KEYS`；不要把新正文藏在未核对字段中。

`gate.py` 与管理项目中的映射、渲染、构建入口会核对大纲；发现变化将旧批准、图片范围/样张、映射及代表页结果标记 stale，关闭批量生图。旧版本批准只有 plan 原始指纹完全匹配时暂时兼容；一旦变化，展示大纲并完成一次新格式确认，不静默升级批准。

重新确认前展示增删页、调序和内容差异。根据稳定 ID 保留原素材关联，再按新页码记录范围；原有用户授权可继承，但不得给新页面自动扩展授权。

## 图片策略与代表页确认

```bash
python3 "$SKILL/scripts/project_decisions.py" image-policy --deck decks/<slug> \
  --generate yes --pages 1,5 --tool "已选择的工具、模型与方向" --note "实际授权"
python3 "$SKILL/scripts/project_decisions.py" image-samples --deck decks/<slug> \
  --status candidate --pages 1 --path /absolute/project/image-samples/01.png
python3 "$SKILL/scripts/project_decisions.py" representative --deck decks/<slug> \
  --decision approve --note "用户确认代表页与样张" \
  --sample-decision approved --sample-pages 1 \
  --sample-path /absolute/project/image-samples/01.png --layout-checked
```

不生图用 `--generate no`；代表页确认时用 `--sample-decision not-needed`。**首批样张只出 1 张最高风险页**，确认后再将其余已授权页面并发批量生成。样张单独 approved 仍不能批量生成，必须同时具备当前大纲下有效的代表页批准。修改源文件或 PPTX 后重新导出验证，避免旧报告继续充当有效证据。

## 尝试上限

三个阶段分别为 capacity、mapping、validation；具体问题 issue 保持稳定，策略 strategy 仅在实际换方法时改变。先检查再运行：

```bash
python3 "$SKILL/scripts/workflow_control.py" check --deck decks/<slug> \
  --stage mapping --issue "第5页五项内容容量" --strategy "复制源模块重排"
python3 "$SKILL/scripts/workflow_control.py" attempt --deck decks/<slug> \
  --stage mapping --issue "第5页五项内容容量" --strategy "复制源模块重排" \
  --result improved --note "五项完整呈现，但说明区仍有两行溢出"
python3 "$SKILL/scripts/workflow_control.py" status --deck decks/<slug>
```

`status` 只读汇总每个活跃问题的已用轮数、剩余额度、最近结果和阻塞原因。

结果用 improved / unchanged / resolved。两次 unchanged 且策略相同则必须换策略；同一问题最多三轮自动尝试，之后保留成果并给用户具体选项。用户给出新意见后才用 `--result user-revision --note "用户原话"` 开启新周期，不能由代理自行重置。

命令有超时且需实时输出时，用 run 包装；成功会记录 resolved，失败/超时记录 unchanged，若已明确观察到改善可用 attempt 记录替代，不要重复记同一轮：

```bash
python3 "$SKILL/scripts/workflow_control.py" run --deck decks/<slug> \
  --stage validation --issue "代表页导出" --strategy "修正源文件" --timeout 120 \
  -- python3 "$SKILL/scripts/build_deck.py" --src decks/<slug>/representative \
     --out decks/<slug>/build/representative.pptx
```

同一问题是否解决由实际结果判断，命令退出 0 只代表该技术命令成功，不代表审美或用户批准。不要用 run 包装付费生图重试。对子进程已有明确 timeout 的脚本直接使用也可以，仍需记录本轮结果。

## 交付后反馈

```bash
python3 "$SKILL/scripts/workflow_control.py" feedback --deck decks/<slug> \
  --kind local --pages 2,5 --note "用户要求替换两张截图、调大行距"
```

kind：local 返回受影响页源文件与导出；outline 返回大纲确认并使下游过期；direction 返回方向与代表页评审，内容大纲保留。用 `deck_state.py --snapshot --label <版本>` 记录实际项目修订版本；不要为无关安装生成多份技能备份。

## 分层、增量与质量闭环

```bash
python3 "$SKILL/scripts/workflow_profiles.py" recommend --deck decks/<slug>
python3 "$SKILL/scripts/workflow_profiles.py" set --deck decks/<slug> \
  --profile standard --reason "常规汇报，保留代表页验证"

python3 "$SKILL/scripts/incremental_cache.py" dirty --deck decks/<slug> \
  --stage render-pages --out decks/<slug>/build/shots 'decks/<slug>/slides/*.html'

python3 "$SKILL/scripts/quality_loop.py" init-contract --deck decks/<slug>
python3 "$SKILL/scripts/quality_loop.py" check-contract --deck decks/<slug>
python3 "$SKILL/scripts/quality_loop.py" score --deck decks/<slug> \
  --pages 'decks/<slug>/representative/*.html' \
  --visual-report decks/<slug>/build/visual/report.json
```

- profile 只调整工作量，不降低门禁；`quick / standard / deep` 规则见 [workflow-profiles.md](workflow-profiles.md)。
- 局部反馈只重建受影响页面；大纲、模板、字体、全局样式或素材变化时让相关缓存与批准失效。
- `workflow_control.py run` 写入 `build/workflow-timings.json`；用实际耗时决定优化顺序。
- 机器评分 `ready-for-review` 不等于用户批准；只有用户明确认可的页面才能进入正例库。
- 空白与语义图标按[风格优先级](visual-design.md#图标与留白)处理。

## 轻量初始化

`quick_init.py --deck <项目> --focus <重点> --audience <受众> --purpose <用途>` 用于读完材料后的简单任务。已经选过入口就直接继承原记录；禁止用新参数覆盖它。首次记录还需 `--mode custom|reference|template --target <方向> --evidence <用户实际原话>`，模板要先选定；明确委托用 `--authority delegated`。不得代拟或用占位词，程序只能过滤已知占位符，不能证明对话真实性。

默认 `--rewrite preserve`。若明确允许润色或重组，用 `--rewrite polish|restructure --rewrite-evidence <改写授权原话>`。美化不改原文。初始化不写容量通过；完成表达单元与分页后再执行 `project_decisions.py capacity`。修改已有摄取记录时回到正式决策流程。

## 测试分层

```bash
python3 "$SKILL/scripts/test_skill.py" --level quick
python3 "$SKILL/scripts/test_skill.py" --level template
python3 "$SKILL/scripts/test_skill.py" --level export
python3 "$SKILL/scripts/test_skill.py" --level all --timeout 240  # 全部 test_*.py
```

quick 检查批准失效、页面绑定、重试、自动参考、美化审计、版面质量、空页/容量/媒体哈希等边界、诊断优化与模块适配；template 增加模板选择与决策记录；export 增加实际严格模板导出回归。修改其他脚本时按需显式指定 `--test tests/test_xxx.py`。每个测试实时输出开始、结束和耗时，默认单项超时 120 秒；无相关改变时不反复跑全套。
