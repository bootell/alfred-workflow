import http.client
import importlib.util
import io
import json
import pathlib
import unittest
import urllib.error
from contextlib import nullcontext
from functools import partial
from unittest import mock
from urllib.parse import parse_qs, urlparse


SCRIPT_PATH = pathlib.Path(__file__).resolve().parents[1] / "workflow" / "youdao_lookup.py"


def load_module():
    spec = importlib.util.spec_from_file_location("youdao_lookup", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


youdao_lookup = load_module()
OFFICIAL_CONFIG = youdao_lookup.Config(app_key="key", app_secret="secret")


def response_opener(body: bytes, *, status=200):
    """Stand in for urlopen and keep the request available for assertions."""
    response = io.BytesIO(body)
    response.status = status
    return mock.Mock(return_value=response)


def broken_response_opener(error):
    response = mock.Mock(status=200)
    response.read.side_effect = error
    return mock.Mock(return_value=nullcontext(response))


class YoudaoConfigurationTests(unittest.TestCase):
    def test_config_defaults_and_lookup_url_use_the_fixed_youdao_contract(self):
        config = youdao_lookup.load_config({})
        parsed = urlparse(youdao_lookup.build_lookup_url("hello world"))

        self.assertEqual(config.timeout_seconds, 5.0)
        self.assertEqual(config.app_key, "")
        self.assertEqual(config.app_secret, "")
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "dict.youdao.com")
        self.assertEqual(parsed.path, "/jsonapi")
        self.assertEqual(
            parse_qs(parsed.query),
            {
                "q": ["hello world"],
                "doctype": ["json"],
                "jsonversion": ["2"],
                "client": ["mobile"],
                "dicts": ['{"count":3,"dicts":[["ec"],["ce"],["web_trans"]]}'],
            },
        )

    def test_config_strips_official_api_credentials(self):
        config = youdao_lookup.load_config({
            "YOUDAO_APP_KEY": "  app-key  ",
            "YOUDAO_APP_SECRET": "  app-secret  ",
        })

        self.assertEqual(config.app_key, "app-key")
        self.assertEqual(config.app_secret, "app-secret")
        self.assertIn("app-key", repr(config))
        self.assertNotIn("app-secret", repr(config))

    def test_lookup_timeout_accepts_only_bounded_positive_values_and_fetch_revalidates_config(self):
        self.assertEqual(
            youdao_lookup.load_config({"TIMEOUT_SECONDS": "60"}).timeout_seconds,
            60.0,
        )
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
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    youdao_lookup.load_config({"TIMEOUT_SECONDS": value}).timeout_seconds,
                    5.0,
                )

        opener = response_opener(b"{}")
        youdao_lookup.fetch_payload(
            "hello",
            youdao_lookup.Config(timeout_seconds=1e308),
            opener=opener,
        )
        self.assertEqual(opener.call_args.kwargs["timeout"], 5.0)


