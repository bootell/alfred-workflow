#!/usr/bin/python3
"""Look up Youdao definitions and optionally translate text for Alfred."""

import hashlib
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Optional, Tuple


DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_TIMEOUT_SECONDS = 60.0
USER_AGENT = "alfred-youdao-dictionary/1.0"
LOOKUP_ENDPOINT = "https://dict.youdao.com/jsonapi"
LOOKUP_DICTS = '{"count":3,"dicts":[["ec"],["ce"],["web_trans"]]}'
TRANSLATION_ENDPOINT = "https://openapi.youdao.com/api"
TRANSLATION_ERROR_MESSAGES = {
    "103": "文本过长",
    "108": "应用 ID 无效",
    "202": "签名校验失败",
    "206": "时间戳无效",
    "207": "请求重复",
    "401": "账户欠费",
    "411": "访问频率受限",
    "412": "长文本请求过于频繁",
}
POS_PREFIX_RE = re.compile(
    r"^(n\.|v\.|vt\.|vi\.|adj\.|adv\.|prep\.|pron\.|conj\.|int\.|num\.|aux\.|art\.)(?:\s+|$)",
    re.IGNORECASE,
)


class LookupError(Exception):
    pass


class InvalidResponseError(ValueError):
    pass


class MissingCredentialsError(ValueError):
    pass


class TranslationRequestError(Exception):
    pass


class InvalidTranslationResponseError(ValueError):
    pass


class RejectRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        raise urllib.error.HTTPError(
            new_url,
            code,
            "Redirects are not allowed",
            headers,
            file_pointer,
        )


@dataclass(frozen=True)
class Config:
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    app_key: str = ""
    app_secret: str = field(default="", repr=False)

    @property
    def translation_enabled(self) -> bool:
        return all(
            isinstance(value, str) and value.strip()
            for value in (self.app_key, self.app_secret)
        )


@dataclass(frozen=True)
class Sense:
    pos: str
    text: str


@dataclass(frozen=True)
class WordForm:
    name: str
    value: str


@dataclass(frozen=True)
class DictionaryResult:
    query: str
    language: str
    uk_phonetic: str
    us_phonetic: str
    senses: Tuple[Sense, ...]
    forms: Tuple[WordForm, ...]
    fallback_translations: Tuple[str, ...]


def parse_timeout(value) -> float:
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_SECONDS
    return timeout if 0 < timeout <= MAX_TIMEOUT_SECONDS else DEFAULT_TIMEOUT_SECONDS


def load_config(env) -> Config:
    return Config(
        timeout_seconds=parse_timeout(env.get("TIMEOUT_SECONDS")),
        app_key=str(env.get("YOUDAO_APP_KEY", "")).strip(),
        app_secret=str(env.get("YOUDAO_APP_SECRET", "")).strip(),
    )


def classify_query(query: str) -> str:
    has_chinese = False
    for character in query:
        name = unicodedata.name(character, "")
        if name.startswith(("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH")):
            has_chinese = True
        elif unicodedata.category(character).startswith("L") and "LATIN" not in name:
            return "unsupported"
    return "zh" if has_chinese else "en"


def is_file_selection(query: str) -> bool:
    query = (query or "").strip()
    return query.lower().startswith("file://") or os.path.isabs(query)


def production_opener():
    return urllib.request.build_opener(RejectRedirectHandler()).open


def decode_json_object(data: bytes, error_type) -> dict:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise error_type(str(error)) from error
    if not isinstance(payload, dict):
        raise error_type("Response JSON must be an object")
    return payload


def build_lookup_url(query: str) -> str:
    parameters = {
        "q": query,
        "doctype": "json",
        "jsonversion": "2",
        "client": "mobile",
        "dicts": LOOKUP_DICTS,
    }
    return f"{LOOKUP_ENDPOINT}?{urllib.parse.urlencode(parameters)}"


def fetch_payload(query: str, config: Config, opener=None) -> dict:
    request = urllib.request.Request(
        build_lookup_url(query), headers={"User-Agent": USER_AGENT}
    )
    if opener is None:
        opener = production_opener()
    try:
        with opener(request, timeout=parse_timeout(config.timeout_seconds)) as response:
            data = response.read()
    except OSError as error:
        raise LookupError(str(error)) from error

    return decode_json_object(data, InvalidResponseError)


