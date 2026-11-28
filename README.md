# DCFEval v8 · 带分阶段经营决策的 DCF 估值测评

15 道原创合成案例，分为固定到期移交、自动转入长期运营、带两年续约权三类，每类五道。每题从空白工作簿出发。Agent 只收到三份原始 CSV、合同规则和输出坐标，可自行安排计算区、工作表和公式。

[仅含题面与 CSV 的盲测包](downloads/DCFEval-v8-candidate.zip) · [15 道 Harbor 任务与标准答案](DCFEval/) · [Astra 盲测报告](results/v8/astra-high-blind/review.md) · [逐题分数](results/v8/astra-high-blind/scores.csv)

## 难度从哪里来

| 考点 | 实际建模工作 | 常见错解 |
|---|---|---|
| 估值日证据及披露更正 | 同时判断披露日期、生效日期、批准状态、同日版本及单位。信息截止日变化后重新选择证据。 | 误用草案、撤回或未来生效的条款。将后发更正用于早期估值。缺失时填零。 |
| 历史与税索引 | 对每条历史保留两批不同到期日的购入税损和本地税损。计算当期实际可抵扣金额。 | 用未来新生税损抵扣本期所得。先扣税损再合并处置所得。合并当前状态相同的历史。 |
| 可执行经营策略 | 第一期选择扩张，第二期选择交回许可证，部分题在第三期另有续约权。每个决策只能使用当时已观察的信息。 | 用事后状态选择提前交回。用均值路径上的单一决策替代条件最优策略。 |
| 清算和价值转接 | 计算处置税基、恢复义务、营运资本回收和稳定期再投资。保持经营价值与股权桥接的边界。 | 漏减剩余税基、重复回收营运资本、在偿还估值日债务前截断股权。 |
| 两条估值路径 | 先做后向决策估值，再以实际可执行策略前向汇总现金流并独立折现。 | 对账单元格直接引用主估值。用首期以外的期限或用平的贴现率替代曲线。 |

一期的时间长度有 0.5、0.625、0.75 年，输入已经按该期长度给出。现金流按各时点的即期折现因子折至估值日。期间之间按折现因子比率转换。提供的概率是与题设折现口径配套的定价输入。所有税法、合同条款和企业数据都是本测评的合成假设。

固定移交题估算经过恢复成本、现金税和营运资本释放调整后的到期结算。长期运营题用首个稳定年度的 NOPAT 减去按增长率与 ROIC 推导的持续再投资。续约题估算合同收费、两年期现金流及期末唯一一次营运资本回收，并与当期移交价值比较。 [Damodaran 的终值与持续再投资说明](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/valquestions/termvalueexreturns.htm)

## 外部测评参考

