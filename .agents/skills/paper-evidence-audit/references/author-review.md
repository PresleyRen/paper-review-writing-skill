# 作者自查、编辑初筛与审稿人复核

## 从用户现有材料开始

只读使用稿件和授权项目，不启动实验。优先复用已有记录。不要要求作者先会选指标、写配置或懂审稿标准。按任务自动执行下面适用的环节。完整初审应把程序结果和原文复核整合成一份中文判断，不把脚本长输出直接交给新手。

在本技能目录运行。只有一个候选稿时省略 --paper。多稿先查项目清单、用户指向和版本记录，无法区分时再确认。--venue 可省略。其他实验根目录使用可重复的 --also-root。输出留在本机。

~~~sh
python3 scripts/review_paper.py --root /project
python3 scripts/review_paper.py --root /project --paper paper/manuscript.md --venue TMLR --json
~~~

Markdown、TeX 和文本适用。PDF、Word 或图像用对应阅读工具另核版面与原图。结果状态 hold 表示发现数值冲突、暂停条件或待补项。review_required 表示需要复核。local_checks_clear 仅表示此次有限检查通过。退出 0 代表已生成报告。退出 1 需定位稿件，2 表示执行受阻。多文件按最需处理的一份提示。禁止自动提交、联系编辑或将私稿送到外部评审服务。

## 先回答核心结论是否成立

1. 从摘要、引言、结果和结论提取最影响读者判断的主张，保留原句行号、比较基线、干预和适用条件。即使脚本没有命中，也逐条检查重要的定性主张、否定、机制、外推和理论命题。
2. 检查 [实验来源与定义](auto-evidence.md)。优先用行名、指标、分母、实验规则和配置查找字段，再比较显示值。比如 0.9 明确表示比例时应写为 90%。表格写 0.9% 就差了一百倍。相同的 90% 可能来自 9/10 和 90/100，不能互相代替。
3. 程序可检查有明确定义的单格、简单中英文陈述及同表同来源的直接高低比较。consistent_value 和 supported_direction 只涉及数值或顺序。value_conflict 与 contradicted_direction 需核查字段身份、倍率、版本和原句。未覆盖的复句、别名、单位、相对变化、复杂比较及置信区间回原文和计算脚本核查。遇到不确定的匹配，要给出证据位置及无法消歧的原因。
4. 由助手复核后按 [audit_protocol.md](audit_protocol.md) 给每条实质性结论判为有证据支持、仅内部一致、证据矛盾、缺少来源或需进一步解释。注明“何种条件下有效”。主终点没有通过时，检查论文是否改报次要指标，不能将停止条件扩展成整篇稿件无价值。复算可用已有记录进行，不自动追加实验或改变研究问题。

## 分开做两种判断

**编辑初筛**。先识别目标刊、文种、版本和作者意图。查官网最新范围、投稿要求、匿名、重复发表、必要声明与 AI 政策，留下链接和日期。对照最接近的工作和目标读者，说明贡献能否在摘要与正文看清。没有目标刊时给通用判断，列出待核事项，不虚构刊规。工具自带 JMLR、TMLR 入口，仅用作索引。其他刊同样应现场检索。未联网核过时明确标记。

**审稿人复核**。用用户当前主张组织问题。核对最强普通基线、公平预算、真实数据来源与泄漏、失效和排除、统计单位、误差与重复、消融和替代解释。理论稿优先核假设和证明。对每一个关键质疑，给出能推翻该质疑的证据。优先检查已有分析，已有证据只支持窄结论时给出可成立的表述，勿以增加实验数量作为默认解决办法。已有 paper-redteam 专项结果可直接复用。

**给作者决定**。先说“建议暂缓”“建议修改后复核”或“可进入完整投稿验收”。分别说明科学依据、目标刊匹配度及投稿材料状态。按影响排序写出最重要的 1 至 3 项，每项包含原文位置、证据、影响、最小修改和验收方法。用一个具体数字解释首要问题。区分作者尚未提供的材料和实际未做的工作。不要推算接收概率。

