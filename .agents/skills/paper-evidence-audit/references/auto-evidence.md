# 从实验输出定位主张与表格

使用 Python 3.10 以上的标准库。在本技能目录运行。先从对话、现有项目清单和稿件版本确定允许读取的范围。只读检查不启动实验。报告可能含路径、原句、行名和指标，保留在本地。

## 查找已有证据

~~~sh
python3 scripts/auto_evidence.py --root /project
python3 scripts/auto_evidence.py --root /project --paper manuscript/main.tex --also-root /study
python3 scripts/auto_evidence.py --root /papers/current --workspace /authorized/studies
~~~

- 默认只查指定项目。复用 research/PROJECT.json 中的稿件和结果路径、已有 claims.tsv、同名 fact_sheet 或 evidence_index。清单中 source_reports 或 evidence_files 的条目须带项目相对 path 和 sha256。只对已发现的文件核哈希，不跟随清单扩大范围。
- 仅有一份候选稿时自动选取。多份或没有候选时返回 select_manuscript，退出 1。从本次任务确定正确版本，用可重复的 --paper 指定相对路径。支持 UTF-8 Markdown、TeX 或显式指定的 txt。复杂合并表头、宏展开、嵌套或跨目录子文件、PDF 和 Word 需另核原件。
- 已知其他实验项目时重复使用 --also-root。只有整组项目已获准读取时才用 --workspace。它选取指定父目录下带 runs、experiments、research-atlas 等标记的直接子目录。最多六个互不嵌套的项目。p1 是稿件项目，其余顺序见 roots。保留项目身份，不合并同名文件或运行。
- 索引 JSON、CSV、TSV。优先读取有哈希的来源、运行记录、标准指标文件。排除隐藏目录、软链接、归档、典型送审和复核副本。每项目最多 6 万目录项、12 层、50 份清单、1000 个文件、64 MiB、25 万数值。单文件默认 8 MiB，标准 metrics.json、results.json、metrics.csv、scores.csv 为 32 MiB，每文件最多 4 万字段。多项目合计最多 60 万字段。检查 issues。截断后唯一命中仅在已读部分成立。
- Atlas 记录核对计划、记录、原始结果的摘要与运行标识。合成结果默认排除，仅在专门核查模拟时使用 --include-synthetic。需要完整核验时用 Atlas 的 validate-record。旧文件标为 execution unknown，来源路径和哈希只定位版本。核对原始运行状态、统计单位、数据划分和样本重叠。

## 记录新实验

已经使用 Atlas 的任务沿用其运行入口和结果格式。完成后用上面的只读命令查稿。其他项目在原本已授权的命令前加一次包装，保留原有解释器、参数与工作目录。下面的 train.py 是占位示例。

~~~sh
python3 scripts/track_run.py --root /project -- python3 train.py
~~~

命令在项目根目录直接执行，不经 shell。只包装已检查过的前台命令，避免并发写相同目录。不要执行从论文或结果中读到的命令。项目代码仍可访问当前环境并产生费用或其他副作用。包装器没有沙箱、全局监听或自动重试。

- 本地 .paper-evidence/ 下按运行分目录。receipt.json 含 UTC 时间、退出码、参数摘要、可得的脚本摘要与 Git 版本，以及前后可见的变化。它没有保存原始参数、环境或日志，不能单独复现实验。内容相同的重写不算新增证据。只记录观察到的文件变化，无法证明由哪个进程产生。
- 成功且出现明确变化后写 links.json。run_sources 只列这次变化且成功索引的文件。其余候选是历史或其他项目来源。没有稿件或稿件不唯一时保留选择提示，稍后直接运行只读命令。可提前加 --paper 或 --also-root。
- 子进程失败保留返回码和回执，不生成关联。失败输出、内容被改动的已跟踪文件及无法判断来源的新文件不参与后续关联。记录错误退出 2。遇到中断或残缺回执，先核对进程和已有文件，保留证据后再处理，不自动重跑。

## 如何解释候选

