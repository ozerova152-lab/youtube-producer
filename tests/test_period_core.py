import json

import pytest

from produce.core import planning_period
from produce.core.errors import RunError
from produce.core.runs import Run


def make_run(tmp_path):
    return Run(tmp_path, {'stage': 'настроен'})


def test_old_run_uses_monthly_limits(tmp_path):
    run = make_run(tmp_path)
    assert planning_period.load(run, {'publishing': {'min_videos_per_month': 2, 'max_videos_per_month': 8}}).days == 30


@pytest.mark.parametrize('days', [7, 14, 30, 90])
def test_period_uses_explicit_limits(tmp_path, days):
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({'version': 1, 'days': days, 'start_date': '2026-11-27', 'min_items': 1, 'max_items': 3, 'week_confirmed': True}))
    period = planning_period.load(run, {})
    assert (period.days, period.minimum, period.maximum) == (days, 1, 3)


def test_week_requires_explicit_confirmation(tmp_path):
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({'version': 1, 'days': 7, 'start_date': '2026-11-27', 'min_items': 1, 'max_items': 3, 'week_confirmed': False}))
    with pytest.raises(RunError):
        planning_period.load(run, {})


def test_strategy_validates_period_based_format_fields(tmp_path):
    from pathlib import Path

    from produce.core import strategy
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({'version': 1, 'days': 14, 'start_date': '2026-11-27', 'min_items': 1, 'max_items': 10, 'week_confirmed': False}))
    sample = Path('examples/demo/expected/strategy.md').read_text().replace('- Запуск: 2026-10, сегмент ru', '- Запуск: 2026-10, сегмент ru\n- Период: 2026-11-27 — 2026-12-10')
    for old, new in [('Длинные видео в месяц', 'Длинные видео за период'), ('Shorts в месяц', 'Shorts за период'), ('Посты в Сообществе в месяц', 'Посты в Сообществе за период'), ('Роликов в месяц', 'Роликов за период')]:
        sample = sample.replace(old, new)
    (tmp_path / 'strategy.md').write_text(sample)
    status, problems = strategy.check(run)
    assert status == 'черновик'
    assert problems == []
    assert strategy.format_counts(run) is not None


def test_period_limits_override_only_when_explicit(tmp_path):
    from produce.core import plan
    run = make_run(tmp_path)
    settings = {'publishing': {'min_videos_per_month': 2, 'max_videos_per_month': 8}}
    assert plan.limits_from(settings, run) == (2, 8)
    (tmp_path / 'planning_period.json').write_text(json.dumps({'version': 1, 'days': 90, 'start_date': '2026-11-27', 'min_items': 4, 'max_items': 9, 'week_confirmed': False}))
    assert plan.limits_from(settings, run) == (4, 9)


@pytest.mark.parametrize('change', [
    {'days': True}, {'days': 15}, {'start_date': '2026-02-30'},
    {'start_date': '20261127'}, {'min_items': True}, {'min_items': -1},
    {'min_items': 4, 'max_items': 3}, {'week_confirmed': 'yes'},
    {'version': True},
])
def test_invalid_period_fails_without_writing(tmp_path, change):
    run = make_run(tmp_path)
    value = {'version': 1, 'days': 14, 'start_date': '2026-11-27',
             'min_items': 1, 'max_items': 3, 'week_confirmed': False}
    value.update(change)
    path = tmp_path / 'planning_period.json'
    path.write_text(json.dumps(value))
    before = path.read_bytes()
    with pytest.raises(RunError):
        planning_period.read(run)
    assert path.read_bytes() == before


def test_period_end_is_inclusive_across_new_year(tmp_path):
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({
        'version': 1, 'days': 14, 'start_date': '2026-12-25',
        'min_items': 0, 'max_items': 3, 'week_confirmed': False,
    }))
    assert planning_period.read(run).end_date.isoformat() == '2027-01-07'


def test_unconfirmed_week_blocks_approved_strategy(tmp_path):
    from produce.core import strategy
    run = make_run(tmp_path)
    (tmp_path / 'strategy.md').write_text('Статус: утверждена\n')
    (tmp_path / 'planning_period.json').write_text(json.dumps({
        'version': 1, 'days': 7, 'start_date': '2026-11-27',
        'min_items': 1, 'max_items': 3, 'week_confirmed': False,
    }))
    assert strategy.gate(run)


