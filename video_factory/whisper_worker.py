"""Run native transcription outside the web server process."""

import json
import sys
from contextlib import redirect_stdout


def transcribe(samples, name, engine):
    """Prefer OpenAI Whisper by default. Use a cached CTranslate2 model on request."""
    if engine == "faster-whisper":
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            pass
        else:
            try:
                model = WhisperModel(
                    name, device="cpu", compute_type="int8", local_files_only=True
                )
                segments, _ = model.transcribe(samples, word_timestamps=True)
                return [
                    {
                        "start": s.start,
                        "end": s.end,
                        "text": s.text,
                        "words": [
                            {"word": w.word, "start": w.start, "end": w.end}
                            for w in s.words or []
                        ],
                    }
                    for s in segments
                ]
            except (OSError, RuntimeError, ValueError):
                pass
    try:
        import whisper
    except ImportError as exc:
        raise SystemExit("Install openai-whisper to transcribe audio.") from exc
    model = whisper.load_model(name, device="cpu")
    return model.transcribe(samples, fp16=False, word_timestamps=True, verbose=None)[
        "segments"
    ]


def main():
    from seo_engine.store import setting

    with redirect_stdout(sys.stderr):
        try:
            import numpy as np
        except ImportError as exc:
            raise SystemExit("Install NumPy to transcribe audio.") from exc
        samples = (
            np.frombuffer(sys.stdin.buffer.read(), dtype="<i2").astype("float32")
            / 32768
        )
        segments = transcribe(
            samples,
            setting("WHISPER_MODEL", "base"),
            setting("WHISPER_ENGINE", "openai-whisper"),
        )
    json.dump({"segments": segments}, sys.stdout, default=float)


if __name__ == "__main__":
    main()