完整投稿级判断沿用 [引文核验](citation-verification.md) 与已安装的 paper-review-atlas/references/acceptance-gates.md，复用已有证据，完成适用的 18 项检查。确定实际期刊与整套提交文件后，在 Atlas 技能目录用真实台账执行下例，每个拟上传文件分别传入。缺材料则交付已核查结论，正式就绪保持待核。只有对应版本的真实验收回执通过，才能报告已达作者确认阶段。

~~~sh
python3 scripts/acceptance_gate.py --root /project --ledger acceptance.json --publication --venue "verified venue" --submission-file manuscript.pdf --submission-file supplement.pdf
~~~

## 可核查的公开依据与已发表范例

以下为初审参考，使用时复查目标刊现行原文。期刊正式要求优先于个人经验。作者自查与受邀审阅他人保密稿件有不同授权边界。

- [JMLR 审稿指南](https://www.jmlr.org/reviewer-guide.html)关注技术正确性、贡献意义、已有工作、论证和实证支持。[作者指南](https://www.jmlr.org/author-info.html)用于筛查篇幅、完整性及已有发表版本等事项。
- [TMLR 录用标准](https://www.jmlr.org/tmlr/acceptance-criteria.html)着重主张的证据质量和对特定读者的价值及表达。[编辑政策](https://www.jmlr.org/tmlr/editorial-policies.html)列出初筛情形。不要机械套用另一刊的创新门槛。
- [TMLR 审稿指南](https://www.jmlr.org/tmlr/reviewer-guide.html)要求审稿人亲自阅读、判断和负责。[Springer Nature 关于同行评审使用 AI 的政策](https://www.springernature.com/gp/policies/editorial-policies/using-ai-in-peer-review)强调保密和独立。助手可按适用政策协助检查术语、证据及替代解释。不能声称掌握非公开审稿记录。
- [Austin Tripp 的机器学习会议审稿经验](https://www.austintripp.ca/blog/2025-06-22-ml-conference-review-guide/)提供个人视角。可以追问即使提升幅度不明显，核心想法或可靠结果仍能带来什么认识。它不构成期刊硬性规则。

为当前论文优先找同刊、同类型、同实验设计的已发表工作。核对正式版本和正文中有关段落，对照研究问题、控制条件、证据展示和结论范围。解释哪一项能借鉴，哪一项不可迁移。保留不利反例，不能用发表事实代替方法验证，也不模仿原句。

- [Lost in the Middle，TACL 2024](https://aclanthology.org/2024.tacl-1.9.pdf) 第 2.1 节与图 1、2。用包含答案的文档和干扰文档说明任务，再检查改变关键证据位置后性能如何变化。可用于检查 RAG 稿件是否把位置、上下文长度与检索质量分开。不能直接把该实验曲线当成其他系统的预期效果。
- [Estimating the Replication Probability of Significant Classification Benchmark Experiments，JMLR 2024](https://www.jmlr.org/papers/volume25/24-0158/24-0158.pdf) 摘要与引言。区分统计显著和复现实验得到相似结论的概率，说明具体比较设计。可借此核查多数据集与交叉验证下的独立单位，不应把文中模拟条件下的数字当作通用阈值。

## 逐句判断与缺口

读 JSON 中的 documents，再回到原文。statements 保留候选句、起止行、起始列、章节、标签、需要的核查和指向 values 的零基索引。支持常见 Markdown、YAML 摘要和 TeX 段落。coverage 中的 unseen_sections 用于提醒补读，不证明章节缺失。标题误识别、缩写断句、多行公式、表格嵌套和正文引用的文献编号都可能影响提取。默认文本只预览五条候选，完整初审逐条检查关键原句，包括程序没提取的结论。

1. 先找会改变摘要和贡献的结论。保留否定、探索性、限制和反例。用 tags 选择核查问题。理论命题回查证明，机制主张回查干预或消融，显著性回查统计单位与不确定性。用最强的替代解释测试结论。
2. 看 evidence 和 value_indices。区分设计待审 design_review、缺少证据 evidence_gap、范围未明 unresolved_scope、只核实数字 values_only 以及受限比较的方向结论。定位不到时先排除年份和章节编号。高低关系成立不能证明比较公平。
3. 看 checks 中与候选关联的聚合和上游计算，查看 provenance_gaps 中尚未核实的输入。算术通过不能证明使用了正确样本。明确声明的公式与记录矛盾时先暂停，推断的统计定义不符时先核对定义。审查同时读取顶层 gates 和 decision.gates，保留失败条件对应的具体研究范围。
4. 用一段话告诉作者“目前能说什么、证据在哪、哪件事会改变结论、先查什么”。没有决定性依据时明确保留判断。对照公开评审时，先保存独立意见，之后按 paper-redteam 的公开评审对照流程逐项比较并检查作者回复。

## 长稿、逐任务结果与期刊适配

- 在同一文件中，cross_section 从摘要、结论、附录等位置与正文对照有限的英文计数单位。成组分数须有共同锚点。逐条打开两处行号，先确认人群、版本、时间和统计单位。check_scope 只要求核查，未提示的定性主张、跨文件引用和不同写法仍须人工对读。
- 同目录同前缀的 test 与 dev、cal、calibration 或 validation JSON 也可作为候选。最小值、最大值和选定变量等列名只辅助同一行已有其他数值支持的匹配。若方法或版本同值，核对行键和来源，禁止选第一项交差。
- 主项目恰有两组可识别的逐任务计分结果时，paired_scores 按文件名排序，对齐 per_task 中唯一的 task_id 与二值 TaskSuccess 或 success。RecoverySuccess 完整时还会比较恢复集合和新增成功集合。先核对方法顺序、版本、完整性、样本与分母，再回到原句判断。脚本不推断因果、不将配对结果自动绑定到正文。
- --venue 指定 Applied Intelligence 或 Computing 时，venue_checks 给出官网链接及简单 TeX 摘要和关键词的离线范围提示。复杂宏、其他文种与格式需另核。policy_verified 保持为假。用最新作者指南确认要求，另从期刊范围说明读者需要哪些证据。

## 逐句核查与同值消歧

运行 review_paper.py 后，先看 holds、semantic_checks 和 trace_summary，再查 statements[].trace。每句保留章节、起止行、原文和正文数字的下标。measurements 将下标连到文件、内容散列、字段路径、原值、倍率、单位及候选强度。pending_indices 标明未解决的数字。表格本身查 values，按行号、cell 和列头复核。含有方法和指标但未报数值时，table_context 仅提供可唯一定位的同名表格单元及对应字段。跨文档、代词、省略的基线和复合主张仍要回原文核实。

- located 代表句中提取的数字均有单个候选，weak_only 只有未确认线索（weak_leads 保存纯数值相同、仅有另一个同记录数值吻合或试次索引未确认的线索，不计入 measurements），partial 有遗漏。都要另查同一版本、指标、样本、分母与统计单位。不得据此认定机制、显著性或因果。识别到的引用、排除说明、计划、问题和未填占位符不挂接为实测。
- 中文表前百分比声明和并列变化量可以补充单位。顺序轴完整且可与整组路径逐项核对时，或同一方法标识由同行另外两个不同数值支持时，查看 resolution 和 alternatives。若版本、来源或次序冲突，保持待核。孤立的 0/1 弱匹配保留在 unqualified_binary，不当作证据。
- semantic_checks 列出原句对、行号、共同词和核查问题。比较因果与相关、无显著差异与等效、子集与总体、增减方向、待测与已测、未提取与未报告。先查两句是否确实在讨论同一设置，尤其注意不同基线和否定。语言规则覆盖有限，仍须逐条检查核心无数字结论。

## 从同刊实证论文提取可核查的写作做法

~~~sh
python3 scripts/review_paper.py --root /project --paper main.md --venue "Empirical Software Engineering" --article-type empirical --json
~~~

journal_examples 返回具体 DOI、已读章节、证据依据、适用范围、稿内词语位置与未匹配线索。缺词不等于缺实验。首次使用或更新时复查出版页、更正与撤稿。默认库仅含一刊的示例。其他刊按[同刊检索流程](../../paper-draft/references/target-journal-papers.md)取材，用 --examples 指向同结构的本地 JSON 数组（替换默认库）。缺少可读原文时保留空结果，不借其他刊填充。保持文种一致，未指定时只给待核候选。

分子等于分母时，必须核对原文顺序和同一记录内的互补字段，如完成数与总任务数。paired_fraction_roles 只在可用字段中找到唯一一对时提供候选。无法区分或分母为零时查看 fraction_pending，不能把同一字段复用为两项证据。

## 从论文结论回查原始计算

完整审查时，先读 review_paper.py 的 argument_audit。按 roles 回到原稿的研究问题、设计、对照、结果和边界。按 chains 的 statement 下标读对应主张，逐一核对 links 给出的上下文、表头、反例和替代解释。同词是回查线索。未定位阶段可能是提取遗漏。对照全文再判断是否缺报告、缺实验或限制充分。未通过的门槛约束正向主张，保留负结果。

1. 对已授权的兄弟项目重复传 --also-root。按 values 中的 links 读取候选来源、指针和 experiment。对照数据集、划分、抽样单位、方法、分母、阈值、聚合、单位及版本。experiment.role 是字段名提示。空字段要回原始记录。不同的种子、试验、总体、类别不能仅因数值相同而合并。并列很多时仅前十二项附上下文。对大型文件留意截断警告。
2. 从句子的 trace.measurements 或表格单元定位 source 和 pointer。按这两个键查 arithmetic，沿 inputs 追到分子和分母。checks 是当前候选实际关联的子集。核对显示精度、单位和分母。明示公式优先，完整分组的同名计数可提出求和假设，合计也可能跨组重复。不要把简单平均当成合并比例。
3. 程序只静态解析同目录 Python 文件以及 runs 所在实验的 code 目录、experiments 同级的 design 目录。每个项目限 16 个目录、每目录先看 2000 项、最多 32 个脚本、每个最多 256 KiB。只识别同一字典中有唯一对应字段的变量或 len 引用、有限四则运算和非零分母条件。检查 scripts 的文件、行、摘要和运行回执。script_hypothesis 只表明该段代码能解释数字，版本与实际执行路径须另核。无法还原的调用、循环、零分母或冲突要原样报告。不得执行研究代码来填补缺口。
4. 分开交付数字定位、算术一致性、可复现性和科学推断。说清关键结论在哪些条件下成立及最小的区分性核查。

## 真实审稿的盲测

仅在要求做盲测时使用。先固定文章、版本、纳入标准、每篇条数及评分规则。优先选择能核实送审初稿且公开首轮评语和修订稿的文章。阅读者隔离，只给无回复、修订说明及评语的初稿与本组检查输出。两组使用相同文本、预算、提示及工具权限。每组每篇分别保存按优先级排列的独立问题，每行一个，带位置、风险和检查方法。先封存所有组，再揭示首轮评语和下一版本。

    python3 scripts/blind_review.py seal --draft original.md --predictions ranked.txt --receipt sealed.json --count 4
    python3 scripts/blind_review.py compare --draft original.md --predictions ranked.txt --receipt sealed.json --pin SHA256 --reports first.txt --revision next.md --sheet judgments.json

将第一条命令打印的摘要单独保管，在第二条命令替换 SHA256。封存只检测后续改动，不能证明读者未泄题。手工逐项判读 judgments.json，按原顺序提供 JSON 数组。每项含 rank（从 1 起）、reason、match（direct、partial 或 miss）、report（非 miss 时首轮评语原文片段，至少 10 个字符）、before（初稿原文片段，至少 8 个字符）、revision（changed、retained 或 unclear）、after（能核对时的修订稿原文片段，至少 8 个字符）。changed 需使用初稿中没有的新片段，retained 使用两版相同的局部原文，无法核实就写 unclear。程序核对片段存在和输入完整性，语义判断需人工复核。直接命中须同对象且同风险或同核查要求，同一审稿要求只计一次。部分重合另列。核对作者实际修改，不能仅凭回复计入。分母是预测条数，不能报告为审稿意见召回率、录用概率或独立同行评议。留出材料一旦用于修复即转作回归样本。

### 表头、终点和分组计算

完整表格核查从标题、邻近表注、列名及行名恢复口径。查看 unit_basis、panel_metric、resolution 和 alternatives。只有明确标示倍率且指标与列相容时才接受换算。表格载明不同倍率、分组或其他单位时，逐列核对原始数据。遇到正式终点和探索性字段同值，检查预先指定的终点、正确数、总数和比例是否来自同一批观测；没有足够依据就保留歧义。selected_configuration 需要完整同级记录相同和分析代码别名线索。核查所选参数、选择数据划分、运行版本和具体脚本，不能将选择后的副本计作独立重复。

aggregate_script_hypothesis 表示静态识别的分组求和、均值或同一批记录的求和与长度关系。查看 scripts、inputs、status 和未读取警告。缺字段或失败的组不能当作零。按种子、任务和观测行求均值会有不同权重。对照研究方案检查筛选、重复、分母和不确定性，尤其避免把多个相关窗口当成独立实验。

已有逐行明细和按组汇总的 JSON 时，助手自己定位文件，在本地复算。不要让作者抄写字段，也不要运行研究脚本。相对路径以 --root 为准。

    python3 scripts/replay_groups.py --root study --rows results/observations.csv --summary results/summary.json --script analysis.py
    python3 scripts/replay_groups.py --root study --rows results/outcomes.jsonl --summary results/totals.json --op sum

汇总结构为组名到指标对象的映射。第一种模式仅解析单个直接的 frame.groupby("group").agg(score=("value","mean")) 形式，支持 sum、mean、数值列 count。第二种模式按协议给出 sum 或 mean，字段同名，按完整组名集合唯一确定分组列。CSV、TSV 或 JSONL 需包含已经按协议选好的明细，任一缺值、失败记录、缺组、重名或多种分组候选应先处理，不能靠改变筛选规则得到一致。检查行数、来源摘要和逐组结果。退出码 0 为所列数字均相符，1 为有数值差异，2 为无法安全复算。上游筛选、数据独立性和实际脚本版本仍需另核。

### 双版本独立评分

两组按前述 seal 分别封存，使用同一初稿和相同条数。每条意见独占一行，前缀可用 A1 加空格。检查文字中没有提示版本或身份的标记。在私有工作区运行以下命令生成匿名清单，密钥文件由主评保管，另存输出，不要将其发送给评分员。

    python3 scripts/blind_review.py mask --draft original.md --predictions first.txt --receipt first.json --pin FIRST_SHA --second-predictions second.txt --second-receipt second.json --second-pin SECOND_SHA --key-file private-key.json

独立评分员只收随机编号清单和两版原文、首轮报告。给每条意见标记 support（supported、unclear 或 false_alarm）和 category（editorial、technical 或 reporting）。未被审稿人提及不自动算误报，确认原稿已有反证才能判误报。评分封存后，主评按私有映射的 arm 和 rank 还原每组顺序，用 compare 核对。直接命中按具体风险去重，部分重合、修订和未被采纳的合理问题单列。保留问题重复度，报告审读者是否真的提供了互补意见。不能根据单次重合率推断期刊录用标准。
