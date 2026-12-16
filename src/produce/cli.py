"""Тонкий интерфейс: разбирает аргументы, вызывает ядро, печатает по-русски."""

import getpass
import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from produce.core import analysis as analyzing
from produce.core import briefs as briefing
from produce.core import collect as collecting
from produce.core import comments as commenting
from produce.core import covers as covering
from produce.core import history, importing, quota, report, runs
from produce.core import niche as niching
from produce.core import overview as overviewing
from produce.core import plan as planning
from produce.core import strategy as strategizing
from produce.core import virals as finding
from produce.core.errors import KeyMissingError, ProduceError, QuotaExceededError, RunError
from produce.core.settings import (
    apply_fixed_date,
    get_segment,
    list_segments,
    load_api_key,
    load_settings,
    my_channel_id,
    read_env_key,
    save_api_key,
)
from produce.core.text import plural
from produce.core.youtube import YouTubeApi

# Локальные переменные в трейсбэке не показываем: в них бывает ключ YouTube.
app = typer.Typer(
    add_completion=False,
    help="AI-продюсер YouTube-канала",
    pretty_exceptions_show_locals=False,
)


def _channel_name(channel: Path) -> str | None:
    try:
        return str(load_settings(channel)["channel"]["name"])
    except (ProduceError, KeyError, TypeError):
        return None


def _refresh_overview(channel: Path, run: runs.Run) -> None:
    """Обновляет `00-overview.md` после шага. Обзор вспомогательный: его сбой команду не роняет."""
    try:
        overviewing.write(run, _channel_name(channel))
    except Exception:  # noqa: BLE001, S110 - обзор вспомогательный, детали (там бывают данные) не печатаем
        pass


def _fail(err: ProduceError) -> typer.Exit:
    typer.echo(str(err))
    return typer.Exit(code=1)


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    channel: Annotated[Path, typer.Option(help="Папка канала с settings.yaml")] = Path("data/default"),
) -> None:
    ctx.obj = channel
    try:
        ctx.meta["fixed_date"], warning = apply_fixed_date(channel)
    except ProduceError as err:
        raise _fail(err) from err
    if warning:
        typer.echo(warning, err=True)  # в stderr: stdout команд (segments и др.) читают построчно
    if ctx.invoked_subcommand is not None:
        return
    try:
        settings = load_settings(channel)
    except ProduceError as err:
        raise _fail(err) from err
    segments = ", ".join(str(s["id"]) for s in list_segments(settings))
    typer.echo(f"Канал: {settings['channel']['name']}. Сегменты: {segments}")


def _stdin_is_tty() -> bool:
    """Отдельной функцией, чтобы автотесты её подменяли."""
    return sys.stdin.isatty()


@app.command(name="add-key")
def add_key(
    env_file: Annotated[Path, typer.Option(help="Куда записать ключ YouTube")] = Path(".env"),
) -> None:
    """Спросить ключ YouTube со скрытым вводом и записать в `.env` (права только для владельца)."""
    if not _stdin_is_tty():
        # Без терминала ввод был бы виден агенту и попал бы в разговор.
        typer.echo(
            "Ключ вводят в обычном терминале: откройте окно терминала в папке проекта "
            "и выполните `make add-key`. Ключ не записан"
        )
        raise typer.Exit(code=1)
    if read_env_key(env_file) is not None and not typer.confirm(
        f"Ключ уже записан в {env_file}. Заменить?", default=False
    ):
        typer.echo("Ключ не изменён")
        return
    try:
        first = getpass.getpass("Вставьте ключ YouTube (при вводе ничего не видно, это нормально): ")
        second = getpass.getpass("Повторите ключ: ")
    except (KeyboardInterrupt, EOFError):
        typer.echo("Ввод отменён, ключ не записан")
        raise typer.Exit(code=1) from None
    if first != second:
        typer.echo("Два ввода не совпали, ключ не записан. Запустите команду ещё раз")
        raise typer.Exit(code=1)
    try:
        save_api_key(first, env_file)
    except ProduceError as err:
        raise _fail(err) from err
    except OSError:
        # Текст системной ошибки не печатаем: в нём бывает путь, а при сбое лучше не рисковать значением.
        typer.echo(f"Не удалось записать {env_file}. Ключ не записан")
        raise typer.Exit(code=1) from None
    typer.echo(
        f"Ключ записан в {env_file}. Права: только для владельца. "
        "Значение не показывается и нигде, кроме этого файла, не сохраняется"
    )


