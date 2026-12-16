"""UI выбора периода на локальном сервере и временных данных."""
import subprocess
import sys


def test_period_form_requires_week_confirmation_and_persists(tmp_path):
    script = r"""
import json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1]); run=root/'demo'/'runs'/'2026-11_ru_v1'; run.mkdir(parents=True)
(run/'run.json').write_text(json.dumps({'stage':'ниша готова'},ensure_ascii=False))
server=BoardServer(BoardStore(root),0)
thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(); page=browser.new_page()
  page.goto('http://127.0.0.1:'+str(server.server_port)+'/',wait_until='networkidle')
  page.get_by_role('button',name='Ниша',exact=True).click()
  page.get_by_label('Срок стратегии').select_option('7')
  page.get_by_label('Дата начала').fill('2026-11-27')
  page.get_by_label('Минимум материалов за период').fill('1')
  page.get_by_label('Максимум материалов за период').fill('2')
  assert page.get_by_text('Неделя даёт мало времени',exact=False).is_visible()
  page.get_by_role('button',name='Сохранить период').click()
  assert not (run/'planning_period.json').exists()
  page.get_by_label('Подтверждаю планирование на неделю').check()
  page.get_by_role('button',name='Сохранить период').click()
  page.get_by_text('Период сохранён',exact=False).wait_for()
  page.reload(wait_until='networkidle'); page.get_by_role('button',name='Ниша',exact=True).click()
  assert page.get_by_text('Выбрано 7 дней',exact=False).is_visible()
  assert json.loads((run/'planning_period.json').read_text())['week_confirmed'] is True
  browser.close()
finally:
 server.shutdown(); server.server_close(); thread.join()
"""
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], capture_output=True,
                            text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stderr


def test_period_save_never_changes_another_selected_channel(tmp_path):
    script = r"""
import json, sys, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1])
for name in ('demo','other'):
 run=root/name/'runs'/'2026-11_ru_v1'; run.mkdir(parents=True)
 (run/'run.json').write_text(json.dumps({'stage':'ниша готова'},ensure_ascii=False))
s=BoardServer(BoardStore(root),0); thread=threading.Thread(target=s.serve_forever,daemon=True); thread.start()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(); page=browser.new_page()
  page.goto('http://127.0.0.1:'+str(s.server_port)+'/',wait_until='networkidle')
  page.get_by_role('button',name='Ниша',exact=True).click()
  page.get_by_label('Срок стратегии').select_option('14')
  page.get_by_label('Дата начала').fill('2026-11-27')
  page.get_by_label('Минимум материалов за период').fill('1')
  page.get_by_label('Максимум материалов за период').fill('2')
  def slow(route):
   time.sleep(1); route.continue_()
  page.route('**/api/session',slow)
  page.evaluate('''() => setTimeout(() => { const select=document.querySelector('#channel'); select.value='other'; select.dispatchEvent(new Event('change',{bubbles:true})); }, 100)''')
  page.get_by_role('button',name='Сохранить период').click()
  page.wait_for_timeout(2200)
  assert (root/'demo'/'runs'/'2026-11_ru_v1'/'planning_period.json').exists()
  assert not (root/'other'/'runs'/'2026-11_ru_v1'/'planning_period.json').exists()
  browser.close()
finally:
 s.shutdown(); s.server_close(); thread.join()
"""
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], capture_output=True,
                            text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stderr