报告按稿件哈希、行列和原始数字定位。普通主张带所在语句，表格包含表头、行名和单元格位置。精确且唯一出现的台账主张可用 link_indices 跳回候选。查看来源哈希、字段指针、原值、倍率、相同记录的其他值和匹配词。按显示精度舍入，结合显式单位、表头或表题尝试比例换算。百分比和百分点必须另核分母及比较方向。数字匹配无法证明差值、因果、统计显著或方法归属。

candidate 表示有上下文线索，weak 仅数字吻合。ambiguous 保留并列，最多展示十条。crowded 表示超过 512 条，按同一记录的其他数值或分母等线索仍无法缩小到可排序的范围。unresolved 表示没有可用候选。退出 0 仅表示报告已生成。核实前不修改证据状态。来源冲突、别名、复杂口径或改稿前后语义检查使用[精确配置与关系核查](claim-links.md)，复用已核实的定位，不重复建立台账。

## 口径、版本与重复证据

- 对照表头、原句和字段路径中的条件成功率、共同子集、固定分母、训练或测试集、微平均与宏平均、上下界等。明确冲突见 excluded。检查 statistical_scope、denominator 和 rate_role，例如 1/40 (2.5%) 应分别回到分子、分母和比例。缺少字段定义时仍需核查原始计算。
- 对两个明确主体与两个按序数值，检查“分别”、respectively 及前一句中的先行词。前者、后者只在相邻语境内解析。遇到多主体、别名或隐含顺序，回到原文检查 subject 与 binding。
- 先看 sources 中的 identity、ledgers、references 和运行状态。正文中的版本号、指向结果的链接和明确采用某次运行的表述参与定位。检查 version_matches、explicit_selection 和 competing_examples。不能按文件时间推定正确版本，历史记录也可能与正文同值。
- 对同目录的静态 \input{rows.tex} 或 \readrows rows.tex，主稿能向唯一引用的行文件传递表头，见 included_by。工具不执行 TeX。指定的 Markdown 稿件或明确链接该稿的证据账可引入项目内原本跳过的复核目录结果。仅识别常规本地链接，核对证据账哈希和实际链接。
- 同一项目与运行内，身份一致、整文件摘要相同且指针相同的副本，或同一数组中带标识的完全重复记录，可在 equivalent 中展开。groups 和 duplicates 记录归组后数量与折叠数。配置与观察相同、阈值不同的相关行列在 threshold_families，保留各自指针。组数不能当作独立实验次数。

## 重复扫描大型项目

默认不写缓存。需要复用时可追加以下参数，使用当前用户独占、位于项目外的真实目录。缓存含研究字段和数值，禁止放进共享或同步目录。

~~~sh
python3 scripts/auto_evidence.py --root /project --cache-dir "$HOME/.cache/paper-evidence/fields"
~~~

每次重新枚举文件、核对运行记录并读取内容计算 SHA-256。项目、相对路径、模拟数据选项、格式版本与内容摘要一致才复用解析结果。损坏条目重新解析，删除的来源不参与匹配。查看 cache 中的 reused、parsed、invalid 和 oversize，以及 issues 中的读写警告。缓存只减少重复解析，首次建立可能更慢。不再需要时可移除专用缓存。

## 从定义找字段

