"""Validate platform titles, creative_pack.json handoff contracts, and publication packages."""
import argparse
import hashlib
import json
import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from core import validate_target_minutes

CONFIG_PATH = Path(__file__).resolve().parents[1] / 'configs/publishing.json'
CHAPTER_TIMELINE = 'subtitles/chapter_timeline.json'
_allow_sleep_tag = ContextVar('allow_sleep_tag', default=False)


@contextmanager
def sleep_tag_experiment(enabled):
    """One CLI invocation, including its nested rechecks. Never persist permission."""
    token = _allow_sleep_tag.set(enabled)
    try:
        yield
    finally:
        _allow_sleep_tag.reset(token)


def load_config():
    return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))


def _nonempty_single_line(value):
    return isinstance(value, str) and bool(value.strip()) and value.splitlines() == [value]


def normalize_anchor_text(text):
    return ''.join(character for character in text if character.isalnum())


def opening_anchor_end(text, anchor, source):
    """Return the exclusive end in normalized text, counting overlapping hits."""
    needle = normalize_anchor_text(anchor)
    start = text.find(needle)
    if start < 0:
        raise ValueError(f'opening_video.end_anchor not found in {source}')
    if text.find(needle, start + 1) >= 0:
        raise ValueError(f'opening_video.end_anchor is repeated in {source}')
    return start + len(needle)


def validate_opening_video(value, script_norm=None):
    if not isinstance(value, dict) or value.get('mode', 'dynamic') not in ('dynamic', 'static'):
        raise ValueError('opening_video.mode must be dynamic or static')
    value = {'mode': 'dynamic', **value}
    dynamic = value['mode'] == 'dynamic'
    for key in ('end_anchor', 'scene_intent'):
        if dynamic or key in value:
            field = value.get(key)
            if not _nonempty_single_line(field) or field.splitlines() != [field]:
                raise ValueError(f'opening_video.{key} must be a nonempty single line')
    if 'end_anchor' in value and len(normalize_anchor_text(value['end_anchor'])) < 4:
        raise ValueError('opening_video.end_anchor must contain at least 4 normalized characters')
    if dynamic and script_norm is not None:
        if opening_anchor_end(script_norm, value['end_anchor'], 'script.md') > 180:
            raise ValueError('opening_video.end_anchor 末字须在正文前 180 个归一化字符内，建议落在第 120–155 个汉字')
    return value


def validate_titles(titles):
    config = load_config()
    if not isinstance(titles, dict):
        raise ValueError('Titles must be a JSON object')
    result = []
    for key, platform in config['platforms'].items():
        title = titles.get(key)
        if not _nonempty_single_line(title):
            raise ValueError(f"{platform['name']}: missing or invalid single-line title")
        if key == 'douyin' and '#' in title:
            raise ValueError('titles.douyin must not include tags. Supply the five tags separately.')
        count = len(title)
        limit = platform['max_characters']
        if limit is not None and count > limit:
            raise ValueError(f"{platform['name']}: {count} characters exceeds {limit}")
        result.append(dict(platform=platform['name'], title=title, characters=count, limit=limit))
    return result


def validate_chapters(document):
    config = load_config()
    limit = config['chapters']['max_name_characters']
    chapters = document.get('chapters')
    if not isinstance(chapters, list) or not chapters:
        raise ValueError('Missing chapter list')
    result = []
    for chapter in chapters:
        if not isinstance(chapter, dict):
            raise ValueError('Chapter entry must be a JSON object')
        title = chapter.get('title')
        if not _nonempty_single_line(title):
            raise ValueError('Missing or invalid chapter name')
        if len(title) > limit:
            raise ValueError(f'Chapter name: {len(title)} characters exceeds {limit}: {title}')
        result.append(dict(title=title, characters=len(title), limit=limit))
    return result


def publication_tags(tags):
    """Map the legacy lead tag on output without modifying the approved source."""
    return ['#读书' if t == '#读书分享' else t for t in tags]


def douyin_copy(data):
    """Use the release tags returned by validate_package in every format."""
    return ' '.join([data['titles']['douyin'], *data['tags']])


