from typing import ClassVar

"""Selected channels enter quota estimation before any confirmed network call."""

from datetime import UTC

from typer.testing import CliRunner

from produce.board import BoardStore
from produce.cli import app

CID = 'UC' + 'a' * 22
DIRECT = 'UC' + 'b' * 22


class FakeApi:
    instances: ClassVar[list] = []

    def __init__(self, _key, on_request=None, **_):
        self.on_request = on_request
        self.calls = []
        self.__class__.instances.append(self)

    def channel_by_handle(self, handle):
        self.calls.append(('handle', handle))
        self.on_request(1)
        return {'id': CID, 'title': 'Example'}

    def search(self, *args):
        self.calls.append(('search', args[0]))
        self.on_request(100)
        return []

    def videos(self, ids):
        self.on_request(1)
        return []

    def channels(self, ids):
        self.calls.append(('channels', tuple(ids)))
        self.on_request(1)
        return [{'id': cid, 'video_count': 0, 'uploads_playlist': ''} for cid in ids]


def test_selected_handles_and_ids_are_confirmed_and_collected(channel, monkeypatch, tmp_path):
    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    monkeypatch.setattr('produce.cli.YouTubeApi', FakeApi)
    key = tmp_path / 'fake.env'
    key.write_text('YOUTUBE_API_KEY=fake-test-only\n')
    store = BoardStore(channel.parent)
    store.save_competitors(channel.name, [
        {'reference': '@creator', 'note': 'формат'}, {'reference': DIRECT, 'note': ''}
    ], None)
    args = ['--channel', str(channel), 'collect', '--segment', 'ru', '--env-file', str(key)]
    estimate = CliRunner().invoke(app, args)
    assert estimate.exit_code == 0, estimate.output
    assert '1 канал' in estimate.output and not FakeApi.instances
    result = CliRunner().invoke(app, [*args, '--confirm'])
    assert result.exit_code == 0, result.output
    calls = FakeApi.instances[-1].calls
    assert ('handle', '@creator') in calls
    assert any(call[0] == 'channels' and CID in call[1] and DIRECT in call[1] for call in calls)
    selected = store.selected_competitors(channel.name)
    assert selected['channels'][0]['id'] == CID


def test_selection_change_requires_fresh_estimate(channel, monkeypatch, tmp_path):
    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    monkeypatch.setattr('produce.cli.YouTubeApi', FakeApi)
    FakeApi.instances.clear()
    key = tmp_path / 'fake.env'
    key.write_text('YOUTUBE_API_KEY=fake-test-only\n')
    store = BoardStore(channel.parent)
    store.save_competitors(channel.name, [{'reference': DIRECT, 'note': ''}], None)
    args = ['--channel', str(channel), 'collect', '--segment', 'ru', '--env-file', str(key)]
    assert CliRunner().invoke(app, args).exit_code == 0
    revision = store.selected_competitors(channel.name)['revision']
    store.save_competitors(channel.name, [{'reference': '@creator', 'note': ''}], revision)
    result = CliRunner().invoke(app, [*args, '--confirm'])
    assert result.exit_code == 1 and not FakeApi.instances
    assert 'изменил' in result.output.lower()


def test_selected_channels_snapshot_keeps_notes_and_marks_missing(channel, monkeypatch, tmp_path):
    import json

    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    class MissingApi(FakeApi):
        def channels(self, ids):
            self.calls.append(('channels', tuple(ids)))
            self.on_request(1)
            return []
    monkeypatch.setattr('produce.cli.YouTubeApi', MissingApi)
    key = tmp_path / 'fake.env'
    key.write_text('YOUTUBE_API_KEY=fake-test-only\n')
    store = BoardStore(channel.parent)
    store.save_competitors(channel.name, [{'reference': DIRECT, 'note': 'Нравятся уроки'}], None)
    args = ['--channel', str(channel), 'collect', '--segment', 'ru', '--env-file', str(key)]
    assert CliRunner().invoke(app, args).exit_code == 0
    result = CliRunner().invoke(app, [*args, '--confirm'])
    assert result.exit_code == 0, result.output
    assert 'недоступ' in result.output.lower()
    snapshot = json.loads((channel / 'runs' / '2026-10_ru_v1' / 'selected_channels.json').read_text())
    assert snapshot['channels'][0]['id'] == DIRECT
    assert snapshot['channels'][0]['note'] == 'Нравятся уроки'
    assert snapshot['channels'][0]['status'] == 'unavailable'
    assert snapshot['channels'][0]['videos'] == []


def test_handle_and_id_same_channel_keep_notes_without_duplicate_lookup(channel, monkeypatch, tmp_path):
    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    monkeypatch.setattr('produce.cli.YouTubeApi', FakeApi)
    key = tmp_path / 'fake.env'
    key.write_text('YOUTUBE_API_KEY=fake-test-only\n')
    store = BoardStore(channel.parent)
    store.save_competitors(channel.name, [
        {'reference': '@creator', 'note': 'уроки'}, {'reference': CID, 'note': 'подача'}
    ], None)
    args = ['--channel', str(channel), 'collect', '--segment', 'ru', '--env-file', str(key)]
    assert CliRunner().invoke(app, args).exit_code == 0
    result = CliRunner().invoke(app, [*args, '--confirm'])
    assert result.exit_code == 0, result.output
    selected = store.selected_competitors(channel.name)['channels']
    assert len(selected) == 2 and [x['note'] for x in selected] == ['уроки', 'подача']
    assert [x['id'] for x in selected] == [CID, CID]
    assert CliRunner().invoke(app, args).exit_code == 0


