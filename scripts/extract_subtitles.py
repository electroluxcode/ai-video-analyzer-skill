"""提取带说话人及词时间的字幕，输出 JSON 和同名 SRT。"""
import hashlib
import io
import re
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from media_cli import MODELS, media_paths, parser, subtitle_options, write_json
from media_cli import array, number, obj, require, span, title

BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
SEGMENTATION = "sherpa-onnx-pyannote-segmentation-3-0"


def cached_model(name, url, digest, member=None):
    path = MODELS / "speakers" / name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[speakers] 下载 {name}")
    with urllib.request.urlopen(BASE + url, timeout=45) as response:
        data = response.read()
    if member:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:bz2") as archive:
            data = archive.extractfile(member).read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"模型校验失败 {name}")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(path)
    return str(path)


def diarize(audio, count=None):
    import sherpa_onnx as so

    seg = cached_model(f"{SEGMENTATION}/model.onnx",
                       f"speaker-segmentation-models/{SEGMENTATION}.tar.bz2",
                       "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079",
                       f"{SEGMENTATION}/model.onnx")
    emb = cached_model("campplus.onnx",
                       "speaker-recongition-models/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx",
                       "e6af4d4c444f3dab01d991bb9b7d5af98eb979e329f6c8880a19d5553561ed25")
    config = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg)),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=emb),
        clustering=so.FastClusteringConfig(num_clusters=count or -1, threshold=0.5),
        min_duration_on=0.45, min_duration_off=0.25,
    )
    if not config.validate():
        raise ValueError("说话人模型配置无效")
    result = so.OfflineSpeakerDiarization(config).process(audio)
    labels = {}
    turns = []
    for turn in result.sort_by_start_time():
        label = labels.setdefault(turn.speaker, f"说话人 {len(labels) + 1}")
        turns.append((turn.start, turn.end, label))
    return turns


def speaker_at(start, end, turns):
    overlap = 0
    speaker = None
    for a, b, label in turns:
        length = min(end, b) - max(start, a)
        if length > overlap:
            speaker, overlap = label, length
    return speaker


def split_captions(segments, turns):
    result = []
    idx = 0
    for seg in segments:
        start, end = seg["start"], seg["end"]
        text = seg["text"]
        if not text.strip() or end <= start:
            continue
        while idx < len(turns) and turns[idx][1] <= start:
            idx += 1
        stop = idx
        while stop < len(turns) and turns[stop][0] < end:
            stop += 1
        active = turns[idx:stop]
        fallback = seg.get("speaker") or speaker_at(start, end, active)
        if turns and not fallback:
            fallback = "未知"

        words = [dict(w) for w in seg.get("words") or []]
        # Keep the segment intact if word offsets cannot be mapped unambiguously.
        splits = []
        pos = 0
        speaker = None
        for i, word in enumerate(words):
            a, b = word.get("start"), word.get("end")
            token = word["word"].strip()
            left = text.find(token, pos)
            if left < 0:
                splits = []
                break
            pos = left + len(token)
            label = word.get("speaker")
            if a is not None and b is not None and b > a:
                label = label or speaker_at(a, b, active)
            label = label or speaker or fallback
            if label:
                word["speaker"] = label
            if speaker and label != speaker and a is not None and start < a < end:
                splits.append((i, left, a, label))
            speaker = label

        first = words[0].get("speaker") if words else None
        boundaries = [(0, 0, start, first or fallback), *splits, (len(words), len(text), end, None)]
        for (i, left, a, label), (j, right, b, _) in zip(boundaries, boundaries[1:]):
            cue = dict(start=a, end=b, text=text[left:right].strip(), words=words[i:j])
            if label:
                cue["speaker"] = label
            result.append(cue)
    return result


