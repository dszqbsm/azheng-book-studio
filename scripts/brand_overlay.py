from PIL import Image

from chapter_bar import chapter_bar_height


def add_brand_overlay(d, script, asset, materials, width, height, duration, has_chapters,
                      *, x=None, y=None, seal_height=None):
    with Image.open(asset) as source:
        seal = source.convert("RGBA")
    bounds = seal.getchannel("A").point(lambda value: 255 if value >= 8 else 0).getbbox()
    if bounds is None:
        raise ValueError("Brand seal has no visible pixels")
    seal = seal.crop(bounds)
    seal_height = max(1, round(height * 96 / 1080)) if seal_height is None else seal_height
    seal_width = min(max(1, round(seal.width * seal_height / seal.height)), max(1, width // 4))
    seal = seal.resize((seal_width, seal_height), Image.Resampling.LANCZOS)
    margin = max(1, round(height * 24 / 1080))
    left = min(margin, width - seal_width) if x is None else x
    top = margin + (chapter_bar_height(height) if has_chapters else 0) if y is None else y
    if not 0 <= left <= width - seal_width or not 0 <= top <= height - seal_height:
        raise ValueError("Brand seal is outside the canvas")
    overlay = Image.new("RGBA", (width, height))
    overlay.alpha_composite(seal, (left, top))
    path = materials / "azheng-seal-overlay.png"
    overlay.save(path)
    script.append_track(d.TrackSpec(d.TrackType.video, "Brand seal"))
    script.add_segment(d.VideoSegment(d.VideoMaterial(str(path)), d.Timerange(0, duration), volume=0), "Brand seal")