@app.command()
def segments(ctx: typer.Context) -> None:
    """Показать сегменты из settings.yaml."""
    try:
        settings = load_settings(ctx.obj)
    except ProduceError as err:
        raise _fail(err) from err
    for s in list_segments(settings):
        typer.echo(f"{s['id']}: регион {s.get('region', '—')}, язык {s.get('language', '—')}")


@app.command()
def start(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; без флага спросим")] = None,
    brief_lang: Annotated[str | None, typer.Option(help="Язык брифа; без флага спросим")] = None,
    month: Annotated[str | None, typer.Option(help="Месяц ГГГГ-ММ; по умолчанию текущий")] = None,
    new_version: Annotated[bool, typer.Option(help="Прямая просьба: создать новую версию")] = False,
) -> None:
    """Найти или создать запуск месяца и сегмента."""
    if ctx.meta.get("fixed_date"):
        typer.echo(
            f"Дата зафиксирована для демо: {ctx.meta['fixed_date']} "
            "(строка `fixed_date` в settings.yaml; для своего канала удалите её)"
        )
    try:
        settings = load_settings(ctx.obj)
        ids = [str(s["id"]) for s in list_segments(settings)]
        if segment is None:
            segment = typer.prompt(f"Сегменты: {', '.join(ids)}. Какой берём?")
        seg = get_segment(settings, segment)
        seg_lang = str(seg.get("language", "ru"))
        if brief_lang is None:
            brief_lang = typer.prompt(
                f"Язык брифа: язык сегмента ({seg_lang}) или русский (ru)?", default=seg_lang
            )
        if brief_lang not in {seg_lang, "ru"}:
            raise RunError(f"Язык брифа «{brief_lang}» не подходит: можно {seg_lang} или ru")
        month = month or runs.current_month(collecting.now().date())
        previous = runs.list_runs(ctx.obj, month, segment)
        if not previous:
            typer.echo(f"За {month} для сегмента {segment} ещё нет запуска. Создаю…")
        elif new_version:
            typer.echo(
                f"В этом месяце уже есть v{previous[-1].data['version']}: "
                "создаю новую версию, кэш копирую, квота не тратится"
            )
        result = runs.start_run(ctx.obj, month, segment, brief_lang, new_version)
    except ProduceError as err:
        raise _fail(err) from err
    data = result.run.data
    if result.action in ("created", "new_version"):  # «продолжить» папку не трогает
        _refresh_overview(ctx.obj, result.run)
    if result.action == "ask_new_version":
        v = data["version"]
        typer.echo(
            f"В этом месяце уже есть v{v}, план готов. Создать новую версию v{v + 1}? "
            "Кэш скопируется, квота не тратится. Напишите «да», и я создам"
        )
    elif result.action == "resume":
        typer.echo(
            f"Запуск {data['month']}, {data['segment']}, v{data['version']}. "
            f"Этап: {data['stage']}. Продолжить?"
        )
    else:
        typer.echo(f"Запуск {result.run.path.name} создан. Этап: {data['stage']}")
        typer.echo(history.summary(ctx.obj, segment, result.run))


def _num(n: int) -> str:
    return f"{n:,}".replace(",", " ")


@app.command()
def collect(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
    confirm: Annotated[bool, typer.Option(help="Слово человека получено: идти за данными")] = False,
    env_file: Annotated[Path, typer.Option(help="Файл с ключом YouTube")] = Path(".env"),
) -> None:
    """Оценить квоту (без флага) или собрать данные YouTube (`--confirm`)."""
    try:
        _collect(ctx.obj, segment, confirm, env_file)
    except ProduceError as err:
        raise _fail(err) from err


