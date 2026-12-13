#!/usr/bin/python3 -B
"""Alfred UI event handler. Pulse updates the clock and clears copy feedback."""
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import available_timezones

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import time_core
from time_core import (DEFAULT_TIME_FORMAT, FORMATS, ISO, ISO_PATTERN, UTC,
                       format_time, is_timestamp, load_config, parse_date,
                       parse_timestamp, resolve_zone, save_settings,
                       unix_seconds, utc_offset_label)


def zone_label(name, now, compact=False):
    offset = utc_offset_label(now.astimezone(resolve_zone(name)))
    if compact and len(name) > 22:
        name = "…/" + name.rsplit("/", 1)[-1]
    return f"{name}   {offset}"


def zone_options(current, config, now):
    # The native list filters these rows in memory, without rerunning Python.
    names = dict.fromkeys([current, config.input_tz, "UTC", *config.output_tzs,
                           *sorted(available_timezones())])
    rows = []
    for name in names:
        try:
            offset = utc_offset_label(now.astimezone(resolve_zone(name)))
        except ValueError:
            continue
        suffix = offset[3:]
        short = suffix[0] + str(int(suffix[1:3]))
        aliases = name.replace("/", " ").replace("_", " ")
        if suffix.endswith(":00"):
            aliases += f" {short} UTC{short}"
        rows.append({"uid": name, "zone": name, "name.text": name, "offset.text": offset,
                     "match": f"{name} {aliases} {offset} {suffix} {suffix.replace(':', '')}"})
    return rows


def clock(config, now):
    local = now.astimezone(resolve_zone(config.input_tz))
    return {"currentStamp": {"text": unix_seconds(now)},
            "currentTime": {"text": format_time(local, config.time_format)},
            "home": {"text": zone_label(config.input_tz, now)}}


# Order matches the deadline arguments of ui.json's one-second pulse.
COPY_BUTTONS = ("copyDate", "copyStamp", "copyCurrentStamp", "copyCurrentTime")


def copy_icon(button, copied=False):
    symbol = "checkmark.circle.fill" if copied else "doc.on.doc"
    icon = {"image": {"type": "symbol", "src": symbol}}
    if button in ("copyDate", "copyStamp"):
        icon["tooltip"] = "已复制" if copied else "复制结果"
    return icon


def copy_result(button, text, now, ids=None):
    if ids is None:
        ids = {}
    ids[button] = dict(copy_icon(button, True), enabled=True)
    return {"copy": {"type": "text", "src": text},
            "update": {"ids": ids},
            "variables": {button + "Until": str(now.timestamp() + 1)}}


def tick(config, now, deadlines):
    ids = clock(config, now)
    changes = {}
    for button, deadline in zip(COPY_BUTTONS, deadlines):
        if deadline and 0 < float(deadline) <= now.timestamp():
            ids[button] = copy_icon(button)
            changes[button + "Until"] = "0"
    data = {"update": {"ids": ids}}
    if changes:
        data["variables"] = changes
    return data


def convert(field, raw, zone, config, now, copy=False):
    stamp = field == "stamp"
    result, button, picker = (("dateResult", "copyDate", "target") if stamp
                              else ("stampResult", "copyStamp", "source"))
    ids = {button: dict(copy_icon(button), enabled=False),
           picker: {"text": zone_label(zone, now, compact=True), "tooltip": zone}}
    if not stamp:
        ids["source"]["hidden"] = False
        ids["explicit"] = {"hidden": True}
    deadline = button + "Until"
    data = {"update": {"ids": ids}, "variables": {deadline: "0"}}
    if not raw.strip():
        ids[result] = {"text": "转换后的时间" if stamp else "转换后的时间戳", "opacity": 0.55}
        return data
    try:
        if stamp:
            instant, _ = parse_timestamp(raw)
            value = instant.astimezone(resolve_zone(zone))
            text = format_time(value, config.time_format)
            explicit = ""
        else:
            value, _, explicit = parse_date(raw, zone, config.time_format)
            text = unix_seconds(value)
        if explicit:
            ids["source"]["hidden"] = True
            ids["explicit"] = {"hidden": False, "text": explicit}
        else:
            # The converted instant may be on the other side of a DST transition.
            ids[picker].update(text=zone_label(zone, value, compact=True),
                               tooltip=f"{zone} · 转换时 {utc_offset_label(value)}")
        ids[result] = {"text": text, "opacity": 1}
        if copy:
            return copy_result(button, text, now, ids)
        ids[button]["enabled"] = True
    except (ValueError, OverflowError) as error:
        message = str(error) if isinstance(error, ValueError) else "超出支持的时间范围"
        ids[result] = {"text": message, "opacity": 0.8}
    return data


def render(config, now, stamp, date, target, source):
    ids = clock(config, now)
    variables = {"sourceZone": source, "targetZone": target}
    for field, raw, zone in (("stamp", stamp, target), ("date", date, source)):
        data = convert(field, raw, zone, config, now)
        ids.update(data["update"]["ids"])
        variables.update(data["variables"])
    return {"variables": variables, "update": {"ids": ids, "relayout": True}}


def format_choice(selected, custom):
    pattern = custom.strip() if selected == "custom" else selected
    if not pattern or len(pattern) > 64 or any(c in pattern for c in "{}\r\n"):
        raise ValueError("请输入不超过 64 个字符的时间格式")
    if "SSS" in pattern or "%f" in pattern:
        raise ValueError("仅支持秒级输出，请去掉小数秒")
    if pattern != ISO and "%" not in pattern and not any(t in pattern for t in ("YY", "MM", "DD", "HH", "hh", "mm", "ss")):
        raise ValueError("请输入 YYYY、MM、DD、HH、mm 或 ss 等格式符")
    return pattern


