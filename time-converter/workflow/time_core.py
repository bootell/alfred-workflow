"""Second-precision conversion shared by the Alfred filter and panel."""
import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
DEFAULT_TIME_FORMAT = "YYYY-MM-DD HH:mm:ss"
ISO = "ISO 8601"
ISO_PATTERN = "YYYY-MM-DDTHH:mm:ssZ"
FORMATS = [DEFAULT_TIME_FORMAT, "YYYY/MM/DD HH:mm:ss", "YYYY.MM.DD HH:mm:ss",
           "YYYY年MM月DD日 HH:mm:ss", "YYYYMMDDHHmmss", ISO]
NUMERIC = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
TOKENS = {"YYYY": "%Y", "YY": "%y", "MM": "%m", "DD": "%d", "HH": "%H",
          "hh": "%I", "mm": "%M", "ii": "%M", "ss": "%S", "ZZ": "%z", "Z": "%z"}
TOKEN_RE = re.compile("|".join(TOKENS))
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


class Config:
    def __init__(self, input_tz, output_tzs, time_format):
        self.input_tz = input_tz
        self.output_tzs = output_tzs
        self.time_format = time_format


def settings_path(env):
    data = env.get("TC_DATA") or env.get("alfred_workflow_data")
    if not data:
        return None
    return Path(data) / "time-settings.json"


def system_zone():
    """Resolve the Mac's IANA name (including its future DST rules)."""
    local = Path("/etc/localtime")
    try:
        for target in (os.readlink(local), str(local.resolve())):
            if "/zoneinfo/" in target:
                name = target.split("/zoneinfo/", 1)[1]
                return resolve_zone(name).key
    except (OSError, ValueError):
        pass
    try:
        return resolve_zone(Path("/etc/timezone").read_text().strip()).key
    except (OSError, ValueError):
        return "UTC"


def load_config(env):
    targets = [z.strip() for z in env.get("OUTPUT_TZS", "").split(",") if z.strip()]
    fmt = env.get("TIME_FORMAT", "").strip() or DEFAULT_TIME_FORMAT
    path = settings_path(env)
    if path:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            zone = resolve_zone(data["zone"]).key
            pattern = data["format"]
            if not isinstance(pattern, str) or not pattern:
                raise ValueError("Invalid saved format")
        except (OSError, ValueError, TypeError, KeyError):
            zone, pattern = system_zone(), fmt
            try:
                save_settings(env, zone, pattern)
            except OSError:
                # Read-only data directories must not prevent conversions.
                pass
        return Config(zone, list(dict.fromkeys([zone, *targets])), pattern)
    # Allow invoking the filter directly without Alfred's data directory.
    zone = env.get("INPUT_TZ", "").strip() or system_zone()
    return Config(zone, targets or [zone], fmt)


def save_settings(env, zone, fmt):
    path = settings_path(env)
    if not path:
        raise ValueError("无法定位 Alfred 的工作流数据目录")
    resolve_zone(zone)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump({"zone": zone, "format": fmt}, f)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def resolve_zone(name):
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError(f"未知时区 {name}") from None


def is_timestamp(text):
    # Reserve calendar-shaped input for dates. Reject invalid dates instead
    # of silently changing them into unrelated timestamps.
    s = text.strip()
    return bool(NUMERIC.fullmatch(s)) and not (s.isdigit() and len(s) in (8, 14))


def parse_timestamp(text):
    raw = text.strip()
    if not NUMERIC.fullmatch(raw) or len(raw) > 64:
        raise ValueError("请输入秒或毫秒时间戳")
    # Work with integers so very long fractional tails never round up.
    integer, _, fraction = raw.partition(".")
    value = int(integer)
    millis = abs(value) >= 100_000_000_000
    if raw.startswith("-") and fraction.strip("0"):
        value -= 1
    seconds = value // 1000 if millis else value
    try:
        return EPOCH + timedelta(seconds=seconds), "milliseconds" if millis else "seconds"
    except OverflowError:
        raise ValueError("时间戳超出支持范围") from None


def unix_seconds(value):
    delta = value.astimezone(UTC) - EPOCH
    return str(delta.days * 86400 + delta.seconds)


def utc_offset_label(value):
    offset = value.strftime("%z")
    return "UTC" + offset[:3] + ":" + offset[3:5]


def python_time_format(pattern):
    if pattern == ISO:
        return "%Y-%m-%dT%H:%M:%S%z"
    if "%" in pattern:
        return pattern
    return TOKEN_RE.sub(lambda m: TOKENS[m[0]], pattern)