def _collect(channel: Path, segment_id: str | None, confirm: bool, env_file: Path) -> None:
    settings = load_settings(channel)
    ids = [str(s["id"]) for s in list_segments(settings)]
    if segment_id is None:
        if len(ids) != 1:
            raise RunError(f"Укажите сегмент: --segment ({', '.join(ids)})")
        segment_id = ids[0]
    segment = get_segment(settings, segment_id)
    from produce.board import BoardError, BoardStore
    from produce.core import competitor_resolution, selected_channels

    store = BoardStore(channel.resolve().parent)
    try:
        selected = store.selected_competitors(channel.resolve().name)
    except BoardError as exc:
        raise RunError(str(exc)) from exc
    selected_ids = [item["id"] for item in selected["channels"] if item.get("id")]
    pending_units = competitor_resolution.estimate_resolution(selected["channels"])
    plan = collecting.make_plan(settings, segment, selected_competitors=selected_ids)

    key = load_api_key(env_file)
    if key is None:
        raise KeyMissingError(
            "Ключа YouTube нет. Можно (1) получить бесплатный ключ: шаги в README, "
            "и записать его командой `make add-key`, "
            "или (2) загрузить видео из файла CSV/JSON. Что выбираете?"
        )

    month = runs.current_month(collecting.now().date())
    existing = runs.list_runs(channel, month, segment_id)
    run = existing[-1] if existing else runs.start_run(
        channel, month, segment_id, str(segment.get("language", "ru"))).run
    cache = collecting.Cache(run.path / "cache")
    ledger = quota.ledger_path(channel)

    typer.echo("Считаю расход квоты…")
    est = collecting.estimate(plan, cache)
    # Each unresolved handle may need lookup, channel metadata, uploads and video details.
    # This intentionally overestimates overlaps and batching before the IDs are known.
    extra_units = pending_units * 4
    estimated_total = est.total + extra_units
    available = quota.remaining_today(ledger)
    runs.advance_stage(run, "оценка квоты")
    _refresh_overview(channel, run)
    if estimated_total > available:
        runs.set_awaiting(run, False)
        raise ProduceError(
            f"Нужно ~{_num(estimated_total)}, доступно {_num(available)}. "
            "Продолжим завтра, прогресс сохранится"
        )
    if not confirm:
        if selected["revision"] is not None:
            run.data["competitor_estimate"] = {"revision": selected["revision"], "total": estimated_total}
        else:
            run.data.pop("competitor_estimate", None)
        runs.set_awaiting(run, True)
        if pending_units:
            typer.echo(f"Нужно проверить ссылок: {pending_units} канал(ов); проверка включена в оценку.")
        typer.echo(
            f"Расход: ~{_num(estimated_total)} из {_num(quota.DAILY_LIMIT)} единиц "
            f"({est.searches} {plural(est.searches, 'поиск', 'поиска', 'поисков')}, "
            f"{est.requests + extra_units} {plural(est.requests + extra_units, 'запрос', 'запроса', 'запросов')}; "
            f"в сумму входит до {est.comment_units} на комментарии залётов). "
            "На сегодня хватает. Запускаем сбор?"
        )
        typer.echo("Жду вашего «да».")
        return

    previous_estimate = run.data.get("competitor_estimate")
    if ((selected["revision"] is not None or previous_estimate is not None)
            and (not isinstance(previous_estimate, dict) or not run.data.get("awaiting_confirmation")
                 or previous_estimate.get("revision") != selected["revision"]
                 or previous_estimate.get("total") != estimated_total)):
        runs.set_awaiting(run, False)
        raise RunError("Список каналов или оценка изменились. Запустите оценку квоты заново и подтвердите её")
    runs.set_awaiting(run, False)
    api = YouTubeApi(key, on_request=lambda cost: runs.record_usage(run, cost, 1, ledger))
    try:
        if pending_units:
            current_revision = selected["revision"]

            def save_result(result: dict) -> None:
                nonlocal current_revision
                if result["status"] == "provided_id":
                    return
                try:
                    current_revision = store.save_competitor_resolutions(
                        channel.resolve().name, [result], current_revision)["revision"]
                except BoardError as exc:
                    raise RunError(str(exc)) from exc

            resolved = competitor_resolution.resolve_selected(
                selected["channels"], api, confirmed=True, available_units=available,
                on_result=save_result)
            missing = [item for item in resolved["channels"] if item["status"] == "not_found"]
            if missing:
                raise RunError(f"YouTube не нашёл каналов: {len(missing)}. Проверьте ссылки на доске и повторите оценку")
            selected_ids = [item["id"] for item in resolved["channels"] if item["id"]]
            plan = collecting.make_plan(settings, segment, selected_competitors=selected_ids)
        summary = collecting.collect(run, plan, api, cache,
                                     progress=lambda text: typer.echo(f"Собираю: {text}…"))
        if selected["revision"] is not None or (run.path / selected_channels.FILE).exists():
            if pending_units:
                # Use the exact notes and references approved before this collection,
                # with IDs resolved during it; later UI changes belong to a later run.
                selected_for_run = resolved["channels"]
            else:
                selected_for_run = selected["channels"]
            snapshot = selected_channels.write_snapshot(run.path, selected_for_run, cache, collecting.now())
            unavailable = sum(item["status"] == "unavailable" for item in snapshot)
            if unavailable:
                typer.echo(f"Внимание: выбранных каналов недоступно: {unavailable}. Проверьте ссылки и доступность.")
    except QuotaExceededError:
        # До завтра квота считается потраченной: повторный запуск сегодня не стучится зря.
        quota.mark_exhausted(ledger)
        raise
    runs.advance_stage(run, "собрано")
    runs.mark_collected(run)
    _refresh_overview(channel, run)
    typer.echo(
        f"Собрано: {summary.videos} видео, {summary.channels} "
        f"{plural(summary.channels, 'канал', 'канала', 'каналов')}. "
        f"Расход: {_num(summary.quota_spent)} ед. Обращений: {summary.requests}. "
        f"Неполные данные: {summary.incomplete} видео"
    )