def settings_fields(config, now, custom=False):
    pattern = config.time_format
    custom = custom or pattern not in FORMATS
    example = format_time(now.astimezone(resolve_zone(config.input_tz)), pattern)
    return {
        "defaultZone": {"text": zone_label(config.input_tz, now)},
        "preset": {"selected": "custom" if custom else pattern},
        "custom": {"hidden": not custom, "text": ISO_PATTERN if pattern == ISO else pattern},
        "preview": {"text": example, "tooltip": example},
    }


def controls(view):
    yield view
    for child in view.get("components", []):
        yield from controls(child)


def overlay(filename, updates):
    layer = json.loads((HERE / filename).read_text(encoding="utf-8"))
    for item in controls(layer):
        if item.get("id") in updates:
            item.update(updates[item["id"]])
    return {"insert": {"ids": {"root": [layer]}}}


def settings(config, now):
    fields = settings_fields(config, now)
    fields["preset"]["items"] = [
        {"value": p, "text": ISO_PATTERN if p == ISO else p}
        for p in FORMATS
    ]
    fields["preset"]["items"].append({"value": "custom", "text": "自定义"})
    result = overlay("settings.json", fields)
    result["update"] = {"ids": {"preferences": {"focus": True}}}
    return result


def zone_search(which, current, config, now):
    if which == "default":
        current = config.input_tz
    rows = zone_options(current, config, now)
    result = overlay("zones.json", {
        "zoneTitle": {"text": {"default": "默认时区", "source": "输入时区", "target": "目标时区"}[which]},
        "zones": {"data": {"type": "basic", "src": rows, "filter": {
            "type": "basic", "args": "match", "matchmode": "wordmatchanyorder",
            "match": "{value:search.text}"}}},
    })
    result["variables"] = {"zoneKind": which}
    result["update"] = {"ids": {"search": {"focus": True}}}
    return result


def update_preferences(event, value, custom, fields, config, env, now):
    stamp, date, target, source = fields
    zone, pattern = config.input_tz, config.time_format
    editing = event == "custom" or (event == "preset" and value == "custom")
    if event == "preset" and value == "custom":
        return {"update": {"ids": {"custom": {"hidden": False, "focus": True}}}}
    try:
        if event == "reset":
            zone, pattern = time_core.system_zone(), DEFAULT_TIME_FORMAT
        elif event == "default":
            zone = resolve_zone(value).key
        else:
            pattern = format_choice(value, custom)
        if event in ("default", "reset"):
            target = source = zone
        save_settings(env, zone, pattern)
    except (ValueError, OSError) as error:
        return {"update": {"ids": {"preview": {"text": str(error), "tooltip": str(error)}}}}
    config.input_tz, config.time_format = zone, pattern
    result = render(config, now, stamp, date, target, source)
    changes = settings_fields(config, now, editing)
    if editing:
        # Don't replace a live field: it would move its caret on each keystroke.
        del changes["custom"]
        del changes["preset"]
    result["update"]["ids"].update(changes)
    return result


def handle(args, env, now):
    event, *values = args
    if event == "copyLive":
        # Copy the displayed snapshot even if a clock tick occurs during launch.
        button, text = values
        return copy_result(button, text, now) if text else {}
    config = load_config(env)
    if event == "start":
        raw = values[0].strip() if values else ""
        field = "stamp" if not raw or is_timestamp(raw) else "date"
        stamp, date = (raw, "") if field == "stamp" else ("", raw)
        target = env.get("TC_TARGET") or config.output_tzs[0]
        try:
            resolve_zone(target)
        except ValueError:
            target = config.input_tz
        data = render(config, now, stamp, date, target, config.input_tz)
        data["update"]["ids"][field] = {"text": raw, "focus": True}
        return data
    if event == "tick":
        return tick(config, now, values)
    if event in ("edit", "copy"):
        return convert(*values, config, now, copy=event == "copy")
    if event == "use":
        field, raw, zone = values
        if field == "date":
            zone = config.input_tz
            instant, _ = parse_timestamp(raw)
            local = instant.astimezone(resolve_zone(zone))
            ambiguous = local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset()
            pattern = config.time_format if config.time_format in FORMATS else FORMATS[0]
            raw = format_time(local, ISO if ambiguous else pattern)
        data = convert(field, raw, zone, config, now)
        ids = data["update"]["ids"]
        ids[field] = {"text": raw, "focus": True}
        if field == "date":
            data["variables"]["sourceZone"] = zone
        return data
    if event == "settings":
        return settings(config, now)
    if event == "zones":
        return zone_search(*values, config, now)
    if event == "choose":
        which, name, *fields = values
        if not name:
            return {}
        if which == "default":
            data = update_preferences("default", name, "", fields, config, env, now)
            data["update"]["ids"]["preferences"] = {"focus": True}
        else:
            field, raw = ("stamp", fields[0]) if which == "target" else ("date", fields[1])
            data = convert(field, raw, name, config, now)
            data["variables"][which + "Zone"] = name
        data["remove"] = {"ids": "zoneLayer"}
        return data
    if event in ("preset", "custom", "reset"):
        value, custom, *fields = values
        return update_preferences(event, value, custom, fields, config, env, now)
    raise ValueError("Unknown event")


if __name__ == "__main__":
    print(json.dumps(handle(sys.argv[1:], os.environ, datetime.now(UTC)), ensure_ascii=False))