class DictionaryParsingTests(unittest.TestCase):
    def test_parse_english_word_reads_ec_senses_and_simple_word_forms(self):
        payload = {
            "simple": {
                "word": [{
                    "ukphone": "rʌn",
                    "usphone": "rʌn",
                    "wfs": [
                        {"wf": {"name": "过去式", "value": "ran"}},
                        {"wf": {"name": "过去分词", "value": "run"}},
                    ],
                }]
            },
            "ec": {
                "word": [{
                    "trs": [
                        {"pos": "v.", "tr": [{"l": {"i": ["跑；运行"]}}]},
                        {"pos": "n.", "tr": [{"l": {"i": ["跑步"]}}]},
                    ]
                }]
            },
        }

        result = youdao_lookup.parse_dictionary_result(" run ", payload)

        self.assertEqual(result.query, "run")
        self.assertEqual(result.language, "en")
        self.assertEqual(result.uk_phonetic, "rʌn")
        self.assertEqual(result.us_phonetic, "rʌn")
        self.assertEqual(
            result.senses,
            (
                youdao_lookup.Sense("v.", "跑；运行"),
                youdao_lookup.Sense("n.", "跑步"),
            ),
        )
        self.assertEqual(
            result.forms,
            (
                youdao_lookup.WordForm("过去式", "ran"),
                youdao_lookup.WordForm("过去分词", "run"),
            ),
        )

    def test_parse_english_phrase_keeps_definition_without_a_part_of_speech(self):
        result = youdao_lookup.parse_dictionary_result(
            "look after",
            {
                "ec": {"word": [{"trs": [{"tr": [{"l": {"i": ["照顾"]}}]}]}]},
            },
        )

        self.assertEqual(result.senses, (youdao_lookup.Sense("", "照顾"),))

    def test_parse_splits_leading_pos_from_ec_definition_and_reads_forms_from_simple_and_ec(self):
        result = youdao_lookup.parse_dictionary_result(
            "test",
            {
                "simple": {"word": [{
                    "wfs": [{"wf": {"name": "复数", "value": "tests"}}],
                }]},
                "ec": {"word": [{
                    "trs": [{"tr": [{"l": {"i": ["v. 测试；检验"]}}]}],
                    "wfs": [{"wf": {"name": "过去式", "value": "tested"}}],
                }]},
            },
        )

        self.assertEqual(result.senses, (youdao_lookup.Sense("v.", "测试；检验"),))
        self.assertEqual(
            result.forms,
            (youdao_lookup.WordForm("复数", "tests"), youdao_lookup.WordForm("过去式", "tested")),
        )

    def test_parse_chinese_mixed_nodes_prefers_text_nodes_and_omits_phonetics(self):
        result = youdao_lookup.parse_dictionary_result(
            "你好",
            {
                "ce": {
                    "word": [{
                        "trs": [{
                            "tr": [{"l": {"i": [{"#text": "你好", "@type": "meta"}, {"@type": "structural"}, "您好"]}}]
                        }],
                    }]
                }
            },
        )

        self.assertEqual(result.language, "zh")
        self.assertEqual(result.uk_phonetic, "")
        self.assertEqual(result.us_phonetic, "")
        self.assertEqual(result.senses, (youdao_lookup.Sense("", "你好 您好"),))

    def test_parse_ce_uses_target_i_text_without_appending_hash_tran(self):
        result = youdao_lookup.parse_dictionary_result(
            "你好",
            {
                "ce": {
                    "word": [{
                        "trs": [
                            {
                                "tr": [{
                                    "l": {
                                        "i": [
                                            "",
                                            {
                                                "#text": "hello",
                                                "@action": "link",
                                                "@href": "app:ds:hello",
                                            },
                                        ],
                                        "#tran": "喂，你好（用于问候或打招呼）；",
                                    }
                                }]
                            },
                            {
                                "tr": [{
                                    "l": {
                                        "i": [{"#text": "hi", "@action": "link"}],
                                        "#tran": "嗨！（表示问候）；",
                                    }
                                }]
                            },
                        ],
                    }]
                }
            },
        )

        self.assertEqual(
            result.senses,
            (youdao_lookup.Sense("", "hello"), youdao_lookup.Sense("", "hi")),
        )

    def test_parse_ec_uses_i_definition_without_sentence_metadata_or_markup(self):
        result = youdao_lookup.parse_dictionary_result(
            "how are you today",
            {
                "ec": {"word": [{"trs": [{"tr": [{"l": {
                    "sentence": [{
                        "enShow": "<b>How are you today</b>?",
                        "en": "How are you today?",
                        "type": "双语例句-《精编例句》",
                        "zh": "你今天怎么样？",
                    }],
                    "i": ["你今天怎么样：一种用于询问对方当天情况的问候语。"],
                }}]}]}]},
            },
        )

        self.assertEqual(
            result.senses,
            (youdao_lookup.Sense("", "你今天怎么样：一种用于询问对方当天情况的问候语。"),),
        )
        self.assertNotIn("<b>", result.senses[0].text)
        self.assertNotIn("双语例句", result.senses[0].text)

    def test_parse_chinese_query_prefers_ce_senses_when_simple_is_also_present(self):
        result = youdao_lookup.parse_dictionary_result(
            "你好",
            {
                "simple": {"word": [{"ukphone": "həˈləʊ"}]},
                "ce": {"word": [{
                    "trs": [{"tr": [{"l": {"i": ["hello"]}}]}],
                }]},
                "web_trans": {"web-translation": [{"trans": [{"value": "网络释义"}]}]},
            },
        )

        self.assertEqual(result.language, "zh")
        self.assertEqual(result.uk_phonetic, "")
        self.assertEqual(result.senses, (youdao_lookup.Sense("", "hello"),))
        self.assertEqual(result.fallback_translations, ())

    def test_parse_english_uses_ec_phonetics_when_simple_omits_them(self):
        result = youdao_lookup.parse_dictionary_result(
            "hello",
            {
                "simple": {"word": [{"return-phrase": "hello"}]},
                "ec": {"word": [{
                    "ukphone": "həˈləʊ",
                    "usphone": "həˈloʊ",
                    "trs": [{"tr": [{"l": {"i": ["你好"]}}]}],
                }]},
            },
        )

        self.assertEqual(result.uk_phonetic, "həˈləʊ")
        self.assertEqual(result.us_phonetic, "həˈloʊ")

    def test_parse_uses_network_translations_only_when_dictionary_senses_are_absent(self):
        result = youdao_lookup.parse_dictionary_result(
            "unknown",
            {
                "web_trans": {
                    "web-translation": [
                        {"trans": [{"value": "网络释义"}, {"value": "web meaning"}]}
                    ]
                }
            },
        )

        self.assertEqual(result.senses, ())
        self.assertEqual(result.fallback_translations, ("网络释义", "web meaning"))

    def test_parse_uses_network_translations_when_only_other_language_section_has_senses(self):
        result = youdao_lookup.parse_dictionary_result(
            "hello",
            {
                "ce": {"word": [{"trs": [{"tr": [{"l": {"i": ["你好"]}}]}]}]},
                "web_trans": {"web-translation": [{"trans": [{"value": "网络释义"}]}]},
            },
        )

        self.assertEqual(result.senses, ())
        self.assertEqual(result.fallback_translations, ("网络释义",))

    def test_parse_preserves_order_while_removing_exact_duplicates(self):
        result = youdao_lookup.parse_dictionary_result(
            "echo",
            {
                "simple": {
                    "word": [{
                        "wfs": [
                            {"wf": {"name": "复数", "value": "echoes"}},
                            {"wf": {"name": "复数", "value": "echoes"}},
                            {"wf": {"name": "过去式", "value": "echoed"}},
                        ],
                    }]
                },
                "ec": {"word": [{"trs": [
                    {"pos": "n.", "tr": [{"l": {"i": ["回声"]}}]},
                    {"pos": "n.", "tr": [{"l": {"i": ["回声"]}}]},
                    {"pos": "v.", "tr": [{"l": {"i": ["回响"]}}]},
                ]}]},
            },
        )

        self.assertEqual(
            result.senses,
            (youdao_lookup.Sense("n.", "回声"), youdao_lookup.Sense("v.", "回响")),
        )
        self.assertEqual(
            result.forms,
            (youdao_lookup.WordForm("复数", "echoes"), youdao_lookup.WordForm("过去式", "echoed")),
        )

    def test_parse_normalizes_mixed_word_translation_and_recursive_pos_nodes(self):
        result = youdao_lookup.parse_dictionary_result(
            "mix",
            {
                "simple": {
                    "word": [
                        None,
                        "not-a-word-object",
                        {
                            "wfs": [None, "ignored", {"wf": {"name": "过去式", "value": "mixed"}}],
                        },
                    ]
                },
                "ec": {
                    "word": [
                        None,
                        "ignored",
                        {
                            "trs": [
                                None,
                                "直接释义",
                                {"#text": "字典自身文本"},
                                {
                                    "pos": [{"#text": "v."}],
                                    "tr": {"l": {"i": "嵌套释义"}},
                                },
                            ]
                        },
                    ]
                },
                "ce": None,
                "web_trans": "ignored-section",
            },
        )

        self.assertEqual(
            result.senses,
            (
                youdao_lookup.Sense("", "直接释义"),
                youdao_lookup.Sense("", "字典自身文本"),
                youdao_lookup.Sense("v.", "嵌套释义"),
            ),
        )
        self.assertEqual(result.forms, (youdao_lookup.WordForm("过去式", "mixed"),))

    def test_parse_normalizes_mixed_web_translation_shapes_with_stable_dedupe(self):
        result = youdao_lookup.parse_dictionary_result(
            "fallback",
            {
                "simple": None,
                "ec": "ignored-section",
                "ce": None,
                "web_trans": {
                    "web-translation": [
                        None,
                        "ignored-entry",
                        {
                            "trans": [
                                None,
                                "直接网络释义",
                                {"value": "值释义"},
                                {"value": {"#text": "递归值释义"}},
                                {"#text": "节点自身释义"},
                                "直接网络释义",
                            ]
                        },
                    ]
                },
            },
        )

        self.assertEqual(
            result.fallback_translations,
            ("直接网络释义", "值释义", "递归值释义", "节点自身释义"),
        )

    def test_only_non_object_explicit_word_structure_becomes_invalid_item_and_run_json(self):
        payload = {"simple": {"word": [None, "broken"]}}

        items = youdao_lookup.build_items(
            "hello",
            youdao_lookup.load_config({}),
            fetcher=lambda _query, _config: payload,
        )
        output = youdao_lookup.run(
            ["hello"],
            env={},
            fetcher=lambda _query, _config: payload,
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "有道词典响应无效")
        self.assertFalse(items[0]["valid"])
        self.assertEqual(json.loads(output), {"items": items})


