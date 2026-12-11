"""Load a transparent collection badge or paint a calligraphic badge locally."""
import math
import os
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


def load_transparent_png(path):
    with Image.open(path) as image:
        rgba = image.convert('RGBA')
        alpha = rgba.getchannel('A')
        bounds = alpha.getbbox()
        if image.format != 'PNG' or not bounds or alpha.getextrema()[0] == 255:
            raise ValueError(f'Badge artwork must be a PNG with visible ink and transparency: {path}')
    return rgba.crop(bounds)


def calligraphy_font(assets, *, dot=False):
    local_fonts = sorted(path for path in (assets / 'fonts').glob('*')
                         if path.suffix.lower() in ('.ttf', '.otf'))
    windows = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    candidates = [(path, 54) for path in local_fonts] + [
        (windows / 'STXINGKA.TTF', 58),
        (windows / 'STKAITI.TTF', 54),
        (windows / 'simkai.ttf', 54),
    ]
    for path, size in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), round(size * .67) if dot else size)
            except OSError:
                continue
    return ImageFont.load_default(size=36 if dot else 54)


def render_calligraphy(tagline, assets, max_width):
    font = calligraphy_font(assets)
    small = calligraphy_font(assets, dot=True) if '·' in tagline else font
    # Draw glyphs separately to preserve original spaces while adding a little tracking.
    advance = sum((small if char == '·' else font).getlength(char) + 3 for char in tagline)
    text = Image.new('RGBA', (math.ceil(advance) + 20, 100))
    draw = ImageDraw.Draw(text)
    x, baseline = 10.0, 74
    _, han_top, _, han_bottom = font.getbbox('人', anchor='ls')
    for char in tagline:
        is_dot = char == '·'
        glyph_font = small if is_dot else font
        offset = 0
        if is_dot:
            _, dot_top, _, dot_bottom = small.getbbox(char, anchor='ls')
            offset = round((han_top + han_bottom - dot_top - dot_bottom) / 2)
        draw.text((x, baseline + offset), char, font=glyph_font, anchor='ls',
                  fill='#D4AF6A' if is_dot else '#EEDBB8')
        x += glyph_font.getlength(char) + 3
    ink = text.getbbox()
    if not ink:
        raise ValueError('Badge tagline contains no visible glyphs')
    text = text.crop(ink)
    if text.width > max_width:
        text = ImageOps.contain(text, (max_width, text.height), Image.Resampling.LANCZOS)
    return text


def paint_brush(width, height):
    # Dense overlapping bristles are broken up by transparent dry-brush streaks.
    randomizer = random.Random(1701)
    w, h = width * 2, height * 2
    image = Image.new('RGBA', (w, h))
    draw = ImageDraw.Draw(image)
    rows = []
    for y in range(h):
        t = y / max(1, h - 1)
        body = math.sin(math.pi * t) ** .54
        span = w * (.36 + .61 * body) * randomizer.uniform(.72 + .24 * body, 1)
        middle = w * (.48 + (t - .5) * .14) + randomizer.uniform(-.022, .022) * w
        left, right = max(0, round(middle - span / 2)), min(w - 1, round(middle + span / 2))
        rows.append((left, right))
        draw.line((left, y, right, y), fill=(99, 18, 11, round(190 * body)))
        inset = round(w * randomizer.uniform(.014, .047))
        if right - left > 2 * inset:
            draw.line((left + inset, y, right - inset, y),
                      fill=(140, 29, 19, round(215 * body)))
    for _ in range(h):
        y = randomizer.randrange(h)
        left, right = rows[y]
        length = randomizer.randrange(4, max(5, w // 5))
        if randomizer.random() < .75:
            x = randomizer.choice((left, max(left, right - length)))
        else:
            x = randomizer.randint(left, right)
        draw.line((x, y, min(right, x + length), y),
                  fill=(99, 18, 11, randomizer.choice((0, 20, 48, 94))))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def render_badge(tagline, style, assets, collection=None):
    asset = style.get('asset')
    options = [assets.parent / asset] if asset else []
    if collection and Path(collection).name == collection:
        options.append(assets / 'badges' / f'{collection}.png')
    for option in options:
        if option.is_file():
            image = load_transparent_png(option)
            return ImageOps.contain(image, (style['max_width'], style['max_height']), Image.Resampling.LANCZOS)

    max_width = style['max_width']
    text = render_calligraphy(tagline, assets, max_width - 110)
    brush_width, brush_height = text.width + 100, max(1, round(text.height * .78))
    brush_path = assets / 'brush-stroke.png'
    if brush_path.is_file():
        brush = load_transparent_png(brush_path).resize((brush_width, brush_height), Image.Resampling.LANCZOS)
    else:
        brush = paint_brush(brush_width, brush_height)
    brush = brush.rotate(1.5, resample=Image.Resampling.BICUBIC, expand=True)
    canvas = Image.new('RGBA', (max(text.width, brush.width) + 16, max(text.height, brush.height) + 32))
    left = (canvas.width - text.width) // 2
    top = (canvas.height - text.height) // 2
    canvas.alpha_composite(brush, ((canvas.width - brush.width) // 2, (canvas.height - brush.height) // 2 + 6))
    mask = Image.new('L', canvas.size)
    mask.paste(text.getchannel('A'), (left + 2, top + 3))
    shadow = Image.new('RGBA', canvas.size, '#140805')
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(2)).point(lambda a: a * 170 // 255))
    canvas.alpha_composite(shadow)
    canvas.alpha_composite(text, (left, top))
    return canvas.crop(canvas.getbbox())