- FinanceBench 保留回答所需的证据。这里将思路落实为逐条报告版本 ID 与转换后的金额，并测试资料缺失和后来重述。 [FinanceBench 原论文](https://www.patronus.ai/financebench.pdf)
- FinQA 将中间推导做成可执行程序。这里用 Excel 情景重算核验税款、时点、策略和可执行估值之间的依赖。 [FinQA 原论文](https://aclanthology.org/2021.emnlp-main.300/)
- ATLAS-Finance 测试跨来源、会更新的业务信息。Vals EMB 的 Scratch 模式考查从空白搭建工作簿。这里借用测量方法，使用原创合成资料和确定性评分。 [ATLAS-Finance](https://joinhandshake.com/research/benchmarks/atlas-finance/) · [Vals Excel Modeling Benchmark](https://www.vals-ai.com/benchmarks/emb-v1-1)

## 评分

每题 12 个情景。基准占 64%，按证据 14%、税务 12%、决策 15%、估值 17% 和运营折现 6% 分组。其余情景覆盖三组披露时间变更、经营扰动、联合扰动、折现曲线、提前交回、边界概率、无效利率、有效证据缺失及独立对账审计。核心经济结果或策略错误时，最高 70%。

每次验证都重建副本并清除公式缓存。针对 v7 的两类误扣，决策标志接受 Excel 布尔值或相同的数值 0/1，指定控制格接受直接数值或等价的常量公式。估值金额、概率和证据记录号仍按明确的数值要求评分。格式和视觉风格不计分。

## 验收与模型实测

正式分数、Oracle 逐题校验值和反例记录见 [v8 验收证据](results/v8/validation.json)。

| 题库 | 评测对象 | 状态 |
|---|---|---|
| v8 | Harbor Oracle 标准答案 | 15/15 满分 |
| v8 | GPT-6.2 Astra，high，隔离盲测 | 平均 98.92/100，10/15 满分 |
| v7 | GPT-6.2 Sol，high，隔离盲测 | 平均 85.41/100，6/15 满分 |

定版 Oracle 覆盖 180 个情景、22,430 个数值和错误检查点。独立脚本在 135 个可估值情景中穷举 12,960 个候选策略，并核对 30 个按题意不可估值的情景。15 题的情景均覆盖扩张和不扩张、提前交回和继续运营。五道续约题全部经历续约和到期移交两种结果。

十种故意写错的工作簿均在 47.92 至 70.00 分之间。使用第三期实际状态指导第二期提前交回的样本失分 91 项，得 70 分。将对账直接引用主估值的样本通过普通情景，独立扰动只检出两项预期差异，得 70 分。将决策标志改成等价布尔值及将两格控制输入改成常量公式的正例仍为满分。

v7 的等价类型修复与文件名修复让诊断副本实现全题满分。v8 的反例检出结果能说明评分器识别财务错误。本次 Astra 的逐题分数、原始答卷与出错情景见 [v8 盲测报告](results/v8/astra-high-blind/review.md)。 [v7 盲测报告](results/v7/sol-high-blind/review.md)

## 自动造题与 Harbor 复现

仓库根目录运行以下命令。生成器从固定种子生成题面、数据、公式参考解和确定性评分预期。公式和数值标准答案分别实现。审计脚本读取导出的原始 CSV，穷举符合信息约束的可行策略并核对关键结果。

```bash
python -m dcfgen.v8_generate --output /tmp/DCFEval-v8-scale --batches 67
python -m qa.audit_v8_economics DCFEval
python -m qa.check_v8 DCFEval
harbor run -p DCFEval -a oracle -n 4 -k 1 -r 0
```

生成端需要 Python 3.12+ 和 `requirements.txt` 中的依赖。干净安装可用便携导出器。仓库内的定版参考工作簿用 Artifact Tool 导出，Harbor 使用容器内 LibreOffice 执行重算。Oracle 的 `solution/solve.sh` 复制参考工作簿。作答镜像只复制原始 CSV，验证阶段另开无网容器并加载隐藏评分文件。

两次各生成 1,005 题，全部 15,076 个文件逐字节一致。1,005 份输入各不相同。整批生成分别用时 52.54 秒和 56.11 秒。另选 15 个留出种子重新生成，独立审计和工作簿情景重算全部通过。

在 macOS 上可经已登录的 Codex CLI 运行独立盲测。正式评测会调用模型。适配器每题创建新的隔离会话，传送题面与原始 CSV，让模型自行设计工作簿。对比不同模型时应固定题库、输出合同和工具权限。

```bash
PYTHONPATH="$PWD" harbor run -p DCFEval \
  -a qa.blind_sol_agent:V8BlindAstraAgent -m openai/gpt-6.2-astra \
  -n 4 -k 1 -r 0 --job-name astra-v8-blind
```

本地提交版把当前 v8 题库放在根目录 `DCFEval/`。盲测包仅含题面和 CSV，供被测方使用。完整交付另含标准答案、评分器、生成代码和验收证据。

复核已完成的 Astra 作答时，运行以下命令汇总本地 Harbor 作业。

```bash
python -m qa.collect_blind_sol --model gpt-6.2-astra --tasks DCFEval \
  --oracle-record results/v8/validation.json --candidate-pack downloads/DCFEval-v8-candidate.zip \
  --output /tmp/verified-astra-results jobs/astra-v8-blind
```
