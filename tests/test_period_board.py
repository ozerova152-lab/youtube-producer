"""Проверки периода через публичный контракт доски."""
import pytest

from produce.board import BoardError, BoardStore


def test_save_period_requires_week_confirmation_and_detects_conflict(tmp_path):
    run = tmp_path / 'demo' / 'runs' / '2026-11_ru_v1'
    run.mkdir(parents=True)
    store = BoardStore(tmp_path)
    payload = {'version': 1, 'days': 7, 'start_date': '2026-11-27',
               'min_items': 1, 'max_items': 2, 'week_confirmed': False}
    with pytest.raises(BoardError):
        store.save_period('demo', run.name, payload, None)
    assert not (run / 'planning_period.json').exists()
    payload['week_confirmed'] = True
    result = store.save_period('demo', run.name, payload, None)
    snapshot = store.snapshot('demo', run.name)
    assert snapshot['planning_period']['days'] == 7
    assert snapshot['period_revision'] == result['revision']
    with pytest.raises(BoardError):
        store.save_period('demo', run.name, payload, None)


def test_existing_strategy_prevents_period_change(tmp_path):
    run = tmp_path / 'demo' / 'runs' / '2026-11_ru_v1'
    run.mkdir(parents=True)
    (run / 'strategy.md').write_text('Статус: черновик\n', encoding='utf-8')
    store = BoardStore(tmp_path)
    payload = {'version': 1, 'days': 30, 'start_date': '2026-11-27',
               'min_items': 1, 'max_items': 4, 'week_confirmed': False}
    with pytest.raises(BoardError, match='стратегия|Стратегия'):
        store.save_period('demo', run.name, payload, None)
    assert not (run / 'planning_period.json').exists()


def test_period_http_rejects_external_origin(tmp_path):
    import subprocess
    import sys

    script = r"""
import http.client, json, sys, threading
from pathlib import Path
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1]); run=root/'demo'/'runs'/'2026-11_ru_v1'; run.mkdir(parents=True)
s=BoardServer(BoardStore(root),0); thread=threading.Thread(target=s.serve_forever,daemon=True); thread.start()
c=http.client.HTTPConnection('127.0.0.1',s.server_port,timeout=5)
def req(method,path,body=None,headers=None):
 c.request(method,path,body,headers or {}); response=c.getresponse(); return response.status,json.loads(response.read())
try:
 token=req('GET','/api/session')[1]['token']; path='/api/channels/demo/runs/2026-11_ru_v1/period'
 value={'period':{'version':1,'days':7,'start_date':'2026-11-27','min_items':1,'max_items':2,'week_confirmed':True},'revision':None}
 headers={'Origin':'http://evil.example','Content-Type':'application/json','X-Board-Token':token}
 assert req('POST',path,json.dumps(value),headers)[0]==403
 assert not (run/'planning_period.json').exists()
 headers['Origin']='http://127.0.0.1:'+str(s.server_port)
 assert req('POST',path,json.dumps(value),headers)[0]==200
 assert req('POST',path,json.dumps(value),headers)[0]==409
finally:
 c.close(); s.shutdown(); s.server_close(); thread.join()
"""
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], capture_output=True,
                            text=True, timeout=20, check=False)
    assert result.returncode == 0, result.stderr