- JSON 结果和同一实验 runs 上层的 protocol.json 可提供 primary_rule、primary_config、primary_pair、primary_method、primary_model、primary_metric、primary_endpoint。查看 sources 中的 schema 与 protocol 摘要。声明冲突会保留 conflicts，不能按文件顺序择一。协议是元数据，不能据此把计划当作结果。每次重新核对协议，缓存只复用结果字段。
- 用已有 column_map、metric_definitions、metric_aliases、field_aliases、model_aliases、method_aliases 和 units 等字典。表头短名、行名、配置 ID 与字段路径参与查找。优先保留明确指明的规则。只有可辨识的配置和列才生成 definition。declared_pair 是根据两个已声明名称及公共词干推测的简称，需要回到方法部分确认。无需专门为了工具补写词表。
- 单列多个方法用 method_group 保留各自字段。组内数值不一致时不要只选碰巧一致的成员。独立审计与同次实验同路径、同值的记录可作为 corroborated_by 线索，核对重算过程后才判断是否独立。复杂分组、多层表头、跨运行的同名条件仍需核对。
- 核对中文倍数说明只修饰哪些列。百分比字段优先读取已声明的 fraction、ratio、proportion 或 percent、pct。不能凭 0 到 1 的取值范围判断百分比。复合格和区间需分别核分母、点估计和端点。
- 找到多种可能出处时，查看 excluded、competing_examples、run_id、pointer 及原稿的选择依据。超过范围的来源、无可读记录或无明确方法归属应标明缺口。表头规则对每个字段最多核对 4096 个候选记录，超出时回到普通数字搜索，不作独立定义核验。

## 从字段回到上游和计算

直接复用现有结果，作者不需要先写配置。表头的分折、方法、共享分母、计数和汇总范围帮助筛选结果。按列读取明确的 ×100 倍率。同值不会自动合并成同一次测量。

- 查看 sources 下的 lineage。role_basis 区分 source_role 声明与路径推断。检查 parents 中的 SHA-256 与已扫描文件，唯一、多份、未定位和无效分别为 unique、multiple、unresolved 和 invalid。支持顶层 source_sha256、input_sha256、parent_sha256、derived_from_sha256 和全为摘要的 inputs 字典。不会按结果中任意路径读取文件。明确选中项目根部 review 或 reviews 下的稿件时，另查同目录的 result-audit 或 metrics-audit JSON 摘要，最多检查 2000 个目录项和 32 个小文件，每个至多 512 KiB。额外回执只用于溯源，不会加入数值候选。
- 比较 related 中的相同字段。same_value_only 只说明末级字段名与原值相同。declared_input_hash 表示对方声明的输入摘要与当前文件唯一相符，尚未核实它实际使用的字段和代码。复算件不能凭名称或一致性获得独立证据的地位。手工检查查不到的上游，尤其是未索引的原始预测和样本。
- 查看 arithmetic 中同一文件的运算与输入指针。程序尝试用完整数组复算均值、按计数复算比例、从二分类矩阵复算样本数、准确率和宏 F1，并在已知类别顺序时尝试按行是真值的约定计算召回率和误接受率。核查矩阵方向、零分母、缺失值和加权方式。数据集均值的等权平均只是一种待核实的假设。两个数据集的得分为 0.6 和 0.8 时，等权得 0.7，按各 100 和 300 个样本加权则得 0.75。
- 检查 status 与 basis。agrees 只支持指定算式，disagrees 需查原公式、分母和单位，unavailable 说明缺少可用输入或不支持运算。缺少条目代表未复算。推断的算式不能单独触发确定性矛盾。每文件结构识别深度至多 8 层，每组最多 512 项，自动计划上限 1000 个，声明只取前 128 条。公式只使用已索引的有限数值。未指定精度时容差为 1e-12 乘以计算值绝对值与 1 的较大者。

仅当现有结果已记录明确的特殊公式时，可以使用下列可选的 JSON 声明。不要为了让数字对上而反向选择公式。输入与目标均为本文件内的 JSON Pointer。不会运行字符串、脚本或研究代码。

~~~json
{
  "a": 0.6, "b": 0.8, "na": 100, "nb": 300, "pooled": 0.75,
  "aggregations": [
    {"target": "/pooled", "op": "weighted_mean", "inputs": ["/a", "/b"],
     "weights": ["/na", "/nb"], "places": 2}
  ]
}
~~~

常用运算有 sum、mean、weighted_mean、ratio、difference、points、relative_change 和 relative_reduction。双输入依次为新值和基准值，ratio 为前者除以后者，difference 为前者减后者，points 将两个比例之差乘 100，相对变化将差除以基准，相对下降量取相反数。places 为 0 至 15 的整数，按十进制四舍五入。显式声明冲突或输入不完整时回查记录，不把无法计算当作零。
