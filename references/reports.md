# 报告与摘要

沿用[报告模板](../assets/template/report/)，将结果写入工作区的 `report/`。完整分析对所有场景填写以下四份报告，清除模板中的 TODO。单项更新保留无关文件。

- `minutes.json` 供左侧摘要使用，保持简短。 `title`、`overview` 交代主题和主线。`sections[]` 按主题分章，每章用 `heading/t_start/t_end/points`。按镜头组织时对齐复核后的切点。
- `aesthetics[]` 每项写 `aspect`（构图、用色、节奏或声画关系）、`t`（原片秒数）、`observation`（可见或可听变化）和 `effect`（对视线、节奏或叙事的影响）。按 `[t_start,t_end)` 归章。左栏摘要单独展示效果，句子须可独立阅读。证据不足时用空数组。
- `quotes.json` 的 `items[]` 对照原话核实 `t/end/quote/speaker/why`，无合适原句用空数组。
- `mindmap.json` 从 `root` 递归填写 `label` 和 `children`，叶节点用空数组。

回看典型镜头前后和同期声音，区分底图与后期图形。没有证据时不推断生成工具、作者或素材出处。

最后由主 Agent 综合以上三份报告、字幕、音频与分镜，生成右侧[全文总结](summary.md) `summary.json`。左栏标题可作为全文标题的起点。右栏先写能独立阅读的全文摘要，再引导读者回看证据、理解做法和编排。