def validate_description_and_tags(description, tags, book_title, config):
    if not isinstance(description, str) or not description.strip() or len(description.splitlines()) != 1:
        raise ValueError('Description must be one nonempty line')
    # Allow a final question or similarly punctuated quote.
    body = description.strip().rstrip('”’」』"').rstrip('。！？!?')
    if not body or '#' in description or re.search(r'[。！？!?]', body):
        raise ValueError('Description must contain one sentence, with tags supplied separately')
    title = book_title.strip().removeprefix('《').removesuffix('》').strip()
    if not title or '#' in title or len(title.splitlines()) != 1:
        raise ValueError('Invalid project book title')

    rules = config.get('tag_rules')
    if not rules:
        if tags != [*config['tag_prefix'], '#' + title]:
            raise ValueError('Expected the four fixed tags followed by the project book title tag')
        return

    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ValueError('Tags must be a list of strings')
    exact_count = rules.get('exact_count', 5)
    if len(tags) != exact_count:
        raise ValueError(f'Expected exactly {exact_count} tags, got {len(tags)}')
    tags = publication_tags(tags)
    if len(set(tags)) != len(tags):
        raise ValueError('Duplicate tags are not allowed')
    for tag in tags:
        if not tag.startswith('#') or len(tag) < 2 or '#' in tag[1:] or any(c.isspace() for c in tag):
            raise ValueError(f'Invalid tag format: {tag}')
    forbidden = set(rules.get('forbidden_tags', []))
    hit_forbidden = [t for t in tags if t in forbidden]
    if hit_forbidden and not (_allow_sleep_tag.get() and len(hit_forbidden) == 1):
        raise ValueError('Forbidden tags present: ' + ', '.join(hit_forbidden))
    required = rules.get('required_tags', [])
    missing_required = [t for t in required if t not in tags]
    if missing_required:
        raise ValueError('Missing required tags: ' + ', '.join(missing_required))
    if required and tags[0] != required[0]:
        raise ValueError(f'First tag must be {required[0]}')
    if rules.get('require_book_title_tag', True):
        # Support either full title (#史记·淮阴侯列传) or split segment (#史记 / #淮阴侯列传)
        segments = [seg.strip() for seg in re.split(r'[·・\s/—\-]+', title) if seg.strip()]
        valid_book_tags = {'#' + title} | {'#' + seg for seg in segments}
        if not any(t in valid_book_tags for t in tags):
            raise ValueError(f'Missing book title tag (expected #{title} or segment tag)')


def validate_pinned_comment(pinned_comment, required=False):
    if pinned_comment is None:
        if required:
            raise ValueError('Missing pinned_comment for cross-episode guidance')
        return None
    if not isinstance(pinned_comment, str) or not pinned_comment.strip():
        raise ValueError('pinned_comment must be a nonempty string')
    lines = pinned_comment.splitlines()
    if len(lines) > 2:
        raise ValueError('pinned_comment should be at most 2 concise lines')
    if len(re.findall(r'《[^《》\n]+》', pinned_comment)) != 1:
        raise ValueError('pinned_comment must name one related older work in 《》')
    return pinned_comment


def chapter_timestamp(start, duration):
    seconds = math.floor(start)
    if duration >= 3600:
        return f'{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}'
    return f'{seconds // 60:02}:{seconds % 60:02}'


def read_creative_pack(project, pack_path=None, *, require_screen_copy=False):
    pack_path = project / 'creative_pack.json' if pack_path is None else pack_path
    script_path = project / 'script.md'
    if not pack_path.is_file():
        if require_screen_copy:
            raise ValueError('Vertical drafts require screen_copy in creative_pack.json')
        raise ValueError('Missing creative_pack.json; run studio.py check-creative')
    if not script_path.is_file():
        raise ValueError('Missing script.md; register the approved script first')
    return _read_creative_pack(pack_path, script_path, require_screen_copy=require_screen_copy)


def validate_creative_pack(pack_path, script_path=None):
    """Validate Gemini's read-only creative_pack.json handoff contract before paid voice synthesis."""
    _, result, _ = _read_creative_pack(pack_path, script_path)
    return result


def validate_screen_copy(screen_copy):
    if not isinstance(screen_copy, dict):
        raise ValueError('creative_pack.screen_copy must be a JSON object')
    for field, limit in (('top_line1', 15), ('top_line2', 15), ('bottom_tagline', 14)):
        value = screen_copy.get(field)
        if not _nonempty_single_line(value) or value.splitlines() != [value] or value != value.strip():
            raise ValueError(f'creative_pack.screen_copy.{field} must be a nonempty single line without edge spaces')
        if len(value) > limit:
            raise ValueError(f'creative_pack.screen_copy.{field} exceeds {limit} characters')