def format_time(value, pattern):
    value = value.replace(microsecond=0)
    if pattern == ISO:
        return value.isoformat(timespec="seconds").replace("+00:00", "Z")
    if "%" in pattern:
        return value.strftime(pattern)
    offset = utc_offset_label(value)[3:]

    def token(m):
        if m[0] == "Z":
            return "Z" if offset == "+00:00" else offset
        return value.strftime(TOKENS[m[0]])

    return TOKEN_RE.sub(token, pattern)


def localize(naive, zone):
    # A round trip rejects gaps. Distinct UTC instants indicate a DST fold.
    candidates = set()
    for fold in (0, 1):
        utc = naive.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        if utc.astimezone(zone).replace(tzinfo=None) == naive:
            candidates.add(utc)
    if not candidates:
        raise ValueError("该时区不存在这个本地时间")
    if len(candidates) > 1:
        raise ValueError("时间重复，请补充 UTC 偏移")
    return candidates.pop().astimezone(zone)


MAIL = re.compile(r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),? )?(\d{1,2}) ([a-z]{3}) "
                  r"(\d{4}) (\d\d:\d\d(?::\d\d)?) (GMT|UTC|[+-]\d\d:?\d\d)", re.I)
LOG = re.compile(r"(\d{1,2})/([a-z]{3})/(\d{4}):(\d\d:\d\d:\d\d) ([+-]\d{4})", re.I)
CALENDAR = re.compile(
    r"(\d{4})([-/.])(\d{1,2})\2(\d{1,2})"
    r"(?:[ T](\d{1,2}):(\d\d)(?::(\d\d)(?:[.,](\d+))?)?"
    r"(\s?(?:Z|UTC|GMT|[+-]\d\d:?\d\d))?)?", re.I)


def normalize(text):
    s = " ".join(text.split())
    mail = MAIL.fullmatch(s)
    log = LOG.fullmatch(s[1:-1] if s.startswith("[") and s.endswith("]") else s)
    if mail or log:
        day, month, year, clock, offset = (mail or log).groups()
        if month.lower() not in MONTHS:
            raise ValueError("英文月份无效")
        return f"{year}-{MONTHS.index(month.lower()) + 1}-{day} {clock}{offset}", (
            "英文日期" if mail else "访问日志")
    if "年" in s:
        s = re.sub(r"^(\d{4})年(\d{1,2})月(\d{1,2})日\s*", r"\1-\2-\3 ", s).strip()
        s = re.sub(r"(\d{1,2})时(\d{1,2})分(?:(\d{1,2})秒)?$",
                   lambda m: f"{m[1]}:{int(m[2]):02d}:{int(m[3] or 0):02d}", s)
        return s, "中文日期"
    compact = re.fullmatch(r"(\d{4})(\d\d)(\d\d)(?:T?(\d\d)(\d\d)(\d\d)"
                           r"((?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?))?", s, re.I)
    if compact:
        y, mo, d, h, mi, sec, suffix = compact.groups()
        clock = f" {h}:{mi}:{sec}{suffix}" if h else ""
        return f"{y}-{mo}-{d}{clock}", "紧凑日期"
    if re.match(r"^\d{1,2}[./-]\d{1,2}[./-]\d{4}\b", s):
        raise ValueError("请将年份放在最前面，如 2023-04-03")
    return s, "ISO 8601" if re.match(r"^\d{4}-\d\d-\d\dT", s, re.I) else "日期时间"


def parse_date(text, zone_name, pattern):
    """Return the instant, detected format and any explicit timezone label."""
    raw, kind = normalize(text)
    match = CALENDAR.fullmatch(raw)
    if match:
        y, _, mo, d, h, mi, sec, fraction, suffix = match.groups()
        tz = None
        if suffix:
            code = suffix.strip().upper().replace(":", "")
            if code in ("Z", "GMT", "UTC"):
                tz = UTC
            else:
                hours, minutes = int(code[1:3]), int(code[3:])
                if hours > 23 or minutes > 59:
                    raise ValueError("时区偏移无效")
                tz = timezone(timedelta(hours=hours, minutes=minutes) * (-1 if code[0] == "-" else 1))
        try:
            parsed = datetime(*(int(n or 0) for n in (y, mo, d, h, mi, sec)), tzinfo=tz)
        except ValueError:
            raise ValueError("日期或时间无效") from None
        if h is None:
            kind += " · 按零点计算"
        if fraction:
            kind += " · 已舍去小数秒"
    else:
        try:
            parsed = datetime.strptime(text.strip(), python_time_format(pattern))
        except (ValueError, KeyError, re.error, IndexError):
            raise ValueError("未识别时间格式，请检查输入") from None
        kind = "自定义格式"
    if parsed.tzinfo is not None:
        return parsed, kind, utc_offset_label(parsed) if parsed.utcoffset() else "UTC"
    return localize(parsed, resolve_zone(zone_name)), kind, ""
