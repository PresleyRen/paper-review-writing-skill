# 从实验输出定位主张与表格

使用 Python 3.10 以上的标准库。在本技能目录运行。先从对话、现有项目清单和稿件版本确定允许读取的范围。只读检查不启动实验。报告可能含路径、原句、行名和指标，保留在本地。

## 查找已有证据

~~~sh
python3 scripts/auto_evidence.py --root /project
python3 scripts/auto_evidence.py --root /project --paper manuscript/main.tex --also-root /study
python3 scripts/auto_evidence.py --root /papers/current --workspace /authorized/studies
~~~

- 默认只查指定项目。复用 research/PROJECT.json 中的稿件和结果路径、已有 claims.tsv、同名 fact_sheet 或 evidence_index。清单中 source_reports 或 evidence_files 的条目须带项目相对 path 和 sha256。只对已发现的文件核哈希，不跟随清单扩大范围。
- 仅有一份候选稿时自动选取。多份或没有候选时返回 select_manuscript，退出 1。从本次任务确定正确版本，用可重复的 --paper 指定相对路径。支持 UTF-8 Markdown、TeX 或显式指定的 txt。复杂合并表头、宏展开、外部子文件、PDF 和 Word 需另核原件。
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

candidate 表示有上下文线索，weak 仅数字吻合。ambiguous 保留并列，最多展示十条。crowded 表示候选超过 512 条。unresolved 表示没有可用候选。退出 0 仅表示报告已生成。核实前不修改证据状态。来源冲突、别名、复杂口径或改稿前后语义检查使用[精确配置与关系核查](claim-links.md)，复用已核实的定位，不重复建立台账。