def _read_creative_pack(pack_path, script_path, *, require_screen_copy=False):
    pack_path = Path(pack_path).resolve()
    source = pack_path.read_bytes()
    data = json.loads(source.decode('utf-8-sig'))
    result, sections = _validate_creative_pack(data, script_path, require_screen_copy=require_screen_copy)
    result['creative_pack_sha256'] = hashlib.sha256(source).hexdigest()
    return data, result, sections


def _validate_creative_pack(data, script_path, *, require_screen_copy=False):
    from doubao_seed3 import narration_sections, validate_narration_opening

    config = load_config()
    if not isinstance(data, dict):
        raise ValueError('creative_pack.json must be a JSON object')
    if type(data.get('schema')) is not int or data['schema'] != 1:
        raise ValueError('creative_pack.schema must be the integer 1')

    if require_screen_copy and 'screen_copy' not in data:
        raise ValueError('Vertical drafts require creative_pack.screen_copy')
    if 'screen_copy' in data:
        validate_screen_copy(data['screen_copy'])

    book = data.get('book')
    if (not isinstance(book, dict) or not _nonempty_single_line(book.get('title'))
            or any(mark in book['title'] for mark in '《》')):
        raise ValueError('creative_pack.book.title is required')
    collection_name = book.get('collection')
    if collection_name not in config['collections']:
        raise ValueError('creative_pack.book.collection must be one of: ' + ', '.join(config['collections']))
    notice = validate_target_minutes(book['target_minutes']) if 'target_minutes' in book else None
    if book.get('collection_action', 'suggest_create') not in ('existing', 'create', 'suggest_create'):
        raise ValueError('creative_pack.book.collection_action is invalid')
    for field in ('author', 'collection_reason', 'collection_description'):
        if field in book and not _nonempty_single_line(book[field]):
            raise ValueError(f'creative_pack.book.{field} must be a nonempty single line')

    titles = validate_titles(data.get('titles'))
    validate_description_and_tags(data.get('description'), data.get('tags'), book['title'], config)

    cover = data.get('cover')
    if not isinstance(cover, dict):
        raise ValueError('creative_pack.cover is required')
    for field in ('display_title', 'subtitle', 'scene_intent'):
        if not _nonempty_single_line(cover.get(field)):
            raise ValueError(f'creative_pack.cover.{field} is required')
    if any(mark in cover['display_title'] for mark in '《》'):
        raise ValueError('creative_pack.cover.display_title should omit book-name brackets')
    source_title = re.split(r'[·・]', book['title'], maxsplit=1)[0]
    cover_notes = []
    if source_title != book['title'] and not cover['subtitle'].startswith(source_title + '｜'):
        cover_notes.append(f'选篇可用四字典故或主角名作大字，副字建议以「{source_title}｜」开头。')

    notes = data.get('narration_notes', {})
    if not isinstance(notes, dict) or type(notes.get('speak_chapter_headings', False)) is not bool:
        raise ValueError('narration_notes.speak_chapter_headings must be a boolean')
    hints = notes.get('pronunciation_hints', [])
    if not isinstance(hints, list) or not all(_nonempty_single_line(hint) for hint in hints):
        raise ValueError('narration_notes.pronunciation_hints must be a list of nonempty strings')
    speak_headings = notes.get('speak_chapter_headings', False)

    chapters = data.get('chapters')
    if not isinstance(chapters, list) or len(chapters) < 2:
        raise ValueError('creative_pack.chapters must list at least opening and one chapter')
    limit = config['chapters']['max_name_characters']
    chapter_summary = []
    script_norm = None
    script_sha256 = None
    sections = None
    if script_path is not None:
        script_file = Path(script_path).resolve()
        if not script_file.is_file():
            raise ValueError(f'Missing script file: {script_file}')
        script_raw = script_file.read_bytes()
        script_text = script_raw.decode('utf-8-sig')
        script_sha256 = hashlib.sha256(script_raw).hexdigest()
        if not script_text.strip():
            raise ValueError('script.md is empty')
        sections = narration_sections(script_text, speak_chapter_headings=speak_headings)
        body = narration_sections(script_text)
        validate_narration_opening(body)
        script_norm = normalize_anchor_text('\n'.join(body))

    opening = validate_opening_video(data['opening_video'], script_norm) if 'opening_video' in data else None
    last_pos = -1
    for idx, ch in enumerate(chapters):
        if not isinstance(ch, dict):
            raise ValueError(f'Chapter entry #{idx + 1} must be an object')
        dtitle = ch.get('display_title')
        anchor = ch.get('anchor_sentence')
        if not _nonempty_single_line(dtitle):
            raise ValueError(f'Chapter #{idx + 1}: missing or invalid display_title')
        if dtitle != dtitle.strip():
            raise ValueError(f'Chapter #{idx + 1}: remove spaces around display_title')
        if len(dtitle) > limit:
            raise ValueError(f'Chapter #{idx + 1} display_title exceeds {limit} characters: {dtitle}')
        if not _nonempty_single_line(anchor) or len(normalize_anchor_text(anchor)) < 4:
            raise ValueError(f'Chapter #{idx + 1} ({dtitle}): anchor_sentence must be at least 4 characters')
        matched = None
        if script_norm is not None:
            anchor_norm = normalize_anchor_text(anchor)
            pos = script_norm.find(anchor_norm)
            if pos < 0:
                raise ValueError(f'Chapter #{idx + 1} ({dtitle}): anchor_sentence not found in script.md: {anchor}')
            if script_norm.find(anchor_norm, pos + 1) >= 0:
                raise ValueError(f'Chapter #{idx + 1} ({dtitle}): anchor_sentence is repeated in script.md')
            if pos < last_pos:
                raise ValueError(f'Chapter #{idx + 1} ({dtitle}): anchor_sentence appears out of order in script.md')
            if idx == 0 and pos != 0:
                raise ValueError('Opening anchor_sentence must start the narration body')
            last_pos = pos + len(anchor_norm)
            matched = True
        chapter_summary.append({
            'display_title': dtitle,
            'characters': len(dtitle),
            'anchor_sentence': anchor,
            'anchor_verified': matched,
        })

    pinned = validate_pinned_comment(data.get('pinned_comment'), required=True)

    return {
        'ok': True,
        'book_title': book['title'],
        **({'target_minutes_warning': notice} if notice else {}),
        **({'cover_notes': cover_notes} if cover_notes else {}),
        'opening_video': opening,
        'collection': collection_name,
        'titles': titles,
        'tags': data['tags'],
        'publication_tags': publication_tags(data['tags']),
        'chapters': chapter_summary,
        'pinned_comment': pinned,
        'speak_chapter_headings': speak_headings,
        'script_checked': script_norm is not None,
        'script_sha256': script_sha256,
    }, sections


