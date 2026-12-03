"""Stage 2: transcription with word-level timestamps via faster-whisper.
Output is a draft; Egyptian Arabic needs the Gemini correction pass before
captions ship (25-50% WER reality on masri)."""
import json
import subprocess
import sys
from pathlib import Path

from .config import FFMPEG, WORK_DIR


def extract_audio(video_path: Path, out_wav: Path) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
         "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000",
         str(out_wav)],
        check=True,
    )
    return out_wav


def transcribe(video_path: str, model_size: str = "large-v3",
               language: str | None = None) -> dict:
    """Returns {language, segments: [{start, end, text, words: [{w, s, e}]}]}"""
    from faster_whisper import WhisperModel

    video_path = Path(video_path)
    stem = video_path.stem
    work = WORK_DIR / stem
    wav = extract_audio(video_path, work / "audio16k.wav")

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(wav), language=language, word_timestamps=True,
        vad_filter=True, beam_size=5,
    )

    out = {"language": info.language, "language_prob": info.language_probability,
           "model": model_size, "segments": []}
    for seg in segments:
        words = [{"w": w.word.strip(), "s": round(w.start, 3),
                  "e": round(w.end, 3)}
                 for w in (seg.words or []) if w.word.strip()]
        out["segments"].append({
            "start": round(seg.start, 3), "end": round(seg.end, 3),
            "text": seg.text.strip(), "words": words,
        })

    dest = work / "transcript.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"transcript: {dest} ({len(out['segments'])} segments, "
          f"lang={info.language} p={info.language_probability:.2f})")
    return out


if __name__ == "__main__":
    transcribe(sys.argv[1],
               model_size=sys.argv[2] if len(sys.argv) > 2 else "large-v3")
