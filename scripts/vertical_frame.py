"""Render the approved screen copy into an opaque frame with a transparent scene window."""
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

from vertical_badge import render_badge

ASSETS = Path(__file__).resolve().parents[1] / 'assets'


def render_line(text, style, max_width, bold):
    font_file = 'C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc'
    ink_height = style['ink_height']
    font = ImageFont.truetype(font_file, round(ink_height * 1.22))
    stroke = 0 if bold else 1
    left, top, right, bottom = font.getbbox(text, stroke_width=stroke)
    ink = Image.new('L', (right - left, bottom - top))
    ImageDraw.Draw(ink).text((-left, -top), text, fill=255, font=font, stroke_width=stroke)
    bounds = ink.getbbox()
    if bounds is None:
        raise ValueError('Approved screen copy contains no visible glyphs')
    ink = ink.crop(bounds)
    # Fit complete lines. Scaling keeps the approved characters and line breaks intact.
    width = min(max_width, round(ink.width * ink_height / ink.height))
    return ink.resize((max(1, width), ink_height), Image.Resampling.LANCZOS)


def warm_background(width, height, start, end, style):
    edge = ImageColor.getrgb(style['window'])
    outer = ImageColor.getrgb(style['outer'])
    near_black = ImageColor.getrgb(style['bottom'])
    fade_start = style['bottom_fade_start']
    rows = []
    for y in range(height):
        distance = max(0, start - y, y - (end - 1))
        weight = min(1, distance / style['fade_distance'])
        weight = weight * weight * (3 - 2 * weight)
        bottom_weight = max(0, (y - fade_start) / max(1, height - 1 - fade_start))
        rows.append(tuple(round((a + (b - a) * weight) * (1 - bottom_weight) + c * bottom_weight)
                          for a, b, c in zip(edge, outer, near_black)))
    strip = Image.new('RGB', (1, height))
    strip.putdata(rows)
    return strip.resize((width, height), Image.Resampling.NEAREST).convert('RGBA')


def add_vertical_frame(d, script, materials, preset, screen_copy, duration, *, collection=None):
    width, height = preset['width'], preset['height']
    start = preset['scene_top']
    end = start + preset['scene_height']
    frame = warm_background(width, height, start, end, preset['background'])
    shadow = Image.new('L', frame.size)
    lines = []
    for field in ('top_line1', 'top_line2'):
        style = preset['screen_copy'][field]
        ink = render_line(screen_copy[field], style, width - 2 * preset['text_margin'], field == 'top_line1')
        left = (width - ink.width) // 2
        top = style['center_y'] - ink.height // 2
        lines.append((ink, left, top, style['color']))
        shadow.paste(ink, (left, top + 4))

    shade = Image.new('RGBA', frame.size, (8, 5, 3, 0))
    shade.putalpha(shadow.filter(ImageFilter.GaussianBlur(5)).point(lambda a: a * 168 // 255))
    frame.alpha_composite(shade)
    for ink, left, top, color in lines:
        line = Image.new('RGBA', ink.size, ImageColor.getrgb(color))
        line.putalpha(ink)
        frame.alpha_composite(line, (left, top))

    badge_style = preset['badge']
    badge = render_badge(screen_copy['bottom_tagline'], badge_style, ASSETS, collection)
    frame.alpha_composite(badge, ((width - badge.width) // 2, badge_style['center_y'] - badge.height // 2))
    frame.paste((0, 0, 0, 0), (0, start, width, end))
    line = preset['divider']
    color = ImageColor.getrgb(line['color'])
    bar_top = start - preset['chapter_bar_height']
    frame.paste(color, (0, bar_top - line['height'], width, bar_top))
    frame.paste(color, (0, end, width, end + line['height']))

    path = materials / 'vertical-frame.png'
    frame.save(path)
    script.append_track(d.TrackSpec(d.TrackType.video, 'Vertical frame'))
    script.add_segment(d.VideoSegment(d.VideoMaterial(str(path)), d.Timerange(0, duration), volume=0), 'Vertical frame')