class YoudaoRequestTests(unittest.TestCase):
    def test_v3_signature_input_and_digest_follow_the_official_contract(self):
        self.assertEqual(youdao_lookup.translation_sign_input("hello"), "hello")
        self.assertEqual(
            youdao_lookup.translation_sign_input("abcdefghijklmnopqrstuvwxyz"),
            "abcdefghij26qrstuvwxyz",
        )
        self.assertEqual(
            youdao_lookup.build_translation_sign(
                "hello", "app-key", "salt", "1700000000", "secret"
            ),
            "48f9d1948f0b921c79aa6006c21962554011c346f28b51361cc371c7f61c1770",
        )
        self.assertEqual(
            youdao_lookup.build_translation_sign(
                "abcdefghijklmnopqrstuvwxyz",
                "app-key",
                "SALT",
                "1700000001",
                "SECRET",
            ),
            "c3e6aa6d39d58f2b8ff488386785bbfa1c037b3489650adfeca646baf2e01e89",
        )

    def test_translation_request_is_https_post_with_exact_v3_form_and_no_secret(self):
        config = youdao_lookup.load_config({
            "YOUDAO_APP_KEY": "app-key",
            "YOUDAO_APP_SECRET": "secret-value",
        })

        request = youdao_lookup.build_translation_request(
            "Hello world", config, salt="fixed-salt", curtime="1700000000"
        )
        parsed_url = urlparse(request.full_url)
        form = parse_qs(request.data.decode("utf-8"))

        self.assertEqual(request.method, "POST")
        self.assertEqual(parsed_url.scheme, "https")
        self.assertEqual(parsed_url.netloc, "openapi.youdao.com")
        self.assertEqual(parsed_url.path, "/api")
        self.assertEqual(parsed_url.query, "")
        self.assertEqual(form, {
            "q": ["Hello world"],
            "from": ["auto"],
            "to": ["zh-CHS"],
            "appKey": ["app-key"],
            "salt": ["fixed-salt"],
            "sign": ["58b90e596d147e1c312ff8027c0fc2a54181a119197ca71355d88ceda880ec33"],
            "signType": ["v3"],
            "curtime": ["1700000000"],
        })
        self.assertNotIn("secret-value", request.full_url)
        self.assertNotIn("secret-value", request.data.decode("utf-8"))
        self.assertEqual(
            request.get_header("Content-type"),
            "application/x-www-form-urlencoded; charset=utf-8",
        )
        self.assertTrue(
            request.get_header("User-agent").startswith("alfred-youdao-dictionary/")
        )

    def test_translation_request_selects_english_for_chinese_source(self):
        config = youdao_lookup.load_config({
            "YOUDAO_APP_KEY": "app-key",
            "YOUDAO_APP_SECRET": "secret",
        })

        request = youdao_lookup.build_translation_request(
            "今天天气很好。", config, salt="fixed", curtime="1700000000"
        )

        self.assertEqual(parse_qs(request.data.decode("utf-8"))["to"], ["en"])

    def test_fetch_payload_rejects_timeout_malformed_and_non_object_responses(self):
        def timeout_urlopen(_request, timeout):
            self.assertEqual(timeout, 5.0)
            raise TimeoutError("timed out")

        with self.assertRaises(youdao_lookup.LookupError):
            youdao_lookup.fetch_payload(
                "hello", youdao_lookup.load_config({}), opener=timeout_urlopen
            )

        for body in (b"not json", b"[]", b"\xff"):
            with self.subTest(body=body):
                with self.assertRaises(youdao_lookup.InvalidResponseError):
                    youdao_lookup.fetch_payload(
                        "hello", youdao_lookup.load_config({}), opener=response_opener(body)
                    )

    def test_lookup_production_redirect_handler_rejects_cross_host_and_https_downgrade(self):
        handler = youdao_lookup.RejectRedirectHandler()
        production_handlers = youdao_lookup.production_opener().__self__.handlers
        request = youdao_lookup.urllib.request.Request(
            "https://dict.youdao.com/jsonapi?q=hello"
        )

        self.assertTrue(
            any(isinstance(item, youdao_lookup.RejectRedirectHandler) for item in production_handlers)
        )

        for destination in (
            "https://evil.example/collect",
            "http://dict.youdao.com/jsonapi?q=hello",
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

    def test_fetch_payload_uses_utf8_fixed_request_and_positive_configured_timeout(self):
        opener = response_opener(b'{"simple": {}}')
        payload = youdao_lookup.fetch_payload(
            "你好 world",
            youdao_lookup.Config(timeout_seconds=2.5),
            opener=opener,
        )

        request = opener.call_args.args[0]
        timeout = opener.call_args.kwargs["timeout"]
        self.assertEqual(payload, {"simple": {}})
        self.assertEqual(timeout, 2.5)
        self.assertEqual(urlparse(request.full_url).netloc, "dict.youdao.com")
        self.assertEqual(parse_qs(urlparse(request.full_url).query)["q"], ["你好 world"])
        self.assertTrue(request.get_header("User-agent").startswith("alfred-youdao-dictionary/"))

    def test_fetch_translation_uses_configured_timeout_and_joins_stripped_results(self):
        payload = {"errorCode": "0", "translation": ["  第一行  ", "第二行", "   "]}
        opener = response_opener(json.dumps(payload).encode("utf-8"))
        config = youdao_lookup.Config(timeout_seconds=2.5, app_key="key", app_secret="secret")
        translation = youdao_lookup.fetch_translation("hello", config, opener=opener)

        self.assertEqual(translation, "第一行\n第二行")
        self.assertEqual(opener.call_args.kwargs["timeout"], 2.5)
        self.assertEqual(opener.call_args.args[0].method, "POST")

    @mock.patch("time.time", return_value=1700000000.987)
    @mock.patch("uuid.uuid4", return_value=mock.Mock(hex="fixed-uuid-hex"))
    def test_fetch_translation_default_uuid_and_time_are_used_in_the_v3_signature(
        self, uuid4, current_time
    ):
        opener = response_opener(b'{"errorCode":"0","translation":["hello"]}')
        config = youdao_lookup.Config(app_key="app-key", app_secret="secret")
        translation = youdao_lookup.fetch_translation("hello", config, opener=opener)
        uuid4.assert_called_once_with()
        current_time.assert_called_once_with()

        form = parse_qs(opener.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(translation, "hello")
        self.assertEqual(form["salt"], ["fixed-uuid-hex"])
        self.assertEqual(form["curtime"], ["1700000000"])
        self.assertEqual(
            form["sign"],
            ["081b7807b73ffba06f5c20f28b2aae7f1bba7386d23f2427dc879f990ade8c16"],
        )

    def test_fetch_translation_returns_empty_only_for_explicit_empty_translation_array(self):
        for payload in (
            {"errorCode": 0, "translation": []},
            {"errorCode": "0", "translation": [" ", "\n"]},
        ):
            with self.subTest(payload=payload):
                opener = response_opener(json.dumps(payload).encode("utf-8"))
                translation = youdao_lookup.fetch_translation("hello", OFFICIAL_CONFIG, opener)
                self.assertEqual(translation, "")

    def test_fetch_translation_rejects_missing_credentials_before_network(self):
        opener = mock.Mock()
        for config in (
            youdao_lookup.Config(app_secret="secret"),
            youdao_lookup.Config(app_key="key"),
            youdao_lookup.Config(app_key="   ", app_secret="secret"),
            youdao_lookup.Config(app_key="key", app_secret="\t\n"),
        ):
            with self.subTest(config=config):
                with self.assertRaises(youdao_lookup.MissingCredentialsError):
                    youdao_lookup.fetch_translation("hello", config, opener=opener)
        opener.assert_not_called()

    def test_fetch_translation_maps_network_http_and_redirect_failures_without_secret(self):
        config = youdao_lookup.Config(app_key="key", app_secret="do-not-leak")

        failures = (
            TimeoutError("timed out"),
            urllib.error.URLError("offline"),
            urllib.error.HTTPError(
                "https://openapi.youdao.com/api", 500, "Server Error", {}, None
            ),
            urllib.error.HTTPError(
                "https://evil.example/collect", 302, "Redirects are not allowed", {}, None
            ),
        )
        for failure in failures:
            with self.subTest(failure=failure):
                with self.assertRaises(youdao_lookup.TranslationRequestError) as raised:
                    youdao_lookup.fetch_translation(
                        "hello", config, opener=mock.Mock(side_effect=failure)
                    )
                self.assertNotIn("do-not-leak", str(raised.exception))

        for status, message in ((503, "HTTP 503"), (None, "HTTP 状态码缺失")):
            with self.subTest(status=status):
                opener = response_opener(
                    b'{"errorCode":"0","translation":["hello"]}', status=status
                )
                with self.assertRaisesRegex(youdao_lookup.TranslationRequestError, message):
                    youdao_lookup.fetch_translation("hello", config, opener=opener)

    def test_fetch_translation_maps_known_service_error_codes_to_chinese(self):
        expected_messages = {
            "103": "文本过长",
            "108": "应用 ID 无效",
            "202": "签名校验失败",
            "206": "时间戳无效",
            "207": "请求重复",
            "401": "账户欠费",
            "411": "访问频率受限",
            "412": "长文本请求过于频繁",
        }
        for code, message in expected_messages.items():
            with self.subTest(code=code):
                body = json.dumps({"errorCode": code}).encode("utf-8")
                with self.assertRaises(youdao_lookup.InvalidTranslationResponseError) as raised:
                    youdao_lookup.fetch_translation(
                        "hello", OFFICIAL_CONFIG, opener=response_opener(body)
                    )
                self.assertIn(code, str(raised.exception))
                self.assertIn(message, str(raised.exception))

    def test_fetch_translation_rejects_malformed_json_object_code_and_translation_shapes(self):
        malformed_bodies = (
            b"not json",
            b"[]",
            b'{"translation": ["hello"]}',
            b'{"errorCode": "0"}',
            b'{"errorCode": "0", "translation": null}',
            b'{"errorCode": "0", "translation": "hello"}',
            b'{"errorCode": "0", "translation": ["hello", 1]}',
            b"\xff",
        )
        for body in malformed_bodies:
            with self.subTest(body=body):
                with self.assertRaises(youdao_lookup.InvalidTranslationResponseError):
                    youdao_lookup.fetch_translation(
                        "hello", OFFICIAL_CONFIG, opener=response_opener(body)
                    )

    def test_fetch_translation_maps_incomplete_response_body_to_request_error(self):
        opener = broken_response_opener(http.client.IncompleteRead(b'{"errorCode":"0"', 20))
        with self.assertRaises(youdao_lookup.TranslationRequestError) as raised:
            youdao_lookup.fetch_translation("hello", OFFICIAL_CONFIG, opener=opener)

        self.assertIn("响应内容不完整", str(raised.exception))
        self.assertNotIn("secret", str(raised.exception))

    def test_fetch_translation_sanitizes_other_http_protocol_errors(self):
        config = youdao_lookup.Config(app_key="key", app_secret="do-not-leak")
        opener = broken_response_opener(http.client.BadStatusLine("do-not-leak"))
        with self.assertRaises(youdao_lookup.TranslationRequestError) as raised:
            youdao_lookup.fetch_translation("hello", config, opener=opener)

        self.assertEqual(str(raised.exception), "HTTP 协议错误")
        self.assertNotIn("do-not-leak", str(raised.exception))


class AlfredItemTests(unittest.TestCase):
    def test_build_items_emits_phonetics_senses_forms_modifiers_and_quick_look(self):
        def fetcher(query, config):
            self.assertEqual(query, "run")
            self.assertEqual(config.timeout_seconds, 5.0)
            return {
                "simple": {"word": [{
                    "return-phrase": "running",
                    "ukphone": "rʌn",
                    "usphone": "rʌn",
                    "wfs": [{"wf": {"name": "过去式", "value": "ran"}}],
                }]},
                "ec": {"word": [{"trs": [
                    {"pos": "v.", "tr": [{"l": {"i": ["跑；运行"]}}]},
                    {"pos": "n.", "tr": [{"l": {"i": ["跑步"]}}]},
                ]}]},
            }

        items = youdao_lookup.build_items(" run ", youdao_lookup.load_config({}), fetcher=fetcher)

        self.assertEqual(
            [item["title"] for item in items],
            ["英 [rʌn]  美 [rʌn]", "v. 跑", "v. 运行", "n. 跑步", "过去式 ran"],
        )
        self.assertEqual(
            items[0]["subtitle"],
            "⌘↩ 播放英式发音  ·  ⌥↩ 播放美式发音",
        )
        self.assertEqual(
            json.loads(items[0]["arg"]),
            {"action": "copy", "text": "英 [rʌn]  美 [rʌn]"},
        )
        self.assertEqual(items[0]["icon"], {"path": "icon-pronunciation.png"})
        self.assertEqual(json.loads(items[1]["arg"]), {"action": "copy", "text": "v. 跑"})
        self.assertEqual(items[1]["text"]["copy"], "v. 跑")
        self.assertEqual(
            json.loads(items[0]["mods"]["cmd"]["arg"]),
            {"action": "pronounce", "text": "run", "accent": "uk"},
        )
        self.assertEqual(
            json.loads(items[0]["mods"]["alt"]["arg"]),
            {"action": "pronounce", "text": "run", "accent": "us"},
        )
        self.assertEqual(
            {item["quicklookurl"] for item in items},
            {"https://dict.youdao.com/result?word=run&lang=en"},
        )

    def test_current_language_dictionary_senses_win_without_official_translation(self):
        cases = (
            (
                "hello",
                {
                    "ec": {"word": [{"trs": ["你好"]}]},
                    "web_trans": {
                        "web-translation": [{"trans": [{"value": "网络"}]}]
                    },
                },
                "你好",
            ),
            (
                "你好",
                {
                    "ce": {"word": [{"trs": ["hello"]}]},
                    "web_trans": {
                        "web-translation": [{"trans": [{"value": "network"}]}]
                    },
                },
                "hello",
            ),
        )

        for query, payload, expected in cases:
            with self.subTest(query=query):
                translate = mock.Mock(return_value="机器译文")
                items = youdao_lookup.build_items(
                    query,
                    OFFICIAL_CONFIG,
                    fetcher=mock.Mock(return_value=payload),
                    translation_fetcher=translate,
                )
                self.assertEqual([item["title"] for item in items], [expected])
                translate.assert_not_called()

    def test_english_and_chinese_sentences_use_one_direct_translation_copy_item(self):
        cases = (
            ("How are you today?", "你今天怎么样？"),
            ("今天天气很好。", "The weather is nice today."),
        )

        for query, translation in cases:
            with self.subTest(query=query):
                translate = mock.Mock(return_value=translation)
                items = youdao_lookup.build_items(
                    query,
                    OFFICIAL_CONFIG,
                    fetcher=mock.Mock(return_value={}),
                    translation_fetcher=translate,
                )

                expected_quicklook = youdao_lookup.build_result_url(query)
                translate.assert_called_once_with(query, OFFICIAL_CONFIG)
                self.assertEqual(items, [{
                    "title": translation,
                    "subtitle": "翻译",
                    "arg": youdao_lookup.compact_action("copy", text=translation),
                    "valid": True,
                    "text": {"copy": translation, "largetype": translation},
                    "quicklookurl": expected_quicklook,
                }])
                self.assertNotIn("mods", items[0])
                self.assertNotIn("icon", items[0])

    def test_official_translation_wins_over_web_translation(self):
        items = youdao_lookup.build_items(
            "How are you?",
            OFFICIAL_CONFIG,
            fetcher=lambda _query, _config: {
                "web_trans": {
                    "web-translation": [{"trans": [{"value": "网络翻译"}]}]
                }
            },
            translation_fetcher=lambda _query, _config: "你好吗？",
        )

        self.assertEqual([item["title"] for item in items], ["你好吗？"])
        self.assertEqual(items[0]["subtitle"], "翻译")

    def test_empty_official_translation_falls_back_to_web_then_original_no_result(self):
        web_items = youdao_lookup.build_items(
            "unknown phrase",
            OFFICIAL_CONFIG,
            fetcher=lambda _query, _config: {
                "web_trans": {
                    "web-translation": [{"trans": [{"value": "网络释义"}]}]
                }
            },
            translation_fetcher=lambda _query, _config: "",
        )
        no_result_items = youdao_lookup.build_items(
            "unknown phrase",
            OFFICIAL_CONFIG,
            fetcher=lambda _query, _config: {},
            translation_fetcher=lambda _query, _config: "",
        )

        self.assertEqual(web_items[0]["title"], "网络释义")
        self.assertEqual(web_items[0]["subtitle"], "网络翻译")
        self.assertEqual(no_result_items[0]["title"], "未找到 “unknown phrase”")

    def test_web_fallback_depends_only_on_the_current_language_dictionary_senses(self):
        cases = (
            (
                "hello",
                {"ce": {"word": [{"trs": ["你好"]}]}},
            ),
            (
                "你好",
                {"ec": {"word": [{"trs": ["hello"]}]}},
            ),
        )

        for query, other_language_section in cases:
            with self.subTest(query=query):
                payload = {
                    **other_language_section,
                    "web_trans": {
                        "web-translation": [{"trans": [{"value": "当前语言网络释义"}]}]
                    },
                }
                items = youdao_lookup.build_items(
                    query,
                    OFFICIAL_CONFIG,
                    fetcher=mock.Mock(return_value=payload),
                    translation_fetcher=lambda _query, _config: "",
                )

                self.assertEqual([item["title"] for item in items], ["当前语言网络释义"])
                self.assertEqual(items[0]["subtitle"], "网络翻译")

    def test_missing_or_partial_credentials_skip_official_and_use_web_fallback(self):
        def unexpected_translation(_query, _config):
            self.fail("official translation must not run without both credentials")

        for env in (
            {},
            {"YOUDAO_APP_KEY": "key"},
            {"YOUDAO_APP_SECRET": "secret"},
            {"YOUDAO_APP_KEY": "  ", "YOUDAO_APP_SECRET": "secret"},
            {"YOUDAO_APP_KEY": "key", "YOUDAO_APP_SECRET": "\t"},
        ):
            with self.subTest(env=env):
                items = youdao_lookup.build_items(
                    "How are you?",
                    youdao_lookup.load_config(env),
                    fetcher=lambda _query, _config: {
                        "web_trans": {
                            "web-translation": [{
                                "trans": [{"value": "旧接口网络释义"}]
                            }]
                        }
                    },
                    translation_fetcher=unexpected_translation,
                )

                self.assertEqual([item["title"] for item in items], ["旧接口网络释义"])
                self.assertEqual(items[0]["subtitle"], "网络翻译")

    def test_missing_credentials_without_legacy_result_returns_no_result(self):
        def unexpected_translation(_query, _config):
            self.fail("official translation must not run without credentials")

        items = youdao_lookup.build_items(
            "How are you?",
            youdao_lookup.load_config({}),
            fetcher=lambda _query, _config: {},
            translation_fetcher=unexpected_translation,
        )

        self.assertEqual(items[0]["title"], "未找到 “How are you?”")
        self.assertEqual(items[0]["subtitle"], "按回车在有道词典中打开")
        self.assertTrue(items[0]["valid"])

    def test_translation_request_and_response_failures_return_distinct_invalid_items(self):
        cases = (
            (youdao_lookup.TranslationRequestError("timed out"), "有道翻译请求失败"),
            (youdao_lookup.InvalidTranslationResponseError("服务错误 202：签名校验失败"), "有道翻译响应无效"),
        )
        for error, title in cases:
            with self.subTest(error=error):
                items = youdao_lookup.build_items(
                    "How are you?",
                    OFFICIAL_CONFIG,
                    fetcher=mock.Mock(return_value={}),
                    translation_fetcher=mock.Mock(side_effect=error),
                )
                self.assertEqual(items, [{"title": title, "subtitle": str(error), "valid": False}])

    def test_incomplete_translation_response_becomes_non_actionable_request_failure_item(self):
        opener = broken_response_opener(http.client.IncompleteRead(b"partial", 8))
        items = youdao_lookup.build_items(
            "How are you?",
            OFFICIAL_CONFIG,
            fetcher=mock.Mock(return_value={}),
            translation_fetcher=partial(youdao_lookup.fetch_translation, opener=opener),
        )
        self.assertEqual(items, [{
            "title": "有道翻译请求失败",
            "subtitle": "响应内容不完整",
            "valid": False,
        }])

    def test_http_protocol_error_becomes_sanitized_non_actionable_request_failure_item(self):
        opener = broken_response_opener(http.client.BadStatusLine("do-not-leak"))
        items = youdao_lookup.build_items(
            "How are you?",
            youdao_lookup.Config(app_key="key", app_secret="do-not-leak"),
            fetcher=mock.Mock(return_value={}),
            translation_fetcher=partial(youdao_lookup.fetch_translation, opener=opener),
        )
        self.assertEqual(items, [{
            "title": "有道翻译请求失败",
            "subtitle": "HTTP 协议错误",
            "valid": False,
        }])
        self.assertNotIn("do-not-leak", repr(items))

    def test_preflight_rejections_do_not_call_dictionary_or_translation_networks(self):
        for query in ("   ", "/Users/alice/secret.txt", "こんにちは"):
            with self.subTest(query=query):
                lookup = mock.Mock()
                translate = mock.Mock()
                youdao_lookup.build_items(query, OFFICIAL_CONFIG, lookup, translate)
                lookup.assert_not_called()
                translate.assert_not_called()

    def test_build_items_splits_version_noun_sense_into_copyable_rows(self):
        def fetcher(_query, _config):
            return {
                "ec": {"word": [{"trs": [{
                    "pos": "n.",
                    "tr": [{"l": {"i": [
                        "（同一种物件稍有不同的）样式，型号；"
                        "（从不同角度的）说法，描述；"
                        "（电影、剧本、乐曲等的）版本，改编形式；"
                        "《圣经》译本；胎位倒转术"
                    ]}}],
                }]}]},
            }

        items = youdao_lookup.build_items(
            "version", youdao_lookup.load_config({}), fetcher=fetcher
        )
        expected_titles = [
            "n. （同一种物件稍有不同的）样式，型号",
            "n. （从不同角度的）说法，描述",
            "n. （电影、剧本、乐曲等的）版本，改编形式",
            "n. 《圣经》译本",
            "n. 胎位倒转术",
        ]

        self.assertEqual([item["title"] for item in items], expected_titles)
        self.assertEqual(
            [json.loads(item["arg"])["text"] for item in items],
            expected_titles,
        )

    def test_english_without_phonetics_omits_the_pronunciation_row(self):
        items = youdao_lookup.build_items(
            "hello",
            youdao_lookup.load_config({}),
            fetcher=lambda _query, _config: {
                "ec": {"word": [{"trs": ["你好"]}]},
            },
        )

        self.assertEqual([item["title"] for item in items], ["你好"])
        self.assertNotIn("mods", items[0])
        self.assertNotIn("icon", items[0])

    def test_empty_input_returns_one_invalid_usage_item_without_fetching(self):
        def fetcher(_query, _config):
            self.fail("empty input must not make a request")

        items = youdao_lookup.build_items("   ", youdao_lookup.load_config({}), fetcher=fetcher)

        self.assertEqual(items, [{
            "title": "有道翻译",
            "subtitle": "请输入要翻译的内容",
            "valid": False,
        }])

    def test_file_selection_paths_are_rejected_before_fetching(self):
        for query in (
            "/Users/alice/Documents/secret-project-name.pdf",
            "file:///Users/alice/Documents/secret-project-name.pdf",
            "/Users/alice/Documents/one.txt\n/Users/alice/Documents/two.txt",
        ):
            with self.subTest(query=query):
                requests = []
                items = youdao_lookup.build_items(
                    query,
                    youdao_lookup.load_config({}),
                    fetcher=lambda value, _config: requests.append(value) or {},
                )

                self.assertEqual(requests, [])
                self.assertEqual(items, [{
                    "title": "不支持查询文件路径",
                    "subtitle": "请先选中文本，再使用 Hotkey 查询",
                    "valid": False,
                }])

    def test_unsupported_letter_scripts_are_rejected_before_fetch_without_pronunciation_modifiers(self):
        for query in ("こんにちは", "カタカナ", "안녕", "γειά", "你好かな"):
            with self.subTest(query=query):
                requests = []
                items = youdao_lookup.build_items(
                    query,
                    youdao_lookup.load_config({}),
                    fetcher=lambda value, _config: requests.append(value) or {},
                )

                self.assertEqual(requests, [])
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["title"], "仅支持中文和英文")
                self.assertFalse(items[0]["valid"])
                self.assertNotIn("mods", items[0])

    def test_chinese_and_english_punctuation_do_not_change_supported_language_route(self):
        calls = []

        def fetcher(query, _config):
            calls.append(query)
            if "你" in query:
                return {"ce": {"word": [{"trs": ["hello"]}]}}
            return {"ec": {"word": [{"trs": ["你好"]}]}}

        chinese_items = youdao_lookup.build_items(
            "你好，世界！", youdao_lookup.load_config({}), fetcher=fetcher
        )
        english_items = youdao_lookup.build_items(
            "hello, world! 123", youdao_lookup.load_config({}), fetcher=fetcher
        )
        punctuation_items = youdao_lookup.build_items(
            "123！？", youdao_lookup.load_config({}), fetcher=fetcher
        )

        self.assertEqual(calls, ["你好，世界！", "hello, world! 123", "123！？"])
        self.assertNotIn("mods", chinese_items[0])
        self.assertNotIn("mods", english_items[0])
        self.assertNotIn("mods", punctuation_items[0])

    def test_unknown_word_returns_one_valid_row_that_opens_the_youdao_result(self):
        items = youdao_lookup.build_items(
            "zzz",
            youdao_lookup.load_config({}),
            fetcher=lambda _query, _config: {},
            translation_fetcher=lambda _query, _config: "",
        )

        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["valid"])
        self.assertEqual(items[0]["title"], "未找到 “zzz”")
        self.assertEqual(items[0]["subtitle"], "按回车在有道词典中打开")
        self.assertEqual(json.loads(items[0]["arg"]), {"action": "open", "query": "zzz"})
        self.assertEqual(items[0]["quicklookurl"], "https://dict.youdao.com/result?word=zzz&lang=en")

    def test_timeout_and_invalid_response_return_distinct_invalid_diagnostic_items(self):
        cases = (
            (youdao_lookup.LookupError("timed out"), "有道词典请求失败"),
            (youdao_lookup.InvalidResponseError("not JSON"), "有道词典响应无效"),
        )
        for error, title in cases:
            with self.subTest(error=error):
                items = youdao_lookup.build_items(
                    "hello", youdao_lookup.load_config({}), fetcher=mock.Mock(side_effect=error)
                )
                self.assertEqual(items, [{"title": title, "subtitle": str(error), "valid": False}])

    def test_lookup_redirect_failure_maps_to_non_actionable_request_failure_item(self):
        def rejecting_opener(_request, timeout):
            self.assertEqual(timeout, 5.0)
            raise urllib.error.HTTPError(
                "https://evil.example/collect", 302, "Redirects are not allowed", {}, None
            )

        items = youdao_lookup.build_items(
            "hello",
            youdao_lookup.load_config({}),
            fetcher=lambda query, config: youdao_lookup.fetch_payload(
                query, config, opener=rejecting_opener
            ),
        )

        self.assertEqual(items[0]["title"], "有道词典请求失败")
        self.assertFalse(items[0]["valid"])

    def test_chinese_query_omits_the_pronunciation_row_and_modifier(self):
        items = youdao_lookup.build_items(
            "你好",
            youdao_lookup.load_config({}),
            fetcher=lambda _query, _config: {"ce": {"word": [{"trs": [
                {"tr": [{"l": {"i": ["hello"]}}]}
            ]}]}},
        )

        self.assertEqual([item["title"] for item in items], ["hello"])
        self.assertNotIn("mods", items[0])
        self.assertNotIn("icon", items[0])

    def test_chinese_quick_look_uses_youdao_english_dictionary_route(self):
        items = youdao_lookup.build_items(
            "今天天气很好我们一起出去玩吧",
            youdao_lookup.load_config({}),
            fetcher=lambda _query, _config: {},
            translation_fetcher=lambda _query, _config: "",
        )

        self.assertEqual(
            items[0]["quicklookurl"],
            "https://dict.youdao.com/result?"
            "word=%E4%BB%8A%E5%A4%A9%E5%A4%A9%E6%B0%94%E5%BE%88%E5%A5%BD"
            "%E6%88%91%E4%BB%AC%E4%B8%80%E8%B5%B7%E5%87%BA%E5%8E%BB%E7%8E%A9%E5%90%A7&lang=en",
        )

    def test_run_serializes_alfred_items_with_an_injected_fetcher(self):
        output = youdao_lookup.run(
            ["web"],
            env={},
            fetcher=lambda _query, _config: {
                "web_trans": {"web-translation": [{"trans": [{"value": "网络"}]}]}
            },
            translation_fetcher=lambda _query, _config: "",
        )

        self.assertEqual(json.loads(output)["items"][0]["subtitle"], "网络翻译")


if __name__ == "__main__":
    unittest.main()
