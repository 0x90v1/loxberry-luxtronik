"""Local HTTP service for the verified Luxtronik DHW start sequence."""

import argparse
import hmac
import json
import logging
import os
import re
import socket
import struct
import threading
import time
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


TARGET = 540  # The shared Extra preset, in tenths of a degree.
TARGETS = {"manual": 520, "legionella": TARGET}
EXTRA_REGISTER = 10071
COMPRESSORS = 0b00011
AUXILIARY_HEATERS = 0b11100
EXTRA_CLEANUP_SECONDS = 180
DHW_RUN_ON_SECONDS = 300
HANDOVER_SECONDS = 300
MAX_SAMPLE_AGE = 15
LEGIONELLA_RETRY_DELAY = 5 * 3600
BASELINE_RETRY_SECONDS = 10
HISTORY_LIMIT = 64
DELIVERY_API = 1
ACTIVE = {"queued", "preparing", "confirming", "heating", "ending"}
MODES = {"legionella", "manual"}
STATUS_CODES = {"idle": 0, "queued": 10, "preparing": 15, "confirming": 20, "heating": 30,
                "ending": 40, "ready": 50, "failed": 90}
REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def receive_exact(connection, length):
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise OSError("Incomplete Modbus response")
        data.extend(chunk)
    return data


class ModbusSession:
    def __init__(self, connection, unit):
        self.connection = connection
        self.unit = unit
        self.transaction = 0

    def exchange(self, function, address, argument):
        self.transaction += 1
        request = struct.pack(">HHHBBHH", self.transaction, 0, 6, self.unit,
                              function, address, argument)
        self.connection.sendall(request)
        transaction, protocol, length, unit = struct.unpack(
            ">HHHB", receive_exact(self.connection, 7))
        if (transaction, protocol, unit) != (self.transaction, 0, self.unit) or not 2 <= length <= 254:
            raise OSError("Invalid Modbus response header")
        response = receive_exact(self.connection, length - 1)
        if response[0] != function:
            raise OSError("Modbus operation rejected")
        return response

    def read(self, function, address, count=1):
        response = self.exchange(function, address, count)
        if len(response) != 2 + 2 * count or response[1] != 2 * count:
            raise OSError("Unexpected Modbus read length")
        return struct.unpack(f">{count}H", response[2:])


@dataclass(frozen=True)
class Sample:
    actual: int
    effective_target: int
    maximum: int
    demand_border: int
    extra_target: int
    extra_duration_min: int
    extra_remaining_min: int
    extra: int
    demand: int
    mode: int
    generators: int
    fault: int

    @property
    def compressor_dhw(self):
        return self.mode == 1 and self.demand == 3 and bool(self.generators & COMPRESSORS)

    @property
    def auxiliary(self):
        return bool(self.generators & AUXILIARY_HEATERS)

    def validate(self):
        if not 10 <= self.actual <= 900 or self.extra not in (0, 1):
            raise OSError("Invalid device data")


@dataclass(frozen=True)
class Luxtronik:
    host: str
    port: int = 502
    unit: int = 1

    def sample(self):
        with socket.create_connection((self.host, self.port), timeout=3) as connection:
            session = ModbusSession(connection, self.unit)
            actual, target, _, maximum, demand_border = session.read(4, 10120, 5)
            extra_target, duration, remaining = session.read(4, 10500, 3)
            generators, = session.read(4, 10000)
            mode, = session.read(4, 10002)
            demand, = session.read(4, 10004)
            fault, = session.read(4, 10201)
            extra, = session.read(3, EXTRA_REGISTER)
        sample = Sample(actual, target, maximum, demand_border, extra_target, duration,
                        remaining, extra, demand, mode, generators, fault)
        sample.validate()
        return sample

    def set_extra(self, enabled):
        # Only the documented timed Extra switch is writable from this service.
        with socket.create_connection((self.host, self.port), timeout=3) as connection:
            session = ModbusSession(connection, self.unit)
            value = int(enabled)
            response = session.exchange(6, EXTRA_REGISTER, value)
            if response != struct.pack(">BHH", 6, EXTRA_REGISTER, value):
                raise OSError("Unexpected Extra write confirmation")


