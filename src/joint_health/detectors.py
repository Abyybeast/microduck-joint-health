"""Three joint-health detectors on what the robot sees (PLAN.md section 6).

1. **Baseline**: alarm when a servo reads 60 degC.
2. **Symmetry**: left/right ratio of heat and tracking error over a sliding window,
   against the healthy ratio of the scenario; on for straight walking and squats only.
3. **Residual**: measured minus expected current, tracking error and temperature. The
   expected current and tracking error come from healthy runs of the same scenario
   (EWMA, in units of the healthy spread); the expected temperature from a Kalman filter
   on the nominal thermal node, driven by the calibrated heat proxy ``V_in * |I_supply|``,
   which also estimates the heat the proxy does not explain.

All three run on 1 s windows (:func:`window_features`) and only look back. Per joint they
give a health score 0 to 100 (50 is the alarm level), a likely fault, a confidence and a
time to 70 degC, and the signals behind the score. No alarm is raised in the first
:data:`WARMUP_S` seconds, while the duck gets up from its home pose and settles.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from . import thermal

#: no alarm before this: on the tuning split a healthy standing duck's knee current and tracking
#: error settle for about 120 s after it gets up (right knee 77 mA at 2 s, 42 mA at 90 s)
WARMUP_S = 120.0
LIMIT_C = 70.0  # datasheet: XL330 Temperature Limit(31) default
BASELINE_ALARM_C = 60.0  # PLAN.md section 6
SLOPE_WINDOW_S = 120.0  # baseline time-to-limit: straight line through this much history
MIN_SLOPE_SAMPLES = 30
EWMA_S = 20.0  # time constant of the residual smoothing
EWMA_START_S = 10.0  # the smoothing starts here; before, the duck is still getting up
SYMMETRY_WINDOW_S = 30.0
SYMMETRY_SCENARIOS = ("walk", "squat")  # PLAN.md section 6: straight walking and squats
HEAT_WINDOW_S = 30.0  # heat used for the residual detector's time to limit
FIT_FROM_S = WARMUP_S  # healthy statistics leave out the settling after getting up
LEG_PARTS = ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")
RESIDUAL_FEATURES = ("current_a", "track_rms_rad", "travel_rad", "speed_rms_radps")
RESIDUAL_CHANNELS = ("current", "track", "travel", "speed", "thermal", "load")
#: smallest healthy spread a feature may get, so a z-score of a joint that never moves stays finite
STD_FLOOR = {"current_a": 0.002, "track_rms_rad": 0.002, "travel_rad": 0.002, "speed_rms_radps": 0.02,
             "heat_unexplained_w": 0.005}
LOG_FLOOR = {"heat": 1e-3, "track": 1e-3}  # W and rad added before a log ratio
FAULT_LABELS = ("overload", "friction", "jam", "backlash", "poor_cooling")

DEFAULT_THRESHOLDS = {
    "current": 4.0,  # |z| of the smoothed current
    "track": 4.0,  # |z| of the smoothed tracking error
    "travel": 4.0,  # -z of the smoothed travel (a joint that stopped moving)
    "speed": 4.0,  # |z| of the smoothed speed
    "thermal": 4.0,  # z of the unexplained heat, its filter spread included
    "load": 3.0,  # median current z of the ten leg servos
    "symmetry": 4.0,  # |z| of a left/right log ratio
    "quiet": 0.5,  # below this share of its threshold a residual counts as normal
}
DEFAULT_KALMAN = {
    "q_temp_k2": 0.02 ** 2,  # model error of the node per second [K^2]
    "q_heat_w2": 0.002 ** 2,  # random walk of the unexplained heat per second [W^2]
    "r_temp_k2": 0.25,  # reading error: 1 degC rounding, which is not white [K^2]
    "p_heat0_w2": 0.3 ** 2,  # prior spread of the unexplained heat [W^2]
}


# ---------------------------------------------------------------- features


@dataclass
class Features:
    """1 s windows of a run as the robot sees it. Row ``k`` covers ``t[k] - 1 <= t < t[k]``."""

    scenario: str
    joint_names: tuple
    t: np.ndarray  # [s] end of each window
    current_a: np.ndarray  # mean supply current magnitude
    heat_proxy_w: np.ndarray  # supply voltage read at the window's end times the mean current
    track_rms_rad: np.ndarray  # RMS of target minus position
    speed_rms_radps: np.ndarray
    travel_rad: np.ndarray  # peak-to-peak position
    temp_c: np.ndarray  # temperature read at the window's end
    vin_v: np.ndarray  # supply voltage read at the window's end
    temp0_c: np.ndarray  # temperature read at 0 s

    PER_WINDOW = ("t", "current_a", "heat_proxy_w", "track_rms_rad", "speed_rms_radps", "travel_rad",
                  "temp_c", "vin_v")

    def until(self, t_s: float) -> "Features":
        """The windows that end at or before ``t_s``."""
        keep = self.t <= t_s
        return replace(self, **{name: getattr(self, name)[keep] for name in self.PER_WINDOW})


def window_features(obs) -> Features:
    """Cut a :class:`sensors.Observed` into 1 s windows."""
    per = 50
    n = len(obs.t) // per
    joints = len(obs.joint_names)

    def windows(values):
        return np.asarray(values, dtype=float)[: n * per].reshape(n, per, joints)

    q, error = windows(obs.q), windows(obs.q_target) - windows(obs.q)
    current = windows(obs.current_a).mean(axis=1)
    vin = np.asarray(obs.vin_v, dtype=float)[1 : n + 1]
    return Features(
        scenario=obs.scenario, joint_names=tuple(obs.joint_names),
        t=np.asarray(obs.t_slow, dtype=float)[1 : n + 1],
        current_a=current, heat_proxy_w=current * vin[:, None],
        track_rms_rad=np.sqrt((error ** 2).mean(axis=1)),
        speed_rms_radps=np.sqrt((windows(obs.dq) ** 2).mean(axis=1)),
        travel_rad=np.ptp(q, axis=1),
        temp_c=np.asarray(obs.temp_c, dtype=float)[1 : n + 1],
        vin_v=vin, temp0_c=np.asarray(obs.temp_c, dtype=float)[0],
    )


# ---------------------------------------------------------------- common output


def score_from_level(level):
    """Health score: 100 with nothing wrong, 50 at the alarm level, halving with each further level."""
    return 100.0 * np.power(2.0, -np.maximum(np.asarray(level, dtype=float), 0.0))


@dataclass
class Output:
    """What a detector says about every joint at every window."""

    detector: str
    joint_names: tuple
    t: np.ndarray
    alarm: np.ndarray  # bool
    score: np.ndarray  # 0 to 100
    likely_fault: np.ndarray  # str, "" while there is no alarm
    confidence: np.ndarray  # 0 to 1, 0 while there is no alarm
    time_to_limit_s: np.ndarray  # inf: never at the present heat; nan: not enough data
    fault_joint: np.ndarray  # per window: the joint blamed ("trunk" for an overload), "" if none
    fault_kind: np.ndarray  # per window: the likely fault of the blamed joint
    signals: dict = field(default_factory=dict)

    @property
    def any_alarm(self) -> np.ndarray:
        return self.alarm.any(axis=1)


def _finish(name, f: Features, level, labels, confidence, ttl, signals, trunk=None) -> Output:
    level = np.asarray(level, dtype=float)
    alarm = (level >= 1.0) & (f.t[:, None] >= WARMUP_S)
    worst = np.argmax(np.where(alarm, level, -np.inf), axis=1)
    rows = np.arange(len(f.t))
    any_alarm = alarm.any(axis=1)
    likely = np.where(alarm, labels, "").astype(object)
    names = np.asarray(f.joint_names, dtype=object)
    fault_joint = np.where(any_alarm, names[worst], "").astype(object)
    fault_kind = np.where(any_alarm, likely[rows, worst], "").astype(object)
    if trunk is not None:  # a fault of the whole robot, not of one joint
        global_alarm = trunk & any_alarm
        fault_joint[global_alarm] = "trunk"
        fault_kind[global_alarm] = "overload"
    return Output(
        detector=name, joint_names=f.joint_names, t=f.t, alarm=alarm, score=score_from_level(level),
        likely_fault=likely, confidence=np.where(alarm, confidence, 0.0), time_to_limit_s=ttl,
        fault_joint=fault_joint, fault_kind=fault_kind, signals=signals,
    )


def _rolling_mean(values, window: int):
    """Causal mean over the last ``window`` rows (fewer at the start)."""
    values = np.asarray(values, dtype=float)
    sums = np.cumsum(values, axis=0)
    out = sums.copy()
    out[window:] = sums[window:] - sums[:-window]
    counts = np.minimum(np.arange(1, len(values) + 1), window).reshape(-1, *([1] * (values.ndim - 1)))
    return out / counts


def rolling_slope(t, temps, window_s=SLOPE_WINDOW_S):
    """Least-squares slope [degC/s] of the readings over the last ``window_s``; nan with too few."""
    t = np.asarray(t, dtype=float)[:, None]
    temps = np.asarray(temps, dtype=float)
    window = int(round(window_s))
    count = np.minimum(np.arange(1, len(t) + 1), window)[:, None]
    # times relative to the first window keep the sums well conditioned
    t = t - t[0]
    mean_t = _rolling_mean(np.broadcast_to(t, temps.shape), window)
    mean_y = _rolling_mean(temps, window)
    mean_ty = _rolling_mean(t * temps, window)
    mean_tt = _rolling_mean(np.broadcast_to(t * t, temps.shape), window)
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = (mean_ty - mean_t * mean_y) / (mean_tt - mean_t ** 2)
    return np.where(count >= MIN_SLOPE_SAMPLES, slope, np.nan)


def linear_time_to_limit(t, temps, limit_c=LIMIT_C, window_s=SLOPE_WINDOW_S):
    """Seconds to ``limit_c`` along a straight line through the last ``window_s`` of readings."""
    temps = np.asarray(temps, dtype=float)
    slope = rolling_slope(t, temps, window_s)
    with np.errstate(divide="ignore", invalid="ignore"):
        ttl = np.where(slope > 1e-9, (limit_c - temps) / slope, np.inf)
    ttl = np.where(temps >= limit_c, 0.0, ttl)
    return np.where(np.isnan(slope), np.nan, ttl)


# ---------------------------------------------------------------- calibration


@dataclass
class Calibration:
    """Everything the symmetry and residual detectors learn from tuning runs."""

    baselines: dict  # scenario -> feature -> {"mean": [J], "std": [J]}
    heat_factor: dict  # scenario -> [J], heat per watt of proxy
    symmetry: dict  # scenario -> "heat"/"track" -> {"mean": [5], "std": [5]}
    thresholds: dict
    kalman: dict
    label_precision: dict  # label -> share of tuning detections with that label that were right
    notes: dict = field(default_factory=dict)

    @classmethod
    def default(cls) -> "Calibration":
        return cls(baselines={}, heat_factor={}, symmetry={}, thresholds=dict(DEFAULT_THRESHOLDS),
                   kalman=dict(DEFAULT_KALMAN), label_precision={}, notes={})

    def to_dict(self) -> dict:
        def plain(value):
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items()}
            if isinstance(value, (list, tuple, np.ndarray)):
                return [plain(v) for v in value]
            if isinstance(value, np.generic):
                return value.item()
            return value

        return plain({"baselines": self.baselines, "heat_factor": self.heat_factor,
                      "symmetry": self.symmetry, "thresholds": self.thresholds,
                      "kalman": self.kalman, "label_precision": self.label_precision,
                      "notes": self.notes})

    @classmethod
    def from_dict(cls, data: dict) -> "Calibration":
        return cls(**{key: data.get(key, {}) for key in (
            "baselines", "heat_factor", "symmetry", "thresholds", "kalman", "label_precision", "notes")})

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1) + "\n", encoding="utf-8", newline="\n")
        return path

    @classmethod
    def load(cls, path) -> "Calibration":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def set_scenario(self, scenario: str, fitted: dict) -> None:
        """Take the healthy statistics :func:`fit_scenario` fitted for ``scenario``."""
        self.baselines[scenario] = fitted["baselines"]
        self.heat_factor[scenario] = fitted["heat_factor"]
        if "symmetry" in fitted:
            self.symmetry[scenario] = fitted["symmetry"]


def _ewma(values, t):
    """Causal exponential smoothing with time constant :data:`EWMA_S`, starting at :data:`EWMA_START_S`.

    Up to the start the output is the input; after it, ``y[k] = y[k-1] + alpha (x[k] - y[k-1])``.
    """
    from scipy.signal import lfilter

    values = np.asarray(values, dtype=float)
    alpha = 1.0 - np.exp(-1.0 / EWMA_S)
    head = max(int(np.count_nonzero(np.asarray(t) <= EWMA_START_S)), 1)
    out = values.copy()
    if head < len(values):
        last = values[head - 1]
        out[head:], _ = lfilter([alpha], [1.0, alpha - 1.0], values[head:], axis=0,
                                zi=((1.0 - alpha) * last)[None, ...])
    return out


def _pairs(joint_names):
    return [(joint_names.index(f"left_{p}"), joint_names.index(f"right_{p}")) for p in LEG_PARTS]


def _log_ratios(f: Features):
    """Left/right log ratios of the windowed heat proxy and tracking error, one column per leg pair."""
    window = int(round(SYMMETRY_WINDOW_S))
    pairs = _pairs(f.joint_names)
    out = {}
    for key, values in (("heat", f.heat_proxy_w), ("track", f.track_rms_rad)):
        mean = _rolling_mean(values, window)
        out[key] = np.stack([np.log((mean[:, l] + LOG_FLOOR[key]) / (mean[:, r] + LOG_FLOOR[key]))
                             for l, r in pairs], axis=1)
    return out


def fit_baselines(runs) -> dict:
    """Mean and spread of every smoothed residual feature over healthy runs of one scenario."""
    fitted = {}
    for name in RESIDUAL_FEATURES:
        stacked = np.concatenate([_ewma(getattr(f, name), f.t)[f.t >= FIT_FROM_S] for f in runs])
        fitted[name] = {"mean": stacked.mean(axis=0).tolist(),
                        "std": np.maximum(stacked.std(axis=0), STD_FLOOR[name]).tolist()}
    return fitted


def fit_heat_factor(runs, shrink_k2: float = 4.0) -> list:
    """Heat per watt of proxy for each joint, from the temperatures of healthy runs.

    The nominal node is linear in the heat, so the temperature rise above what the start
    and the room give is ``factor`` times the rise the proxy alone would give; one least
    squares fit per joint over all runs. ``shrink_k2`` pulls a joint whose proxy barely
    warms it (the fit would be all rounding noise) towards 1.
    """
    numerator = denominator = 0.0
    for f in runs:
        ambient = float(np.median(f.temp0_c))
        params = thermal.ThermalParams(ambient_c=ambient)
        start = thermal.simulate(np.zeros_like(f.heat_proxy_w), 1.0, params, start_c=f.temp0_c)[1:]
        response = thermal.simulate(f.heat_proxy_w, 1.0, params, start_c=ambient)[1:] - ambient
        rise = f.temp_c - start
        numerator = numerator + (rise * response).sum(axis=0)
        denominator = denominator + (response * response).sum(axis=0)
    span = max(len(f.t) for f in runs)
    return ((numerator + shrink_k2 * span) / (denominator + shrink_k2 * span)).tolist()


def fit_thermal_baseline(runs, heat_factor, kalman) -> dict:
    """Mean and spread of the thermal filter's unexplained heat over healthy runs of one scenario.

    A healthy unit whose R_th or C differs from the nominal node, or whose heat the proxy
    over- or underestimates, shows a steady unexplained heat; this is its fleet spread.
    """
    stacked = []
    for f in runs:
        params = thermal.ThermalParams(ambient_c=float(np.median(f.temp0_c)))
        _, extra, _ = thermal_filter(f, f.heat_proxy_w * np.asarray(heat_factor), kalman, params)
        stacked.append(extra[f.t >= FIT_FROM_S])
    stacked = np.concatenate(stacked)
    return {"mean": stacked.mean(axis=0).tolist(),
            "std": np.maximum(stacked.std(axis=0), STD_FLOOR["heat_unexplained_w"]).tolist()}


def fit_symmetry(runs) -> dict:
    """Mean and spread of the left/right log ratios over healthy runs of one scenario."""
    fitted = {}
    for key in ("heat", "track"):
        stacked = np.concatenate([_log_ratios(f)[key][f.t >= FIT_FROM_S] for f in runs])
        fitted[key] = {"mean": stacked.mean(axis=0).tolist(),
                       "std": np.maximum(stacked.std(axis=0), 0.01).tolist()}
    return fitted


def fit_scenario(runs, scenario: str, kalman: dict) -> dict:
    """Every healthy statistic the detectors read for ``scenario``, from healthy stretches of runs."""
    runs = list(runs)
    baselines = fit_baselines(runs)
    factor = fit_heat_factor(runs)
    baselines["heat_unexplained_w"] = fit_thermal_baseline(runs, factor, kalman)
    fitted = {"baselines": baselines, "heat_factor": factor}
    if scenario in SYMMETRY_SCENARIOS:
        fitted["symmetry"] = fit_symmetry(runs)
    return fitted


# ---------------------------------------------------------------- 1. baseline


class BaselineDetector:
    """Alarm when a servo reads :data:`BASELINE_ALARM_C` or more."""

    name = "baseline"

    def __init__(self, alarm_c: float = BASELINE_ALARM_C, limit_c: float = LIMIT_C):
        self.alarm_c, self.limit_c = alarm_c, limit_c

    def run(self, f: Features) -> Output:
        start = np.minimum(f.temp0_c, self.alarm_c - 1.0)
        level = (f.temp_c - start) / (self.alarm_c - start)
        labels = np.full(level.shape, "overheating", dtype=object)
        ttl = linear_time_to_limit(f.t, f.temp_c, self.limit_c)
        return _finish(self.name, f, level, labels, np.ones(level.shape), ttl,
                       {"temp_c": f.temp_c, "slope_c_per_min": rolling_slope(f.t, f.temp_c) * 60.0})


# ---------------------------------------------------------------- 2. symmetry


class SymmetryDetector:
    """Left/right log ratio of heat and tracking error against the healthy ratio."""

    name = "symmetry"

    def __init__(self, calibration: Calibration):
        self.cal = calibration

    channels = ("symmetry",)

    def _pair_z(self, f: Features):
        """Per joint: |z| of the stronger ratio on the side whose feature grew; and both z."""
        shape = f.temp_c.shape
        stat = np.zeros(shape)
        z = {"heat": np.full(shape, np.nan), "track": np.full(shape, np.nan)}
        if f.scenario in SYMMETRY_SCENARIOS:
            ref = self.cal.symmetry[f.scenario]
            ratios = _log_ratios(f)
            for p, (left, right) in enumerate(_pairs(f.joint_names)):
                zh = (ratios["heat"][:, p] - ref["heat"]["mean"][p]) / ref["heat"]["std"][p]
                zt = (ratios["track"][:, p] - ref["track"]["mean"][p]) / ref["track"]["std"][p]
                for key, values in (("heat", zh), ("track", zt)):
                    z[key][:, left] = values
                    z[key][:, right] = values
                strongest = np.where(np.abs(zh) >= np.abs(zt), zh, zt)
                stat[:, left] = np.where(strongest > 0, np.abs(strongest), 0.0)
                stat[:, right] = np.where(strongest <= 0, np.abs(strongest), 0.0)
        return stat, z

    def channel_stats(self, f: Features) -> dict:
        """The statistic each threshold applies to, one value per window and joint."""
        return {"symmetry": self._pair_z(f)[0]}

    def run(self, f: Features) -> Output:
        shape = f.temp_c.shape
        ttl = linear_time_to_limit(f.t, f.temp_c)
        stat, z = self._pair_z(f)
        level = stat / self.cal.thresholds["symmetry"]
        labels = np.full(shape, "asymmetry", dtype=object)
        confidence = np.clip(level - 1.0, 0.0, 1.0)
        return _finish(self.name, f, level, labels, confidence, ttl,
                       {"heat_log_ratio_z": z["heat"], "track_log_ratio_z": z["track"],
                        "valid": np.full(shape, f.scenario in SYMMETRY_SCENARIOS)})


# ---------------------------------------------------------------- 3. residual


def thermal_filter(f: Features, heat_w, kalman: dict, params: thermal.ThermalParams):
    """Kalman filter on the nominal node with an unexplained-heat state.

    State per joint: temperature and extra heat [W] (a random walk). Input: ``heat_w``, the
    heat the model expects. Returns the filtered temperature, the extra heat and its
    standard deviation, one row per window.
    """
    a = np.exp(-1.0 / params.time_constant_s)
    b = (1.0 - a) * params.resistance_k_per_w
    n, joints = f.temp_c.shape
    temp = np.asarray(f.temp0_c, dtype=float).copy()
    extra = np.zeros(joints)
    p_tt = np.full(joints, kalman["r_temp_k2"])
    p_tp = np.zeros(joints)
    p_pp = np.full(joints, kalman["p_heat0_w2"])
    out_temp, out_extra, out_std = np.empty((n, joints)), np.empty((n, joints)), np.empty((n, joints))
    for k in range(n):
        temp = a * temp + (1.0 - a) * (params.ambient_c + params.resistance_k_per_w * heat_w[k]) + b * extra
        p_tt, p_tp, p_pp = (a * a * p_tt + 2 * a * b * p_tp + b * b * p_pp + kalman["q_temp_k2"],
                            a * p_tp + b * p_pp, p_pp + kalman["q_heat_w2"])
        s = p_tt + kalman["r_temp_k2"]
        gain_t, gain_p = p_tt / s, p_tp / s
        innovation = f.temp_c[k] - temp
        temp = temp + gain_t * innovation
        extra = extra + gain_p * innovation
        p_tt, p_tp, p_pp = (1.0 - gain_t) * p_tt, (1.0 - gain_t) * p_tp, p_pp - gain_p * p_tp
        out_temp[k], out_extra[k], out_std[k] = temp, extra, np.sqrt(np.maximum(p_pp, 0.0))
    return out_temp, out_extra, out_std


class ResidualDetector:
    """Measured minus expected current, tracking error and temperature."""

    name = "residual"

    def __init__(self, calibration: Calibration):
        self.cal = calibration

    def residuals(self, f: Features) -> dict:
        """Every residual signal of the run, one row per window."""
        base = self.cal.baselines[f.scenario]
        z = {}
        for name in RESIDUAL_FEATURES:
            smooth = _ewma(getattr(f, name), f.t)
            z[name] = (smooth - np.asarray(base[name]["mean"])) / np.asarray(base[name]["std"])
        factor = np.asarray(self.cal.heat_factor.get(f.scenario, [1.0] * len(f.joint_names)))
        heat = f.heat_proxy_w * factor
        ambient = float(np.median(f.temp0_c))
        params = thermal.ThermalParams(ambient_c=ambient)
        temp, extra, extra_std = thermal_filter(f, heat, self.cal.kalman, params)
        legs = [i for i, name in enumerate(f.joint_names) if name.startswith(("left_", "right_"))]
        load = np.median(z["current_a"][:, legs], axis=1)
        heat_now = np.maximum(_rolling_mean(heat, int(round(HEAT_WINDOW_S))) + extra, 0.0)
        healthy_extra = base["heat_unexplained_w"]
        spread = np.sqrt(np.asarray(healthy_extra["std"]) ** 2 + extra_std ** 2)
        return {
            "current_z": z["current_a"], "track_z": z["track_rms_rad"], "travel_z": z["travel_rad"],
            "speed_z": z["speed_rms_radps"], "heat_expected_w": heat, "heat_unexplained_w": extra,
            "heat_unexplained_std_w": extra_std,
            "thermal_z": (extra - np.asarray(healthy_extra["mean"])) / spread, "temp_model_c": temp,
            "load_z": np.broadcast_to(load[:, None], heat.shape).copy(),
            "time_to_limit_s": thermal.time_to_limit_s(temp, heat_now, params),
        }

    channels = RESIDUAL_CHANNELS

    @staticmethod
    def _stats(r: dict, joint_names) -> dict:
        legs = np.array([name.startswith(("left_", "right_")) for name in joint_names])
        return {
            "current": np.abs(r["current_z"]),
            "track": np.abs(r["track_z"]),
            "travel": np.maximum(-r["travel_z"], 0.0),  # a joint that stopped moving
            "speed": np.abs(r["speed_z"]),
            "thermal": np.maximum(r["thermal_z"], 0.0),  # more heat than the current explains
            "load": np.where(legs[None, :], np.maximum(r["load_z"], 0.0), 0.0),
        }

    def channel_stats(self, f: Features) -> dict:
        """The statistic each threshold applies to, one value per window and joint."""
        return self._stats(self.residuals(f), f.joint_names)

    def run(self, f: Features) -> Output:
        h = self.cal.thresholds
        r = self.residuals(f)
        stats = self._stats(r, f.joint_names)
        levels = {c: stats[c] / h[c] for c in self.channels}
        legs = np.array([name.startswith(("left_", "right_")) for name in f.joint_names])
        level = np.max(np.stack(list(levels.values())), axis=0)
        load = levels["load"]
        quiet = h["quiet"]
        labels = np.full(level.shape, "friction", dtype=object)
        motion = np.maximum(levels["track"], levels["speed"])
        labels[(motion >= 1.0) & (levels["current"] < quiet) & (levels["thermal"] < 1.0)] = "backlash"
        labels[(levels["thermal"] >= 1.0) & (np.maximum(levels["current"], motion) < quiet)] = "poor_cooling"
        # a clear drop in travel: backlash never takes motion away, a jam does
        labels[levels["travel"] >= quiet] = "jam"
        overload = (load.max(axis=1) >= 1.0) if legs.any() else np.zeros(len(f.t), dtype=bool)
        labels[overload[:, None] & legs[None, :]] = "overload"
        precision = self.cal.label_precision
        confidence = np.vectorize(lambda label: precision.get(label, 0.5), otypes=[float])(labels)
        signals = {key: value for key, value in r.items() if key != "time_to_limit_s"}
        return _finish(self.name, f, level, labels, confidence, r["time_to_limit_s"], signals,
                       trunk=overload)