def test_week_plan_rejects_second_week(tmp_path):
    from produce.core import plan
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({
        'version': 1, 'days': 7, 'start_date': '2026-11-27',
        'min_items': 0, 'max_items': 3, 'week_confirmed': True,
    }))
    (tmp_path / 'plan.md').write_text(
        '# План\n- Запуск: 2026-11, сегмент ru\n- Принятых брифов: 0\n'
        '- Пределы за период: 0–3\n\n## Неделя 1\n\n'
        '- Бриф 1 (длинное видео): «Тема» — `briefs/01.md`\n\n'
        '## Неделя 2\n\n- Бриф 2 (длинное видео): «Тема» — `briefs/02.md`\n',
        encoding='utf-8',
    )
    assert any('за выбранный период' in problem for problem in plan.check_plan(run, [], 0, 3))


def test_strategy_period_rejects_total_outside_selected_bounds(tmp_path):
    from pathlib import Path

    from produce.core import strategy
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({'version': 1, 'days': 7, 'start_date': '2026-11-27', 'min_items': 1, 'max_items': 1, 'week_confirmed': True}))
    sample = Path('examples/demo/expected/strategy.md').read_text()
    for old, new in [('Длинные видео в месяц', 'Длинные видео за период'), ('Shorts в месяц', 'Shorts за период'), ('Посты в Сообществе в месяц', 'Посты в Сообществе за период'), ('Роликов в месяц', 'Роликов за период')]:
        sample = sample.replace(old, new)
    sample = sample.replace('- Запуск: 2026-10, сегмент ru', '- Запуск: 2026-10, сегмент ru\n- Период: 2026-11-27 — 2026-12-03')
    (tmp_path / 'strategy.md').write_text(sample)
    assert any('пределы периода' in p for p in strategy.check(run)[1])


def test_period_dates_required_and_match_for_strategy_and_plan(tmp_path):
    from pathlib import Path

    from produce.core import plan, strategy
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({'version': 1, 'days': 7, 'start_date': '2026-11-27', 'min_items': 1, 'max_items': 12, 'week_confirmed': True}))
    sample = Path('examples/demo/expected/strategy.md').read_text()
    for old, new in [('Длинные видео в месяц', 'Длинные видео за период'), ('Shorts в месяц', 'Shorts за период'), ('Посты в Сообществе в месяц', 'Посты в Сообществе за период'), ('Роликов в месяц', 'Роликов за период')]: sample = sample.replace(old, new)
    (tmp_path / 'strategy.md').write_text(sample)
    assert any('Период' in p for p in strategy.check(run)[1])
    (tmp_path / 'plan.md').write_text('# План\n- Запуск: 2026-11, сегмент ru\n- Принятых брифов: 0\n- Пределы за период: 1–12\n- Период: 2026-11-27 — 2026-12-04\n\n## Неделя 1\n\n- Бриф 1 (длинное видео): «Тема» — `briefs/01.md`\n')
    assert any('Период' in p for p in plan.check_plan(run, [], 1, 12))


def test_plan_shows_exact_partial_last_week_dates(tmp_path):
    from produce.core import plan
    run = make_run(tmp_path)
    (tmp_path / 'planning_period.json').write_text(json.dumps({
        'version': 1, 'days': 30, 'start_date': '2026-11-27',
        'min_items': 0, 'max_items': 10, 'week_confirmed': False,
    }))
    path = tmp_path / 'plan.md'
    path.write_text('# План\n- Запуск: 2026-11, сегмент ru\n- Принятых брифов: 0\n'
                    '- Пределы за период: 0–10\n- Период: 2026-11-27 — 2026-12-26\n\n'
                    '## Неделя 1 (2026-11-27 — 2026-12-03)\n- Бриф 1 (длинное видео): «Тема» — `briefs/01.md`\n\n'
                    '## Неделя 2 (2026-12-04 — 2026-12-10)\n- Бриф 2 (длинное видео): «Тема» — `briefs/02.md`\n\n'
                    '## Неделя 3 (2026-12-11 — 2026-12-17)\n- Бриф 3 (длинное видео): «Тема» — `briefs/03.md`\n\n'
                    '## Неделя 4 (2026-12-18 — 2026-12-24)\n- Бриф 4 (длинное видео): «Тема» — `briefs/04.md`\n\n'
                    '## Неделя 5 (2026-12-25 — 2026-12-31)\n- Бриф 5 (длинное видео): «Тема» — `briefs/05.md`\n', encoding='utf-8')
    problems = plan.check_plan(run, [], 0, 10)
    assert any('2026-12-25 — 2026-12-26' in x for x in problems)
    text = path.read_text(encoding='utf-8').replace('2026-12-25 — 2026-12-31', '2026-12-25 — 2026-12-26')
    path.write_text(text, encoding='utf-8')
    assert not any('укажите даты' in x for x in plan.check_plan(run, [], 0, 10))
