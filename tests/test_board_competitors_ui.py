"""Browser scenario for explicitly selected competitor channels."""

import subprocess
import sys


def test_selected_channels_are_persisted_and_marked_pending(tmp_path):
    script = r"""
import sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1]); (root/'demo'/'runs'/'2026-10_ru_v1').mkdir(parents=True)
(root/'demo'/'runs'/'2026-10_ru_v1'/'run.json').write_text('{"stage":"настроен"}')
srv=BoardServer(BoardStore(root),0); t=threading.Thread(target=srv.serve_forever,daemon=True); t.start()
try:
 with sync_playwright() as p:
  b=p.chromium.launch(); page=b.new_page(); page.set_default_timeout(3000)
  page.goto('http://127.0.0.1:'+str(srv.server_port)+'/',wait_until='networkidle')
  page.get_by_role('button',name='Конкуренты',exact=True).click()
  page.get_by_label('Ссылка или ID канала').fill('@creator')
  page.get_by_label('Почему интересен канал').fill('Понятные уроки')
  page.get_by_role('button',name='Добавить канал').click()
  page.get_by_text('Ожидает проверки',exact=True).wait_for()
  page.reload(wait_until='networkidle')
  page.get_by_role('button',name='Конкуренты',exact=True).click()
  page.get_by_text('@creator',exact=True).wait_for()
  assert page.get_by_text('@creator',exact=True).count()==1
  assert page.get_by_text('Ожидает проверки',exact=True).count()==1
  assert page.get_by_text('Понятные уроки',exact=True).count()==1
  page.get_by_role('button',name='Убрать канал @creator').click()
  page.get_by_text('Своих каналов пока нет',exact=True).wait_for()
  b.close()
finally:
 srv.shutdown();srv.server_close();t.join()
"""
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
