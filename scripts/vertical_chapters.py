"""Fit display-only chapter labels into the 56 px portrait chapter bar."""
import re
import warnings


_PREFIX = re.compile(
    r"^(?:(?:开场|序言|序章|引言|尾声|结语|结尾|后记)\s*[：:]|"
    r"第[零〇一二三四五六七八九十百两0-9]+[章节回部篇][：:、.．\s]*)\s*"
)


def _wrap(text, font, width):
    """Keep both lines balanced, avoiding punctuation at the start of line two."""
    total = font.getlength(text)
    if total <= width:
        return (text,)
    if total > 2 * width:
        return None
    choices = []
    for i in range(1, len(text)):
        first, second = text[:i].rstrip(), text[i:].lstrip()
        if not first or not second or second[0] in "，。！？：、；）》」”" or first[-1] in "（《「“":
            continue
        a, b = font.getlength(first), font.getlength(second)
        if max(a, b) <= width:
            penalty = second[0] in "的地得" or first[-1] in "与和及"
            choices.append(((abs(a - b), penalty, i), (first, second)))
    return min(choices)[1] if choices else None


def fit_label(title, cell_width, font, short_title=None):
    """Return lines and font. Only shorten when the original needs a third line."""
    width = cell_width - 6
    if width <= 0:
        return (), font
    single = font.font_variant(size=23)
    if single.getlength(title) <= width:
        return (title,), single
    for size in (21, 19):
        face = font.font_variant(size=size)
        lines = _wrap(title, face, width)
        if lines:
            return lines, face

    if short_title is not None:
        if (not isinstance(short_title, str) or not short_title.strip()
                or short_title.splitlines() != [short_title]):
            raise ValueError(f"Invalid vertical chapter label for {title}")
        text = short_title.strip()
    else:
        text = _PREFIX.sub("", title) or title
    # Leave a few pixels inside a very narrow cell, even for a two-character heading.
    if width < face.size:
        face = font.font_variant(size=width)
    lines = _wrap(text, face, width)
    if lines:
        return lines, face
    warnings.warn(f"Chapter label too long: {title}. Set book.json vertical_chapter_labels for this title.")
    for length in range(min(len(text), 2 * width), 0, -1):
        lines = _wrap(text[:length] + "…", face, width)
        if lines:
            return lines, face
    return (), face


def draw_label(draw, layout, left, right, top, ink):
    lines, font = layout
    centers = (26,)
    if len(lines) == 2:
        # Compact labels in narrow cells leave extra room for the moving dot.
        centers = (13, 35) if font.size <= 19 else (15, 38)
    for line, center in zip(lines, centers):
        l, t, r, b = draw.textbbox((0, 0), line, font=font)
        position = (round((left + right - l - r) / 2), round(top + center - (t + b) / 2))
        draw.text(position, line, font=font, fill=ink)