class Coordinator:
    def __init__(self, plant, state_file, start_timeout, run_timeout, now=time.time, installer=None):
        self.plant = plant
        self.file = state_file
        self.start_timeout = start_timeout
        self.run_timeout = run_timeout
        self.now = now
        self.installer = installer
        self.lock = threading.RLock()
        self.state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {
            "run": {"phase": "idle"}, "seen": []}
        self.run = self.state["run"]
        # A persisted success is history, never a new heater permit on startup.
        self.handover_open = False
        # Legacy state has no journal. Preserve its last finished request on first upgrade.
        if "history" not in self.state:
            self.state["history"] = []
            self._record_result()
        self.published = dict(self.run, recent_runs=self.state["history"])

    def _record_result(self):
        if self.run.get("phase") not in {"ready", "failed"}:
            return
        # The unguessable client request identifier and device settings stay private.
        fields = ("mode", "sequence", "requested_at", "sent_at", "compressor_started_at",
                  "finished_at", "phase", "reason", "target_raw", "initial_temperature_c",
                  "target_reached_at", "compressor_confirmed", "deliveries")
        item = {key: self.run[key] for key in fields if key in self.run}
        actual = self.run.get("sample", {}).get("actual")
        item["last_sample_c"] = actual / 10 if type(actual) in (float, int) else None
        item["sampled_at"] = self.run.get("sampled_at")
        self.state["history"] = (self.state["history"] + [item])[-HISTORY_LIMIT:]

    @property
    def target(self):
        return self.run.get("target_raw", TARGETS.get(self.run.get("mode"), TARGET))

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as stream:
            json.dump(self.state, stream, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.file)
        self.published = dict(self.run, recent_runs=self.state["history"])

    def status(self):
        result = self.published.copy()
        result["status_code"] = STATUS_CODES[result["phase"]]
        result["target_c"] = result.get("target_raw", TARGETS.get(result.get("mode"), TARGET)) / 10
        sampled = result.get("sampled_at")
        result["sample_age_seconds"] = round(max(0, self.now() - sampled), 1) if sampled else None
        result["hot_water_c"] = result["sample"]["actual"] / 10 if sampled else None
        now = self.now()
        result["retry_after_seconds"] = max(0, int(self.state.get("retry_after", 0) - now))
        result["handover_ready"] = (result.get("mode") == "legionella" and result["phase"] == "ready"
                                    and self.handover_open
                                    and result["sample_age_seconds"] is not None
                                    and 0 <= now - sampled <= MAX_SAMPLE_AGE
                                    and 0 <= now - result.get("finished_at", 0) <= HANDOVER_SECONDS
                                    and not result.get("communication_error")
                                    and not result.get("handover_invalid")
                                    and result.get("hot_water_c", 0) >= TARGET / 10)
        return result

    def loxone_status(self):
        result = self.status()
        sequence = result.get("sequence", 0)
        # Receipt is proof of a persisted request only. Heating and handover remain separate.
        live = result["phase"] in ACTIVE or result["handover_ready"]
        ack = sequence if live else 0
        legio = result.get("mode") == "legionella"
        running = (result.get("compressor_confirmed") and result.get("sample_age_seconds") is not None
                   and 0 <= self.now() - result["sampled_at"] <= MAX_SAMPLE_AGE
                   and not result.get("communication_error") and result["phase"] == "heating")
        return {
            "phase": result["status_code"],
            "delivery_api": DELIVERY_API,
            "manual_ack": ack if not legio else 0,
            "legionella_ack": ack if legio else 0,
            "legionella_started": ack if legio and running else 0,
            "legionella_no_start": sequence if legio and result["phase"] == "failed"
            and result.get("reason") in {"no_compressor_dhw_start", "extra_unconfirmed"} else 0,
            "retry_after": result["retry_after_seconds"],
            "manual_failed": result.get("sequence", 0)
                if result.get("mode") == "manual" and result["phase"] == "failed" else 0,
            "busy": int(result["phase"] in ACTIVE or bool(result.get("installer_cleanup_error"))
                        or bool(result.get("extra_cleanup_pending"))
                        or result.get("reason") == "extra_stop_unverified"),
            "legionella_ready": result.get("sequence", 0) if result["handover_ready"] else 0,
            "legionella_failed": result.get("sequence", 0)
                if result.get("mode") == "legionella" and result["phase"] == "failed" else 0,
            "manual_done": result.get("sequence", 0)
                if result.get("mode") == "manual" and result["phase"] in {"ready", "failed"} else 0,
        }

    def can_reconfigure(self):
        run = self.run
        return (run["phase"] not in ACTIVE and not run.get("installer_cleanup_error")
                and not run.get("extra_cleanup_pending") and run.get("reason") != "extra_stop_unverified")

    def set_loxone_request(self, mode, sequence):
        if sequence:
            with self.lock:
                request_id = f"loxone-{mode}-{sequence}"
                if self.run.get("request_id") == request_id and self.run.get("mode") == mode:
                    # A repeated delivery must never reset a deadline, start again or reopen a permit.
                    if self.run["phase"] in ACTIVE:
                        self.run["deliveries"] = self.run.get("deliveries", 1) + 1
                        self.save()
                    return 200
                return self.start(request_id, mode, sequence)
        with self.lock:
            if self.run.get("mode") == mode and self.run.get("sequence"):
                self.abort_locked(self.run["request_id"])
            return 200

    def start(self, request_id, mode, sequence=None):
        with self.lock:
            if self.run.get("request_id") == request_id:
                return 200 if self.run.get("mode") == mode else 409
            if request_id in self.state["seen"] or not self.can_reconfigure():
                return 409
            now = self.now()
            if mode == "legionella" and now < self.state.get("retry_after", 0):
                return 409
            self.run = {"phase": "queued", "request_id": request_id, "mode": mode, "requested_at": now,
                        "target_raw": TARGETS[mode],
                        "start_deadline": now + self.start_timeout, "reason": "waiting_for_baseline",
                        "command_accepted": False, "compressor_confirmed": False}
            if sequence is not None:
                self.run["sequence"] = sequence
                self.run["deliveries"] = 1
            self.state["run"] = self.run
            self.state["seen"].append(request_id)
            self.save()
            return 202

    def abort(self, request_id):
        with self.lock:
            return self.abort_locked(request_id)

    def abort_locked(self, request_id):
        if self.run.get("request_id") != request_id:
            return 409
        if self.run["phase"] == "queued":
            self.finish("failed", "cancelled")
        elif self.run["phase"] in {"preparing", "confirming", "heating"}:
            self.end("failed", "cancelled")
        elif self.run["phase"] == "ending" and self.run.get("end_result") == "ready":
            self.run.update(end_result="failed", reason="cancelled")
        self.save()
        return 200

    def finish(self, phase, reason):
        now = self.now()
        self.run.update(phase=phase, reason=reason, finished_at=now)
        self._record_result()
        self.handover_open = phase == "ready" and self.run.get("mode") == "legionella"
        if self.run.get("mode") == "legionella" and phase == "failed":
            self.state["retry_after"] = now + LEGIONELLA_RETRY_DELAY

    def end(self, phase, reason):
        self.run.update(phase="ending", reason=reason, end_result=phase,
                        end_deadline=self.now() + EXTRA_CLEANUP_SECONDS)

    def tick(self):
        with self.lock:
            if self.run["phase"] == "failed":
                if self.run.get("installer_cleanup_error"):
                    self.retry_installer_restoration()
                if self.run.get("extra_cleanup_pending") or self.run.get("reason") == "extra_stop_unverified":
                    self.verify_extra_has_ended()
                return
            if self.run["phase"] == "ready" and self.run.get("mode") == "legionella":
                self.refresh_handover()
                return
            if self.run["phase"] not in ACTIVE:
                return
            try:
                sample = self.plant.sample()
            except OSError:
                self.missing_data()
            else:
                self.run.update(sample=asdict(sample), sampled_at=self.now())
                self.evaluate(sample)
            self.save()

    def refresh_handover(self):
        # Never revive an expired or invalid handover, including after a restart.
        now = self.now()
        elapsed = now - self.run.get("finished_at", 0)
        if self.run.get("handover_invalid") or elapsed > HANDOVER_SECONDS:
            self.handover_open = False
            return
        age = now - self.run.get("sampled_at", 0)
        if not self.handover_open or elapsed < 0 or age < 0 or age > MAX_SAMPLE_AGE:
            self.run.update(handover_invalid=True, reason="handover_sample_stale")
        else:
            try:
                sample = self.plant.sample()
            except OSError:
                self.run.update(communication_error=True, handover_invalid=True,
                                reason="handover_read_failed")
            else:
                self.run.update(sample=asdict(sample), sampled_at=self.now())
                if (sample.fault or sample.extra or sample.extra_remaining_min or sample.auxiliary
                        or sample.mode == 1 or sample.actual < self.target
                        or self.now() - now > MAX_SAMPLE_AGE):
                    self.run.update(handover_invalid=True, reason="handover_conditions_lost")
        if self.run.get("handover_invalid"):
            self.finish("failed", self.run["reason"])
        self.save()

    def verify_extra_has_ended(self):
        now = self.now()
        if now < self.run.get("next_extra_verification", 0):
            return
        self.run["next_extra_verification"] = now + 30
        try:
            sample = self.plant.sample()
        except OSError:
            return
        if sample.extra or sample.extra_remaining_min or sample.mode == 1:
            return
        self.run.update(reason="extra_stop_verified_after_timeout", extra_stopped=True, extra_cleanup_pending=False,
                        sampled_at=now, sample=asdict(sample), communication_error=False)
        self.save()

    def retry_installer_restoration(self):
        now = self.now()
        if now < self.run.get("next_restoration_attempt", 0):
            return
        self.run["next_restoration_attempt"] = now + 60
        if self.restore_installer_settings():
            self.run["installer_recovered_at"] = now
        self.save()

    def missing_data(self):
        now = self.now()
        phase = self.run["phase"]
        self.run["communication_error"] = True
        if phase == "ending" and now >= self.run.get("dhw_end_deadline", self.run["end_deadline"]):
            self.restore_installer_settings()
            reason = "extra_stop_unverified" if self.run.get("sent_at") else "controller_unreachable"
            if self.run.get("sent_at") and not self.run.get("extra_stopped"):
                self.run["extra_cleanup_pending"] = True
            if self.run.get("installer_cleanup_error"):
                reason = "installer_restore_unverified"
            self.finish("failed", reason)
        elif phase == "queued" and now >= self.run["start_deadline"]:
            self.finish("failed", "baseline_unavailable")
        elif phase in {"preparing", "confirming", "heating"} and now - self.run["sampled_at"] >= 20:
            self.end("failed", "controller_unreachable")

    def evaluate(self, sample):
        self.run["communication_error"] = False
        phase = self.run["phase"]
        if phase == "queued":
            self.prepare(sample)
        elif phase == "preparing":
            self.confirm_installer_setup(sample)
        elif phase == "ending":
            self.cleanup(sample)
        else:
            self.observe(sample)

    def prepare(self, sample):
        self.run.setdefault("initial_temperature_c", sample.actual / 10)
        if self.now() >= self.run["start_deadline"]:
            self.finish("failed", "start_window_elapsed")
        elif sample.fault:
            self.finish("failed", "controller_fault")
        elif sample.extra or sample.extra_remaining_min:
            self.finish("failed", "external_extra_active")
        elif sample.demand != 1 or sample.mode == 1 or sample.auxiliary:
            self.finish("failed", "existing_demand_or_auxiliary_heat")
        elif sample.actual >= self.target:
            self.finish("ready", "already_at_target")
        elif min(sample.maximum, sample.extra_target) != TARGET or not sample.extra_duration_min:
            self.finish("failed", "controller_target_mismatch")
        elif self.installer is None:
            self.start_extra(sample)
        elif sample.extra_target != TARGET:
            self.finish("failed", "controller_extra_preset_mismatch")
        else:
            if self.now() < self.run.get("next_baseline_read", 0):
                return
            try:
                original = self.installer.baseline()
            except OSError as exc:
                reason = getattr(exc, "reason", "installer_baseline_unavailable")
                attempts = self.run.get("baseline_attempts", 0) + 1
                self.run.update(baseline_attempts=attempts, reason=reason)
                if (getattr(exc, "transient", False) and attempts < 3
                        and self.now() + BASELINE_RETRY_SECONDS < self.run["start_deadline"]):
                    self.run["next_baseline_read"] = self.now() + BASELINE_RETRY_SECONDS
                else:
                    self.finish("failed", reason)
                return
            if self.now() >= self.run["start_deadline"] or self.now() - self.run["sampled_at"] > MAX_SAMPLE_AGE:
                self.finish("failed", "baseline_read_timeout")
                return
            self.run.update(phase="preparing", reason="preparing_installer_settings",
                            installer_baseline=original,
                            installer_actions=[],
                            baseline_target_raw=sample.effective_target,
                            settings_deadline=self.now() + 30)
            # Persist the original settings before any WebSocket writes.
            self.save()
            try:
                self.installer.prepare(original, self.record_installer_intent)
                self.run["setup_complete"] = True
            except OSError:
                self.end("failed", "installer_setup_unverified")

    def record_installer_intent(self, action):
        self.run["installer_actions"] = [*self.run["installer_actions"], action]
        self.save()

    def confirm_installer_setup(self, sample):
        if not self.run.get("setup_complete"):
            self.end("failed", "interrupted_installer_setup")
        elif sample.fault or sample.auxiliary or sample.extra:
            self.end("failed", "controller_state_changed_during_setup")
        elif self.now() >= min(self.run["start_deadline"], self.run["settings_deadline"]):
            self.end("failed", "installer_demand_border_unverified")
        elif (sample.effective_target == self.run["baseline_target_raw"]
              and sample.demand_border == self.run["baseline_target_raw"] - 20):
            self.start_extra(sample)

    def start_extra(self, sample):
        now = self.now()
        self.run.update(phase="confirming", reason="waiting_for_dhw_start", sent_at=now,
                        initial_temperature_c=sample.actual / 10,
                        baseline_target_c=sample.effective_target / 10,
                        run_deadline=now + min(self.run_timeout, sample.extra_duration_min * 60))
        # Persist before FC06. After an uncertain reply or restart, read back first.
        self.save()
        try:
            self.plant.set_extra(True)
        except OSError:
            self.run["reason"] = "extra_reply_uncertain"

    def restore_installer_settings(self):
        original = self.run.get("installer_baseline")
        if original is None:
            return True
        if self.installer is None:
            self.run["installer_cleanup_error"] = True
            return False
        actions = (
            ("hysteresis", "hysteresis_restored", lambda: self.installer.restore_hysteresis(original)),
            ("role", "user_role_restored", self.installer.restore_role),
            ("operating_mode", "operating_mode_restored", lambda: self.installer.restore_mode(original)),
        )
        ok = True
        for setting, flag, action in actions:
            if setting not in self.run.get("installer_actions", ()) or self.run.get(flag):
                continue
            try:
                action()
            except OSError:
                ok = False
            else:
                self.run[flag] = True
        self.run["installer_cleanup_error"] = not ok
        return ok

    def observe(self, sample):
        now = self.now()
        if sample.extra == 1:
            self.run["command_accepted"] = True
        if sample.fault or sample.auxiliary:
            self.end("failed", "controller_fault" if sample.fault else "auxiliary_heat_detected")
        elif sample.extra == 1 and now - self.run["sent_at"] >= 8 and sample.effective_target != TARGET:
            self.end("failed", "effective_target_mismatch")
        elif sample.actual >= self.target and self.run["compressor_confirmed"]:
            self.run["target_reached_at"] = now
            self.end("ready", "target_reached")
        elif not sample.extra and self.run["command_accepted"]:
            self.end("failed", "extra_ended_before_target")
        elif now >= self.run["run_deadline"]:
            self.end("failed", "charge_timeout")
        else:
            valid_start = bool(sample.extra and sample.effective_target == TARGET and sample.compressor_dhw)
            self.run["start_samples"] = self.run.get("start_samples", 0) + 1 if valid_start else 0
            if self.run["start_samples"] >= 2:
                self.run["compressor_confirmed"] = True
                self.run.setdefault("compressor_started_at", now)
                if not self.restore_installer_settings():
                    self.end("failed", "installer_restore_unverified")
                    return
                self.run.update(phase="heating", reason="compressor_dhw_verified")
            if sample.actual >= self.target and self.run["compressor_confirmed"]:
                self.run["target_reached_at"] = now
                self.end("ready", "target_reached")
            elif now >= self.run["start_deadline"] and not self.run["compressor_confirmed"]:
                reason = "no_compressor_dhw_start" if self.run["command_accepted"] else "extra_unconfirmed"
                self.end("failed", reason)

    def cleanup(self, sample):
        if self.run.get("sent_at") and (sample.extra or sample.extra_remaining_min):
            if self.now() >= self.run["end_deadline"]:
                restored = self.restore_installer_settings()
                reason = "extra_stop_unverified" if restored else "installer_restore_unverified"
                self.run["extra_cleanup_pending"] = True
                self.finish("failed", reason)
            else:
                try:
                    self.plant.set_extra(False)
                except OSError:
                    self.run["communication_error"] = True
            return
        if self.run.get("sent_at"):
            self.run["extra_stopped"] = True
        if not self.restore_installer_settings():
            if self.now() >= self.run["end_deadline"]:
                self.finish("failed", "installer_restore_unverified")
            return
        if self.run["end_result"] == "failed":
            self.finish("failed", self.run["reason"])
        elif sample.fault or sample.auxiliary or sample.actual < self.target:
            self.finish("failed", "handover_conditions_lost")
        elif sample.mode != 1:
            self.finish("ready", "target_reached")
        else:
            now = self.now()
            deadline = self.run.setdefault("dhw_end_deadline", now + DHW_RUN_ON_SECONDS)
            if now >= deadline:
                self.finish("failed", "dhw_still_running")