def validate_chapter_timeline(chapters, audio, creative):
    if not isinstance(chapters, dict):
        raise ValueError('Chapter timeline must be a JSON object')
    if chapters.get('audio_sha256') != audio['sha256']:
        raise ValueError('Chapter timeline does not match the final audio')
    if chapters.get('script_sha256') != creative['script_sha256']:
        raise ValueError('Chapter timeline does not match the approved script')
    if chapters.get('creative_pack_sha256') != creative['creative_pack_sha256']:
        raise ValueError('Chapter timeline does not match creative_pack.json')

    validate_chapters(chapters)
    expected = creative['chapters']
    rows = chapters['chapters']
    if len(rows) != len(expected):
        raise ValueError('Chapter timeline count does not match creative_pack.json')
    duration = chapters.get('duration')
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration != audio['duration']:
        raise ValueError('Chapter timeline duration does not match final audio')
    previous = -1
    for row, chapter in zip(rows, expected):
        if (row['title'] != chapter['display_title']
                or row.get('display_title', row['title']) != row['title']
                or row.get('anchor_sentence') != chapter['anchor_sentence']):
            raise ValueError('Chapter timeline title or anchor differs from creative_pack.json')
        start = row.get('start')
        if type(start) not in (int, float) or not math.isfinite(start) or not 0 <= start < duration or start <= previous:
            raise ValueError('Invalid chapter timestamp ordering')
        if row.get('timestamp') != chapter_timestamp(start, duration):
            raise ValueError('Chapter timestamp label mismatch')
        previous = start
    if rows[0]['start'] != 0:
        raise ValueError('Opening chapter must start at 00:00')