@app.command(name="import")
def import_command(
    ctx: typer.Context,
    file: Annotated[Path, typer.Argument(help="Файл CSV или JSON, формат в docs/import-format.md")],
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
) -> None:
    """Загрузить видео и каналы из файла (без ключа YouTube, без обращений к сети)."""
    try:
        _import(ctx.obj, file, segment)
    except ProduceError as err:
        raise _fail(err) from err


def _import(channel: Path, file: Path, segment_id: str | None) -> None:
    settings = load_settings(channel)
    ids = [str(s["id"]) for s in list_segments(settings)]
    if segment_id is None:
        if len(ids) != 1:
            raise RunError(f"Укажите сегмент: --segment ({', '.join(ids)})")
        segment_id = ids[0]
    segment = get_segment(settings, segment_id)
    minimum = int((settings.get("thresholds") or {}).get("min_channel_videos",
                                                          importing.MIN_CHANNEL_VIDEOS))
    # Файл проверяется до создания запуска: неверный файл не оставляет следов.
    mine = my_channel_id(settings)
    importing.parse(file, minimum, mine)
    month = runs.current_month(collecting.now().date())
    existing = runs.list_runs(channel, month, segment_id)
    run = existing[-1] if existing else runs.start_run(
        channel, month, segment_id, str(segment.get("language", "ru"))).run
    result = importing.import_file(run, file, minimum, mine)
    _refresh_overview(channel, run)
    typer.echo(
        f"Загружено: {len(result.videos)} видео, {len(result.channels)} "
        f"{plural(len(result.channels), 'канал', 'канала', 'каналов')}. Обращений к YouTube: 0"
    )
    if result.skipped_channels:
        typer.echo(f"Каналов с менее чем {minimum} роликами: {len(result.skipped_channels)}, "
                   "они пропущены")
    if not result.comments:
        typer.echo("Комментариев нет: причины предположительные, по названиям и описаниям")


@app.command()
def virals(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
) -> None:
    """Найти залёты по кэшу запуска (без сети) и записать `virals.json`."""
    try:
        settings = load_settings(ctx.obj)
        ids = [str(s["id"]) for s in list_segments(settings)]
        if segment is None:
            if len(ids) != 1:
                raise RunError(f"Укажите сегмент: --segment ({', '.join(ids)})")
            segment = ids[0]
        get_segment(settings, segment)
        found = runs.list_runs(ctx.obj, runs.current_month(collecting.now().date()), segment)
        if not found:
            raise RunError(f"Запуска для сегмента {segment} ещё нет: сначала `produce collect`")
        result = finding.find_and_save(found[-1], settings)
        _refresh_overview(ctx.obj, found[-1])
    except ProduceError as err:
        raise _fail(err) from err
    typer.echo(f"Проверено видео: {result['checked']}. Залётов: {len(result['virals'])}")
    for v in result["virals"]:
        typer.echo(f"- {v['title']}: {_num(v['views'])} просмотров, норма {_num(v['norm'])}, "
                   f"{finding.times_text(v)}")
    if not result["virals"]:
        typer.echo("Залётов нет. Ближайшие 5 к порогу:")
        for v in result["nearest"]:
            typer.echo(f"- {v['title']}: {_num(v['views'])} просмотров, норма {_num(v['norm'])}, "
                       f"{finding.times_text(v)}")
        typer.echo("Могу предложить ослабить пороги в `settings.yaml`, "
                   "но менять его вы будете сами")
    if result["skipped"]:
        typer.echo(f"Мало данных: пропущено {len(result['skipped'])} видео")


