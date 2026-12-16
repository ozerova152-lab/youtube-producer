from datetime import UTC

import pytest

from produce.board import BoardError, BoardStore
from produce.core.collect import make_plan

ID='UC'+'a'*22
ID2='UC'+'b'*22

def test_channels_save_dedup_revision_and_plan(tmp_path):
    (tmp_path/'demo').mkdir()
    store=BoardStore(tmp_path)
    assert store.selected_competitors('demo') == {'channels': [], 'revision': None}
    result=store.save_competitors('demo',[{'reference':ID,'note':'пример'}],None)
    assert store.selected_competitors('demo')['channels'][0]['id']==ID
    settings={'keywords':{'ru':['нейросеть']}, 'competitors':[ID]}
    plan=make_plan(settings,{'id':'ru'},selected_competitors=[ID,ID2])
    assert plan.competitors == [ID,ID2]
    assert result['revision']

def test_invalid_url_and_stale_revision_never_overwrite(tmp_path):
    import pytest

    from produce.board import BoardError
    (tmp_path/'demo').mkdir()
    store=BoardStore(tmp_path)
    one=store.save_competitors('demo',[{'reference':ID,'note':''}],None)
    with pytest.raises(BoardError): store.save_competitors('demo',[{'reference':'https://youtube.com.evil.test/@handle','note':''}],one['revision'])
    with pytest.raises(BoardError): store.save_competitors('demo',[],None)
    assert store.selected_competitors('demo')['channels'][0]['id']==ID


def test_handle_is_saved_pending_without_network(tmp_path):
    (tmp_path / "demo").mkdir()
    store = BoardStore(tmp_path)
    store.save_competitors("demo", [{"reference": "https://www.youtube.com/@creator", "note": "важен формат"}], None)
    item = store.selected_competitors("demo")["channels"][0]
    assert item["reference"] == "https://www.youtube.com/@creator"
    assert item["id"] is None and item["status"] == "pending"


def test_api_requires_origin_and_token(tmp_path):
    import subprocess
    import sys

    script = r"""
import http.client,json,sys,threading
from pathlib import Path
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1]); (root/'demo').mkdir()
srv=BoardServer(BoardStore(root),0)
t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
c=http.client.HTTPConnection('127.0.0.1',srv.server_port,timeout=5)
def req(method,path,data=None,headers=None):
 c.request(method,path,data,headers or {}); r=c.getresponse(); return r.status,json.loads(r.read())
try:
 token=req('GET','/api/session')[1]['token']
 path='/api/channels/demo/competitors'
 body=json.dumps({'channels':[{'reference':'@creator','note':'example'}],'revision':None}).encode()
 headers={'Content-Type':'application/json','Origin':'http://evil.example','X-Board-Token':token}
 assert req('POST',path,body,headers)[0]==403
 headers['Origin']='http://127.0.0.1:'+str(srv.server_port)
 assert req('POST',path,body,headers)[0]==200
 assert req('GET',path)[1]['channels'][0]['status']=='pending'
 assert req('POST',path,body,headers)[0]==409
 assert req('GET','/api/channels/%2e%2e/competitors')[0]==400
finally:
 c.close();srv.shutdown();srv.server_close();t.join()
"""
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], capture_output=True, text=True, timeout=15, check=False)
    assert result.returncode == 0, result.stderr


def test_existing_author_cache_reestimated_for_competitor(tmp_path):
    from produce.core.collect import Cache, estimate, make_plan

    cache = Cache(tmp_path)
    cache.progress['searches']['RU|ru|тест'] = []
    cache.channels[ID] = {'id': ID, 'recent_ids': ['old']}
    settings = {'keywords': {'ru': ['тест']}, 'competitors': []}
    plan = make_plan(settings, {'id': 'ru', 'region': 'RU'}, selected_competitors=[ID])
    assert estimate(plan, cache).requests >= 1
    cache.channels[ID]['competitor_uploads'] = 50
    assert estimate(plan, cache).requests == 0