def validate_package(path):
    from PIL import Image

    path = Path(path).resolve()
    project = path.parent.parent
    raw = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(raw, dict):
        raise ValueError('Publishing package must be a JSON object')
    if raw.get('creative_pack', 'creative_pack.json') != 'creative_pack.json':
        raise ValueError('Publishing must use the approved project creative_pack.json')
    if 'creative_pack' not in raw and 'titles' in raw:
        raise ValueError('Legacy release package; use a new package with approved creative_pack.json to regenerate')
    pack, creative, _ = read_creative_pack(project)
    book = pack['book']
    collection = {
        'action': book.get('collection_action', 'suggest_create'),
        'name': book['collection'],
        'description': book.get('collection_description', f"归入「{book['collection']}」核心合集"),
        'reason': book.get('collection_reason', '按本期确认的合集归属'),
    }
    locked = {key: pack[key] for key in ('titles', 'description', 'tags', 'cover', 'pinned_comment')}
    locked['collection'] = collection
    for key, value in locked.items():
        if key in raw and raw[key] != value:
            raise ValueError(f'Publishing field {key} differs from creative_pack.json')
    data = {**raw, **locked, 'tags': creative['publication_tags']}

    def local_file(value):
        if not _nonempty_single_line(value) or Path(value).is_absolute():
            raise ValueError('Expected project-relative file path')
        target = (project / value).resolve()
        if not target.is_relative_to(project) or not target.is_file():
            raise ValueError('Missing project file: ' + value)
        return target

    chapter_path = local_file(data.get('chapters_file', CHAPTER_TIMELINE))
    if chapter_path != (project / CHAPTER_TIMELINE).resolve():
        raise ValueError('Publishing and draft must use subtitles/chapter_timeline.json')
    chapters = json.loads(chapter_path.read_text(encoding='utf-8-sig'))
    audio = json.loads(local_file('audio/final.json').read_text(encoding='utf-8-sig'))
    validate_chapter_timeline(chapters, audio, creative)
    titles = creative['titles']
    config = load_config()

    if set(data.get('covers', {})) != set(config['covers']['formats']):
        raise ValueError('Exactly two covers required: 3:4 and 4:3')
    cover_paths = {}
    for ratio, size in config['covers']['formats'].items():
        cover = local_file(data['covers'][ratio])
        with Image.open(cover) as image:
            image.verify()
        with Image.open(cover) as image:
            if image.size != (size['width'], size['height']):
                raise ValueError('Incorrect cover dimensions: ' + ratio)
        cover_paths[ratio] = cover
    return data, titles, chapters, cover_paths


def render_cover_review(path):
    """Show the actual release covers at feed size, with an occluded portrait copy."""
    from PIL import Image, ImageDraw

    data, _, _, covers = validate_package(path)
    review = load_config()['covers']['review']
    width = review['thumbnail_width_px']

    def thumbnail(file):
        with Image.open(file) as image:
            size = (width, round(width * image.height / image.width))
            return image.convert('RGB').resize(size, Image.Resampling.LANCZOS)

    portrait = thumbnail(covers['3:4'])
    masked = portrait.copy()
    x0, y0, x1, y1 = review['portrait_badge_pct_xyxy']
    box = (round(width * x0 / 100), round(masked.height * y0 / 100),
           round(width * x1 / 100), round(masked.height * y1 / 100))
    masked.paste('#CB2044', box)
    # Simulate the lower-left play counter on a copy, leaving both originals intact.
    counter_top = round(masked.height * .92)
    masked.paste('#252426', (0, counter_top, round(width * .42), masked.height))
    ImageDraw.Draw(masked).text((3, counter_top), '> 2,027', fill='white')
    panels = [('3:4', portrait), ('3:4 + badge', masked), ('4:3', thumbnail(covers['4:3']))]
    refs = review['references_by_collection'].get(data['collection']['name'], {})
    for ratio, filename in refs.items():
        panels.append((f'Ref {ratio}', thumbnail(CONFIG_PATH.parent.parent / filename)))

    gap, top = 10, 26
    size = (gap + (width + gap) * len(panels), top + portrait.height + gap)
    sheet = Image.new('RGB', size, '#252426')
    draw = ImageDraw.Draw(sheet)
    for index, (label, image) in enumerate(panels):
        left = gap + index * (width + gap)
        draw.text((left, 6), label, fill='white')
        sheet.paste(image, (left, top))
    return sheet