def read_lrc(path, duration):
    """Use an explicitly supplied, time-synced lyric file without inventing word times."""
    with open(path, encoding="utf-8-sig") as f:
        content = f.read()
    offset = re.search(r"\[offset:([+-]?\d+)\]", content, re.I)
    shift = int(offset[1]) / 1000 if offset else 0
    stamp = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
    rows = []
    for line in content.splitlines():
        text = stamp.sub("", line).strip()
        for minute, sec in stamp.findall(line):
            t = max(0, round(int(minute) * 60 + float(sec) - shift, 3))
            if t < duration:
                rows.append((t, text))
    rows.sort(key=lambda row: row[0])
    rows.append((duration, ""))
    cues = [dict(start=a, end=b, text=text, words=[])
            for (a, text), (b, _) in zip(rows, rows[1:])
            if b > a and text and text not in {"[間奏]", "[间奏]", "[伴奏]", "[Instrumental]"}]
    if not cues:
        raise ValueError("LRC 没有可用的时间标签或歌词")
    return cues


def check_subtitles(data, duration, raw=False):
    if data.get("language") is not None:
        title(data["language"], "language")
    if "diarization" in data:
        require(data["diarization"] in ("disabled", "single", "unavailable", "sherpa-onnx"),
                "diarization 状态无效")
    source = obj(data.get("source", {}), "source")
    lrc = source.get("backend") == "lrc"
    if "source" in data or raw:
        title(source.get("backend"), "source.backend")
        require(source.get("mode") in ("speech", "mv"), "source.mode 必须为 speech 或 mv")
        if lrc:
            require(not raw, "subtitles_asr 不能使用 LRC")
            require(source["mode"] == "mv" and source.get("model") is None, "LRC 来源或模型标记错误")
        else:
            title(source.get("model"), "source.model")
    previous = 0
    for i, seg in enumerate(array(data.get("segments"), "segments")):
        key = f"segments[{i}]"
        a, b = span(seg, key, duration=duration)
        require(a >= previous, f"{key}.start 顺序错误")
        previous = a
        title(seg.get("text"), key + ".text")
        if "speaker" in seg or data.get("diarization") in ("single", "sherpa-onnx"):
            title(seg.get("speaker"), key + ".speaker")
        words = array(seg.get("words", []), key + ".words")
        require(not lrc or not words, f"{key} LRC 不能包含推测的词时间")
        last = a
        for j, word in enumerate(words):
            k = f"{key}.words[{j}]"
            title(obj(word, k).get("word"), k + ".word")
            if "start" in word or "end" in word:
                x = number(word.get("start"), k + ".start")
                y = number(word.get("end"), k + ".end")
                require(last <= x <= y <= b, f"{k} 词时间越界或倒序")
                last = x


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def speech_windows(turns, samples):
    """Split long exchanges in the gap between speakers, never during overlap."""
    start = 0
    minimum = 10 * 16000
    for (_, end, prev), (begin, _, curr) in zip(turns, turns[1:]):
        split = round((end + begin) / 2 * 16000)
        if prev != curr and begin >= end and split - start >= minimum and samples - split >= minimum:
            yield start, split
            start = split
    yield start, samples


def speaker_turns(audio, count):
    if count == 1:
        return [(0, len(audio) / 16000, "说话人 1")], "single"
    if count == 0 or not len(audio):
        return [], "disabled"
    try:
        turns = diarize(audio, count)
        if not turns:
            raise ValueError("未检测到人声")
        return turns, "sherpa-onnx"
    except Exception as e:
        print(f"[speakers] 无法区分说话人，保留分行字幕: {e}", file=sys.stderr)
        return [], "unavailable"


