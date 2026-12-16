import subprocess
import sys


def test_niche_summary_separates_findings_from_analytics(tmp_path):
    script = r"""
import json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1]); run=root/'demo'/'runs'/'2026-10_ru_v1'; run.mkdir(parents=True)
(run/'run.json').write_text(json.dumps({'stage':'ниша готова'},ensure_ascii=False))
(run/'niche.md').write_text('# Ниша\n## Темы\n### Тема 1: Практика\n- Что объединяет: Показывать результат и пример.\n## Форматы\n- Shorts (до 3 минут): 5\n## Повторяющиеся каналы\nНет',encoding='utf-8')
(run/'report.md').write_text('# Отчёт\n- Видео: 120',encoding='utf-8')
server=BoardServer(BoardStore(root),0); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(); page=browser.new_page(viewport={'width':375,'height':800}); page.goto(f'http://127.0.0.1:{server.server_port}/',wait_until='networkidle')
  page.get_by_role('button',name='Ниша',exact=True).click()
  assert page.get_by_text('Показывать результат и пример.',exact=False).count()
  assert page.get_by_text('короче трёх минут',exact=False).count()
  assert page.get_by_text('недостаточно данных',exact=False).count()
  assert not page.get_by_text('Видео: 120',exact=False).count()
  assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
  page.get_by_role('button',name='Аналитика ниши',exact=True).click()
  assert page.get_by_text('Видео: 120',exact=False).count()
  browser.close()
finally: server.shutdown(); server.server_close(); thread.join()
"""
    result=subprocess.run([sys.executable,'-c',script,str(tmp_path)],capture_output=True,text=True,timeout=90,check=False)
    assert result.returncode == 0, result.stderr


def test_explicit_niche_summary_and_hypotheses_are_visible_without_opening_raw_file(tmp_path):
    script = r"""
import json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from produce.board import BoardServer, BoardStore
root=Path(sys.argv[1]); run=root/'demo'/'runs'/'2026-10_ru_v1'; run.mkdir(parents=True)
(run/'run.json').write_text(json.dumps({'stage':'ниша готова'},ensure_ascii=False),encoding='utf-8')
(run/'niche.md').write_text('# Ниша\n## Темы\n### Тема 1\n- Что объединяет: Уроки.\n'
'## Сводка и позиционирование\n- Период наблюдения: ноябрь\n- Источники: report.md\n'
'- О чём ниша: инструменты ИИ\n- Что показала выборка: примеры интересны\n'
'- Ограничения данных: рост неизвестен\n### Гипотеза 1: Разбор задач\n'
'- Предложение: Обучать новичков\n- Основание: video123\n- Для кого и зачем: для авторов\n'
'### Гипотеза 2: Проверка ошибок\n- Предложение: Сравнить результаты\n'
'- Основание: video456\n- Для кого и зачем: для начинающих\n'
'## Другой раздел\n- Не выводить: Скрытый текст\n',encoding='utf-8')
(run/'report.md').write_text('# Отчёт\n- Просмотры: 120',encoding='utf-8')
server=BoardServer(BoardStore(root),0); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(); page=browser.new_page(viewport={'width':375,'height':800})
  page.goto(f'http://127.0.0.1:{server.server_port}/',wait_until='networkidle')
  page.get_by_role('button',name='Ниша',exact=True).click()
  for value in ('ноябрь','инструменты ИИ','примеры интересны','рост неизвестен',
                'Разбор задач','Обучать новичков','video123','Проверка ошибок','Сравнить результаты','video456'):
   assert page.get_by_text(value,exact=False).first.is_visible(),value
  assert not page.get_by_text('Скрытый текст',exact=False).first.is_visible()
  assert not page.get_by_text('Просмотры: 120',exact=False).count()
  assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
  page.get_by_role('button',name='Аналитика ниши',exact=True).click()
  assert page.get_by_text('Просмотры: 120',exact=False).count()
  assert not page.get_by_text('Обучать новичков',exact=False).count()
  browser.close()
finally:
 server.shutdown(); server.server_close(); thread.join()
"""
    result=subprocess.run([sys.executable,'-c',script,str(tmp_path)],capture_output=True,text=True,timeout=90,check=False)
    assert result.returncode == 0, result.stderr
