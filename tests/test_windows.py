"""Window vent and close: confirmation, signed path, and close location."""

import json
from pathlib import Path

import pytest

from core.cli import build_parser, main
from core.errors import CommandFailed, ConfigError, ConfirmationRequired, NotParked, VerificationFailed
from core.family import classify, expand_action
from core.fleet.snapshot import from_vehicle_data
from core.ops import PUBLIC_COMMANDS
from core.safety.catalog import TOOL_ARGS, load_specs, schedule_blocks
from tests.test_cars_and_family import VIN_A
from tests.test_cars_and_family import Http as CarsHttp
from tests.test_cars_and_family import make_app as cars_app
from tests.test_cars_and_family import payload as cars_payload
from tests.test_cars_and_family import row
from tests.test_refresh_and_check import VIN, Control, Http, listed, make_app, urls, vehicle_payload
from tests.test_safety import Adapter, Runner, execute, parked

ROOT = Path(__file__).resolve().parents[1]
LAT = "12.345678"
LON = "98.765432"
OPEN = {"fd_window": 1, "fp_window": 1, "rd_window": 1, "rp_window": 1}
CLOSED = {"fd_window": 0, "fp_window": 0, "rd_window": 0, "rp_window": 0}


class ProtocolControl(Control):
    def run(self, *, vin, access_token, args, timeout=90):
        self.calls.append({"vin": vin, "token": access_token, "args": list(args)})
        raise CommandFailed("protocol not supported")


class WindowHttp(Http):
    def __init__(self, listed_rows, data=None, polls=None, latitude=LAT, longitude=LON):
        super().__init__(listed_rows, data, polls)
        self.latitude = latitude
        self.longitude = longitude
        self.commands = []

    def request_json(self, method, url, headers, timeout=30, body=None):
        if "location_data" in url:
            self.calls.append((method, url, body))
            payload = json.loads(json.dumps(self.data))
            drive = payload.setdefault("response", {}).setdefault("drive_state", {})
            if self.latitude is None or self.longitude is None:
                drive.pop("latitude", None)
                drive.pop("longitude", None)
            else:
                drive["latitude"] = float(self.latitude)
                drive["longitude"] = float(self.longitude)
            return 200, payload
        if url.rstrip("/").endswith("/command/window_control"):
            self.calls.append((method, url, body))
            self.commands.append(json.loads(body.decode()))
            return 200, {"response": {"result": True, "reason": ""}}
        return super().request_json(method, url, headers, timeout=timeout, body=body)


def test_window_commands_are_sensitive_and_named():
    specs = load_specs()
    assert PUBLIC_COMMANDS["window-vent"] == "window_vent"
    assert PUBLIC_COMMANDS["window-close"] == "window_close"
    assert specs["window_vent"].tier == "sensitive"
    assert specs["window_close"].tier == "sensitive"
    assert specs["window_vent"].tool_args == ("windows-vent",)
    assert specs["window_close"].tool_args == ("windows-close",)
    assert specs["window_vent"].action == "vent windows"
    assert specs["window_close"].action == "close windows"
    assert TOOL_ARGS["window_vent"] == ("windows-vent",)
    choices = set(build_parser()._subparsers._group_actions[0].choices)
    assert "window-vent" in choices
    assert "window-close" in choices


def test_snapshot_reads_window_flags():
    opened = from_vehicle_data(vehicle_payload(vehicle_state=OPEN))
    closed = from_vehicle_data(vehicle_payload(vehicle_state=CLOSED))
    assert opened.windows_open is True
    assert closed.windows_open is False


def test_vent_and_close_send_the_signed_command_once():
    cases = (
        ("window_vent", "I confirm vent windows", ["windows-vent"], parked(windows_open=True)),
        ("window_close", "I confirm close windows", ["windows-close"], parked(windows_open=False)),
    )
    for command, statement, args, after in cases:
        _, runner = execute(command, adapter=Adapter(statement), after=after)
        assert runner.calls[0]["args"] == args
        assert len(runner.calls) == 1


def test_window_commands_need_confirmation_and_park():
    runner = Runner()
    with pytest.raises(ConfirmationRequired):
        execute("window_vent", adapter=Adapter("yes"), after=parked(windows_open=True), runner=runner)
    with pytest.raises(ConfirmationRequired):
        execute("window_close", adapter=Adapter("I confirm vent windows"), after=parked(windows_open=False), runner=runner)
    with pytest.raises(NotParked):
        execute("window_vent", shift="D", adapter=Adapter("I confirm vent windows"), runner=runner)
    assert runner.calls == []


def test_cli_window_commands_confirm_wake_and_read_back(monkeypatch):
    monkeypatch.setattr("core.ops.sys.stdin.isatty", lambda: False)
    http = Http(listed("online"), vehicle_payload(vehicle_state=OPEN))
    control = Control()
    app = make_app(http, control)
    with pytest.raises(ConfirmationRequired) as missing:
        app.command("window-vent", preferred=None, argument=None, statement=None, sleep=lambda _seconds: None)
    assert "vent windows" in str(missing.value)
    assert control.calls == []

    text = app.command(
        "window-vent",
        preferred=None,
        argument=None,
        statement="I confirm vent windows",
        sleep=lambda _seconds: None,
    )
    assert text == "OK: window-vent\nWindows: open"
    assert control.calls[0]["args"] == ["windows-vent"]
    assert "location_data" not in "".join(urls(http))

    close_http = Http(listed("online"), vehicle_payload(vehicle_state=CLOSED))
    close_control = Control()
    closed = make_app(close_http, close_control).command(
        "window-close",
        preferred=None,
        argument=None,
        statement="I confirm close windows",
        sleep=lambda _seconds: None,
    )
    assert closed == "OK: window-close\nWindows: closed"
    assert close_control.calls[0]["args"] == ["windows-close"]
    assert "location_data" not in "".join(urls(close_http))


