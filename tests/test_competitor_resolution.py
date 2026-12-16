import pytest

from produce.core.competitor_resolution import estimate_resolution, resolve_selected
from produce.core.errors import RunError

CID = 'UC' + 'a' * 22


class FakeApi:
    def __init__(self):
        self.calls = []

    def channel_by_handle(self, handle):
        self.calls.append(handle)
        return {'id': CID, 'title': 'Example'} if handle == '@creator' else None


def test_quota_confirmation_and_handle_resolution():
    selected = [{'reference': '@creator', 'note': '', 'id': None, 'status': 'pending'}]
    api = FakeApi()
    assert estimate_resolution(selected) == 1
    with pytest.raises(RunError):
        resolve_selected(selected, api, confirmed=False, available_units=10)
    with pytest.raises(RunError):
        resolve_selected(selected, api, confirmed=True, available_units=0)
    assert api.calls == []
    outcome = resolve_selected(selected, api, confirmed=True, available_units=1)
    assert api.calls == ['@creator']
    assert outcome['channels'][0]['id'] == CID
    assert outcome['channels'][0]['reference'] == '@creator'
    assert outcome['channels'][0]['title'] == 'Example'


def test_unknown_handle_remains_explicitly_unresolved():
    api = FakeApi()
    selected = [{'reference': 'https://www.youtube.com/@missing', 'note': 'watch', 'id': None, 'status': 'pending'}]
    result = resolve_selected(selected, api, confirmed=True, available_units=1)
    assert result['channels'][0]['id'] is None
    assert result['channels'][0]['status'] == 'not_found'


def test_direct_id_has_no_network_or_confirmation():
    api = FakeApi()
    selected = [{'reference': CID, 'note': '', 'id': CID, 'status': 'resolved'}]
    result = resolve_selected(selected, api, confirmed=False, available_units=0)
    assert result['channels'][0]['id'] == CID and api.calls == []
from produce.core.youtube import YouTubeApi


def test_youtube_api_uses_handle_and_one_unit():
    class Channels:
        def list(self, **params):
            assert params == {'part': 'snippet', 'forHandle': '@creator'}
            return 'request'

    class Service:
        def channels(self):
            return Channels()

    api = YouTubeApi.__new__(YouTubeApi)
    api._svc = Service()
    seen = []

    def run(request, cost):
        seen.append((request, cost))
        return {'items': [{'id': CID, 'snippet': {'title': 'Test'}}]}

    api._run = run
    assert api.channel_by_handle('@creator') == {'id': CID, 'title': 'Test'}
    assert seen == [('request', 1)]


def test_previously_resolved_handle_does_not_repeat_request():
    api = FakeApi()
    selected = [{'reference': '@creator', 'note': '', 'id': CID, 'status': 'resolved'}]
    assert estimate_resolution(selected) == 0
    result = resolve_selected(selected, api, confirmed=False, available_units=0)
    assert result['channels'][0]['id'] == CID and api.calls == []
from produce.board import BoardStore


def test_confirmed_lookup_persists_and_can_be_reused(tmp_path):
    (tmp_path / 'demo').mkdir()
    store = BoardStore(tmp_path)
    store.save_competitors('demo', [{'reference': '@creator', 'note': 'формат'}], None)
    selected = store.selected_competitors('demo')
    api = FakeApi()
    outcome = resolve_selected(selected['channels'], api, confirmed=True, available_units=1)
    store.save_competitor_resolutions('demo', outcome['channels'], selected['revision'])
    updated = store.selected_competitors('demo')
    assert updated['channels'][0]['id'] == CID
    assert estimate_resolution(updated['channels']) == 0