def make_handler(coordinator, token, loxone_peer=None, current_access=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def emit(self, status, value):
            body = json.dumps(value, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self.emit(200, {"status": "ok"})
            elif self.path == "/status":
                details = coordinator.status()
                if self.client_address[0] not in {"127.0.0.1", "::1"}:
                    details.pop("recent_runs", None)
                self.emit(200, details)
            elif self.path == "/loxone/status":
                self.emit(200, coordinator.loxone_status())
            else:
                self.emit(404, {"error": "unknown_endpoint"})

        def authorized(self):
            auth = self.headers.get("Authorization", "").encode("utf-8")
            expected, peer = current_access() if current_access is not None else (token, loxone_peer)
            return ((not peer or self.client_address[0] in {peer, "127.0.0.1"})
                    and hmac.compare_digest(auth, expected))

        def do_POST(self):
            modes = {"/loxone/manual": "manual", "/loxone/legionella": "legionella",
                     "/loxone/redeliver": "legionella"}
            if self.path not in {"/start", "/stop", *modes}:
                self.emit(404, {"error": "unknown_endpoint"})
                return
            if not self.authorized():
                self.emit(401, {"error": "unauthorized"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= 1024:
                    raise ValueError
                self.connection.settimeout(3)
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
                if self.path in modes:
                    value = body.get("sequence")
                    if set(body) != {"sequence"} or not isinstance(value, str) or not re.fullmatch(
                        r"[0-9]{1,8}(?:[.,]0{1,8})?", value
                    ):
                        raise ValueError
                    sequence = int(Decimal(value.replace(",", ".")))
                else:
                    request_id = body.get("request_id")
                    if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
                        raise ValueError
                    if self.path == "/start" and (set(body) != {"request_id", "mode"} or body["mode"] not in MODES):
                        raise ValueError
                    if self.path == "/stop" and set(body) != {"request_id"}:
                        raise ValueError
            except (TypeError, ValueError, OSError, RecursionError, InvalidOperation):
                self.emit(400, {"error": "invalid_request"})
                return
            with coordinator.lock:
                if not self.authorized():
                    code, response = 401, {"error": "unauthorized"}
                elif self.path in modes:
                    # An auxiliary retry output going low must not cancel the main request.
                    if self.path == "/loxone/redeliver" and not sequence:
                        code = 200
                    else:
                        code = coordinator.set_loxone_request(modes[self.path], sequence)
                    response = {"sequence": sequence}
                else:
                    code = coordinator.start(request_id, body["mode"]) if self.path == "/start" else coordinator.abort(request_id)
                    response = {"request_id": request_id, "result": "conflict" if code == 409 else "accepted"}
            self.emit(code, response)

    return Handler


def main(settings_loader=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="Read the controller and exit without writes")
    parser.add_argument("--lux-host", default=os.getenv("LUX_HOST", "127.0.0.1"))
    parser.add_argument("--lux-port", type=int, default=os.getenv("LUX_PORT", "502"))
    parser.add_argument("--unit", type=int, default=os.getenv("LUX_UNIT", "1"))
    parser.add_argument("--bind", default=os.getenv("HTTP_BIND", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.getenv("HTTP_PORT", "8074"))
    parser.add_argument("--state-file", type=Path, default=os.getenv("STATE_FILE", "state.json"))
    parser.add_argument("--token-file", type=Path, default=os.getenv("TOKEN_FILE", "api-token"))
    parser.add_argument("--poll", type=float, default=os.getenv("POLL_SECONDS", "5"))
    parser.add_argument("--start-timeout", type=int, default=os.getenv("START_SECONDS", "900"))
    parser.add_argument("--run-timeout", type=int, default=os.getenv("RUN_SECONDS", "7200"))
    args = parser.parse_args()
    instance = settings_loader() if settings_loader is not None else None
    plant = Luxtronik(instance.lux_host if instance else args.lux_host, args.lux_port, args.unit)
    if args.probe:
        print(json.dumps(asdict(plant.sample())))
        return
    if not 1 <= args.poll <= 10 or not 20 <= args.start_timeout < args.run_timeout:
        parser.error("Expected poll between 1 and 10 seconds and a shorter start timeout than charge timeout")
    from installer import Installer
    if instance:
        token, password, code = instance.api_token.encode("ascii"), instance.web_password, instance.installer_code
    else:
        token = args.token_file.read_bytes().strip()
        if not re.fullmatch(rb"[A-Za-z0-9_-]{24,128}", token):
            parser.error("Invalid API token file format")
        web_file = Path(os.getenv("LUX_WEB_PASSWORD_FILE", "lux-web-password"))
        installer_file = Path(os.getenv("LUX_INSTALLER_CODE_FILE", "lux-installer-code"))
        try:
            password = web_file.read_text(encoding="ascii").strip()
            code = installer_file.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            parser.error("Both local Luxtronik credential files are required")
        if not re.fullmatch(r"[0-9]{6}", password) or not re.fullmatch(r"[0-9]{4}", code):
            parser.error("Invalid Luxtronik credential file format")
    coordinator = Coordinator(plant, args.state_file, args.start_timeout, args.run_timeout,
                              installer=Installer(plant.host, password, code))
    stop = threading.Event()
    worker_failed = threading.Event()

    def current_access():
        if instance is not None:
            return instance.authorization, instance.loxone_peer
        return b"Bearer " + token, os.getenv("LOXONE_PEER")

    def reload_settings():
        nonlocal instance
        with coordinator.lock:
            if not coordinator.can_reconfigure():
                return
            try:
                updated = settings_loader()
            except (OSError, ValueError, TypeError):
                return
            if updated != instance:
                coordinator.plant = Luxtronik(updated.lux_host, args.lux_port, args.unit)
                coordinator.installer = Installer(updated.lux_host, updated.web_password, updated.installer_code)
                instance = updated

    def poll():
        try:
            while not stop.is_set():
                coordinator.tick()
                if settings_loader is not None:
                    reload_settings()
                stop.wait(args.poll)
        except Exception:
            logging.exception("Warm-water worker stopped")
            worker_failed.set()
            server.shutdown()

    with ThreadingHTTPServer((args.bind, args.port),
                             make_handler(coordinator, b"", current_access=current_access)) as server:
        worker = threading.Thread(target=poll, daemon=True)
        worker.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(timeout=10)
    if worker_failed.is_set():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
