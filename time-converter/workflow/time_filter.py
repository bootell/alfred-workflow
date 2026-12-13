#!/usr/bin/env python3
import json
import os
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from time_core import (format_time, is_timestamp, load_config, parse_date,
                       parse_timestamp, resolve_zone, unix_seconds, utc_offset_label)

GLOBE_FLAG = "🌐"
ZONE_TAB_PATHS = (
    Path("/usr/share/zoneinfo/zone.tab"),
    Path("/var/db/timezone/zoneinfo/zone.tab"),
)


def timestamp_item(value):
    text = unix_seconds(value)
    return alfred_item(text, "Unix timestamp (seconds)")


def time_item(value, zone_name, zone, time_format):
    zoned_value = value.astimezone(zone)
    text = format_time(zoned_value, time_format)
    return alfred_item(text, timezone_subtitle(zone_name, zoned_value))


def timezone_subtitle(zone_name, value):
    return f"{flag_for_timezone(zone_name)} {zone_name} ({utc_offset_label(value)})"


def flag_for_timezone(zone_name):
    country_code = timezone_country_code(zone_name)
    if not country_code:
        return GLOBE_FLAG
    return country_code_to_flag(country_code)


def timezone_country_code(zone_name):
    return load_zone_country_map().get(zone_name)


@lru_cache(maxsize=1)
def load_zone_country_map():
    zone_tab_path = find_zone_tab_path()
    if zone_tab_path is None:
        return {}

    zone_countries = {}
    with zone_tab_path.open(encoding="utf-8") as zone_file:
        for line in zone_file:
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            country_codes = parts[0].split(",")
            zone_name = parts[2]
            zone_countries[zone_name] = country_codes[0]
    return zone_countries


def find_zone_tab_path():
    for path in ZONE_TAB_PATHS:
        if path.exists():
            return path
    return None


def country_code_to_flag(country_code):
    normalized = country_code.upper()
    if len(normalized) != 2 or not normalized.isalpha():
        return GLOBE_FLAG
    regional_indicator_base = 0x1F1E6
    return "".join(
        chr(regional_indicator_base + ord(letter) - ord("A"))
        for letter in normalized
    )


def alfred_item(title, subtitle, valid=True):
    item = {
        "title": title,
        "subtitle": subtitle,
        "arg": title,
        "valid": valid,
        "text": {
            "copy": title,
            "largetype": title,
        },
    }
    if valid:
        item["match"] = f"{title} {subtitle}"
    return item


def error_item(title, subtitle):
    return [
        {
            "title": title,
            "subtitle": subtitle,
            "valid": False,
        }
    ]


def build_items(query, config, now=None):
    raw = (query or "").strip()
    try:
        zones = [(name, resolve_zone(name)) for name in config.output_tzs]
        items = []
        if not raw:
            value = now or datetime.now(timezone.utc)
            if value.tzinfo is None:
                value = value.replace(tzinfo=resolve_zone(config.input_tz))
            items.append(timestamp_item(value))
        elif is_timestamp(raw):
            value, _ = parse_timestamp(raw)
        else:
            value, kind, explicit = parse_date(raw, config.input_tz, config.time_format)
            items.append(alfred_item(unix_seconds(value), f"{kind} · {explicit or config.input_tz}"))
        items.extend(time_item(value, name, zone, config.time_format) for name, zone in zones)
        return items
    except (ValueError, OverflowError) as error:
        return error_item("时间转换失败", str(error) if isinstance(error, ValueError) else "超出支持的时间范围")


def run(argv=None, env=None, now=None):
    args = sys.argv[1:] if argv is None else argv
    query = args[0].strip() if args else ""
    env = os.environ if env is None else env
    config = load_config(env)
    items = build_items(query, config, now=now)
    payload = {"items": items, "strictmods": True,
               "variables": {"TC_DATA": env.get("alfred_workflow_data", "")}}
    if not query and items[0]["valid"]:
        # Keep one stable, immediately actionable launcher while the clock ticks.
        stamp, current = items[:2]
        payload["rerun"] = 1
        payload["items"] = [{
            "uid": "time-open", "title": "时间转换", "arg": "", "valid": True,
            "subtitle": f'{current["title"]}  ·  {stamp["title"]}    ↵ 打开独立窗口',
            "text": stamp["text"],
            "mods": {"cmd": {"arg": stamp["title"], "subtitle": "复制当前时间戳"}},
        }]
        return json.dumps(payload, ensure_ascii=False)

    # Forward the original input to the panel, even when the preview is invalid.
    first_zone = 0 if is_timestamp(query) else 1
    for index, item in enumerate(items):
        valid = item["valid"]
        if not valid:
            item.update(title=item["subtitle"], subtitle="回车进入面板修改", valid=True)
        else:
            item["subtitle"] += "   ↵ 打开窗口   ⌘↵ 复制"
        item["mods"] = {"cmd": {"valid": valid, "arg": item["title"], "subtitle": "复制当前结果"}}
        item["arg"] = query
        if valid and index >= first_zone:
            item["variables"] = {"TC_TARGET": config.output_tzs[index - first_zone]}
    return json.dumps(payload, ensure_ascii=False)


if __name__ == "__main__":
    print(run())
