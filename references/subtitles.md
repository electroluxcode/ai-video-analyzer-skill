# 字幕

```powershell
python run.py extract_subtitles clip.mp4 -o workspace/clip/report/subtitles.json
python run.py extract_subtitles vocals.wav --mv --lang zh -o workspace/clip/report/subtitles_asr.json
```

- 默认 faster-whisper 配合 `large-v3`。保留模型句界，只在词时间戳能定位换人时拆段。大段漏识别先检查输入、语言和实际后端，再用合适的强模型重识别。禁止按字数、标点或时长强拆。
- 单语可加 `--lang zh` 等，多语问答留空。默认自动分人，已知人数用 `--speakers 2` 等，`0` 关闭。片内编号不代表真实身份。检查插话、交接和 `diarization`，分人失败时注明 `unavailable`。
- 连续演唱用 `--mv` 关闭对白 VAD。使用与成片同步的人声，保留片头、停顿和间奏。`--lyrics clip.lrc` 导入带时间码的歌词，跳过识别，默认不分人。检查首尾、重复段和偏移，禁止补写未听清的内容或推造词时间。
- `subtitles.json` 是主轨。比较时将独立语音识别结果存为 `subtitles_asr.json`，在查看器切换，核对 `source.backend`、`source.model` 和同名 SRT。导入歌词不能算作模型结果，条数接近也需逐句核对。

## 专名与事实核对

1. 对照原声、片内姓名条、演示界面和上下文，核对人名、队名、产品名、术语、数字和单位。区分说话人、被提及的人和画面主体。模型转写与据此生成的摘要只算同一条线索。
2. 比赛中先确认队伍、球衣号码和动作发生的回合，再用片内名单、姓名条或可核实的当场名单核对球员。留意解说滞后和慢动作回放。只有同音读法或号码时，在分析中写“白队 8 号”等可确认信息，附时间和存疑原因。
3. 确认误识别后同步修正主轨 JSON、SRT 及引用该内容的分镜和报告。保留原始识别对照轨、原话含义和有依据的时间戳。若发言者本人说错，忠实保留原话，在分析中说明差异。无法听清时标注存疑，避免猜写。
