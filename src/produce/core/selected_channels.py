"""Snapshots of channels selected by a person for a specific collection run."""

import json
import re
from datetime import datetime
from pathlib import Path

from produce.core.errors import RunError
from produce.core.files import write_text_atomic

FILE = 'selected_channels.json'
_CHANNEL_ID = re.compile(r'UC[A-Za-z0-9_-]{22}\Z')
_VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')


def write_snapshot(run_path: Path, selected: list[dict], cache, collected_at: datetime) -> list[dict]:
    """Record only verified cache data and the selection agreed for this run."""
    channels = []
    for item in selected:
        channel_id = item.get('id')
        if not isinstance(channel_id, str) or not _CHANNEL_ID.fullmatch(channel_id):
            raise RunError('Не удалось определить выбранный канал. Данные не изменены')
        metadata = cache.channels.get(channel_id)
        available = isinstance(metadata, dict)
        videos = []
        if available:
            for video_id in metadata.get('recent_ids', []):
                video = cache.videos.get(video_id)
                if not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id) or not isinstance(video, dict):
                    continue
                videos.append({
                    'id': video_id, 'title': str(video.get('title') or ''),
                    'views': video.get('views'), 'published_at': str(video.get('published_at') or ''),
                    'url': 'https://www.youtube.com/watch?v=' + video_id,
                })
        channels.append({
            'id': channel_id, 'reference': str(item.get('reference') or ''),
            'note': str(item.get('note') or ''), 'status': 'available' if available else 'unavailable',
            'title': str(metadata.get('title') or '') if available else '', 'videos': videos,
        })
    payload = {'version': 1, 'collected_at': collected_at.isoformat(), 'channels': channels}
    write_text_atomic(run_path / FILE, json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    return channels


def selected_ids(run_path: Path) -> set[str]:
    """Known IDs from the collection snapshot; missing file means an older run."""
    path = run_path / FILE
    if not path.exists() and not path.is_symlink():
        return set()
    try:
        if path.is_symlink() or path.stat().st_size > 2_000_000:
            raise ValueError
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('channels'), list):
            raise ValueError
        result = set()
        for entry in data['channels']:
            if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not _CHANNEL_ID.fullmatch(entry['id']):
                raise ValueError
            result.add(entry['id'])
        return result
    except (OSError, UnicodeDecodeError, ValueError, TypeError) as exc:
        raise RunError('Снимок выбранных каналов повреждён. Данные не изменены') from exc
