# 分镜

## 分镜初稿与主 Agent 复核

主 Agent 负责每个镜头的切点、画面说明和声画分析。没有本地视觉模型时，新项目自动生成候选 `cuts.json` 和 `frames/`。直接对照原片编写 `timeline.json`，跳过模型草稿命令，继续[逐镜复核](#逐镜复核)。已有时间轴时优先核对原稿。

## 可选的本地视觉模型

使用 Python 3.11 和 ONNX Runtime GenAI。准备受信任的多模态模型包，保留 `genai_config.json` 所引用的视觉图、文本解码图、外部权重、处理器、分词器和聊天模板。单个 ONNX 或 GGUF 文件无法独立完成这条推理流程。

按优先级选目录，不启动推理服务。

1. 初始化用 `--vision-model`，单独运行 `extract_cuts.py` 时用 `--model`。字幕的 `--model` 独立生效。
2. 读取环境变量 `VIDEO_ANALYZE_VISION_MODEL`。
3. 自动选择 `models/vision/` 下唯一含 `genai_config.json` 的子目录。有多个时显式选择。

默认用模型自带的聊天模板处理图片与文字。若模板需要字符串形式的图片占位符，按模型说明设置 `VIDEO_ANALYZE_IMAGE_TOKEN`，其中 `{i}` 会替换为从 1 开始的序号。新模型先用一镜检查输出。仅检测切点用 `--detect-only`，后续仍需逐镜说明。

## 生成模型草稿

```powershell
python run.py extract_cuts --describe workspace/clip --shots 2
python run.py extract_cuts --describe workspace/clip
python run.py extract_cuts --apply-drafts workspace/clip
```

- 新工作区先由 PySceneDetect 检测切点，PyAV 按显示时间戳（PTS）抽帧。模型读中帧、尾帧，只写 `title/desc`。失败用中帧重试。分镜初稿标为 `reviewed: false`。
- `--describe` 更新 `report/shot_drafts.json`，不覆盖人工时间轴。换模型或从旧后端迁移时先生成全片草稿。`--shots` 从 1 编号，仅合并同一视频、同一模型且帧时间相符的结果。`--apply-drafts` 仅在没有 `timeline.json` 且草稿齐全时使用。

## 逐镜复核

按[时间轴样例](../tests/fixtures/timeline.json)编辑 `report/timeline.json`。`video` 与成片文件名一致。每镜含 `t/end/title/desc`，可选 `transition`。区间 `[t,end)` 按原片 PTS 连续覆盖到最后一帧的显示结束。转场从新画面出现的首帧归入下一镜。不要用播放器舍入的时间码反推帧序号。

主 Agent 对照首中尾帧、额外关键帧和原片，检查长镜内部、短镜和转场两侧。逐镜核对主体、动作、文字和运镜，纠正草稿中的遗漏和误判。核对重叠字幕、说话人、同期声音和分轨。旁白不能代替画面证据，光流估计也可能来自文字运动。整套交付时逐镜填写 `events[].analysis`。

| 字段 | 核对内容 |
| --- | --- |
| `role` | 该镜在上下文中的作用 |
| `source` | 实拍、插画、图形动效等可见依据和不确定处 |
| `subjects` | 主体、场景、道具和位置，跨镜名称一致 |
| `design` | 构图、用色、光线和景别如何引导视线 |
| `graphics` | 标题、字幕、贴纸与底图文字及出入方式 |
| `rhythm` | 相邻镜长、动作、运镜和切点的关系 |
| `sound` | 同期对白、配乐、音效、停顿及声画错开的位置 |

完成全片核对后才标记 `reviewed: true`。缺少原片、无法核听或仍有疑点时保留待复核状态，并列出镜号和时间。编辑时间轴后重新生成帧图及图文版，再验证原片。

```powershell
python run.py extract_cuts workspace/clip/clip.mp4 -o workspace/clip/report/cuts.json
python run.py init_workspace --require-storyboard --verify-frames workspace/clip
```

预览错位时先查成片版本和切点，再对照 `frames` 与 `frame_times`。点时间播放，点帧图暂停核对。若抽帧一致，检查播放器跳转、循环边界和工作区切换。
