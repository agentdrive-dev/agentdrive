"""Normalize a vehicle_data payload into the fields the safety checks need.

Drive-state latitude and longitude are not copied onto this observation.
status, check, and report do not request location_data. Precise coordinates
are read only when the caller asks: where --precise, a departure place
taken from the car, or a window close on a car that still needs latitude
and longitude. History does not store them. Charging-timetable and
departure-schedule places stay on those rows, which only those commands print.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.fleet.charge_schedule import ChargeScheduleRow, schedules_from_vehicle_data
from core.fleet.departure import DepartureRow
from core.fleet.departure import schedules_from_vehicle_data as departure_schedules_from_vehicle_data


@dataclass
class Observation:
    shift_state: str | None = None
    speed: float | None = None
    locked: bool | None = None
    climate_on: bool | None = None
    frunk_open: bool | None = None
    trunk_open: bool | None = None
    sentry_on: bool | None = None
    battery_level: int | None = None
    charging_state: str | None = None
    charge_limit_soc: int | None = None
    charge_amps: int | None = None
    charge_current_request: int | None = None
    charge_current_request_max: int | None = None
    tpms_soft_warning: bool | None = None
    tpms_hard_warning: bool | None = None
    tyre_fl: float | None = None
    tyre_fr: float | None = None
    tyre_rl: float | None = None
    tyre_rr: float | None = None
    driver_temp: float | None = None
    inside_temp: float | None = None
    outside_temp: float | None = None
    seat_heat: dict[str, int] | None = None
    steering_heater: bool | None = None
    defrost_mode: int | str | None = None
    front_defroster_on: bool | None = None
    rear_defroster_on: bool | None = None
    battery_range_miles: float | None = None
    open_closure: bool | None = None
    charge_schedules: tuple[ChargeScheduleRow, ...] = ()
    charge_schedule_section_present: bool = False
    charge_schedule_list_present: bool = False
    departure_schedules: tuple[DepartureRow, ...] = ()
    departure_schedule_section_present: bool = False
    departure_schedule_list_present: bool = False
    driver_present: bool | None = None
    climate_keeper: str | None = None
    bioweapon_on: bool | None = None
    seat_cool: dict[str, int] | None = None
    auto_seat_left: bool | None = None
    auto_seat_right: bool | None = None
    seat_cooling: bool | None = None
    charge_port_open: bool | None = None
    charge_port_latch: str | None = None
    charge_cable: str | None = None
    car_version: str | None = None
    software_update_status: str | None = None
    software_update_version: str | None = None
    windows_open: bool | None = None


def _section(payload: dict, name: str) -> dict:
    body = payload.get("response") if isinstance(payload.get("response"), dict) else payload
    if not isinstance(body, dict):
        return {}
    section = body.get(name)
    return section if isinstance(section, dict) else {}


def _optional_float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _open_closure(value) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    try:
        return int(value) != 0
    except (TypeError, ValueError):
        return None


_SOFT_WARNINGS = (
    "tpms_soft_warning_fl",
    "tpms_soft_warning_fr",
    "tpms_soft_warning_rl",
    "tpms_soft_warning_rr",
)
_HARD_WARNINGS = (
    "tpms_hard_warning_fl",
    "tpms_hard_warning_fr",
    "tpms_hard_warning_rl",
    "tpms_hard_warning_rr",
)
_WINDOW_KEYS = (
    "fd_window",
    "fp_window",
    "rd_window",
    "rp_window",
)
_CLOSURE_KEYS = (
    "df",
    "dr",
    "pf",
    "pr",
    "ft",
    "rt",
    *_WINDOW_KEYS,
)


def _flag_group(vehicle: dict, keys: tuple[str, ...]) -> bool | None:
    values = [vehicle.get(key) for key in keys if key in vehicle]
    if not values:
        return None
    if any(item is True for item in values):
        return True
    if any(item is False for item in values):
        return False
    return None


def _any_open(vehicle: dict) -> bool | None:
    present = [key for key in _CLOSURE_KEYS if key in vehicle]
    if not present:
        return None
    opened = [_open_closure(vehicle.get(key)) for key in present]
    if any(item is True for item in opened):
        return True
    if all(item is False for item in opened):
        return False
    return None


# tesla-control `seat-heater` names. Backrest heaters are not in that command.
SEAT_API_FIELDS = {
    "seat_heater_left": "front-left",
    "seat_heater_right": "front-right",
    "seat_heater_rear_left": "2nd-row-left",
    "seat_heater_rear_center": "2nd-row-center",
    "seat_heater_rear_right": "2nd-row-right",
    "seat_heater_third_row_left": "3rd-row-left",
    "seat_heater_third_row_right": "3rd-row-right",
}
SEAT_HEATER_LEVELS = {"off": 0, "low": 1, "medium": 2, "high": 3}


def seat_heater_names() -> tuple[str, ...]:
    return tuple(SEAT_API_FIELDS.values())


# Front seats only. The signed seat-cooler command has no rear positions.
SEAT_COOLER_NAMES = ("front-left", "front-right")
SEAT_COOLER_LEVELS = {"off": 0, "low": 1, "medium": 2, "high": 3}
_SEAT_COOLER_FIELDS = {
    "front-left": ("seat_fan_front_left", "seat_cooler_left"),
    "front-right": ("seat_fan_front_right", "seat_cooler_right"),
}
_KEEPER_NAMES = {
    "0": "off",
    "off": "off",
    "1": "keep",
    "on": "keep",
    "keep": "keep",
    "2": "dog",
    "dog": "dog",
    "3": "camp",
    "camp": "camp",
}
_EMPTY_CABLE = {"", "<invalid>", "invalid", "<null>", "null", "none", "disconnected"}


def climate_keeper_name(value) -> str | None:
    """Map a climate-keeper reading to off, keep, dog, or camp."""
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        key = str(int(value))
    else:
        key = str(value).strip().lower()
    return _KEEPER_NAMES.get(key)


def driver_seat_text(present: bool | None) -> str:
    """The check and report line. Unknown is not treated as empty."""
    if present is True:
        return "someone appears to be in the driver seat"
    if present is False:
        return "no one detected in the driver seat"
    return "the driver-seat sensor did not report"


def cable_plugged(observation: Observation) -> bool:
    """True when the charge state says a cable is still attached."""
    latch = str(observation.charge_port_latch or "").strip().lower()
    if latch == "engaged":
        return True
    cable = str(observation.charge_cable or "").strip().lower()
    if cable not in _EMPTY_CABLE:
        return True
    state = str(observation.charging_state or "").strip().lower()
    return bool(state) and state != "disconnected"


def _heater_level(value) -> int | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 0 or number > 3:
        return None
    return number


def _seat_heat(climate: dict) -> dict[str, int]:
    heaters: dict[str, int] = {}
    for field, name in SEAT_API_FIELDS.items():
        level = _heater_level(climate.get(field))
        if level is not None:
            heaters[name] = level
    return heaters


def _seat_cool(climate: dict) -> dict[str, int]:
    coolers: dict[str, int] = {}
    for name, keys in _SEAT_COOLER_FIELDS.items():
        for key in keys:
            if key not in climate:
                continue
            level = _heater_level(climate.get(key))
            if level is not None:
                coolers[name] = level
                break
    return coolers


def _present(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in (0, 1) and not isinstance(value, bool):
        return bool(value)
    return None


def _text(value) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _flag(value) -> bool | None:
    return value if isinstance(value, bool) else None


def _optional_mode(value) -> int | str | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def defrost_state(mode, front: bool | None, rear: bool | None) -> str | None:
    """Return ``max``, ``off``, or None when the climate reading does not say.

    Max defrost is ``defrost_mode`` 2 in the Fleet API climate state, and 3 in
    the command protocol's Max enum. Mode 0 is off. Front or rear defroster
    flags are the same reading when the mode number is absent.
    """
    mode_max = False
    mode_off = False
    if isinstance(mode, str):
        text = mode.strip().lower()
        mode_max = text in {"max", "2", "3"}
        mode_off = text in {"off", "0"}
    elif isinstance(mode, (int, float)) and not isinstance(mode, bool):
        number = int(mode)
        mode_max = number in {2, 3}
        mode_off = number == 0
    if mode_max or front is True or rear is True:
        return "max"
    if mode_off or (front is False and rear is False):
        return "off"
    return None


def from_vehicle_data(payload: dict) -> Observation:
    drive = _section(payload, "drive_state")
    vehicle = _section(payload, "vehicle_state")
    climate = _section(payload, "climate_state")
    charge = _section(payload, "charge_state")
    config = _section(payload, "vehicle_config")
    update = vehicle.get("software_update") if isinstance(vehicle.get("software_update"), dict) else {}
    bioweapon = _flag(climate.get("bioweapon_mode"))
    if bioweapon is None:
        bioweapon = _flag(climate.get("bioweapon_mode_on"))
    request = charge.get("charge_current_request")
    amps = charge.get("charge_amps")
    if amps is None:
        amps = request
    shift = drive.get("shift_state")
    section_present, list_present, schedules = schedules_from_vehicle_data(payload)
    departure_section, departure_list, departures = departure_schedules_from_vehicle_data(payload)
    return Observation(
        shift_state=str(shift) if shift not in (None, "") else None,
        speed=_optional_float(drive.get("speed")),
        locked=vehicle.get("locked") if isinstance(vehicle.get("locked"), bool) else None,
        climate_on=climate.get("is_climate_on") if isinstance(climate.get("is_climate_on"), bool) else None,
        frunk_open=_open_closure(vehicle.get("ft")),
        trunk_open=_open_closure(vehicle.get("rt")),
        sentry_on=vehicle.get("sentry_mode") if isinstance(vehicle.get("sentry_mode"), bool) else None,
        battery_level=_optional_int(charge.get("battery_level")),
        charging_state=str(charge["charging_state"]) if charge.get("charging_state") else None,
        charge_limit_soc=_optional_int(charge.get("charge_limit_soc")),
        charge_amps=_optional_int(amps),
        charge_current_request=_optional_int(request) if "charge_current_request" in charge else None,
        charge_current_request_max=_optional_int(charge.get("charge_current_request_max"))
        if "charge_current_request_max" in charge
        else None,
        tpms_soft_warning=_flag_group(vehicle, _SOFT_WARNINGS),
        tpms_hard_warning=_flag_group(vehicle, _HARD_WARNINGS),
        tyre_fl=_optional_float(vehicle.get("tpms_pressure_fl")),
        tyre_fr=_optional_float(vehicle.get("tpms_pressure_fr")),
        tyre_rl=_optional_float(vehicle.get("tpms_pressure_rl")),
        tyre_rr=_optional_float(vehicle.get("tpms_pressure_rr")),
        driver_temp=_optional_float(climate.get("driver_temp_setting")),
        inside_temp=_optional_float(climate.get("inside_temp")),
        outside_temp=_optional_float(climate.get("outside_temp")),
        seat_heat=_seat_heat(climate),
        steering_heater=climate.get("steering_wheel_heater") if isinstance(climate.get("steering_wheel_heater"), bool) else None,
        defrost_mode=_optional_mode(climate.get("defrost_mode")),
        front_defroster_on=climate.get("is_front_defroster_on") if isinstance(climate.get("is_front_defroster_on"), bool) else None,
        rear_defroster_on=climate.get("is_rear_defroster_on") if isinstance(climate.get("is_rear_defroster_on"), bool) else None,
        battery_range_miles=_optional_float(charge.get("battery_range")),
        open_closure=_any_open(vehicle),
        charge_schedules=schedules,
        charge_schedule_section_present=section_present,
        charge_schedule_list_present=list_present,
        departure_schedules=departures,
        departure_schedule_section_present=departure_section,
        departure_schedule_list_present=departure_list,
        driver_present=_present(vehicle.get("is_user_present")) if "is_user_present" in vehicle else None,
        climate_keeper=climate_keeper_name(climate.get("climate_keeper_mode")) if "climate_keeper_mode" in climate else None,
        bioweapon_on=bioweapon,
        seat_cool=_seat_cool(climate),
        auto_seat_left=_flag(climate.get("auto_seat_climate_left")) if "auto_seat_climate_left" in climate else None,
        auto_seat_right=_flag(climate.get("auto_seat_climate_right")) if "auto_seat_climate_right" in climate else None,
        seat_cooling=_flag(config.get("has_seat_cooling")) if "has_seat_cooling" in config else None,
        charge_port_open=_flag(charge.get("charge_port_door_open")) if "charge_port_door_open" in charge else None,
        charge_port_latch=_text(charge.get("charge_port_latch")) if "charge_port_latch" in charge else None,
        charge_cable=_text(charge.get("conn_charge_cable")) if "conn_charge_cable" in charge else None,
        car_version=_text(vehicle.get("car_version")),
        software_update_status=_text(update.get("status")) if update else None,
        software_update_version=_text(update.get("version")) if update else None,
        windows_open=_windows_open(vehicle),
    )


def _windows_open(vehicle: dict) -> bool | None:
    """True when any reported window is open. Vent leaves the glass open a little."""
    present = [key for key in _WINDOW_KEYS if key in vehicle]
    if not present:
        return None
    opened = [_open_closure(vehicle.get(key)) for key in present]
    if any(item is True for item in opened):
        return True
    if all(item is False for item in opened):
        return False
    return None