@app.command(name="report")
def report_command(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
) -> None:
    """Собрать `report.md` запуска."""
    try:
        settings = load_settings(ctx.obj)
        ids = [str(s["id"]) for s in list_segments(settings)]
        if segment is None:
            if len(ids) != 1:
                raise RunError(f"Укажите сегмент: --segment ({', '.join(ids)})")
            segment = ids[0]
        get_segment(settings, segment)
        found = runs.list_runs(ctx.obj, runs.current_month(collecting.now().date()), segment)
        if not found:
            raise RunError(f"Запуска для сегмента {segment} ещё нет: сначала `produce collect`")
        report.write_report(found[-1], my_channel_id(settings))
        _refresh_overview(ctx.obj, found[-1])
        typer.echo(f"Отчёт записан: {found[-1].path / 'report.md'}")
    except ProduceError as err:
        raise _fail(err) from err


def _current_run(channel: Path, segment_id: str | None) -> tuple[dict, dict, runs.Run]:
    """Настройки, сегмент и последний запуск этого месяца; запуска нет — ошибка."""
    settings = load_settings(channel)
    ids = [str(s["id"]) for s in list_segments(settings)]
    if segment_id is None:
        if len(ids) != 1:
            raise RunError(f"Укажите сегмент: --segment ({', '.join(ids)})")
        segment_id = ids[0]
    segment = get_segment(settings, segment_id)
    found = runs.list_runs(channel, runs.current_month(collecting.now().date()), segment_id)
    if not found:
        raise RunError(f"Запуска для сегмента {segment_id} ещё нет: сначала `produce collect`")
    return settings, segment, found[-1]


@app.command()
def comments(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
    confirm: Annotated[bool, typer.Option(help="Слово человека получено: докачивать")] = False,
    env_file: Annotated[Path, typer.Option(help="Файл с ключом YouTube")] = Path(".env"),
) -> None:
    """Оценить расход (без флага) или докачать комментарии залётов (`--confirm`)."""
    try:
        _comments(ctx.obj, segment, confirm, env_file)
    except ProduceError as err:
        raise _fail(err) from err


def _comments(channel: Path, segment_id: str | None, confirm: bool, env_file: Path) -> None:
    settings, _, run = _current_run(channel, segment_id)
    limit, _ = commenting.limits_from(settings)
    ids = commenting.viral_ids(run)
    if not ids:
        raise RunError("Залётов нет: докачивать комментарии не у кого")
    todo = commenting.pending(run, ids)
    if not todo:
        typer.echo("Комментарии залётов уже собраны. Обращений к YouTube: 0")
        return

    key = load_api_key(env_file)
    if key is None:
        if run.data.get("source") == "import" and run.data.get("no_comments"):
            typer.echo("Комментариев нет: причины предположительные, по названиям и описаниям")
            return
        raise KeyMissingError(
            "Ключа YouTube нет. Можно (1) получить бесплатный ключ: шаги в README, "
            "и записать его командой `make add-key`, "
            "или (2) загрузить видео из файла CSV/JSON. Что выбираете?"
        )

    units = commenting.estimate_units(len(todo))
    ledger = quota.ledger_path(channel)
    available = quota.remaining_today(ledger)
    if units > available:
        runs.set_awaiting(run, False)
        raise ProduceError(
            f"Нужно ~{_num(units)}, доступно {_num(available)}. Продолжим завтра, прогресс сохранится"
        )
    if not confirm:
        runs.set_awaiting(run, True)
        typer.echo(f"Комментарии {len(todo)} {plural(len(todo), 'залёт', 'залёта', 'залётов')}: "
                   f"~{_num(units)} ед. Докачать?")
        typer.echo("Жду вашего «да».")
        return

    runs.set_awaiting(run, False)
    api = YouTubeApi(key, on_request=lambda cost: runs.record_usage(run, cost, 1, ledger))
    spent_before = int(run.data["quota_spent"])
    try:
        stored = commenting.fetch(run, api, ids, limit,
                                  progress=lambda text: typer.echo(f"Собираю: {text}…"))
    except QuotaExceededError:
        quota.mark_exhausted(ledger)
        raise QuotaExceededError(
            quota.quota_message(int(run.data["quota_spent"]) - spent_before, units)
        ) from None
    _refresh_overview(channel, run)
    total = sum(len(stored.get(i, [])) for i in ids)
    typer.echo(f"Комментарии собраны: {len(ids)} {plural(len(ids), 'залёт', 'залёта', 'залётов')}, "
               f"{total} комментариев. Расход: {_num(int(run.data['quota_spent']) - spent_before)} ед.")


