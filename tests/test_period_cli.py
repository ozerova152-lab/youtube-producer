"""Проверка выбора периода через действующие команды проекта."""
import json
import shutil

from typer.testing import CliRunner

from conftest import DEMO
from produce.cli import app


def invoke(channel, *args):
    return CliRunner().invoke(app, ['--channel', str(channel), *args, '--segment', 'ru'])


def test_strategy_and_plan_use_explicit_period(channel, monkeypatch):
    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    monkeypatch.delenv('YOUTUBE_API_KEY', raising=False)
    assert invoke(channel, 'import', str(DEMO / 'import_comments.json')).exit_code == 0
    assert invoke(channel, 'virals').exit_code == 0
    run = channel / 'runs' / '2026-10_ru_v1'
    shutil.copy(DEMO / 'expected' / 'analysis.md', run / 'analysis.md')
    period = {'version': 1, 'days': 7, 'start_date': '2026-10-27',
              'min_items': 1, 'max_items': 1, 'week_confirmed': True}
    (run / 'planning_period.json').write_text(json.dumps(period), encoding='utf-8')
    text = (DEMO / 'expected' / 'strategy.md').read_text(encoding='utf-8').replace('- Запуск: 2026-10, сегмент ru', '- Запуск: 2026-10, сегмент ru\n- Период: 2026-10-27 — 2026-11-02')
    for old, new in [('Длинные видео в месяц', 'Длинные видео за период'),
                     ('Shorts в месяц', 'Shorts за период'),
                     ('Посты в Сообществе в месяц', 'Посты в Сообществе за период'),
                     ('Роликов в месяц', 'Роликов за период')]:
        text = text.replace(old, new)
    text = (text.replace('Длинные видео за период: 4', 'Длинные видео за период: 1')
            .replace('Shorts за период: 2', 'Shorts за период: 0')
            .replace('Посты в Сообществе за период: 4', 'Посты в Сообществе за период: 0')
            .replace('Роликов за период: 6', 'Роликов за период: 1'))
    (run / 'strategy.md').write_text(text, encoding='utf-8')
    checked = invoke(channel, 'check-files', '--step', 'strategy')
    assert checked.exit_code == 0, checked.output
    assert 'черновик' in checked.output
    period['week_confirmed'] = False
    (run / 'planning_period.json').write_text(json.dumps(period), encoding='utf-8')
    denied = invoke(channel, 'check-files', '--step', 'strategy')
    assert denied.exit_code == 1 and 'подтверждение' in denied.output


def test_week_period_is_used_by_cli_plan_and_old_limits_do_not_leak(channel, monkeypatch):
    monkeypatch.setenv('PRODUCE_NOW', '2026-10-27')
    monkeypatch.delenv('YOUTUBE_API_KEY', raising=False)
    assert invoke(channel, 'import', str(DEMO / 'import_comments.json')).exit_code == 0
    assert invoke(channel, 'virals').exit_code == 0
    run = channel / 'runs' / '2026-10_ru_v1'
    shutil.copy(DEMO / 'expected' / 'analysis.md', run / 'analysis.md')
    (run / 'planning_period.json').write_text(json.dumps({
        'version': 1, 'days': 7, 'start_date': '2026-10-27',
        'min_items': 1, 'max_items': 1, 'week_confirmed': True,
    }), encoding='utf-8')
    text = (DEMO / 'expected' / 'strategy.md').read_text(encoding='utf-8').replace('- Запуск: 2026-10, сегмент ru', '- Запуск: 2026-10, сегмент ru\n- Период: 2026-10-27 — 2026-11-02')
    for old, new in [('Длинные видео в месяц: 4', 'Длинные видео за период: 1'),
                     ('Shorts в месяц: 2', 'Shorts за период: 0'),
                     ('Посты в Сообществе в месяц: 4', 'Посты в Сообществе за период: 0'),
                     ('Роликов в месяц: 6', 'Роликов за период: 1')]:
        text = text.replace(old, new)
    text = text.replace('Статус: черновик', 'Статус: утверждена', 1)
    (run / 'strategy.md').write_text(text, encoding='utf-8')
    checked = invoke(channel, 'check-files', '--step', 'strategy')
    assert checked.exit_code == 0, checked.output
    (run / 'briefs').mkdir(exist_ok=True)
    brief = (DEMO / 'expected' / 'briefs' / '01.md').read_text(encoding='utf-8')
    (run / 'briefs' / '01.md').write_text(brief, encoding='utf-8')
    checked = invoke(channel, 'check-files', '--step', 'briefs')
    assert checked.exit_code == 0, checked.output
    (run / 'briefs' / '01.md').write_text(brief.replace('- Статус:\n', '- Статус: принят\n', 1), encoding='utf-8')
    (run / 'plan.md').write_text(
        '# План на неделю\n- Запуск: 2026-10, сегмент ru\n- Принятых брифов: 1\n'
        '- Пределы за период: 1–1\n- Период: 2026-10-27 — 2026-11-02\n\n## Неделя 1 (2026-10-27 — 2026-11-02)\n'
        '- Бриф 1 (длинное видео): «Нейросеть для таблиц без формул» — `briefs/01.md`\n',
        encoding='utf-8',
    )
    checked = invoke(channel, 'check-files', '--step', 'plan')
    assert checked.exit_code == 0, checked.output
    assert 'План готов' in checked.output
    assert '1–1' in checked.output
