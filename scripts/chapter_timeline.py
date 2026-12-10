"""Build the shared draft and publishing timeline from reviewed ASR tokens."""
import math

from core import digest, read, save
from publishing import (
    CHAPTER_TIMELINE,
    chapter_timestamp,
    normalize_anchor_text,
    read_creative_pack,
    validate_chapter_timeline,
)


def build_chapter_timeline(project, token_path):
    if token_path is None or not token_path.is_file():
        raise ValueError('Provide reviewed ASR tokens with --input')
    token_path = token_path.resolve()
    if not token_path.is_relative_to(project.resolve()):
        raise ValueError('Reviewed token evidence must be inside the project')
    if token_path == (project / CHAPTER_TIMELINE).resolve():
        raise ValueError('Use a separate file for reviewed token evidence')
    evidence = read(token_path)
    _, creative, _ = read_creative_pack(project)
    audio_path = project / 'audio/final.json'
    if not audio_path.is_file():
        raise ValueError('Register the final mixed audio before aligning chapters')
    audio = read(audio_path)
    if (not isinstance(evidence, dict) or evidence.get('audio_sha256') != audio['sha256']
            or evidence.get('script_sha256') != creative['script_sha256']):
        raise ValueError('Reviewed tokens must match the final audio and approved script')

    duration = audio['duration']
    tokens = evidence.get('tokens')
    if not isinstance(tokens, list) or not tokens:
        raise ValueError('Reviewed token evidence must contain tokens with text and time')
    pieces, sources = [], []
    previous = -1
    for index, row in enumerate(tokens):
        if not isinstance(row, dict) or not isinstance(row.get('text'), str):
            raise ValueError(f'Token #{index + 1} has no text')
        time = row.get('time')
        if type(time) not in (int, float) or not math.isfinite(time) or not 0 <= time < duration or time < previous:
            raise ValueError(f'Token #{index + 1} must have an ordered time inside the audio')
        text = normalize_anchor_text(row['text'])
        pieces.append(text)
        sources.extend([index] * len(text))
        previous = time
    recognized = ''.join(pieces)

    rows = []
    previous = -1
    for chapter in creative['chapters']:
        title = chapter['display_title']
        anchor = normalize_anchor_text(chapter['anchor_sentence'])
        position = recognized.find(anchor)
        if position < 0 or recognized.find(anchor, position + 1) >= 0 or position < previous:
            raise ValueError(f'Chapter {title}: review the missing, repeated, or out-of-order ASR anchor')
        index = sources[position]
        start = tokens[index]['time'] if rows else 0.0
        rows.append({
            'title': title,
            'anchor_sentence': chapter['anchor_sentence'],
            'start': start,
            'timestamp': chapter_timestamp(start, duration),
            'token_index': index,
            'token_start': tokens[index]['time'],
        })
        previous = position + len(anchor)
    document = {
        'audio_sha256': audio['sha256'],
        'script_sha256': creative['script_sha256'],
        'creative_pack_sha256': creative['creative_pack_sha256'],
        'duration': duration,
        'token_evidence': token_path.relative_to(project.resolve()).as_posix(),
        'token_evidence_sha256': digest(token_path),
        'chapters': rows,
    }
    validate_chapter_timeline(document, audio, creative)
    save(project / CHAPTER_TIMELINE, document)
    return document
