"""Explicitly confirmed resolution of selected YouTube channel handles.

A channels.list(forHandle=...) call costs one unit according to Google. Estimation
never performs I/O. Callers supply the already-accounting YouTubeApi, show the
estimate to the user and only pass confirmed=True after their explicit consent.
"""

from __future__ import annotations

from produce.core.competitor_reference import CHANNEL_ID, parse_reference
from produce.core.errors import RunError
from produce.core.youtube import COST_LIST


def _channel_reference(value: object) -> tuple[str, str | None]:
    try:
        reference, channel_id = parse_reference(value)
        if channel_id is None:
            return reference.rsplit("/", 1)[-1], None
        return reference, channel_id
    except ValueError as exc:
        raise RunError("Некорректная ссылка на YouTube-канал") from exc


def _selection(selected: object) -> list[tuple[dict, str, str | None]]:
    if not isinstance(selected, list) or len(selected) > 100:
        raise RunError("Некорректный список каналов")
    found = []
    seen = set()
    for item in selected:
        if not isinstance(item, dict):
            raise RunError("Некорректная запись канала")
        reference = item.get("reference")
        normalised, direct_id = _channel_reference(reference)
        # Distinct references may resolve to the same channel. Keep each note,
        # while make_plan deduplicates the resulting IDs for network collection.
        reference_key = direct_id if direct_id is not None else normalised.casefold()
        if direct_id is None and item.get("status") == "resolved":
            saved_id = item.get("id")
            if not isinstance(saved_id, str) or not CHANNEL_ID.fullmatch(saved_id):
                raise RunError("Некорректный ID сохранённого канала")
            direct_id = saved_id
        key = reference_key
        if key in seen:
            raise RunError("Один канал указан в списке несколько раз")
        seen.add(key)
        found.append((item, normalised, direct_id))
    return found


def estimate_resolution(selected: object) -> int:
    """Estimate units for handle lookups, without sending network requests."""
    return sum(COST_LIST for _, _, direct_id in _selection(selected) if direct_id is None)


def resolve_selected(selected: object, api, *, confirmed: bool, available_units: int,
                     on_result=None) -> dict:
    """Resolve a checked snapshot, reporting each result to an optional callback.

    The callback allows a caller to save progress after each request. It must
    perform revision checks itself; this function does not alter local data.
    An invalid response aborts instead of inventing an identity.
    """
    items = _selection(selected)
    units = sum(COST_LIST for _, _, direct_id in items if direct_id is None)
    if units and confirmed is not True:
        raise RunError("Для поиска каналов нужно подтверждение расхода квоты")
    if not isinstance(available_units, int) or isinstance(available_units, bool) or available_units < units:
        raise RunError("Недостаточно доступной квоты для поиска каналов")
    channels = []
    for item, reference, direct_id in items:
        result = {"reference": item["reference"], "note": item.get("note", ""), "id": direct_id,
                  "title": "", "status": "provided_id" if direct_id else "not_found"}
        if direct_id is None:
            response = api.channel_by_handle(reference)
            if response is not None:
                if (not isinstance(response, dict) or not isinstance(response.get("id"), str)
                        or not CHANNEL_ID.fullmatch(response["id"])):
                    raise RunError("YouTube вернул некорректные данные канала")
                result.update(id=response["id"], title=str(response.get("title") or ""), status="resolved")
        channels.append(result)
        if on_result is not None:
            on_result(result.copy())
    return {"estimated_units": units, "channels": channels}
