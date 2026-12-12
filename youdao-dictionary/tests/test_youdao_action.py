import importlib.util
import io
import pathlib
import unittest
import urllib.error
from contextlib import redirect_stderr
from unittest import mock
from urllib.parse import parse_qs, urlparse


SCRIPT_PATH = pathlib.Path(__file__).resolve().parents[1] / "workflow" / "youdao_action.py"


def load_module():
    spec = importlib.util.spec_from_file_location("youdao_action", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


youdao_action = load_module()


def audio_response(body=b"mp3-bytes", content_type="audio/mpeg"):
    response = io.BytesIO(body)
    response.headers = {"Content-Type": content_type}
    return response


class YoudaoActionTests(unittest.TestCase):
    def test_action_timeout_accepts_only_bounded_positive_values(self):
        self.assertEqual(youdao_action.parse_timeout("2.75"), 2.75)
        self.assertEqual(youdao_action.parse_timeout("60"), 60.0)
        for value in (
            "nan",
            "inf",
            "+Infinity",
            "-Infinity",
            "0",
            "-1",
            "60.0001",
            "1e308",
            "bad",
            None,
        ):
            with self.subTest(value=value):
                self.assertEqual(youdao_action.parse_timeout(value), 5.0)

    def test_parse_action_accepts_only_the_compact_lookup_action_schemas(self):
        self.assertEqual(
            youdao_action.parse_action('{"action":"copy","text":"释义"}'),
            {"action": "copy", "text": "释义"},
        )
        self.assertEqual(
            youdao_action.parse_action('{"action":"pronounce","text":"hello","accent":"us"}'),
            {"action": "pronounce", "text": "hello", "accent": "us"},
        )
        self.assertEqual(
            youdao_action.parse_action('{"action":"open","query":"hello world"}'),
            {"action": "open", "query": "hello world"},
        )

        for raw in (
            "not json",
            "[]",
            '{"action":"delete","path":"/tmp/x"}',
            '{"action":"copy","text":"   "}',
            '{"action":"pronounce","text":"hello","accent":"au"}',
            '{"action":"pronounce","text":"你好","accent":"default"}',
            '{"action":"pronounce","text":"hello","accent":[]}',
            '{"action":"open","query":"hello","url":"https://evil.example"}',
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    youdao_action.parse_action(raw)

    def test_copy_text_sends_exact_utf8_bytes_to_fixed_pbcopy_argv(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))

        youdao_action.copy_text("你好; $(open /tmp/nope)", runner=runner)

        self.assertEqual(
            calls,
            [(
                ["/usr/bin/pbcopy"],
                {"input": "你好; $(open /tmp/nope)".encode("utf-8"), "check": True},
            )],
        )

    def test_build_pronunciation_url_uses_fixed_host_encoded_text_and_accent_mapping(self):
        expected_queries = {
            "us": {"audio": ["hello world; &"], "type": ["2"]},
            "uk": {"audio": ["hello world; &"], "type": ["1"]},
        }
        for accent, expected_query in expected_queries.items():
            with self.subTest(accent=accent):
                parsed = urlparse(
                    youdao_action.build_pronunciation_url("hello world; &", accent)
                )
                self.assertEqual(parsed.scheme, "https")
                self.assertEqual(parsed.netloc, "dict.youdao.com")
                self.assertEqual(parsed.path, "/dictvoice")
                self.assertEqual(parse_qs(parsed.query), expected_query)

    def test_pronounce_downloads_audio_plays_it_and_removes_the_temporary_file(self):
        played_paths = []

        def opener(url, timeout):
            self.assertEqual(timeout, 5.0)
            self.assertEqual(
                url,
                "https://dict.youdao.com/dictvoice?audio=hello&type=2",
            )
            return audio_response()

        def runner(argv, **kwargs):
            self.assertEqual(kwargs, {"check": True})
            self.assertEqual(argv[0], "/usr/bin/afplay")
            path = pathlib.Path(argv[1])
            self.assertEqual(path.suffix, ".mp3")
            self.assertEqual(path.read_bytes(), b"mp3-bytes")
            played_paths.append(path)

        self.assertTrue(youdao_action.pronounce("hello", "us", opener=opener, runner=runner))
        self.assertEqual(len(played_paths), 1)
        self.assertFalse(played_paths[0].exists())

    def test_pronounce_rejects_non_audio_response_and_notifies_without_query_interpolation(self):
        calls = []
        query = 'hello"; do shell script "bad"; --'

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertFalse(
                youdao_action.pronounce(
                    query,
                    "uk",
                    opener=mock.Mock(return_value=audio_response(b"not audio", "text/html")),
                    runner=runner,
                )
            )

        self.assertIn("Pronunciation failed:", stderr.getvalue())
        self.assertEqual(calls[0][0][0], "/usr/bin/osascript")
        self.assertEqual(calls[0][1], {"check": True})
        self.assertNotIn(query, " ".join(calls[0][0]))

    def test_pronounce_rejects_empty_audio_without_starting_the_player(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertFalse(
                youdao_action.pronounce(
                    "empty",
                    "uk",
                    opener=mock.Mock(return_value=audio_response(b"")),
                    runner=runner,
                )
            )
        self.assertEqual([argv[0] for argv, _kwargs in calls], ["/usr/bin/osascript"])
        self.assertIn("Response audio is empty", stderr.getvalue())

    def test_pronounce_removes_temporary_audio_when_playback_and_notification_fail(self):
        temporary_paths = []

        def runner(argv, **kwargs):
            self.assertEqual(kwargs, {"check": True})
            if argv[0] == "/usr/bin/afplay":
                path = pathlib.Path(argv[1])
                self.assertTrue(path.exists())
                temporary_paths.append(path)
                raise RuntimeError("afplay failed")
            self.assertEqual(argv[0], "/usr/bin/osascript")
            raise RuntimeError("notification failed")

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertFalse(
                youdao_action.pronounce(
                    "hello",
                    "uk",
                    opener=mock.Mock(return_value=audio_response()),
                    runner=runner,
                )
            )

        self.assertEqual(len(temporary_paths), 1)
        self.assertFalse(temporary_paths[0].exists())
        self.assertIn("afplay failed", stderr.getvalue())
        self.assertIn("notification failed", stderr.getvalue())

    def test_open_result_passes_injection_shaped_query_only_as_fixed_youdao_url_data(self):
        calls = []
        query = "hello & open https://evil.example; $(whoami)"

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))

        youdao_action.open_result(query, runner=runner)

        self.assertEqual(calls[0][0][0], "/usr/bin/open")
        self.assertEqual(calls[0][1], {"check": True})
        parsed = urlparse(calls[0][0][1])
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "dict.youdao.com")
        self.assertEqual(parsed.path, "/result")
        self.assertEqual(parse_qs(parsed.query), {"word": [query], "lang": ["en"]})

    @mock.patch.object(youdao_action, "copy_text")
    @mock.patch.object(youdao_action, "pronounce", return_value=True)
    @mock.patch.object(youdao_action, "open_result")
    def test_dispatch_routes_only_valid_actions_and_rejects_invalid_input_before_side_effects(
        self, open_result, pronounce, copy_text
    ):
        self.assertTrue(youdao_action.dispatch('{"action":"copy","text":"释义"}'))
        self.assertTrue(
            youdao_action.dispatch('{"action":"pronounce","text":"hello","accent":"uk"}')
        )
        self.assertTrue(youdao_action.dispatch('{"action":"open","query":"hello"}'))

        with self.assertRaises(ValueError):
            youdao_action.dispatch('{"action":"open","query":"hello","command":"open"}')
        copy_text.assert_called_once_with("释义")
        pronounce.assert_called_once_with("hello", "uk", timeout=mock.ANY)
        open_result.assert_called_once_with("hello")

    @mock.patch.object(youdao_action, "pronounce", return_value=True)
    def test_dispatch_passes_environment_timeout_to_pronunciation_download(self, pronounce):
        self.assertTrue(
            youdao_action.dispatch(
                '{"action":"pronounce","text":"hello","accent":"uk"}',
                env={"TIMEOUT_SECONDS": "2.75"},
            )
        )
        pronounce.assert_called_once_with("hello", "uk", timeout=2.75)

    def test_pronounce_revalidates_timeout_and_passes_default_to_opener(self):
        calls = []

        def opener(url, timeout):
            calls.append((url, timeout))
            return audio_response()

        self.assertTrue(
            youdao_action.pronounce(
                "hello",
                "us",
                opener=opener,
                runner=lambda _argv, **_kwargs: None,
                timeout=float("inf"),
            )
        )
        self.assertEqual(calls[0][1], 5.0)

    @mock.patch("tempfile.NamedTemporaryFile")
    def test_pronounce_download_failure_never_creates_audio_or_starts_afplay(self, temporary_file):
        query = "hello; $(open /tmp/nope)"
        runner = mock.Mock()
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertFalse(
                youdao_action.pronounce(
                    query,
                    "us",
                    opener=mock.Mock(side_effect=OSError("download failed")),
                    runner=runner,
                )
            )

        temporary_file.assert_not_called()
        runner.assert_called_once()
        argv = runner.call_args.args[0]
        self.assertEqual(argv[0], "/usr/bin/osascript")
        self.assertNotIn(query, " ".join(argv))
        self.assertIn("download failed", stderr.getvalue())

    def test_pronunciation_production_redirect_handler_rejects_cross_host_and_https_downgrade(self):
        handler = youdao_action.RejectRedirectHandler()
        production_handlers = youdao_action.production_opener().__self__.handlers
        request = youdao_action.urllib.request.Request(
            "https://dict.youdao.com/dictvoice?audio=hello&type=2"
        )

        self.assertTrue(
            any(isinstance(item, youdao_action.RejectRedirectHandler) for item in production_handlers)
        )

        for destination in (
            "https://evil.example/audio.mp3",
            "http://dict.youdao.com/dictvoice?audio=hello&type=2",
        ):
            with self.subTest(destination=destination):
                with self.assertRaises(urllib.error.HTTPError):
                    handler.redirect_request(
                        request,
                        None,
                        302,
                        "Found",
                        {},
                        destination,
                    )

    @mock.patch("tempfile.NamedTemporaryFile")
    def test_pronunciation_redirect_failure_notifies_without_creating_or_playing_audio(
        self, temporary_file
    ):
        error = urllib.error.HTTPError(
            "https://evil.example/audio.mp3", 302, "Redirects are not allowed", {}, None
        )
        opener = mock.Mock(side_effect=error)
        runner = mock.Mock()
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertFalse(
                youdao_action.pronounce("hello", "us", opener=opener, runner=runner)
            )

        opener.assert_called_once_with(mock.ANY, timeout=5.0)
        temporary_file.assert_not_called()
        runner.assert_called_once()
        self.assertEqual(runner.call_args.args[0][0], "/usr/bin/osascript")
        self.assertIn("Redirects are not allowed", stderr.getvalue())

    @mock.patch.object(youdao_action, "dispatch", return_value=True)
    def test_main_reports_dispatch_errors(self, dispatch):
        raw = '{"action":"copy","text":"ok"}'
        self.assertEqual(youdao_action.main([raw]), 0)
        dispatch.assert_called_once_with(raw, env=None)

        dispatch.side_effect = ValueError("bad action")
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(youdao_action.main(["not valid"]), 1)
        self.assertIn("bad action", stderr.getvalue())

    @mock.patch.object(youdao_action, "copy_text")
    @mock.patch.object(youdao_action, "pronounce")
    @mock.patch.object(youdao_action, "open_result")
    def test_non_string_action_is_rejected_by_parse_and_main_before_any_side_effect(
        self, open_result, pronounce, copy_text
    ):
        raw = '{"action":[],"text":"hello"}'
        with self.assertRaises(ValueError):
            youdao_action.parse_action(raw)

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(youdao_action.main([raw]), 1)
        self.assertIn("Invalid action", stderr.getvalue())
        copy_text.assert_not_called()
        pronounce.assert_not_called()
        open_result.assert_not_called()

    def test_action_script_uses_the_required_system_python_shebang(self):
        self.assertEqual(SCRIPT_PATH.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/python3")


if __name__ == "__main__":
    unittest.main()
