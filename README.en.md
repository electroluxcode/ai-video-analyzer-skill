[中文](README.md) · **English**

# video-analyzer-skill

Help Codex, Claude Code, and other AI agents understand video content by analyzing visuals, speech, and sound effects to produce **structured analysis data** and **interactive visual reports**.

[Quick start](#quick-start) · [Report preview](#report-preview) · [Projects and outputs](#projects-and-outputs) · [Default and recommended models](#default-and-recommended-models)

## Quick start

**1. Install the skill**

Open Codex, Claude Code, or another AI agent in your project and paste this prompt into the chat.

```text
Install video-analyzer-skill for this project by cloning the full repository into your project-level skills directory.
https://github.com/electroluxcode/video-analyzer-skill
Check for Python 3.10+, uv, and FFmpeg (including ffprobe). Install any missing dependencies.
Run python run.py from the skill root to initialize the environment and verify that you can read SKILL.md.
Tell me where you installed the skill, whether verification passed, and whether I need to restart the session.
```

**2. Give your agent a video**

> Use video-analyzer-skill to analyze `D:\Videos\render-challenge.mp4`.

You can also ask a specific question or choose where to save the report.

> How did this team break down the zone defense? Analyze `D:\Videos\final.mp4` and save the results in `D:\Reports\final`.

**3. Open the report**

The agent returns a **local preview link** and the **absolute project path**. The summary groups lessons by concept, basketball highlights by possession, and music videos by changes in visuals and rhythm.

## Report preview

[Web viewer](https://electroluxcode.github.io/video-analyzer-skill/web-ui/index.html) · [Live demo](https://electroluxcode.github.io/video-analyzer-skill/web-ui/index.html?project=examples/demo) · [Sample project](examples/demo/)

### Storyboard

![Shots 15–17 from the Slowly music video, with time ranges, transitions, shot descriptions, and key frames.](docs/images/storyboard-preview.webp)

### Subtitles

![Time-coded commentary from the China vs. Nigeria game, with labels for each commentator and overlapping speech.](docs/images/subtitles-preview.webp)

## Projects and outputs

Projects default to `~/.video-analyzer-skill/workspace/<project-id>/`. Each contains a copy of the source video, `audio.mp3`, `project.json`, and a `report/` folder.

| Feature | What you can do | Main files in `report/` |
| --- | --- | --- |
| [Summary](references/summary.md) | Read the main takeaway, key moments, applicable steps and structure, then replay individual scenes | `summary.json` |
| [Storyboard](references/storyboard.md) | Loop a shot and compare its first, middle, and last frames to study composition and cuts | `cuts.md`, `cuts.json`, `timeline.json` |
| [Subtitles](references/subtitles.md) | Follow speakers, replay individual lines, and export SRT captions | `subtitles.json`, `subtitles.srt` |
| [Audio](references/audio.md) | Listen to vocals, music, and effects separately. Find pauses and sound cues. | `audio.md`, `pitch.json`, `stems/` when available |
| [Notes, quotes, and mind map](references/reports.md) | Browse chapters, replay quotes, and see how topics connect | `minutes.json`, `quotes.json`, `mindmap.json` |

To reopen a project, select its folder in the local [web viewer](web-ui/index.html) or run `python run.py preview "D:\Reports\final"` from the skill root. The mind map loads Mermaid over the internet.

<details>
<summary>Command line and storage</summary>

Run these commands from the skill root. The launcher uses uv to set up Python 3.11. Use `--output-dir` for the exact destination or `--out` to create a subfolder named after the project ID.

```powershell
python run.py init_workspace "D:\Videos\final.mp4" --output-dir "D:\Reports\final"
```

This creates the project and initial drafts. Once the agent finishes the [review and reports](SKILL.md), validate the project and open the preview.

```powershell
python run.py init_workspace --require-complete --verify-frames --preview "D:\Reports\final"
```

Run `python run.py` after an update to restore the directory links. Deleting files through `workspace/` or `models/` also deletes the underlying files in your home directory.

</details>

## Default and recommended models

| Task | Model | Configuration | Approx. size |
| --- | --- | --- | ---: |
| Transcription and subtitle segmentation | [faster-whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) | Default | 3.09 GB |
| Speaker diarization | pyannote Segmentation 3.0 + CAM++ | Default | 34 MB |
| Vocal and instrumental separation | UVR-MDX-NET Inst HQ 3 | Default | 67 MB |
| Sound effect separation | Bandit v2 Multi | Default | 149 MB |
| Draft shot descriptions | [Qwen3-VL-2B-Instruct ONNX (CPU INT4)](https://huggingface.co/onnx-community/Qwen3-VL-2B-Instruct-ONNX/tree/main/onnxruntime/cpu_and_mobile/cpu-int4-rtn-block-32) | Recommended (optional) | 1.44 GB |

Default models download on demand to `~/.video-analyzer-skill/models/` and take up about **3.34 GB** in total. The optional vision model helps draft shot descriptions. The agent checks each shot against the source, then combines the visuals, captions, and audio into the final summary.