def whisper_model_path(name):
    """Resolve the shared CTranslate2 weights before choosing a transcription backend."""
    local = Path(name).expanduser()
    if local.is_dir():
        return str(local.resolve())

    root = MODELS / "asr"
    if name in ("large", "Systran/faster-whisper-large-v3"):
        name = "large-v3"
    if re.fullmatch(r"[\w.-]+", name):
        path = root / f"faster-whisper-{name}"
    elif re.fullmatch(r"[\w-][\w.-]*/[\w-][\w.-]*", name):
        path = root / "repos" / name
    else:
        raise ValueError(f"无效的 Whisper 模型名或目录不存在 {name}")

    required = ("model.bin", "config.json", "tokenizer.json")
    if name == "large-v3":
        required += ("preprocessor_config.json", "vocabulary.json")

    def complete():
        return all((path / f).is_file() and (path / f).stat().st_size for f in required)

    if not complete():
        from faster_whisper import download_model
        print(f"[faster-whisper] 下载 {name} 到 {path}")
        download_model(name, output_dir=str(path))
        if not complete():
            raise FileNotFoundError(f"Whisper 模型文件不完整，请检查 {path}")
    return str(path)


def transcribe(audio, turns, args):
    if args.lyrics:
        return read_lrc(args.lyrics, len(audio) / 16000), args.lang, "lrc"

    model_path = whisper_model_path(args.model)
    device = args.device
    if not device:
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except (ImportError, OSError):
            device = "cpu"
    if args.backend == "whisperx":
        try:
            import whisperx
            model = whisperx.load_model(model_path, device=device, compute_type="int8", language=args.lang)
            result = model.transcribe(audio, language=args.lang)
            del model
            language = result["language"]
            aligner, meta = whisperx.load_align_model(language_code=language, device=device)
            aligned = whisperx.align(result["segments"], aligner, meta, audio, device)
            return aligned["segments"], language, "whisperx"
        except Exception as e:
            print(f"[whisperx] 失败，回退到 faster-whisper 词时间戳: {e}")

    from faster_whisper import WhisperModel
    print(f"[faster-whisper] {model_path} ({device})")
    model = WhisperModel(model_path, device=device, compute_type="int8")
    segments = []
    language = None
    windows = list(speech_windows(turns if not args.lang and not args.mv else [], len(audio)))
    for start, end in windows:
        # Detect the language afresh on each long turn. Giving the model
        # a mixed 30s window can drop the end of a question mid-switch.
        it, info = model.transcribe(audio[start:end], language=args.lang, word_timestamps=True,
                                    vad_filter=not args.mv,
                                    multilingual=not args.mv and args.lang is None and len(windows) == 1,
                                    temperature=0 if args.mv else [0., .2, .4, .6, .8, 1.],
                                    condition_on_previous_text=False)
        offset = start / 16000
        for seg in it:
            language = language or info.language
            segments.append(dict(start=seg.start + offset, end=seg.end + offset, text=seg.text,
                                 words=[dict(word=w.word, start=w.start + offset, end=w.end + offset)
                                        for w in seg.words or []]))
    return segments, language, "faster"


def main():
    ap = parser(__doc__, "subtitles")
    subtitle_options(ap)
    ap.add_argument("--device")
    args = ap.parse_args()
    media, out = media_paths(args)
    args.mv = args.mv or bool(args.lyrics)
    if args.lyrics and args.speakers is None:
        args.speakers = 0

    from faster_whisper.audio import decode_audio
    audio = decode_audio(str(media))
    turns, status = speaker_turns(audio, args.speakers)
    segments, language, backend = transcribe(audio, turns, args)
    segments = split_captions(segments, turns)
    source = {"backend": backend, "model": None if args.lyrics else args.model,
              "mode": "mv" if args.mv else "speech"}
    write_json(out, dict(language=language, source=source, diarization=status, segments=segments))
    with out.with_suffix(".srt").open("w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, 1):
            prefix = f"[{seg['speaker']}] " if seg.get("speaker") else ""
            f.write(f"{i}\n{srt_time(seg['start'])} --> {srt_time(seg['end'])}\n"
                    f"{prefix}{seg['text'].strip()}\n\n")
    n_words = sum(len(s.get("words") or []) for s in segments)
    print(f"done: {out} (+.srt) | segments={len(segments)} words={n_words} speakers={status}")


if __name__ == "__main__":
    main()