def test_window_command_wakes_a_sleeping_car_and_check_does_not():
    http = Http(
        listed("asleep"),
        vehicle_payload(vehicle_state=OPEN),
        polls=[{"response": {"state": "online", "vin": VIN}}],
    )
    control = Control()
    text = make_app(http, control).command(
        "window-vent",
        preferred=None,
        argument=None,
        statement="I confirm vent windows",
        sleep=lambda _seconds: None,
    )
    assert text.startswith("OK: window-vent")
    assert sum(1 for url in urls(http) if url.endswith("/wake_up")) == 1

    quiet = Http(listed("asleep"), vehicle_payload())
    report = make_app(quiet, Control()).check(preferred=None, tyre_bar=2.5, low_battery_percent=30)
    assert report.skipped is True
    assert not any(url.endswith("/wake_up") for url in urls(quiet))


def test_close_uses_the_car_location_only_when_the_signed_protocol_is_missing():
    http = WindowHttp(listed("online"), vehicle_payload(vehicle_state=CLOSED))
    control = ProtocolControl()
    text = make_app(http, control).command(
        "window-close",
        preferred=None,
        argument=None,
        statement="I confirm close windows",
        sleep=lambda _seconds: None,
    )
    assert text == "OK: window-close\nWindows: closed"
    assert control.calls[0]["args"] == ["windows-close"]
    assert http.commands == [{"command": "close", "lat": float(LAT), "lon": float(LON)}]
    assert sum("location_data" in url for url in urls(http)) == 1
    assert LAT not in text
    assert LON not in text
    assert not any(url.endswith("/wake_up") for url in urls(http))


def test_vent_rest_fallback_does_not_read_location():
    http = WindowHttp(listed("online"), vehicle_payload(vehicle_state=OPEN))
    text = make_app(http, ProtocolControl()).command(
        "window-vent",
        preferred=None,
        argument=None,
        statement="I confirm vent windows",
        sleep=lambda _seconds: None,
    )
    assert text == "OK: window-vent\nWindows: open"
    assert http.commands == [{"command": "vent", "lat": 0.0, "lon": 0.0}]
    assert "location_data" not in "".join(urls(http))
    assert LAT not in text


def test_close_without_a_location_does_not_print_coordinates():
    http = WindowHttp(listed("online"), vehicle_payload(vehicle_state=CLOSED), latitude=None, longitude=None)
    with pytest.raises(ConfigError) as caught:
        make_app(http, ProtocolControl()).command(
            "window-close",
            preferred=None,
            argument=None,
            statement="I confirm close windows",
            sleep=lambda _seconds: None,
        )
    assert "did not return" in str(caught.value)
    assert LAT not in str(caught.value)
    assert http.commands == []
    assert not any(url.endswith("/wake_up") for url in urls(http))


def test_a_window_that_stays_wrong_is_not_retried():
    runner = Runner()
    with pytest.raises(VerificationFailed):
        execute(
            "window_close",
            adapter=Adapter("I confirm close windows"),
            after=parked(windows_open=True),
            runner=runner,
        )
    assert len(runner.calls) == 1


def test_schedule_and_family_treat_windows_like_the_trunk(tmp_path, monkeypatch, capsys):
    from core.garage import remember_car

    assert schedule_blocks("window-vent")
    assert schedule_blocks("window close")
    assert schedule_blocks("vent windows")
    http = CarsHttp([row(VIN_A)], cars_payload())
    control = Control()
    app = cars_app(tmp_path, http, control)
    remember_car(tmp_path, http.rows, "0001", "Sunny")
    monkeypatch.setattr("core.cli.build_app", lambda home: app)
    assert main(["--home", str(tmp_path), "family", "add", "rider"]) == 0
    assert main(["--home", str(tmp_path), "family", "allow", "rider", "windows"]) == 0
    assert classify(tmp_path, "rider", "window-vent") == "request"
    assert classify(tmp_path, "rider", "window-close") == "request"
    assert expand_action("windows") == [("window-vent", "request"), ("window-close", "request")]
    capsys.readouterr()
    assert main(
        [
            "--home",
            str(tmp_path),
            "--as",
            "rider",
            "--car",
            "Sunny",
            "window-vent",
            "--confirm",
            "I confirm vent windows on Sunny",
        ]
    ) == 0
    relay = capsys.readouterr().out
    assert "Pending request" in relay
    assert "window-vent" in relay
    assert "This action was not run." in relay
    assert control.calls == []


def test_docs_and_skill_describe_the_window_commands():
    queries = (ROOT / "docs" / "06-queries-and-commands.md").read_text(encoding="utf-8")
    skill = (ROOT / ".agents" / "skills" / "agentdrive" / "SKILL.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for text in (queries, skill):
        assert "window-vent" in text
        assert "window-close" in text
        assert "I confirm vent windows" in text
        assert "I confirm close windows" in text
        assert "I confirm vent windows on Sunny" in text
    assert "window" in readme.lower()
    assert "may wake a sleeping car" not in readme
    assert "## Next" not in readme
    assert "cloudflare" not in readme.lower()
    assert "cloudflare" not in queries.lower()
