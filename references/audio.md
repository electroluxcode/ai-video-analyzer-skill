# 分轨与音频分析

```powershell
python run.py extract_pitch workspace/clip/clip.mp4 --stems on -o workspace/clip/report/pitch.json
python run.py extract_pitch workspace/clip/clip.mp4 --stems reuse --reuse-pitch -o workspace/clip/report/pitch.json
```

工作区默认 `--stems auto`。项目内的 [分轨模块](../scripts/separation/stems.py) 用 ONNX Runtime 在 CPU 上运行。首次按需下载并校验权重，默认缓存在 `models/audio/`。离线部署可将以下两份文件放到 `VIDEO_ANALYZE_AUDIO_MODELS` 指定的目录。

- `UVR-MDX-NET-Inst_HQ_3.onnx` 估计伴奏，原始混音减去伴奏得到人声。
- `bandit-v2-multi.onnx` 单独估计音效，并在命中处削弱伴奏中的音效。音效模型不可用时仍可保留人声和配乐。

`auto` 分离失败时继续分析原片。`on` 要求人声和配乐都生成成功，`off` 跳过，`reuse` 读取 `report/stems/` 下的 `vocals.wav`、`music.wav` 和可选 `effects.wav`。只在原片和音高来源没变时加 `--reuse-pitch`。

传入 `--vocals vocals.wav` 会在自动模式下跳过分离。用与成片同版、未裁掉静音的人声轨分析停顿和基频，初始化时也用于字幕。原片始终是画面和静音检测的时间基准。

核对 `pitch.json` 和 `audio.md`。区分原片静音、人声停顿和字幕空档。配乐起音、音效峰值是候选，切换试听并对照动作、文字入场和转场，确认后写进逐镜 `analysis.sound`。有串音或无法确认时标注疑点。
