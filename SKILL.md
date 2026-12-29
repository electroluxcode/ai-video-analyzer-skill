---
name: video-analyzer-skill
description: 分析本地视频和音频，生成带时间码的字幕、分轨、逐镜说明和可浏览报告。适用于识别说话人、分析 MV、修复分镜或字幕不同步，以及创建或更新视频分析项目。
metadata:
  version: "0.2.0"
---

# video-analyzer-skill

用户只提供视频时，默认按以下流程完整分析，交付[统一的项目文件](README.md#项目与输出)。根据素材自行判断分析重点。用户指定用途时优先满足该目标，仍保留全套交付。仅当用户明确限定单项时，按对应指南更新相关文件。

## 1. 准备输入

在 Skill 根目录用 `python run.py <命令>` 运行。确认 uv、ffmpeg 和 ffprobe 可用。启动器管理 Python 3.11 环境，自动恢复目录链接。安装或更新后若需先浏览历史项目，执行 `python run.py`。

默认数据目录为 `~/.video-analyzer-skill/`。`models/` 和 `workspace/` 是指向该目录下同名文件夹的链接。链接不可用时使用实际路径。不要把分析结果直接写进安装目录。转写、分轨和说话人模型按需下载，本地视觉模型仅辅助生成分镜初稿。

新项目默认保存在 `workspace/<项目ID>/`，ID 默认取不含扩展名的文件名。用户指定最终文件夹时用 `--output-dir "D:\分析\样片"`，直接写入该目录。指定多个项目的父目录时用 `--out "D:\分析"`，按项目 ID 建子目录。相对路径按用户的工作目录解析为绝对路径后传入。更新已有项目先核对 `project.json` 中的原片和 `report/timeline.json` 的复核状态。同一素材的不同剪辑分别建项目。

## 2. 建项目并提取初稿

```powershell
python run.py init_workspace clip.mp4 --output-dir "D:\分析\样片" --title "样片分析"
```

按素材追加参数。已知双人访谈用 `--speakers 2`，混合语言留空 `--lang`。连续演唱用 `--mv`，已有同步歌词用 `--lyrics clip.lrc`。只建模板用 `--skip-extract`。未配置视觉模型时自动保留候选切点和帧图，继续执行后续步骤。

记录命令输出的 `[项目路径]`，后续提取、验收和预览都使用这个实际目录，替换示例中的 `D:\分析\样片`。确认原片副本、`audio.mp3`、`project.json` 和 `report/` 已生成。检查各脚本的错误和降级提示。以下文件均相对该项目的 `report/`。

## 3. 核对字幕和声音

- [字幕](references/subtitles.md)　对照原声检查 `subtitles.json` 和 SRT 的起止时间、换人、长段与漏句。保留模型句界，避免机械断句。导入的 LRC 与独立识别的 `subtitles_asr.json` 分开标明来源。
- **专名与事实**　核对人名、术语、数字及其归属。结合原声、画面标注和上下文交叉验证。证据不足时用可确认的称呼，记录时间和疑点。按[字幕指南](references/subtitles.md#专名与事实核对)同步校订字幕、分镜和报告。
- [音频](references/audio.md)　查看 `pitch.json` 和 `audio.md`，试听原片及 `stems/` 中可用的音轨。分别标出原片静音、人声停顿和字幕空档。回听音效候选再判断是否与剪辑同步。

## 4. 逐镜复核并重建预览

主 Agent 按[分镜指南](references/storyboard.md)逐镜查看原片与首、中、尾帧，回看转场两侧、短镜和长镜内部。有 `shot_drafts.json` 时逐项核实标题和画面描述，保留原始草稿。无草稿时从 `cuts.json` 和帧图起步，直接编写 `timeline.json`。

按原片显示时间戳划分连续的 `[t,end)` 区间。将核实后的标题、画面说明和 `analysis` 写入 `timeline.json`，结合对应字幕和声音核对。每个镜头均由主 Agent 复核。

仅在全片复核完成后将 `reviewed` 设为 `true`。若仍有疑点，保留 `false` 并记录镜号和时间。修改时间轴后重建 `cuts.json`、`frames/` 和 `cuts.md`。

```powershell
python run.py extract_cuts "D:\分析\样片\clip.mp4" -o "D:\分析\样片\report\cuts.json"
```

## 5. 整理纪要、金句和思维导图

按[报告指南](references/reports.md)填写左栏简短纪要 `minutes.json`、金句 `quotes.json` 和导图 `mindmap.json`。替换模板里的 TODO。纪要省略“摘要”标题，无适合引用的原话时金句用空的 `items`。

## 6. 最后生成全文总结

主 Agent 综合校订字幕、音频分析、已复核的分镜预览、纪要、金句和思维导图，按[全文总结指南](references/summary.md)写入 `summary.json`。标题概括全片主题，可参考左栏摘要的措辞。首段写成能独立阅读的全文摘要，交代视频讲什么、如何展开、最终呈现了什么。再写最值得看的片段、可复用的操作流程（SOP）、构思与布局，最后附逐段时间轴。没有可复用流程时省略 SOP。交付 Markdown 或在对话中展开总结时沿用这个顺序。

遮住下文，只读标题和首段。若读者只能复述某个局部发现，或把分析者提出的问题误当成作者的主题，就重写摘要。逐条核对推荐时间、回放范围和关键帧。若发现冲突，回看原片，修正相关文件并重建受影响的预览。

## 7. 验收和交付

```powershell
python run.py init_workspace --require-complete --verify-frames --preview "D:\分析\样片"
```

整套交付须通过上述命令。单项检查用 `--validate`，只验分镜用 `--require-storyboard --verify-frames`，后者允许标明待复核的初稿。校验失败时修正对应文件，重新生成受影响的输出后再验。

用命令输出的直达链接打开统一 Web UI，抽查全文总结的片段回放和定格、字幕定位、分轨切换和首尾镜跳转。已有项目或部分成果可用 `python run.py preview "D:\分析\样片"` 单独获取链接。预览不代替验收。

交付时给出可点击的项目预览链接，保留 `?project=...` 参数。单独一行显示「项目路径」和命令输出的完整绝对路径，做成可点击的目录链接。部分交付也要注明已保存的位置。不要在项目目录生成 `index.html` 或独立查看器。附实际模型或歌词来源及验收结果。涉及分镜时附 `cuts.md`、`timeline.json` 和已核对镜头数。明确列出未完成项和存疑时间段。
