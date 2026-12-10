"""Synthesize consecutive narration sections in one Seed TTS 3.0 session."""

import asyncio
import base64
import json
import re
from urllib.parse import quote
import uuid


URL = "wss://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming-input"
CLOSED = "TTS_STREAM_FINAL_REASON_CLOSED"
SECTION_HEADING = re.compile(r"^(?:第[零〇一二三四五六七八九十百两0-9]+章|结语)(?=$|[\s｜|：:、.．])")
LOCAL_PROFILE_KEYS = {"voice_id", "speak_chapter_headings"}
RUNTIME_ANNOUNCEMENT = re.compile(
    r"^\s*[「“\"']?\s*(?:[0-9０-９]+|[零〇一二三四五六七八九十百两]+|[NnＸXx]+)"
    r"\s*分钟\s*(?:听完|听懂|读完|讲完|听[《〈]|读[《〈])"
)


def narration_sections(text, speak_chapter_headings=False):
    """Split narration into consecutive sections; omit chapter headings by default."""
    sections = []
    lines = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        markdown_heading = re.match(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)\s*$", raw_line)
        heading_text = markdown_heading.group(1).strip() if markdown_heading else stripped
        is_heading = bool(markdown_heading) or stripped == "开场" or bool(SECTION_HEADING.match(stripped))
        if is_heading:
            section = "\n".join(lines).strip()
            if section:
                sections.append(section)
            lines = []
            if heading_text == "开场" or not speak_chapter_headings:
                continue
            lines.append(heading_text)
            continue
        lines.append(raw_line)
    section = "\n".join(lines).strip()
    if section:
        sections.append(section)
    if not sections:
        raise ValueError("No narration text to synthesize")
    return sections


def validate_narration_opening(sections):
    if not sections:
        raise ValueError("The approved narration has no spoken text")
    if RUNTIME_ANNOUNCEMENT.match(sections[0]):
        raise ValueError("The narration starts with a minutes announcement; approve a version that opens with the story")


async def stream_session(socket, sections, profile, session_id, output):
    init = {name: value for name, value in profile.items() if name not in LOCAL_PROFILE_KEYS}
    await socket.send(json.dumps(dict(init, event="init", session_id=session_id), ensure_ascii=False))

    async def receive():
        event = json.loads(await asyncio.wait_for(socket.recv(), timeout=90))
        if event.get("event") == "error":
            error = event.get("error", {})
            code = re.sub(r"[^a-zA-Z0-9_-]", "", str(error.get("code", "")))[:80]
            raise ValueError(f"Seed TTS 3.0 service error: {code or 'unknown'}")
        return event

    ready = await receive()
    if ready.get("event") != "ready":
        raise ValueError("Seed TTS 3.0 did not acknowledge session initialization")
    for index, section in enumerate(sections):
        content = section + ("\n\n" if index < len(sections) - 1 else "")
        await socket.send(json.dumps({"event": "text", "content": content}, ensure_ascii=False))
    await socket.send('{"event":"close"}')

    while True:
        event = await receive()
        if event.get("event") == "audio":
            output.write(base64.b64decode(event["audio"], validate=True))
        elif event.get("event") == "final":
            if event.get("reason") != CLOSED or not output.tell():
                raise ValueError("Seed TTS 3.0 did not finish with a nonempty continuous audio stream")
            return


async def synthesize(sections, profile, key, partial):
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidStatus

    session_id = str(uuid.uuid4())
    url = URL.format(voice_id=quote(profile["voice_id"], safe=""))
    headers = {"X-Api-Key": key, "X-Request-Id": session_id}
    try:
        async with connect(url, additional_headers=headers, open_timeout=30, close_timeout=5,
                           max_size=10 * 1024 * 1024, compression=None) as socket:
            with partial.open("xb") as output:
                await stream_session(socket, sections, profile, session_id, output)
    except InvalidStatus as exc:
        raise ValueError(f"Seed TTS 3.0 WebSocket rejected: HTTP {exc.response.status_code}") from None
    return session_id