@app.command()
def later(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
    pick: Annotated[list[int] | None, typer.Option(help="Номер брифа «позже» из списка; можно несколько раз")] = None,
    all_: Annotated[bool, typer.Option("--all", help="Вернуть все брифы «позже»")] = False,
) -> None:
    """Показать историю и вернуть брифы «позже» прошлых запусков сегмента в текущий запуск."""
    try:
        _later(ctx.obj, segment, pick or [], all_)
    except ProduceError as err:
        raise _fail(err) from err


def _later(channel: Path, segment_id: str | None, picks: list[int], everything: bool) -> None:
    settings = load_settings(channel)
    ids = [str(s["id"]) for s in list_segments(settings)]
    if segment_id is None:
        if len(ids) != 1:
            raise RunError(f"Укажите сегмент: --segment ({', '.join(ids)})")
        segment_id = ids[0]
    get_segment(settings, segment_id)
    month = runs.current_month(collecting.now().date())
    current = (runs.list_runs(channel, month, segment_id) or [None])[-1]
    info = history.overview(channel, segment_id, current)
    if not info.runs_count:
        typer.echo(history.MSG_NO_RUNS)
        return
    if not picks and not everything:
        typer.echo(history.summary(channel, segment_id, current))
        for title, items in (("Отклонённые темы", info.rejected), ("Уже предложенные темы", info.proposed)):
            if items:
                typer.echo(f"{title}:")
                for b in items:
                    typer.echo(f"- «{b.title}», {b.month}, `{b.rel}`")
        if not info.later:
            typer.echo("Брифов «позже» нет")
            return
        typer.echo("Брифы «позже»:")
        for n, b in enumerate(info.later, start=1):
            typer.echo(f"{n}. «{b.title}» ({b.kind}), {b.month}, `{b.rel}`")
        typer.echo("Вернуть: `produce later --pick 1 --pick 2` или `--all`. Старые запуски не меняются")
        return
    wanted = list(range(1, len(info.later) + 1)) if everything else picks
    bad = [n for n in wanted if not 1 <= n <= len(info.later)]
    if bad or not wanted:
        raise RunError(f"Нет брифа «позже» под номером {bad[0] if bad else '—'}. "
                       f"Номера: 1–{len(info.later)}" if info.later else "Брифов «позже» нет")
    run = history.require_run(channel, segment_id, month)
    done = history.return_briefs(run, [info.later[n - 1] for n in dict.fromkeys(wanted)])
    _refresh_overview(channel, run)
    for old, target in done:
        typer.echo(f"Бриф «{old.title}» из `{old.rel}` -> `briefs/{target.name}`, статус пустой")
    typer.echo(f"Возвращено брифов: {len(done)}")


def _selected_board_run(channel: Path, segment_id: str | None, run_name: str | None):
    """Resolve an explicitly selected board run, without silently falling back."""
    if run_name is None:
        return _current_run(channel, segment_id)
    from produce.board import BoardError, BoardStore

    channel = Path(channel).resolve()
    try:
        if run_name not in BoardStore(channel.parent).runs(channel.name):
            raise RunError("Выбранный запуск не найден. Обновите доску")
    except BoardError as err:
        raise RunError(str(err)) from err
    run = runs.load_run(channel / "runs" / run_name)
    settings = load_settings(channel)
    selected_segment = run.data.get("segment")
    if not isinstance(selected_segment, str) or (segment_id and segment_id != selected_segment):
        raise RunError("Сегмент запуска не совпадает с выбранным. Обновите доску")
    return settings, get_segment(settings, selected_segment), run


