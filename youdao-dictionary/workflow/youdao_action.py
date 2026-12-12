#!/usr/bin/python3
"""Run the copy, open and pronunciation actions emitted by the Script Filter."""

import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request


ACTION_FIELDS = {
    "copy": {"action", "text"},
    "pronounce": {"action", "text", "accent"},
    "open": {"action", "query"},
}
VOICE_TYPES = {"uk": "1", "us": "2"}
DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_TIMEOUT_SECONDS = 60.0


class RejectRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        raise urllib.error.HTTPError(
            new_url,
            code,
            "Redirects are not allowed",
            headers,
            file_pointer,
        )


def parse_timeout(value) -> float:
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_SECONDS
    return timeout if 0 < timeout <= MAX_TIMEOUT_SECONDS else DEFAULT_TIMEOUT_SECONDS


def parse_action(raw: str) -> dict:
    try:
        action = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as error:
        raise ValueError("Action must be a JSON object") from error
    if not isinstance(action, dict):
        raise ValueError("Action must be a JSON object")

    name = action.get("action")
    if not isinstance(name, str) or name not in ACTION_FIELDS:
        raise ValueError("Unsupported action")
    if action.keys() != ACTION_FIELDS[name]:
        raise ValueError("Unsupported action")
    required_field = "query" if name == "open" else "text"
    value = action.get(required_field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{required_field} must be a non-empty string")
    if name == "pronounce":
        accent = action["accent"]
        if not isinstance(accent, str) or accent not in VOICE_TYPES:
            raise ValueError("Unsupported accent")
    return action


def copy_text(text: str, runner=subprocess.run):
    return runner(["/usr/bin/pbcopy"], input=text.encode("utf-8"), check=True)


def build_pronunciation_url(text: str, accent: str) -> str:
    if accent not in VOICE_TYPES:
        raise ValueError("Unsupported accent")
    parameters = {"audio": text, "type": VOICE_TYPES[accent]}
    return "https://dict.youdao.com/dictvoice?" + urllib.parse.urlencode(parameters)


def notify_failure(runner=subprocess.run):
    return runner(
        [
            "/usr/bin/osascript",
            "-e",
            'display notification "Unable to play pronunciation" with title "Youdao Dictionary"',
        ],
        check=True,
    )


def response_content_type(response) -> str:
    headers = response.headers
    if hasattr(headers, "get_content_type"):
        return headers.get_content_type().lower()
    return headers.get("Content-Type", "").split(";", 1)[0].strip().lower()


def production_opener():
    return urllib.request.build_opener(RejectRedirectHandler()).open


def download_audio(text: str, accent: str, timeout, opener) -> bytes:
    url = build_pronunciation_url(text, accent)
    with opener(url, timeout=parse_timeout(timeout)) as response:
        if not response_content_type(response).startswith("audio/"):
            raise ValueError("Response content type is not audio")
        audio = response.read()
    if not audio:
        raise ValueError("Response audio is empty")
    return audio


def pronounce(
    text,
    accent,
    opener=None,
    runner=subprocess.run,
    notifier=notify_failure,
    timeout=DEFAULT_TIMEOUT_SECONDS,
) -> bool:
    try:
        if opener is None:
            opener = production_opener()
        audio = download_audio(text, accent, timeout, opener)
        with tempfile.NamedTemporaryFile(suffix=".mp3") as audio_file:
            audio_file.write(audio)
            audio_file.flush()
            runner(["/usr/bin/afplay", audio_file.name], check=True)
        return True
    except Exception as error:
        print(f"Pronunciation failed: {error}", file=sys.stderr)
        try:
            notifier(runner=runner)
        except Exception as notification_error:
            print(
                f"Pronunciation failure notification failed: {notification_error}",
                file=sys.stderr,
            )
        return False


def open_result(query: str, runner=subprocess.run):
    url = "https://dict.youdao.com/result?" + urllib.parse.urlencode(
        {"word": query, "lang": "en"}
    )
    return runner(["/usr/bin/open", url], check=True)


def dispatch(raw, env=None) -> bool:
    action = parse_action(raw)
    name = action["action"]
    if name == "copy":
        copy_text(action["text"])
    elif name == "pronounce":
        environment = os.environ if env is None else env
        return pronounce(
            action["text"],
            action["accent"],
            timeout=parse_timeout(environment.get("TIMEOUT_SECONDS")),
        )
    else:
        open_result(action["query"])
    return True


def main(argv=None, env=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Expected exactly one action JSON argument", file=sys.stderr)
        return 1
    try:
        return 0 if dispatch(args[0], env=env) else 1
    except ValueError as error:
        print(f"Invalid action: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