def render_package(path):
    return package_markdown(*validate_package(path))


def package_markdown(data, titles, chapters, covers):
    lines = ['# 发布包', '', '## 抖音发布文案（极简）', '', douyin_copy(data), '', '## 四平台标题', '']
    lines += [f"- {t['platform']}（{t['characters']}字）：{t['title']}" for t in titles]
    lines += ['', '## 简介', '', data['description'], '', '## 推荐标签', '', ' '.join(data['tags']), '', '## 章节', '', '```text']
    lines += [f"{c['timestamp']} {c['title']}" for c in chapters['chapters']]
    c = data['collection']
    action = {
        'existing': '建议归入已有合集',
        'create': '建议新建合集',
        'suggest_create': '建议新建（尚未核对已有合集）',
    }[c['action']]
    lines += ['```', '', '## 合集建议', '', f"{action}：{c['name']}", '', c['description'], '', c['reason']]
    if data.get('pinned_comment'):
        lines += ['', '## 置顶评论（导流旧作）', '', data['pinned_comment']]
    lines += ['', '## 封面', '']
    lines += [f'- [{ratio} 封面]({file.as_posix()})' for ratio, file in covers.items()]
    lines += ['', '基于当前最终配音时间；如发布视频增加片头、删减或变速，需重核章节时间。此包未自动上传或发布。', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--chapters', action='store_true', help='Validate chapter names instead of platform titles')
    modes.add_argument('--package', action='store_true', help='Validate and render the complete publication package')
    modes.add_argument('--cover-review', action='store_true', help='Preview package covers and portrait badge as a PNG')
    modes.add_argument('--cover-subtitle', choices=('3:4', '4:3'), help='Render the approved two-line subtitle as a transparent PNG')
    parser.add_argument('--font', type=Path, help='CJK font for --cover-subtitle (defaults to Windows KaiTi)')
    modes.add_argument('--creative', action='store_true', help='Validate Gemini creative_pack.json handoff contract')
    parser.add_argument('--allow-sleep-tag', action='store_true', help='仅本次命令允许一个助眠标签做单变量测试')
    parser.add_argument('--script', type=Path, help='Optional script.md path used with --creative to verify anchor sentences')
    parser.add_argument('--output', type=Path, help='Write package Markdown or a cover review PNG to a new file')
    args = parser.parse_args()
    _allow_sleep_tag.set(args.allow_sleep_tag)
    try:
        if args.cover_subtitle:
            from cover_layout import subtitle_layer
            if not args.output or args.output.suffix.lower() != '.png':
                raise ValueError('--cover-subtitle requires --output FILE.png')
            pack, _, _ = _read_creative_pack(args.input, args.script)
            layer = subtitle_layer(pack['cover']['subtitle'], load_config()['covers'],
                                   args.cover_subtitle, args.font or 'C:/Windows/Fonts/simkai.ttf')
            with args.output.open('xb') as output:
                layer.save(output, format='PNG')
            print(json.dumps({'ok': True, 'output': str(args.output)}, ensure_ascii=False))
            raise SystemExit(0)
        if args.font:
            raise ValueError('--font requires --cover-subtitle')
        if args.cover_review:
            if not args.output or args.output.suffix.lower() != '.png':
                raise ValueError('--cover-review requires --output FILE.png')
            sheet = render_cover_review(args.input)
            with args.output.open('xb') as output:
                sheet.save(output, format='PNG')
            print(json.dumps({'ok': True, 'output': str(args.output)}, ensure_ascii=False))
            raise SystemExit(0)
        if args.creative:
            if args.output:
                raise ValueError('--output requires --package')
            print(json.dumps(validate_creative_pack(args.input, args.script), ensure_ascii=False, indent=2))
            raise SystemExit(0)
        if args.package:
            text = render_package(args.input)
            if args.output:
                with args.output.open('x', encoding='utf-8') as output:
                    output.write(text)
                print(json.dumps({'ok': True, 'output': str(args.output)}, ensure_ascii=False))
            else:
                print(text)
            raise SystemExit(0)
        if args.output:
            raise ValueError('--output requires --package or --cover-review')
        validate = validate_chapters if args.chapters else validate_titles
        print(json.dumps(validate(json.loads(args.input.read_text(encoding='utf-8-sig'))), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(2, str(error) + '\n')
