"""Run native transcription outside the web server process."""
import json
import sys
from contextlib import redirect_stdout


def main():
    with redirect_stdout(sys.stderr):
        try:
            import numpy as np
            import whisper
        except ImportError as exc:
            raise SystemExit("Install openai-whisper to transcribe audio.") from exc

        samples = np.frombuffer(sys.stdin.buffer.read(), dtype="<i2").astype("float32") / 32768
        model = whisper.load_model("base", device="cpu")
        result = model.transcribe(samples, fp16=False, word_timestamps=True, verbose=None)
    json.dump({"segments": result["segments"]}, sys.stdout, default=float)


if __name__ == "__main__":
    main()
