"""Build the on-screen chapter bar from the final narration timeline."""
import math
from pathlib import Path

from core import digest, read


def load_chapters(project, path, audio, fps):
    document = read(path)
    if document.get("audio_sha256") != audio["sha256"]:
        raise ValueError("Chapter timeline does not match the final audio")
    if "script_sha256" in document and document["script_sha256"] != digest(project / "script.md"):
        raise ValueError("Chapter timeline does not match the script")
    end = math.ceil(audio["duration"] * fps)
    chapters = []
    for row in document["chapters"]:
        start = row["start"]
        title = row.get("display_title") or row["title"].rsplit("｜", 1)[-1]
        if not isinstance(start, (int, float)) or not math.isfinite(start) or not 0 <= start < audio["duration"]:
            raise ValueError("Invalid chapter start time")
        frame = round(start * fps)
        if frame >= end or (chapters and (start <= chapters[-1][0] or frame <= chapters[-1][1])):
            raise ValueError("Chapter starts must occupy distinct, ordered frames")
        if not title.strip():
            raise ValueError("Empty chapter label")
        chapters.append((start, frame, title.strip()))
    if not chapters or chapters[0][0] != 0:
        raise ValueError("Chapter timeline must begin at zero")
    return [(frame, title) for _, frame, title in chapters], end


def chapter_bar_height(height):
    return max(28, round(height * .075))


def add_chapter_bar(d, script, materials, width, height, fps, chapters, end, *,
                    y_offset=0, bar_height=None, short_titles=None):
    from PIL import Image, ImageDraw, ImageFont

    def micros(frame):
        return round(frame * 1_000_000 / fps)

    frames = [frame for frame, _ in chapters] + [end]
    edges = [round(width * frame / end) for frame in frames]
    default_height = bar_height is None
    bar_height = chapter_bar_height(height) if default_height else bar_height
    if y_offset < 0 or bar_height <= 0 or y_offset + bar_height > height:
        raise ValueError('Chapter bar is outside the canvas')
    bottom = y_offset + bar_height - 1
    font_path = Path("C:/Windows/Fonts/msyhbd.ttc")
    font = ImageFont.truetype(str(font_path), max(12, round(bar_height * .43)))
    layouts = None
    if not default_height and height > width:
        from vertical_chapters import draw_label, fit_label
        if short_titles is None:
            short_titles = {}
        if not isinstance(short_titles, dict):
            raise ValueError("book.json vertical_chapter_labels must map titles to short labels")
        layouts = [fit_label(title, right - left, font, short_titles.get(title))
                   for (_, title), left, right in zip(chapters, edges, edges[1:])]
    script.append_track(d.TrackSpec(d.TrackType.video, "Chapter bar"))
    script.append_track(d.TrackSpec(d.TrackType.video, "Chapter progress"))
    for active, start in enumerate(frames[:-1]):
        canvas = Image.new("RGBA", (width, height))
        draw = ImageDraw.Draw(canvas)
        for index, (_, title) in enumerate(chapters):
            left, right = edges[index:index + 2]
            if right <= left:
                continue
            selected = index == active
            draw.rectangle((left, y_offset, right - 1, bottom), fill=(26, 24, 21, 224))
            if selected:
                draw.rectangle((left, y_offset, right - 1, bottom), fill=(102, 73, 31, 245))
            if index:
                draw.line((left, y_offset, left, bottom), fill=(255, 255, 255, 105))
            label = title
            ink = (255, 226, 153) if selected else (244, 242, 237)
            if layouts is not None:
                draw_label(draw, layouts[index], left, right, y_offset, ink)
                continue
            while label and font.getlength(label) > right - left - 12:
                label = label[:-2] + "…" if len(label) > 2 else ""
            if label:
                draw.text(((left + right) / 2, y_offset + bar_height / 2), label, font=font, anchor="mm",
                          fill=ink)
        image_path = materials / f"chapter_bar_{active + 1:02}.png"
        canvas.save(image_path)
        duration = micros(frames[active + 1]) - micros(start)
        segment = d.VideoSegment(d.VideoMaterial(str(image_path)), d.Timerange(micros(start), duration), volume=0)
        script.add_segment(segment, "Chapter bar")

    cursor = Image.new("RGBA", (width, height))
    center = width // 2
    # Keep the original horizontal travel while reserving space above the dot for text.
    inset = max(2, round(height * .005))
    radius = 4 if layouts is not None else inset
    cursor_bottom = min(height - 1, bottom + default_height)
    ImageDraw.Draw(cursor).ellipse((center - radius, cursor_bottom - 2 * radius, center + radius, cursor_bottom),
                                  fill=(255, 211, 96))
    cursor_path = materials / "chapter_progress.png"
    cursor.save(cursor_path)
    duration = micros(end)
    segment = d.VideoSegment(d.VideoMaterial(str(cursor_path)), d.Timerange(0, duration), volume=0)
    travel = 1 - 2 * inset / width
    segment.add_keyframe(d.KeyframeProperty.position_x, 0, -travel)
    segment.add_keyframe(d.KeyframeProperty.position_x, micros(end - 1), travel)
    script.add_segment(segment, "Chapter progress")