@app.command(name="run-status")
def run_status(
    ctx: typer.Context,
    run_name: Annotated[str, typer.Option("--run", help="Имя запуска на доске")],
    segment: Annotated[str | None, typer.Option(help="Сегмент запуска")] = None,
) -> None:
    """Показать этап выбранного запуска без создания новой версии."""
    try:
        _, _, run = _selected_board_run(ctx.obj, segment, run_name)
        typer.echo(f"Запуск {run.path.name}. Этап: {run.stage}")
    except ProduceError as err:
        raise _fail(err) from err


@app.command(name="ideas-list")
def ideas_list(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент запуска")] = None,
    run_name: Annotated[str | None, typer.Option("--run", help="Имя запуска на доске")] = None,
) -> None:
    """Показать идеи и ревизию для продолжения агентом."""
    from produce.board import BoardError, BoardStore

    try:
        _, _, run = _selected_board_run(ctx.obj, segment, run_name)
        channel = Path(ctx.obj).resolve()
        snapshot = BoardStore(channel.parent).snapshot(channel.name, run.path.name)
        if snapshot["ideas_revision"] is None and (run.path / "ideas.json").exists():
            raise RunError("Файл идей повреждён. Решения не изменены")
        typer.echo(json.dumps({"revision": snapshot["ideas_revision"], "ideas": snapshot["ideas"]},
                              ensure_ascii=False))
    except BoardError as err:
        raise _fail(RunError(str(err))) from err
    except ProduceError as err:
        raise _fail(err) from err


@app.command(name="ideas-save")
def ideas_save(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент запуска")] = None,
    run_name: Annotated[str | None, typer.Option("--run", help="Имя запуска на доске")] = None,
) -> None:
    """Сохранить предложения агента из JSON stdin без изменения решений человека."""
    from produce.board import BoardError, BoardStore

    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or set(payload) != {"revision", "ideas"}:
            raise RunError("Ожидается JSON с полями revision и ideas. Ничего не сохранено")
        _, _, run = _selected_board_run(ctx.obj, segment, run_name)
        problems = strategizing.gate(run)
        if problems:
            raise RunError("\n".join(problems))
        channel = Path(ctx.obj).resolve()
        result = BoardStore(channel.parent).save_ideas(channel.name, run.path.name,
                                                       payload["ideas"], payload["revision"])
        typer.echo(json.dumps(result, ensure_ascii=False))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise _fail(RunError("Не удалось прочитать JSON идей. Ничего не сохранено")) from None
    except BoardError as err:
        raise _fail(RunError(str(err))) from err
    except ProduceError as err:
        raise _fail(err) from err


CHECK_STEPS = ("covers", "strategy", "briefs", "idea-briefs", "plan")


def _check_step(channel: Path, run: runs.Run, step: str, settings: dict) -> list[str]:
    """Проверка шага обложек, стратегии, брифов или плана; печатает успех, возвращает проблемы."""
    if step == "covers":
        # Необязательный шаг 3б: этап в run.json не двигается, признак — сам covers.md.
        mode, problems = covering.check(run)
        if problems:
            return problems
        if mode == covering.MODE_NONE:
            typer.echo("Проверено: разбор обложек пропущен (нет данных), ошибок нет")
        else:
            count = len(commenting.viral_ids(run))
            typer.echo(f"Проверено: разбор обложек по {count} {plural(count, 'залёту', 'залётам', 'залётам')}, "
                       "ошибок нет")
        return []
    if step == "strategy":
        status, problems = strategizing.check(run)
        # Повтор отклонённой темы называется вместе с остальными ошибками файла.
        problems += history.strategy_repeats(channel, run)
        if problems:
            return problems
        if status == strategizing.APPROVED:
            runs.advance_stage(run, "стратегия утверждена")
            typer.echo(strategizing.MSG_APPROVED)
        else:
            runs.advance_stage(run, "стратегия ждёт утверждения")
            typer.echo("Проверено: стратегия, статус «черновик», ошибок нет")
        return []
    problems = strategizing.gate(run)
    if problems:
        return problems
    if step in ("briefs", "idea-briefs"):
        found, problems = (briefing.check(run) if step == "briefs" else briefing.check_idea_briefs(run))
        problems += history.brief_repeats(channel, run)
        if problems:
            return problems
        for n, brief in enumerate(found, start=1):
            typer.echo(f"Бриф {n} из {len(found)}: {brief.kind} «{brief.title}»")
        runs.advance_stage(run, briefing.STAGE_DECISION)
        typer.echo(f"Проверено брифов: {len(found)}, ошибок нет")
        return []
    minimum, maximum = planning.limits_from(settings, run)
    found, problems = planning.check(run, minimum, maximum)
    problems += briefing.check_plan_idea_links(run, found)
    if problems:
        return problems
    accepted = sum(1 for b in found if b.status == planning.ACCEPTED)
    runs.advance_stage(run, runs.FINAL_STAGE)
    typer.echo(f"Проверено: план из {accepted} принятых брифов, пределы {minimum}–{maximum}, "
               "ошибок нет")
    typer.echo("План готов. Публикацию делаете вы" if (run.path / "planning_period.json").exists()
               else planning.MSG_DONE)
    return []


