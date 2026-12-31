"""Render only the approved subtitle, for compositing onto a text-free area."""
from PIL import Image, ImageDraw, ImageFont


def subtitle_lines(text):
    """Keep a source prefix together and prefer a natural break near the middle."""
    prefix, mark, _ = text.partition('｜')
    minimum = len(prefix) + 1 if mark else 1
    cuts = [i for i in range(minimum, len(text))
            if text[i] not in '，。！？：；、）》」”｜,.?!' and text[i-1] not in '（《「“'
            and text[:i].strip() and text[i:].strip()]
    if not cuts:
        raise ValueError('cover.subtitle 无法分为两行，请确认副字与出处')
    # Avoid orphaning a short phrase. Prefer a pause or question boundary.
    def cost(i):
        pause = text[i-1] in '，。！？：；、' or text.startswith(('如何', '为何', '怎么', '为什么'), i)
        return abs(len(text) - 2*i) - (3 if pause else 0)
    cut = min(cuts, key=cost)
    return text[:cut], text[cut:]


def subtitle_layer(text, covers, ratio, font_file):
    width, height = (covers['formats'][ratio][k] for k in ('width', 'height'))
    style = covers['typography']
    margin = style['subtitle_bottom_margin_pct']
    if not 8 <= margin <= 10:
        raise ValueError('Subtitle bottom margin must be 8–10%')
    lines = subtitle_lines(text)
    # Fit both lines at the same type size, retaining the exact punctuation.
    stroke = 2
    for size in range(round(min(width, height) * .08), 23, -1):
        font = ImageFont.truetype(str(font_file), size)
        boxes = [font.getbbox(s, stroke_width=stroke) for s in lines]
        if max(r - l for l, _, r, _ in boxes) <= width * .90:
            break
    else:
        raise ValueError('cover.subtitle too long for a readable two-line layout')
    layer = Image.new('RGBA', (width, height))
    bottom = height - round(height * margin / 100)
    for line, (l, t, r, b) in reversed(list(zip(lines, boxes))):
        mask = Image.new('L', (r-l, b-t))
        ImageDraw.Draw(mask).text((-l, -t), line, font=font, fill=255, stroke_width=stroke)
        bounds = mask.getbbox()
        if not bounds:
            raise ValueError('Empty cover subtitle line')
        mask = mask.crop(bounds)
        bottom -= mask.height
        ink = Image.new('RGBA', mask.size, style['subtitle_color'])
        ink.putalpha(mask)
        layer.paste(ink, ((width-mask.width)//2, bottom))
        bottom -= round(size * .22)
    return layer
