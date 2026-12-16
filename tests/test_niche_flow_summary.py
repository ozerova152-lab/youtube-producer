"""Сводка ниши добавляется к прежнему формату без поломки проверки."""

import json
import shutil

from typer.testing import CliRunner

from conftest import DEMO
from produce.cli import app


def test_niche_summary_does_not_break_existing_check(channel, monkeypatch):
    monkeypatch.setenv("PRODUCE_NOW", "2026-10-27")
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    cli = CliRunner()
    def call(*args):
        return cli.invoke(app, ["--channel", str(channel), *args, "--segment", "ru"])

    for args in (("import", str(DEMO / "import_comments.json")), ("virals",)):
        result = call(*args)
        assert result.exit_code == 0, result.output
    run = channel / "runs" / "2026-10_ru_v1"
    for name in ("analysis.md", "niche.md", "candidates.md"):
        shutil.copy(DEMO / "expected" / name, run / name)
    niche = run / "niche.md"
    with niche.open("a", encoding="utf-8") as file:
        file.write("\n## Сводка и позиционирование\n\n- Период наблюдения: неизвестен\n"
                   "- Источники: report.md\n- О чём ниша: практика ИИ\n"
                   "- Что показала выборка: есть обучающие ролики\n"
                   "- Ограничения данных: нет сопоставимых периодов\n\n"
                   "### Гипотеза 1: обучение\n\n- Предложение: показывать примеры\n"
                   "- Основание: report.md\n- Для кого и зачем: для начинающих\n")
    result = call("check-files")
    assert result.exit_code == 0, result.output
    assert json.loads((run / "run.json").read_text(encoding="utf-8"))["stage"] == "ниша готова"
