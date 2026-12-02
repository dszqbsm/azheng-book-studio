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


def narration_sections(text):
    """Keep spoken headings and paragraph breaks, including in plain-text input."""
    sections = []
    lines = []
    for line in text.splitlines():
        markdown_heading = re.match(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)\s*$", line)
        if markdown_heading:
            line = markdown_heading.group(1)
        if markdown_heading or line.strip() == "开场" or SECTION_HEADING.match(line.strip()):
            section = "\n".join(lines).strip()
            if section:
                sections.append(section)
            lines = []
            if line.strip() == "开场":
                continue
        lines.append(line)
    section = "\n".join(lines).strip()
    if section:
        sections.append(section)
    if not sections:
        raise ValueError("No narration text to synthesize")
    return sections


async def stream_session(socket, sections, profile, session_id, output):
    init = {name: value for name, value in profile.items() if name != "voice_id"}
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
