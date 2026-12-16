"""Период планирования конкретного запуска и его явные пределы."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from produce.core.errors import FileFormatError, RunError
from produce.core.files import read_json

FILE = "planning_period.json"
DURATIONS = (7, 14, 30, 90)


@dataclass(frozen=True)
class PlanningPeriod:
    days: int
    start_date: date | None
    minimum: int
    maximum: int

    @property
    def end_date(self) -> date | None:
        return self.start_date + timedelta(days=self.days - 1) if self.start_date else None


def parse(data: object) -> PlanningPeriod:
    """Проверяет пользовательский выбор без записи на диск."""
    try:
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError
        days = data.get("days")
        minimum, maximum = data.get("min_items"), data.get("max_items")
        confirmed = data.get("week_confirmed")
        if type(days) is not int or days not in DURATIONS:
            raise ValueError
        if type(minimum) is not int or type(maximum) is not int or not 0 <= minimum <= maximum:
            raise ValueError
        if type(confirmed) is not bool or (days == 7 and not confirmed):
            raise ValueError
        raw_date = data.get("start_date")
        if not isinstance(raw_date, str):
            raise TypeError
        start = date.fromisoformat(raw_date)
        if start.isoformat() != raw_date:
            raise ValueError
        start + timedelta(days=days - 1)
        return PlanningPeriod(days, start, minimum, maximum)
    except (FileFormatError, TypeError, ValueError, OverflowError) as exc:
        raise RunError("Период планирования не задан или повреждён. Проверьте дату, срок и пределы; "
                       "для недели требуется подтверждение. Данные не изменены") from exc


def read(run) -> PlanningPeriod | None:
    """Читает явный период; отсутствие файла означает прежний месячный режим."""
    path = run.path / FILE
    if not path.exists():
        return None
    try:
        data = read_json(path)
    except FileFormatError as exc:
        raise RunError("Период планирования повреждён. Данные не изменены") from exc
    return parse(data)


def load(run, settings: dict) -> PlanningPeriod:
    """Возвращает явный период или прежние месячные пределы без пересчёта."""
    explicit = read(run)
    if explicit is not None:
        return explicit
    from produce.core.plan import limits_from
    minimum, maximum = limits_from(settings)
    return PlanningPeriod(30, None, minimum, maximum)


def check_document_dates(fields: dict[str, str], period: PlanningPeriod, filename: str) -> list[str]:
    """Сверяет явно показанные даты документа с выбранным периодом."""
    value = fields.get("Период", "")
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})\s*[—–-]\s*(\d{4}-\d{2}-\d{2})", value)
    expected_start = period.start_date.isoformat()
    expected_end = period.end_date.isoformat()
    if not match or match.groups() != (expected_start, expected_end):
        return [f"`{filename}`, вверху файла: поле «Период» должно быть «{expected_start} — {expected_end}»"]
    return []


def week_bounds(period: PlanningPeriod, number: int) -> tuple[date, date]:
    """Даты календарного блока в пределах выбранного числа дней."""
    start = period.start_date + timedelta(days=(number - 1) * 7)
    return start, min(start + timedelta(days=6), period.end_date)
