import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from . import DATA


def local_voice(folder, text, mode, reference, reference_text, log):
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work = Path(temp).resolve()
        output = work / "voice.wav"
        if mode == "voice_clone":
            from .caption_and_compose import ffmpeg

            ffmpeg(
                "-i", reference, "-vn", "-ac", "1", "-ar", "24000", work / "sample.wav"
            )
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "video_factory.tts_captions"],
                    cwd=Path(__file__).resolve().parents[1],
                    input=json.dumps([str(work), text, reference_text]),
                    text=True,
                    capture_output=True,
                    timeout=1800,
                )
                if (
                    result.returncode == 0
                    and output.exists()
                    and output.stat().st_size > 44
                ):
                    return output.replace(folder / f"{uuid4().hex}.wav")
            except subprocess.TimeoutExpired:
                pass
            log("MLX clone unavailable · using macOS system voice")
        output = work / "voice.aiff"
        subprocess.run(
            ["/usr/bin/say", "-o", str(output)],
            input=text,
            text=True,
            check=True,
            timeout=600,
        )
        return output.replace(folder / f"{uuid4().hex}.aiff")


async def voiceover(
    text: str,
    voice="en-US-AriaNeural",
    *,
    mode="edge",
    reference=None,
    reference_text="",
    log=lambda msg: None,
):
    """Only Edge mode sends narration text to Microsoft."""
    if not text.strip():
        raise ValueError("Enter voiceover text.")

    folder = DATA / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    if mode in ("local", "voice_clone"):
        return await asyncio.to_thread(
            local_voice, folder, text, mode, reference, reference_text, log
        )
    import edge_tts

    output = folder / f"{uuid4().hex}.mp3"
    try:
        await edge_tts.Communicate(text, voice, rate="+12%").save(str(output))
    except Exception:
        output.unlink(missing_ok=True)
        raise
    return output


if __name__ == "__main__":
    # Run native inference out of process so a Metal failure cannot kill the dashboard.
    try:
        from mlx_audio.tts.generate import generate_audio
    except ImportError:
        sys.exit(2)
    folder, script, transcript = json.load(sys.stdin)
    generate_audio(
        model="mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16",
        text=script,
        ref_audio=str(Path(folder) / "sample.wav"),
        ref_text=transcript or None,
        output_path=folder,
        file_prefix="voice",
        audio_format="wav",
        join_audio=True,
    )
