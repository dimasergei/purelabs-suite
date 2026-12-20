from uuid import uuid4

from . import DATA


async def voiceover(text: str, voice="en-US-AriaNeural"):
    """Send text to Microsoft's online speech service and save the MP3 locally."""
    if not text.strip():
        raise ValueError("Enter voiceover text.")
    import edge_tts

    folder = DATA / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"{uuid4().hex}.mp3"
    try:
        await edge_tts.Communicate(text, voice, rate="+12%").save(str(output))
    except Exception:
        output.unlink(missing_ok=True)
        raise
    return output