def test_previous_author_is_refetched_when_explicitly_selected(tmp_path):
    from datetime import datetime

    from produce.core.collect import Cache, collect, make_plan
    from produce.core.runs import Run

    class FakeAPI:
        def __init__(self):
            self.limits = []

        def uploads(self, playlist, limit):
            self.limits.append(limit)
            return [{"id": "new-video", "published_at": "2026-11-26T00:00:00+00:00"}]

        def videos(self, ids):
            return [{"id": video_id, "views": 1} for video_id in ids]

    cache = Cache(tmp_path / 'cache')
    cache.progress['searches']['RU|ru|тест'] = []
    cache.channels[ID] = {'id': ID, 'recent_ids': ['old'], 'video_count': 1, 'uploads_playlist': 'UUexample'}
    plan = make_plan({'keywords': {'ru': ['тест']}}, {'id': 'ru', 'region': 'RU'}, [ID])
    run = Run(tmp_path, {'quota_spent': 0, 'requests_count': 0, 'incomplete_data': []})
    api = FakeAPI()
    collect(run, plan, api, cache, moment=datetime(2026, 11, 27, tzinfo=UTC))
    assert api.limits == [50]
    assert cache.channels[ID]['recent_ids'] == ['new-video']
    assert cache.channels[ID]['competitor'] is True


def test_resolved_handle_is_persisted_and_cannot_be_forged(tmp_path):
    (tmp_path / 'demo').mkdir()
    store = BoardStore(tmp_path)
    store.save_competitors('demo', [{'reference': '@creator', 'note': ''}], None)
    selection = store.selected_competitors('demo')
    result = [{'reference': '@creator', 'id': ID, 'status': 'resolved'}]
    revision = store.save_competitor_resolutions('demo', result, selection['revision'])['revision']
    channel = store.selected_competitors('demo')['channels'][0]
    assert channel['id'] == ID and channel['status'] == 'resolved'
    with pytest.raises(BoardError):
        store.save_competitor_resolutions('demo', result, selection['revision'])
    forged = {'reference': '@creator', 'note': '', 'id': ID2, 'status': 'resolved'}
    with pytest.raises(BoardError):
        store.save_competitors('demo', [forged], revision)
    assert store.selected_competitors('demo')['channels'][0]['id'] == ID


def test_unicode_handle_share_link_is_stored_without_network(tmp_path):
    (tmp_path / 'demo').mkdir()
    store = BoardStore(tmp_path)
    store.save_competitors('demo', [{'reference': 'https://www.youtube.com/@%D0%9C%D0%B8%D1%80?si=share', 'note': ''}], None)
    item = store.selected_competitors('demo')['channels'][0]
    assert item['reference'] == 'https://www.youtube.com/@Мир'
    assert item['id'] is None and item['status'] == 'pending'


def test_removed_competitor_refetches_author_history_and_clears_flag(tmp_path):
    from datetime import datetime

    from produce.core.collect import Cache, collect, estimate, make_plan
    from produce.core.runs import Run

    class FakeAPI:
        def __init__(self):
            self.limits = []

        def uploads(self, playlist, limit):
            self.limits.append(limit)
            return [{'id': 'fresh', 'published_at': '2026-11-26T00:00:00+00:00'}]

        def videos(self, ids):
            return [{'id': value, 'views': 1} for value in ids]

    cache = Cache(tmp_path / 'cache')
    cache.progress['searches']['RU|ru|тест'] = [{'id': 'video', 'channel_id': ID}]
    cache.videos['video'] = {'id': 'video', 'views': 1}
    cache.channels[ID] = {'id': ID, 'recent_ids': ['old'], 'competitor': True,
                          'competitor_uploads': 50, 'video_count': 1, 'uploads_playlist': 'UUexample'}
    plan = make_plan({'keywords': {'ru': ['тест']}}, {'id': 'ru', 'region': 'RU'})
    assert estimate(plan, cache).requests >= 1
    run = Run(tmp_path, {'quota_spent': 0, 'requests_count': 0, 'incomplete_data': []})
    api = FakeAPI()
    collect(run, plan, api, cache, moment=datetime(2026, 11, 27, tzinfo=UTC))
    assert api.limits == [20]
    assert not cache.channels[ID].get('competitor')
    assert 'competitor_uploads' not in cache.channels[ID]
    assert cache.channels[ID]['recent_ids'] == ['fresh']
    assert estimate(plan, cache).requests == 0
