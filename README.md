**中文** · [English](README.en.md)

# video-analyzer-skill

让 Codex、Claude Code 等 AI 助手理解视频内容，结合画面、语音与音效生成**结构化分析数据**和**交互式可视化报告**。

[快速开始](#快速开始) · [报告预览](#报告预览) · [项目与输出](#项目与输出) · [默认与推荐模型](#默认与推荐模型)

## 快速开始

**1. 安装 Skill**

在目标项目中打开 Codex、Claude Code 等 AI 助手，复制下面这段话发给它。

```text
请为当前项目安装 video-analyzer-skill，完整克隆以下仓库到你的项目级 skills 目录下。
https://github.com/electroluxcode/video-analyzer-skill
检查并安装缺失的依赖，包括 Python 3.10+、uv 和 FFmpeg（含 ffprobe）。
在 Skill 根目录运行 python run.py 初始化环境，确认能读取 SKILL.md。
完成后告诉我安装路径、验证结果，以及是否需要重启会话。
```

**2. 把视频交给 AI 助手**

> 用 video-analyzer-skill 分析 `D:\视频\渲染大赛.mp4`。

也可以补充分析目标和保存位置。

> 这支球队怎么破联防？分析 `D:\视频\决赛.mp4`，结果保存到 `D:\分析\决赛`。

**3. 打开报告**

分析完成后，助手会返回**本机预览链接**和**项目绝对路径**。「全文总结」先概括主旨，再给出值得回看的片段、可复用的操作流程（适用时）和构思与布局。下方时间轴可以按知识点、比赛回合或 MV 段落回放。

## 报告预览

[在线查看器](https://electroluxcode.github.io/video-analyzer-skill/web-ui/index.html) · [体验示例](https://electroluxcode.github.io/video-analyzer-skill/web-ui/index.html?project=examples/demo) · [示例文件](examples/demo/)

### 分镜预览

![《Slowly》MV 的第 15 至 17 个镜头，逐镜展示起止时间、转场方式、画面描述和关键帧。](docs/images/storyboard-preview.webp)

### 字幕轨道

![中国男篮对尼日利亚的比赛解说字幕，逐句标注起止时间、解说员和两人同时说话的片段。](docs/images/subtitles-preview.webp)

## 项目与输出

默认保存在 `~/.video-analyzer-skill/workspace/<项目ID>/`。每个项目包含原片副本、`audio.mp3`、`project.json` 和 `report/`。


| 功能                                          | 可以做什么                                     | `report/` 中的主要文件                        |
| --------------------------------------------- | ---------------------------------------------- | --------------------------------------------- |
| [全文总结](references/summary.md)             | 从结论跳到对应片段，暂停查看关键画面           | `summary.json`                                |
| [分镜预览](references/storyboard.md)          | 循环播放单个镜头，对照首、中、尾帧看构图与转场 | `cuts.md`、`cuts.json`、`timeline.json`       |
| [字幕轨道](references/subtitles.md)           | 区分说话人，逐句回听，导出 SRT                 | `subtitles.json`、`subtitles.srt`             |
| [音频分析](references/audio.md)               | 分轨试听人声、配乐和音效，定位停顿和音效起点   | `audio.md`、`pitch.json`、`stems/`（如有）    |
| [摘要、金句与思维导图](references/reports.md) | 浏览章节，定位原话，梳理主题关系               | `minutes.json`、`quotes.json`、`mindmap.json` |

重新查看时，打开本地 [Web 查看器](web-ui/index.html) 选择项目文件夹，或在 Skill 根目录运行 `python run.py preview "D:\分析\决赛"`。思维导图需联网加载 Mermaid。

<details>
<summary>命令行用法与数据存储</summary>

在 Skill 根目录运行以下命令。启动器用 uv 准备 Python 3.11 环境。`--output-dir` 指定最终目录，`--out` 则在指定目录下按项目 ID 建文件夹。

```powershell
python run.py init_workspace "D:\视频\决赛.mp4" --output-dir "D:\分析\决赛"
```

初始化只生成素材和初稿。主 Agent 按 [SKILL.md](SKILL.md) 复核并完成报告后，运行验收命令。

```powershell
python run.py init_workspace --require-complete --verify-frames --preview "D:\分析\决赛"
```

更新后运行 `python run.py` 可恢复目录链接。`workspace/` 和 `models/` 指向用户目录，删除其中的文件也会删除原数据。

</details>

## 默认与推荐模型


| 用途           | 模型                                                                                                                                                                | 配置         | 大小（约） |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------ | ---------: |
| 字幕转写与分句 | [faster-whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3)                                                                                   | 默认         |    3.09 GB |
| 说话人区分     | pyannote Segmentation 3.0 + CAM++                                                                                                                                   | 默认         |      34 MB |
| 人声与配乐分离 | UVR-MDX-NET Inst HQ 3                                                                                                                                               | 默认         |      67 MB |
| 音效分离       | Bandit v2 Multi                                                                                                                                                     | 默认         |     149 MB |
| 分镜描述初稿   | [Qwen3-VL-2B-Instruct ONNX（CPU INT4）](https://huggingface.co/onnx-community/Qwen3-VL-2B-Instruct-ONNX/tree/main/onnxruntime/cpu_and_mobile/cpu-int4-rtn-block-32) | 推荐（可选） |    1.44 GB |

默认模型按需下载到 `~/.video-analyzer-skill/models/`，合计约 **3.34 GB**。视觉模型仅用于辅助起草分镜描述。主 Agent 会逐镜核对原片，最后综合画面、字幕和声音生成全文总结。