@app.command(name="check-files")
def check_files(
    ctx: typer.Context,
    step: Annotated[str | None, typer.Option(help="covers, strategy, briefs, idea-briefs или plan; без флага: разбор, ниша и кандидаты")] = None,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
    run_name: Annotated[str | None, typer.Option("--run", help="Имя запуска на доске")] = None,
) -> None:
    """Проверить структуру файлов агента по шаблонам (смысл проверяет человек)."""
    try:
        if step is not None and step not in CHECK_STEPS:
            raise RunError(f"Неизвестный шаг «{step}». Допустимые: {', '.join(CHECK_STEPS)}")
        if step is not None:
            settings, _, run = _selected_board_run(ctx.obj, segment, run_name)
            problems = _check_step(ctx.obj, run, step, settings)
            for line in problems:
                typer.echo(line)
            if problems:
                raise typer.Exit(code=1)
            _refresh_overview(ctx.obj, run)
            return
        settings, seg, run = _selected_board_run(ctx.obj, segment, run_name)
        _, minimum = commenting.limits_from(settings)
        niche_written = any((run.path / name).exists() for name in (niching.NICHE, niching.CANDIDATES))
        virals = niching.load_virals(run) if niche_written else []
        # Залётов нет — разбирать нечего (сценарий 03 пропущен), проверяется только ниша.
        skip_analysis = niche_written and not virals
        problems = [] if skip_analysis else analyzing.check(
            run, str(seg.get("language", "ru")), minimum)
        if not problems and not skip_analysis:
            count = len(commenting.viral_ids(run))
            runs.advance_stage(run, "разбор готов")
            typer.echo(f"Проверено: разбор по {count} {plural(count, 'залёту', 'залётам', 'залётам')}, "
                       "ошибок нет")
        if niche_written and not problems:
            from produce.core import selected_channels

            plan = collecting.make_plan(settings, seg)
            known = (set(plan.competitors) | selected_channels.selected_ids(run.path)
                     | ({plan.my_channel} if plan.my_channel else set()))
            problems = (niching.check_niche(run, virals)
                        + niching.check_candidates(run, virals, known))
            if not problems:
                runs.advance_stage(run, "ниша готова")
                found = len(niching.candidate_channels(niching.repeating_channels(virals), known))
                typer.echo(f"Проверено: ниша по {len(virals)} {plural(len(virals), 'залёту', 'залётам', 'залётам')}, "
                           f"кандидатов в конкуренты: {found}, ошибок нет")
    except ProduceError as err:
        raise _fail(err) from err
    if problems:
        for line in problems:
            typer.echo(line)
        raise typer.Exit(code=1)
    _refresh_overview(ctx.obj, run)


@app.command(name="overview")
def overview_command(
    ctx: typer.Context,
    segment: Annotated[str | None, typer.Option(help="Сегмент; если он один, берётся он")] = None,
) -> None:
    """Пересобрать `00-overview.md` текущего запуска (без сети и ключа)."""
    try:
        _, _, run = _current_run(ctx.obj, segment)
        path = overviewing.write(run, _channel_name(ctx.obj))
    except OSError as err:
        typer.echo(f"Не удалось записать обзор запуска: {err.__class__.__name__}")
        raise typer.Exit(code=1) from None
    except ProduceError as err:
        raise _fail(err) from err
    except Exception:  # noqa: BLE001 - человеческое сообщение вместо traceback, без деталей
        typer.echo("Не удалось собрать обзор запуска: проверьте `run.json` в папке запуска")
        raise typer.Exit(code=1) from None
    typer.echo(f"Обзор записан: {path}")


if __name__ == "__main__":
    app()