# Official v3 text translation.


def translation_sign_input(query: str) -> str:
    return query if len(query) <= 20 else f"{query[:10]}{len(query)}{query[-10:]}"


def build_translation_sign(query, app_key, salt, curtime, app_secret) -> str:
    sign_source = f"{app_key}{translation_sign_input(query)}{salt}{curtime}{app_secret}"
    return hashlib.sha256(sign_source.encode("utf-8")).hexdigest()


def build_translation_request(
    query: str, config: Config, salt, curtime
) -> urllib.request.Request:
    if not config.translation_enabled:
        raise MissingCredentialsError(
            "请在 Workflow Configuration 中填写 YOUDAO_APP_KEY 和 YOUDAO_APP_SECRET"
        )

    salt = str(salt)
    curtime = str(curtime)
    parameters = {
        "q": query,
        "from": "auto",
        "to": "en" if classify_query(query) == "zh" else "zh-CHS",
        "appKey": config.app_key,
        "salt": salt,
        "sign": build_translation_sign(query, config.app_key, salt, curtime, config.app_secret),
        "signType": "v3",
        "curtime": curtime,
    }
    return urllib.request.Request(
        TRANSLATION_ENDPOINT,
        data=urllib.parse.urlencode(parameters).encode("utf-8"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )


def response_status(response) -> int:
    status = getattr(response, "status", None)
    if status is None:
        getcode = getattr(response, "getcode", None)
        status = getcode() if callable(getcode) else None
    if status is None:
        raise TranslationRequestError("HTTP 状态码缺失")
    try:
        return int(status)
    except (TypeError, ValueError) as error:
        raise TranslationRequestError("HTTP 状态码无效") from error


def fetch_translation(
    query: str, config: Config, opener=None, salt=None, curtime=None
) -> str:
    request = build_translation_request(
        query,
        config,
        salt=uuid.uuid4().hex if salt is None else salt,
        curtime=int(time.time()) if curtime is None else curtime,
    )
    if opener is None:
        opener = production_opener()
    try:
        with opener(request, timeout=parse_timeout(config.timeout_seconds)) as response:
            status = response_status(response)
            if not 200 <= status < 300:
                raise TranslationRequestError(f"HTTP {status}")
            data = response.read()
    except http.client.IncompleteRead:
        raise TranslationRequestError("响应内容不完整") from None
    except http.client.HTTPException:
        raise TranslationRequestError("HTTP 协议错误") from None
    except urllib.error.HTTPError as error:
        raise TranslationRequestError(f"HTTP {error.code}: {error.reason}") from error
    except OSError as error:
        raise TranslationRequestError(str(error)) from error

    payload = decode_json_object(data, InvalidTranslationResponseError)
    return parse_translation(payload)


def parse_translation(payload: dict) -> str:
    """Only a successful response with no usable text permits a web fallback."""
    raw_error_code = payload.get("errorCode")
    if isinstance(raw_error_code, bool) or not isinstance(raw_error_code, (str, int)):
        raise InvalidTranslationResponseError("errorCode must be a string or integer")
    error_code = str(raw_error_code).strip()
    if not error_code:
        raise InvalidTranslationResponseError("errorCode must not be empty")
    if error_code != "0":
        message = TRANSLATION_ERROR_MESSAGES.get(error_code, "未知服务错误")
        raise InvalidTranslationResponseError(f"服务错误 {error_code}：{message}")

    translations = payload.get("translation")
    if translations is None:
        raise InvalidTranslationResponseError("translation must be present")
    if not isinstance(translations, list):
        raise InvalidTranslationResponseError("translation must be an array")
    if any(not isinstance(value, str) for value in translations):
        raise InvalidTranslationResponseError("translation must contain only strings")
    lines = (value.strip() for value in translations)
    return "\n".join(line for line in lines if line)


# Dictionary response parsing.


def as_nodes(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def word_nodes(section):
    if not isinstance(section, dict) or "word" not in section:
        return ()
    raw_words = section["word"]
    candidates = raw_words if isinstance(raw_words, list) else [raw_words]
    words = tuple(item for item in candidates if isinstance(item, dict))
    if candidates and not words:
        raise InvalidResponseError("word must contain an object")
    return words


def unique(values) -> tuple:
    return tuple(dict.fromkeys(values))


def text_value(value) -> str:
    """Read Youdao's mixed text nodes, ignoring XML-style attributes."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        if "#text" in value:
            return text_value(value["#text"])
        value = [item for key, item in value.items() if not key.startswith("@")]
    if isinstance(value, list):
        parts = (text_value(item) for item in value)
        return " ".join(part for part in parts if part)
    return ""


def definition_text(value) -> str:
    """Only follow definition fields. Examples and #tran contain unrelated text."""
    if isinstance(value, list):
        parts = (definition_text(item) for item in value)
        return " ".join(part for part in parts if part)
    if isinstance(value, dict):
        if "i" in value:
            return text_value(value["i"])
        if "#text" in value:
            return text_value(value["#text"])
        return definition_text(value.get("l"))
    return text_value(value)


def sense_text(entry) -> str:
    if isinstance(entry, dict):
        if "tr" in entry:
            return definition_text(entry["tr"])
        if "tran" in entry:
            return definition_text(entry["tran"])
        if "#text" in entry:
            return text_value(entry["#text"])
    return definition_text(entry)


def parse_sense(entry) -> Optional[Sense]:
    text = sense_text(entry)
    pos = text_value(entry.get("pos")) if isinstance(entry, dict) else ""
    if not pos:
        prefix = POS_PREFIX_RE.match(text)
        if prefix:
            pos = prefix.group(1)
            text = text[prefix.end():].strip()
    return Sense(pos, text) if text else None


def parse_senses(words) -> Tuple[Sense, ...]:
    senses = []
    for word in words:
        for entry in as_nodes(word.get("trs")):
            sense = parse_sense(entry)
            if sense:
                senses.append(sense)
    return unique(senses)


def parse_forms(words) -> Tuple[WordForm, ...]:
    forms = []
    for word in words:
        for item in as_nodes(word.get("wfs")):
            form = item.get("wf") if isinstance(item, dict) else None
            if not isinstance(form, dict):
                continue
            name = text_value(form.get("name"))
            value = text_value(form.get("value"))
            if name and value:
                forms.append(WordForm(name, value))
    return unique(forms)


def parse_fallback_translations(section) -> Tuple[str, ...]:
    translations = []
    if not isinstance(section, dict):
        return ()
    for entry in as_nodes(section.get("web-translation")):
        if not isinstance(entry, dict):
            continue
        for translation in as_nodes(entry.get("trans")):
            if isinstance(translation, dict) and "value" in translation:
                text = text_value(translation["value"])
            else:
                text = text_value(translation)
            if text:
                translations.append(text)
    return unique(translations)


def parse_dictionary_result(query: str, payload: dict) -> DictionaryResult:
    if not isinstance(payload, dict):
        raise InvalidResponseError("Response JSON must be an object")

    query = (query or "").strip()
    language = classify_query(query)
    simple = word_nodes(payload.get("simple"))
    ec = word_nodes(payload.get("ec"))
    ce = word_nodes(payload.get("ce"))

    simple_word = simple[0] if simple else {}
    ec_word = ec[0] if ec else {}

    def phonetic(key: str) -> str:
        if language != "en":
            return ""
        return text_value(simple_word.get(key)) or text_value(ec_word.get(key))

    senses = parse_senses(ec if language == "en" else ce)
    return DictionaryResult(
        query=query,
        language=language,
        uk_phonetic=phonetic("ukphone"),
        us_phonetic=phonetic("usphone"),
        senses=senses,
        forms=parse_forms(simple + ec),
        fallback_translations=(
            () if senses else parse_fallback_translations(payload.get("web_trans"))
        ),
    )


# Alfred results and actions.


def compact_action(action: str, **values) -> str:
    return json.dumps(
        {"action": action, **values}, ensure_ascii=False, separators=(",", ":")
    )


def build_result_url(query: str) -> str:
    return "https://dict.youdao.com/result?" + urllib.parse.urlencode(
        {"word": query, "lang": "en"}
    )


def copy_item(title: str, subtitle: str, quicklookurl: str) -> dict:
    return {
        "title": title,
        "subtitle": subtitle,
        "arg": compact_action("copy", text=title),
        "valid": True,
        "text": {"copy": title, "largetype": title},
        "quicklookurl": quicklookurl,
    }


def phonetic_title(result: DictionaryResult) -> str:
    values = []
    if result.uk_phonetic:
        values.append(f"英 [{result.uk_phonetic}]")
    if result.us_phonetic:
        values.append(f"美 [{result.us_phonetic}]")
    return "  ".join(values)


def pronunciation_item(result: DictionaryResult, quicklookurl: str) -> Optional[dict]:
    title = phonetic_title(result)
    if result.language != "en" or not title:
        return None
    item = copy_item(
        title,
        "⌘↩ 播放英式发音  ·  ⌥↩ 播放美式发音",
        quicklookurl,
    )
    item["icon"] = {"path": "icon-pronunciation.png"}
    item["mods"] = {
        "cmd": {"arg": compact_action("pronounce", text=result.query, accent="uk")},
        "alt": {"arg": compact_action("pronounce", text=result.query, accent="us")},
    }
    return item


def invalid_item(title: str, subtitle: str) -> list:
    return [{"title": title, "subtitle": subtitle, "valid": False}]


def no_result_item(result: DictionaryResult, quicklookurl: str) -> list:
    title = f"未找到 “{result.query}”"
    return [{
        "title": title,
        "subtitle": "按回车在有道词典中打开",
        "arg": compact_action("open", query=result.query),
        "valid": True,
        "quicklookurl": quicklookurl,
    }]


def dictionary_items(result: DictionaryResult, quicklookurl: str) -> list:
    items = []
    pronunciation = pronunciation_item(result, quicklookurl)
    if pronunciation:
        items.append(pronunciation)

    for sense in result.senses:
        for meaning in sense.text.split("；"):
            meaning = meaning.strip()
            if meaning:
                title = f"{sense.pos} {meaning}".strip()
                items.append(copy_item(title, "释义", quicklookurl))

    for translation in result.fallback_translations:
        items.append(copy_item(translation, "网络翻译", quicklookurl))

    if result.forms:
        forms = "；".join(f"{form.name} {form.value}" for form in result.forms)
        items.append(copy_item(forms, "词形变化", quicklookurl))
    return items


def build_items(
    query: str,
    config: Config,
    fetcher=fetch_payload,
    translation_fetcher=fetch_translation,
) -> list:
    query = (query or "").strip()
    if not query:
        return invalid_item("有道翻译", "请输入要翻译的内容")
    if is_file_selection(query):
        return invalid_item("不支持查询文件路径", "请先选中文本，再使用 Hotkey 查询")
    if classify_query(query) == "unsupported":
        return invalid_item("仅支持中文和英文", "请输入中文汉字、拉丁字母、数字或标点")

    try:
        payload = fetcher(query, config)
        result = parse_dictionary_result(query, payload)
    except LookupError as error:
        return invalid_item("有道词典请求失败", str(error))
    except InvalidResponseError as error:
        return invalid_item("有道词典响应无效", str(error))

    quicklookurl = build_result_url(query)
    if result.senses:
        return dictionary_items(result, quicklookurl)

    if config.translation_enabled:
        try:
            translation = translation_fetcher(query, config)
        except TranslationRequestError as error:
            return invalid_item("有道翻译请求失败", str(error))
        except InvalidTranslationResponseError as error:
            return invalid_item("有道翻译响应无效", str(error))
        if translation:
            return [copy_item(translation, "翻译", quicklookurl)]

    if result.fallback_translations:
        return dictionary_items(result, quicklookurl)
    return no_result_item(result, quicklookurl)


def run(
    argv=None, env=None, fetcher=fetch_payload, translation_fetcher=fetch_translation
) -> str:
    args = sys.argv[1:] if argv is None else argv
    query = args[0] if args else ""
    config = load_config(os.environ if env is None else env)
    items = build_items(query, config, fetcher, translation_fetcher)
    return json.dumps({"items": items}, ensure_ascii=False)


def main(argv=None):
    sys.stdout.write(run(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