def test_niche_check_excludes_channels_chosen_for_the_run(channel, monkeypatch):
    import json

    from conftest import DEMO

    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    runner = CliRunner()
    def call(*args):
        return runner.invoke(app, ['--channel', str(channel), *args, '--segment', 'ru'])
    assert call('import', str(DEMO / 'import_comments.json')).exit_code == 0
    assert call('virals').exit_code == 0
    run = channel / 'runs' / '2026-10_ru_v1'
    virals = json.loads((run / 'virals.json').read_text())
    for video in virals['virals']:
        video['channel_id'] = DIRECT
        video['channel_title'] = 'Выбранный канал'
    virals['virals'][1]['duration_seconds'] = 55
    (run / 'virals.json').write_text(json.dumps(virals, ensure_ascii=False))
    for name in ('analysis.md', 'niche_repeats.md', 'candidates_no_virals.md'):
        target = {'niche_repeats.md': 'niche.md', 'candidates_no_virals.md': 'candidates.md'}.get(name, name)
        text = (DEMO / 'expected' / name).read_text().replace('UC_demo_b', DIRECT)
        (run / target).write_text(text)
    (run / 'selected_channels.json').write_text(json.dumps({'version': 1, 'channels': [
        {'id': DIRECT, 'reference': DIRECT, 'note': 'Подача', 'status': 'available', 'videos': []}]}))
    result = call('check-files', '--run', run.name)
    assert result.exit_code == 0, result.output
    assert 'кандидатов в конкуренты: 0' in result.output
    (run / 'selected_channels.json').unlink()
    assert call('check-files', '--run', run.name).exit_code == 1


def test_run_snapshot_includes_selected_channel_without_viral_and_its_actual_video(tmp_path):
    import json
    from datetime import datetime

    from produce.core.collect import Cache
    from produce.core.selected_channels import selected_ids, write_snapshot

    cache = Cache(tmp_path / 'cache')
    cache.channels[DIRECT] = {'id': DIRECT, 'title': 'Выбранный автор', 'recent_ids': ['video123']}
    cache.videos['video123'] = {'id': 'video123', 'title': 'Урок', 'views': 12,
                                'published_at': '2026-11-26T00:00:00Z'}
    selected = [{'id': DIRECT, 'reference': '@creator', 'note': 'Нравится подача'}]
    write_snapshot(tmp_path, selected, cache, datetime(2026, 11, 27, tzinfo=UTC))
    snapshot = json.loads((tmp_path / 'selected_channels.json').read_text())
    assert snapshot['channels'][0]['title'] == 'Выбранный автор'
    assert snapshot['channels'][0]['note'] == 'Нравится подача'
    assert snapshot['channels'][0]['videos'][0]['title'] == 'Урок'
    assert snapshot['channels'][0]['videos'][0]['views'] == 12
    assert selected_ids(tmp_path) == {DIRECT}


def test_selected_unavailable_channel_retries_after_new_confirmation(channel, monkeypatch, tmp_path):
    import json

    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    class FirstApi(FakeApi):
        def channels(self, ids):
            self.calls.append(('channels', tuple(ids)))
            self.on_request(1)
            return []
    monkeypatch.setattr('produce.cli.YouTubeApi', FirstApi)
    key = tmp_path / 'fake.env'
    key.write_text('YOUTUBE_API_KEY=fake-test-only\n')
    store = BoardStore(channel.parent)
    store.save_competitors(channel.name, [{'reference': DIRECT, 'note': 'Канал для сравнения'}], None)
    args = ['--channel', str(channel), 'collect', '--segment', 'ru', '--env-file', str(key)]
    assert CliRunner().invoke(app, args).exit_code == 0
    first = CliRunner().invoke(app, [*args, '--confirm'])
    assert first.exit_code == 0 and 'недоступ' in first.output.lower()
    run = channel / 'runs' / '2026-10_ru_v1'
    assert json.loads((run / 'selected_channels.json').read_text())['channels'][0]['status'] == 'unavailable'
    monkeypatch.setattr('produce.cli.YouTubeApi', FakeApi)
    FakeApi.instances.clear()
    estimate = CliRunner().invoke(app, args)
    assert estimate.exit_code == 0 and '3 запроса' in estimate.output, estimate.output
    assert not FakeApi.instances
    second = CliRunner().invoke(app, [*args, '--confirm'])
    assert second.exit_code == 0, second.output
    assert any(call[0] == 'channels' and DIRECT in call[1] for call in FakeApi.instances[-1].calls)
    assert json.loads((run / 'selected_channels.json').read_text())['channels'][0]['status'] == 'available'
    assert DIRECT not in json.loads((run / 'cache' / 'progress.json').read_text())['unavailable_channels']
