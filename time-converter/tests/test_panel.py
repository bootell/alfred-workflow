import json
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "workflow"
UI = ROOT / "time.alfredui"
sys.path[:0] = [str(ROOT), str(UI)]
import panel
import time_core as core
import time_filter

NOW = datetime.fromtimestamp(1700000000, timezone.utc)
SH = "Asia/Shanghai"
LOCAL = "2023-11-15 06:13:20"
ZULU = "2023-11-14T22:13:20Z"


def call(*args, env=None):
    return panel.handle(args, env or {}, NOW)


def ids(*args, **kwargs):
    return call(*args, **kwargs)["update"]["ids"]


def controls(view):
    yield view
    for child in view.get("components", []):
        yield from controls(child)


class PanelTests(unittest.TestCase):
    def setUp(self):
        local = patch.object(core, "system_zone", return_value=SH)
        self.system_zone = local.start()
        self.addCleanup(local.stop)

    def test_system_zone_cached_until_reset(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {"TC_DATA": folder}
            self.system_zone.return_value = "Asia/Kathmandu"
            fields = ("1700000000", LOCAL, "UTC", SH)
            self.assertEqual(core.load_config(env).input_tz, "Asia/Kathmandu")
            self.assertTrue(core.settings_path(env).is_file())
            self.system_zone.return_value = "Europe/Paris"
            self.assertEqual(core.load_config(env).input_tz, "Asia/Kathmandu")
            reset = call("reset", "reset", "", *fields, env=env)
            self.assertNotIn("remove", reset)
            self.assertEqual(reset["variables"]["sourceZone"], "Europe/Paris")
            self.assertEqual(core.load_config(env).input_tz, "Europe/Paris")
            self.assertEqual(reset["update"]["ids"]["custom"]["text"], core.DEFAULT_TIME_FORMAT)

    def test_system_catalog_and_search(self):
        rows = panel.zone_options(SH, core.load_config({}), NOW)
        names = {row["zone"]: row for row in rows}
        self.assertGreater(len(names), 300)
        self.assertEqual(names["Asia/Kathmandu"]["offset.text"], "UTC+05:45")
        self.assertIn("+8", names[SH]["match"])
        self.assertIn("New York", names["America/New_York"]["match"])
        zones = call("zones", "target", SH)["insert"]["ids"]["root"][0]
        self.assertIn("search", {c.get("id") for c in controls(zones)})

    def test_temporary_zone_keeps_defaults_and_uses_event_date_for_dst(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {"TC_DATA": folder}
            stamp = str(int(datetime(2024, 7, 1, tzinfo=timezone.utc).timestamp()))
            result = call("choose", "target", "America/New_York", stamp, "", SH, SH, env=env)
            changes = result["update"]["ids"]
            self.assertIn("UTC-04:00", changes["target"]["text"])
            self.assertIn("UTC-05:00", ids("edit", "stamp", "", "America/New_York")["target"]["text"])
            summer = ids("edit", "date", "2024-07-01 12:00", "America/New_York")
            self.assertIn("UTC-04:00", summer["source"]["text"])
            self.assertEqual(core.load_config(env).input_tz, SH)
            self.assertNotIn("source", changes)

    def test_same_instant_across_formats(self):
        for raw in (ZULU, "2023-11-14T22:13:20.999999999Z", "2023-11-15T06:13:20+08:00",
                    "2023-11-14T17:13:20-0500", "2023-11-15T06:13:20", LOCAL,
                    "2023/11/15 06:13:20", "2023.11.15 06:13:20", "20231115061320",
                    "2023年11月15日 06时13分20秒", "Tue, 14 Nov 2023 22:13:20 GMT",
                    "[14/Nov/2023:22:13:20 +0000]"):
            with self.subTest(raw=raw):
                preview = json.loads(time_filter.run([raw], {}))["items"][0]
                self.assertEqual(preview["arg"], raw)
                self.assertEqual(preview["mods"]["cmd"]["arg"], "1700000000")
                fields = ids("start", preview["arg"])
                self.assertEqual(fields["date"]["text"], raw)
                self.assertEqual(fields["stampResult"]["text"], "1700000000")

    def test_date_only_and_minutes(self):
        for raw in ("20231115", "2023-11-15", "2023-11-15 00:00", "2023年11月15日"):
            self.assertEqual(ids("start", raw)["stampResult"]["text"], "1699977600")

    def test_copy_feedback_is_local_and_temporary(self):
        for field, raw, button, expected in (("stamp", "1700000000", "copyDate", LOCAL),
                                             ("date", ZULU, "copyStamp", "1700000000")):
            data = call("copy", field, raw, SH)
            self.assertEqual(data["copy"]["src"], expected)
            changed = data["update"]["ids"]
            self.assertEqual(changed[button]["image"]["src"], "checkmark.circle.fill")
            self.assertEqual(changed[button]["tooltip"], "已复制")
            self.assertFalse({"dateHint", "stampHint"} & changed.keys())
            edited = call("edit", field, raw, SH)
            self.assertEqual(edited["variables"][button + "Until"], "0")
            self.assertEqual(edited["update"]["ids"][button]["image"]["src"], "doc.on.doc")
        tick = ["tick", str(NOW.timestamp() + 1), str(NOW.timestamp() + 2)]
        self.assertNotIn("copyDate", ids(*tick))
        expired = panel.handle(tick, {}, NOW + timedelta(seconds=1))
        self.assertEqual(expired["variables"], {"copyDateUntil": "0"})
        self.assertEqual(expired["update"]["ids"]["copyDate"]["image"]["src"], "doc.on.doc")
        self.assertNotIn("copyStamp", expired["update"]["ids"])

    def test_copy_live_uses_visible_text_without_editing_conversions(self):
        ui = json.loads((UI / "ui.json").read_text())
        views = {v["id"]: v for v in controls(ui["window"]["root"]) if "id" in v}
        for button, label, text in (("copyCurrentStamp", "currentStamp", "1699999999"),
                                    ("copyCurrentTime", "currentTime", "2023-11-15T06:13:19+08:00")):
            args = views[button]["events"][0]["action"]["args"]
            self.assertEqual(args, ["copyLive", button, "{value:" + label + ".text}"])
            self.assertEqual(call(*args[:2], ""), {})
            data = call(*args[:2], text)
            self.assertEqual(data["copy"], {"type": "text", "src": text})
            self.assertEqual(list(data["update"]["ids"]), [button])
            self.assertEqual(data["update"]["ids"][button]["image"]["src"], "checkmark.circle.fill")
            deadlines = [data["variables"].get(key + "Until", "0") for key in panel.COPY_BUTTONS]
            self.assertNotIn(button, ids("tick", *deadlines))
            expired = panel.handle(["tick", *deadlines], {}, NOW + timedelta(seconds=2))
            self.assertEqual(expired["variables"], {button + "Until": "0"})
            restored = expired["update"]["ids"][button]
            self.assertEqual(restored["image"], views[button]["image"])
            for state in (views[button], data["update"]["ids"][button], restored):
                self.assertNotIn("tooltip", state)

    def test_zone_hover_does_not_apply_selection(self):
        layer = call("zones", "target", SH)["insert"]["ids"]["root"][0]
        zones = next(v for v in controls(layer) if v.get("id") == "zones")
        self.assertTrue(zones["behaviour"]["selection"]["hover"])
        for event in zones["events"]:
            self.assertNotIn("changed", event["triggers"])

    def test_invalid_input_shows_error_in_result(self):
        for field, button, result in (("date", "copyStamp", "stampResult"),
                                      ("stamp", "copyDate", "dateResult")):
            data = call("copy", field, "oops", SH)
            self.assertNotIn("copy", data)
            changed = data["update"]["ids"]
            self.assertFalse(changed[button]["enabled"])
            self.assertIn("输入", changed[result]["text"])
            self.assertEqual(data["variables"][button + "Until"], "0")

    def test_timestamp_precision(self):
        for raw in ("1700000000", "1700000000999", "1700000000.99999999999"):
            self.assertEqual(ids("start", raw)["dateResult"]["text"], LOCAL)
            self.assertEqual(call("copy", "stamp", raw, SH)["copy"]["src"], LOCAL)
        self.assertEqual(ids("edit", "stamp", "-0.001", "UTC")["dateResult"]["text"],
                         "1969-12-31 23:59:59")
        self.assertFalse(ids("edit", "stamp", "9" * 60, "UTC")["copyDate"]["enabled"])

    def test_invalid_and_ambiguous_dates_keep_input_without_copy(self):
        for raw in ("invalid", "03/04/2023", "2023-02-29", "20230229", "2023-01-01T00:00:00+08:60"):
            row = json.loads(time_filter.run([raw], {}))["items"][0]
            self.assertTrue(row["valid"])
            self.assertFalse(row["mods"]["cmd"]["valid"])
            self.assertEqual(ids("start", row["arg"])["date"]["text"], raw)
            self.assertNotIn("copy", call("copy", "date", raw, SH))

    def test_dst_gap_and_fold(self):
        for date in ("2026-03-08 02:30:00", "2026-11-01 01:30:00"):
            self.assertFalse(ids("edit", "date", date, "America/New_York")["copyStamp"]["enabled"])
        def fold(offset):
            return int(call("copy", "date", "2026-11-01T01:30:00" + offset, SH)["copy"]["src"])
        self.assertEqual(fold("-05:00") - fold("-04:00"), 3600)

    def test_source_picker_returns_when_offset_removed(self):
        self.assertTrue(ids("edit", "date", ZULU, SH)["source"]["hidden"])
        self.assertFalse(ids("edit", "date", LOCAL, SH)["source"]["hidden"])
        self.assertEqual(ids("edit", "date", ZULU, "America/New_York")["stampResult"]["text"], "1700000000")

    def test_live_clock_and_use_are_independent(self):
        self.assertEqual(set(ids("tick")), {"currentStamp", "currentTime", "home"})
        for fmt in core.FORMATS:
            date = ids("use", "date", "1700000000", "UTC", env={"TIME_FORMAT": fmt})
            self.assertNotIn("stamp", date)
            self.assertEqual(date["stampResult"]["text"], "1700000000")
        stamp = ids("use", "stamp", "1700000000", "UTC")
        self.assertNotIn("date", stamp)
        self.assertEqual(stamp["dateResult"]["text"], "2023-11-14 22:13:20")

    def test_use_keeps_native_press_feedback_and_stable_title(self):
        ui = json.loads((UI / "ui.json").read_text())
        buttons = {v.get("id"): v for v in controls(ui["window"]["root"]) if v["type"] == "button"}
        for field, button in (("stamp", "useStamp"), ("date", "useDate")):
            use = buttons[button]
            self.assertEqual(use["text"], "使用")
            self.assertEqual(use.get("effect", "default"), "default")
            self.assertEqual([e["triggers"] for e in use["events"]], ["actioned"])
            self.assertEqual(use["events"][0]["action"]["args"][:2], ["use", field])
            data = call("use", field, "1700000000", SH)
            self.assertTrue(data["update"]["ids"][field]["focus"])
            self.assertNotIn(button, data["update"]["ids"])
            self.assertNotIn(button + "Until", data["variables"])
            self.assertNotIn("copy", data)

    def test_settings_apply_without_save_and_survive_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {"TC_DATA": folder}
            fields = ("1700000000", LOCAL, SH, SH)
            preset = call("preset", core.ISO, "", *fields, env=env)
            self.assertNotIn("remove", preset)
            self.assertEqual(preset["update"]["ids"]["custom"]["text"], "YYYY-MM-DDTHH:mm:ssZ")
            zone = call("choose", "default", "UTC", *fields, env=env)
            self.assertEqual(zone["remove"]["ids"], "zoneLayer")
            self.assertEqual(zone["update"]["ids"]["dateResult"]["text"], ZULU)
            row = json.loads(time_filter.run([fields[0]], {"alfred_workflow_data": folder}))["items"][0]
            self.assertEqual(row["title"], ZULU)
            self.assertEqual(row["variables"]["TC_TARGET"], "UTC")
            self.assertEqual(ids("tick", env=env)["currentTime"]["text"], ZULU)
            invalid = ids("custom", "custom", "HH:mm:ss.SSS", *fields, env=env)
            self.assertIn("仅支持秒", invalid["preview"]["text"])
            self.assertEqual(core.load_config(env).time_format, core.ISO)
            ids("custom", "custom", "YYYY/MM/DD", *fields, env=env)
            self.assertEqual(core.load_config(env).time_format, "YYYY/MM/DD")

    def test_custom_pattern_and_iso(self):
        env = {"TIME_FORMAT": "YYYY/MM/DD HH:mm:ss Z"}
        self.assertEqual(ids("tick", env=env)["currentTime"]["text"], "2023/11/15 06:13:20 +08:00")
        self.assertEqual(ids("tick", env={"TIME_FORMAT": core.ISO})["currentTime"]["text"],
                         "2023-11-15T06:13:20+08:00")

    def test_filter_routing(self):
        payload = json.loads(time_filter.run([], {}, NOW))
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["title"], "时间转换")
        self.assertIn(LOCAL, payload["items"][0]["subtitle"])
        self.assertEqual(payload["rerun"], 1)
        self.assertEqual(payload["items"][0]["arg"], "")
        self.assertEqual(payload["items"][0]["mods"]["cmd"]["arg"], "1700000000")
        result = json.loads(time_filter.run(["1700000000"], {"OUTPUT_TZS": SH + ",UTC"}))
        self.assertNotIn("rerun", result)
        item = result["items"][1]
        self.assertEqual(ids("start", item["arg"], env=item["variables"])["dateResult"]["text"], item["title"])

    def test_external_window_uses_workflow_icon(self):
        ui = json.loads((UI / "ui.json").read_text())
        self.assertTrue((UI / ui["iconpath"]).samefile(ROOT / "icon.png"))

    def test_single_return_launches_external_ui(self):
        wf = plistlib.loads((ROOT / "info.plist").read_bytes())
        objects = {o["uid"]: o for o in wf["objects"]}
        source, links = next(iter(wf["connections"].items()))
        config = objects[source]["config"]
        self.assertEqual(config["argumenttype"], 1)
        self.assertFalse(config["withspace"])
        self.assertFalse(config["argumenttreatemptyqueryasnil"])
        direct = next(link for link in links if link["modifiers"] == 0)
        self.assertTrue(direct["vitoclose"])
        self.assertEqual(objects[direct["destinationuid"]]["config"]["launchmode"], 1)

    def test_labels_centered_and_settings_compact(self):
        ui = json.loads((UI / "ui.json").read_text())
        for c in controls(ui["window"]["root"]):
            if c["type"] == "label":
                self.assertEqual(c["constraints"]["position"], "centre")
                self.assertEqual(c["constraints"]["stretch"], "horizontal")
        settings = call("settings")["insert"]["ids"]["root"][0]
        views = list(controls(settings))
        labels = [c.get("text", "") for c in views]
        self.assertIn("恢复默认值", labels)
        self.assertFalse(any("自动保存" in t or "Mac" in t for t in labels))
        card = settings["components"][1]
        rows = card["components"][1:-1]
        self.assertEqual([row["components"][0]["text"] for row in rows],
                         ["默认时区", "时间格式", "格式预览"])
        self.assertEqual(len({r["components"][0]["constraints"]["size"]["width"] for r in rows}), 1)
        fields = {c["id"]: c for c in views if "id" in c}
        self.assertEqual(fields["preview"]["text"], LOCAL)
        self.assertTrue(fields["custom"]["hidden"])
        self.assertEqual(fields["custom"]["text"], core.DEFAULT_TIME_FORMAT)
        self.assertEqual([item["value"] for item in fields["preset"]["items"]], [*core.FORMATS, "custom"])
        for item in fields["preset"]["items"][:-1]:
            expected = core.ISO_PATTERN if item["value"] == core.ISO else item["value"]
            self.assertEqual(item["text"], expected)
        self.assertFalse(ids("preset", "custom", "", "", "", SH, SH)["custom"]["hidden"])
        self.assertNotIn("保存", labels)
        self.assertNotIn("取消", labels)
        self.assertNotIn("samples", {v.get("id") for v in controls(ui["window"]["root"])})

    def test_overlay_clicks_are_scoped_to_the_top_card(self):
        for action in (("settings",), ("zones", "default", SH), ("zones", "target", SH)):
            layer = call(*action)["insert"]["ids"]["root"][0]
            backdrop, card = layer["components"]
            dismiss = {"type": "json", "src": {"remove": {"ids": layer["id"]}}}
            self.assertEqual(backdrop["events"][0]["action"], dismiss)
            self.assertEqual(layer["shortcuts"][0]["action"], dismiss)
            # A passive view lets clicks on labels and padding reach the backdrop.
            self.assertIn({"triggers": "mousedown", "action": {"type": "json", "src": {}}},
                          card["events"])
            close = next(c for c in controls(card) if c.get("tooltip") == "关闭")
            self.assertEqual(close["events"][0]["action"], dismiss)

    def test_workflow_wiring_and_ui_actions(self):
        wf = plistlib.loads((ROOT / "info.plist").read_bytes())
        objects = {o["uid"]: o for o in wf["objects"]}
        links = next(iter(wf["connections"].values()))
        routes = {link["modifiers"]: objects[link["destinationuid"]] for link in links}
        self.assertEqual(routes[0]["config"]["path"], UI.name)
        self.assertEqual(routes[1048576]["type"], "alfred.workflow.output.clipboard")
        ui = json.loads((UI / "ui.json").read_text())
        deadlines = [name + "Until" for name in panel.COPY_BUTTONS]
        self.assertEqual(ui["pulse"]["args"], ["tick"] + ["{var:" + key + "}" for key in deadlines])
        for key in deadlines:
            self.assertEqual(ui["variablesconfig"][key]["default"], "0")
        self.assertEqual(ui["pulse"]["interval"], 1)
        views = list(controls(ui["window"]["root"])) + list(controls(call("settings")["insert"]["ids"]["root"][0]))
        views.extend(controls(call("zones", "target", SH)["insert"]["ids"]["root"][0]))
        names = {c.get("id") for c in views}
        self.assertLessEqual(set(ids("start", ZULU)), names)
        for view in views:
            for event in view.get("events", []):
                action = event["action"]
                if action["type"] == "script":
                    self.assertTrue((UI / action["src"]).stat().st_mode & 0o100)
                    for arg in action["args"]:
                        if arg.startswith("{value:"):
                            self.assertIn(arg[7:].split(".")[0], names)
