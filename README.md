# AI Video Analyzer Skill

在本地提取带说话人的字幕、分离音轨、生成逐镜预览。在[查看器](web-ui/index.html)中按时间码回看原片、核对分镜和阅读报告。

## 示例提示词

> 用 ai-video-analyzer-skill 分析 `D:\videos\game.mp4`。

只需提供视频路径。Skill 会根据内容组织分析。也可以补充个人目标。

> 用 ai-video-analyzer-skill 分析 `D:\videos\game.mp4`。我想学这支球队怎么破联防。

> 分析 `D:\videos\game.mp4`，结果保存到 `D:\分析\决赛`。

## 快速开始

准备 Python 3.10+、uv 和 FFmpeg（含 ffprobe）。在 Skill 根目录打开 PowerShell。启动器会通过 uv 准备 Python 3.11 环境。

```powershell
python run.py init_workspace "D:\videos\game.mp4"
```

命令提取字幕、音频、候选切点和帧图。主 Agent 按 [SKILL.md](SKILL.md) 对照原片逐镜核对画面描述，重建分镜预览，编写纪要、金句和导图，最后综合各项分析生成全文总结。完成后运行验收命令。

```powershell
python run.py init_workspace --require-complete --verify-frames --preview workspace/game
```

建项目和验收结束时，终端会显示项目的绝对路径。点击验收输出的链接即可在统一查看器中打开该项目。刷新页面可读取最新报告。

<details>
<summary>无需模型的分镜示例（3 秒，3 个镜头）</summary>

安装依赖后运行以下命令，点击输出的链接预览 3 个镜头和 9 张帧图。

```powershell
python run.py init_workspace tests/fixtures/sample.mp4 --project-id demo --skip-extract
if (-not (Test-Path workspace/demo/report/timeline.json)) {
    Copy-Item tests/fixtures/timeline.json workspace/demo/report/timeline.json
}
python run.py extract_cuts workspace/demo/sample.mp4 -o workspace/demo/report/cuts.json
python run.py init_workspace --require-storyboard --verify-frames --preview workspace/demo
```

</details>

## 数据目录

同一用户的不同安装共享 `~/.ai-video-analyzer/`。更新 Skill 后执行任意 `python run.py` 命令即可恢复目录链接，单独运行 `python run.py` 只准备环境。

| 位置 | 用途 |
| --- | --- |
| `workspace/` | 原片副本、分析项目和报告 |
| `models/` | 已下载的模型 |
| `.venv/` | 由 uv 管理的 Python 环境 |
| `config.json` | 本机预览端口 `preview_port`，默认 17862 |

前三个目录在 Skill 根目录有同名快捷入口。链接不可用时可直接使用用户目录中的完整路径。**从链接内删除文件也会删除原数据。** 旧版用户应在更新前将安装目录里的真实 `models/` 和 `workspace/` 移到上述位置，遇到同名项目先核对内容。

## 推荐模型

转写、说话人和分轨模型按需自动下载，合计约 **3.34 GB**。本地视觉模型可选，加入下表推荐版本后共约 **4.78 GB**。

| 用途 | 推荐模型 | 本地目录 | 约占空间 |
| --- | --- | --- | ---: |
| 字幕转写与分句 | [faster-whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3)（默认） | `models/asr/faster-whisper-large-v3/` | 3.09 GB |
| 说话人分段与聚类 | pyannote Segmentation 3.0 + CAM++ | `models/speakers/` | 34 MB |
| 人声与配乐分离 | UVR-MDX-NET Inst HQ 3 | `models/audio/` | 67 MB |
| 音效分离 | Bandit v2 Multi | `models/audio/` | 149 MB |
| 分镜初稿（可选） | [Qwen3-VL-2B-Instruct ONNX · CPU INT4](https://huggingface.co/onnx-community/Qwen3-VL-2B-Instruct-ONNX/tree/main/onnxruntime/cpu_and_mobile/cpu-int4-rtn-block-32) | `models/vision/<模型名>/` | 1.44 GB |

- **字幕**保留模型句界，仅在能用词时间戳定位换人时拆分。用 `--model` 指定其他模型名或本地 CTranslate2 目录。
- **分镜**由 PySceneDetect 检测切点。有本地视觉模型时，主 Agent 逐镜复核并修订初稿。未配置时，主 Agent 直接依据原片和帧图撰写说明。可选模型的配置见[分镜指南](references/storyboard.md)。

## 项目与输出

所有完整分析都交付字幕、音频分析、逐镜分镜和四份报告。视频类型影响内容的组织方式，文件结构保持一致。

项目包含原片副本、`audio.mp3`、`project.json` 和 `report/`。以 `game.mp4` 为例，建项目时选择以下任一方式。

| 输出参数 | 最终项目路径 |
| --- | --- |
| 省略 | `~/.ai-video-analyzer/workspace/game/` |
| `--output-dir "D:\分析\决赛"` | `D:\分析\决赛\` |
| `--out "D:\分析"` | `D:\分析\game\` |
| `--out "D:\分析" --project-id final` | `D:\分析\final\` |

后续命令直接传入终端显示的项目路径，例如 `python run.py preview "D:\分析\决赛"`。自定义目录的预览链接使用本机标识，路径映射保存在 `~/.ai-video-analyzer/preview-links/`。

| 指南 | `report/` 下的文件 |
| --- | --- |
| [字幕](references/subtitles.md) | `subtitles.json`、`subtitles.srt` |
| [音频](references/audio.md) | `pitch.json`、`audio.md` |
| [分镜](references/storyboard.md) | `timeline.json` 时间轴、`cuts.md` 图文分镜、`cuts.json` 和 `frames/` 预览数据 |
| [纪要、金句与思维导图](references/reports.md) | `minutes.json`、`quotes.json`、`mindmap.json` |
| [全文总结](references/summary.md) | `summary.json` 综合结论、回放区间和定格画面 |

另有按需生成的识别对照轨 `subtitles_asr.json`、分离音轨 `stems/` 和视觉模型初稿 `shot_drafts.json`。

## 预览已有项目

```powershell
python run.py preview workspace/game
```

传入项目目录或 `project.json` 路径，命令会启动或复用本机服务，输出 `http://127.0.0.1:17862/web-ui/index.html?project=game`。所有项目共用同一个查看器。服务只在本机运行，停止后重新执行命令即可恢复链接。用 `python run.py preview --stop` 停止服务。

也可以直接打开[查看器](web-ui/index.html)，选择项目目录或整个工作区。右上角的文件夹按钮可切换项目或重新载入同一目录。点击左上角标志可在已打开的项目间切换。在「全文总结」中，点击时间段可回放片段，点击缩略图可定格到对应画面。

模块设置保存在当前浏览器，思维导图通过 CDN 加载 Mermaid。
