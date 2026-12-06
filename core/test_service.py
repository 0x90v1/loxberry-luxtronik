import json
import secrets
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from service import Coordinator, Sample, ThreadingHTTPServer, make_handler


BASELINE = Sample(actual=442, effective_target=520, maximum=540, demand_border=420,
                  extra_target=550, extra_duration_min=120, extra_remaining_min=0,
                  extra=0, demand=1, mode=5, generators=0, fault=0)


class Plant:
    def __init__(self):
        self.reading = BASELINE
        self.writes = []
        self.available = True
        self.lose_reply = False

    def sample(self):
        if not self.available:
            raise TimeoutError
        return self.reading

    def set_extra(self, enabled):
        self.writes.append(enabled)
        self.reading = replace(self.reading, extra=int(enabled), extra_remaining_min=120 if enabled else 0,
                               effective_target=540 if enabled else 520)
        if self.lose_reply:
            raise TimeoutError


class InstallerStub:
    def __init__(self, plant):
        self.plant = plant
        self.events = []
        self.interrupt_before_mode = False
        self.mode_restore_available = True

    def baseline(self):
        self.events.append("baseline")
        return {"hysteresis": 100, "mode": 0}

    def prepare(self, original, record_intent):
        record_intent("role")
        record_intent("hysteresis")
        self.plant.reading = replace(self.plant.reading, demand_border=500)
        self.events.append("hysteresis_2k")
        if self.interrupt_before_mode:
            raise KeyboardInterrupt
        record_intent("operating_mode")
        self.events.append("party")

    def restore_hysteresis(self, original):
        self.events.append("hysteresis_restored")
        self.plant.reading = replace(self.plant.reading, demand_border=420)

    def restore_role(self):
        self.events.append("user_role_restored")

    def restore_mode(self, original):
        if not self.mode_restore_available:
            raise TimeoutError
        self.events.append("operating_mode_restored")


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "state.json"
        self.plant = Plant()
        self.installer = None
        self.clock = 1000
        self.coordinator = self.make_coordinator()

    def make_coordinator(self):
        return Coordinator(self.plant, self.file, 30, 300, lambda: self.clock, installer=self.installer)

    def start(self, mode="legionella"):
        self.assertEqual(self.coordinator.start("run-1", mode), 202)
        self.coordinator.tick()

    def reach_target(self, target):
        self.plant.reading = replace(self.plant.reading, mode=1, demand=3, generators=1, actual=470)
        self.coordinator.tick()
        self.assertFalse(self.coordinator.status()["compressor_confirmed"])
        self.coordinator.tick()
        self.assertTrue(self.coordinator.status()["compressor_confirmed"])
        self.plant.reading = replace(self.plant.reading, actual=target - 1)
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["phase"], "heating")
        self.plant.reading = replace(self.plant.reading, actual=target)
        self.coordinator.tick()
        self.coordinator.tick()
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["phase"], "ending")
        self.assertTrue(self.coordinator.status()["extra_stopped"])

    def finish_charge(self, target=540):
        self.reach_target(target)
        self.plant.reading = replace(self.plant.reading, mode=5, demand=1, generators=0)
        self.coordinator.tick()

    def test_legionella_handover_requires_confirmed_compressor_and_54(self):
        self.start()
        self.finish_charge()
        self.assertEqual(self.plant.writes, [True, False])
        self.assertTrue(self.coordinator.status()["handover_ready"])
        self.clock += 16
        self.assertFalse(self.coordinator.status()["handover_ready"])

    def test_legionella_waits_for_run_on_after_extra_is_off(self):
        self.start()
        self.reach_target(540)
        self.clock += 210
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["phase"], "ending")
        self.assertFalse(self.coordinator.status()["handover_ready"])
        self.coordinator = self.make_coordinator()
        self.plant.reading = replace(self.plant.reading, mode=0, demand=1)
        self.coordinator.tick()
        self.assertTrue(self.coordinator.status()["handover_ready"])
        self.assertEqual(self.plant.writes, [True, False])

    def test_legionella_run_on_has_a_separate_five_minute_limit(self):
        self.start()
        self.reach_target(540)
        self.clock += 299
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["phase"], "ending")
        self.clock += 1
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "dhw_still_running")
        self.assertFalse(self.coordinator.status()["handover_ready"])

    def test_manual_never_offers_boiler_handover(self):
        self.assertEqual(self.coordinator.set_loxone_request("manual", 8), 202)
        self.coordinator.tick()
        self.finish_charge(520)
        self.assertEqual(self.coordinator.status()["phase"], "ready")
        self.assertEqual(self.coordinator.status()["hot_water_c"], 52.0)
        self.assertFalse(self.coordinator.status()["handover_ready"])
        self.assertEqual(self.coordinator.loxone_status()["manual_done"], 8)
        self.assertEqual(self.coordinator.loxone_status()["legionella_ready"], 0)

    def test_legionella_feedback_is_bound_to_the_current_sequence_and_expires(self):
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 12), 202)
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 12), 200)
        self.assertEqual(self.coordinator.set_loxone_request("manual", 12), 409)
        self.coordinator.tick()
        self.finish_charge()
        self.assertEqual(self.coordinator.loxone_status()["legionella_ready"], 12)
        self.clock += 16
        self.assertEqual(self.coordinator.loxone_status()["legionella_ready"], 0)
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 13), 202)
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 12), 409)
        self.assertEqual(self.coordinator.loxone_status()["legionella_ready"], 0)

    def test_unverified_extra_blocks_new_work_until_readback_recovers(self):
        self.coordinator.run.update(phase="failed", reason="extra_stop_unverified")
        self.coordinator.save()
        self.assertEqual(self.coordinator.set_loxone_request("manual", 11), 409)
        self.plant.available = False
        self.coordinator.tick()
        self.assertEqual(self.coordinator.loxone_status()["busy"], 1)
        self.plant.available = True
        self.clock += 30
        self.coordinator.tick()
        self.assertEqual(self.coordinator.loxone_status()["busy"], 0)
        self.assertEqual(self.coordinator.set_loxone_request("manual", 11), 202)

    def test_accepted_extra_with_no_dhw_demand_fails_and_cancels(self):
        self.start("manual")
        self.coordinator.tick()
        self.clock += 30
        self.coordinator.tick()
        self.coordinator.tick()
        self.coordinator.tick()
        result = self.coordinator.status()
        self.assertEqual(result["phase"], "failed")
        self.assertEqual(result["reason"], "no_compressor_dhw_start")
        self.assertTrue(result["command_accepted"])
        self.assertFalse(result["compressor_confirmed"])
        self.assertTrue(result["extra_stopped"])
        self.assertEqual(self.plant.writes, [True, False])

    def test_ambiguous_write_and_restart_never_repeat_start(self):
        self.plant.lose_reply = True
        self.start()
        self.coordinator = self.make_coordinator()
        self.assertEqual(self.coordinator.start("run-1", "legionella"), 200)
        self.assertEqual(self.coordinator.start("run-1", "manual"), 409)
        self.coordinator.tick()
        self.assertTrue(self.coordinator.status()["command_accepted"])
        self.assertEqual(self.plant.writes, [True])

    def test_declines_existing_extra(self):
        self.plant.reading = replace(BASELINE, extra=1, extra_remaining_min=60)
        self.start()
        self.assertEqual(self.coordinator.status()["reason"], "external_extra_active")
        self.assertEqual(self.plant.writes, [])

    def test_declines_controller_above_54(self):
        self.plant.reading = replace(BASELINE, maximum=550)
        self.start()
        self.assertEqual(self.coordinator.status()["reason"], "controller_target_mismatch")
        self.assertEqual(self.plant.writes, [])

    def test_auxiliary_heat_triggers_cleanup(self):
        self.start()
        self.plant.reading = replace(self.plant.reading, mode=1, demand=3, generators=5)
        self.coordinator.tick()
        self.coordinator.tick()
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "auxiliary_heat_detected")
        self.assertEqual(self.plant.writes, [True, False])
        self.assertFalse(self.coordinator.status()["handover_ready"])

    def test_network_loss_is_stale_and_cleanup_resumes_after_reconnection(self):
        self.start()
        self.plant.available = False
        self.clock += 20
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["phase"], "ending")
        self.assertTrue(self.coordinator.status()["communication_error"])
        self.coordinator = self.make_coordinator()
        self.plant.available = True
        self.coordinator.tick()
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "controller_unreachable")
        self.assertEqual(self.plant.writes, [True, False])

    def test_stop_preserves_the_orderly_extra_cleanup(self):
        self.start("manual")
        self.assertEqual(self.coordinator.abort("other-run"), 409)
        self.assertEqual(self.coordinator.abort("run-1"), 200)
        self.coordinator.tick()
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "cancelled")
        self.assertEqual(self.plant.writes, [True, False])

    def test_http_validation_and_authorization(self):
        auth = "Bearer " + secrets.token_urlsafe(32)
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.coordinator, auth.encode())) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                with urlopen(url + "/health", timeout=3) as response:
                    self.assertEqual(json.load(response), {"status": "ok"})

                def post(body, token=None, path="/start"):
                    headers = {"Authorization": token} if token else {}
                    try:
                        with urlopen(Request(url + path, json.dumps(body).encode(), headers), timeout=3) as response:
                            return response.status
                    except HTTPError as error:
                        with error:
                            return error.code

                self.assertEqual(post({"mode": "manual", "request_id": "run-1"}), 401)
                self.assertEqual(post({"mode": "bad", "request_id": "run-1"}, auth), 400)
                self.assertEqual(post({"mode": "manual", "request_id": "run-1"}, auth), 202)
                self.assertEqual(post({"mode": "manual", "request_id": "run-1"}, auth), 200)
                self.assertEqual(post({"mode": "legionella", "request_id": "run-2"}, auth), 409)
                with urlopen(url + "/status", timeout=3) as response:
                    self.assertEqual(json.load(response)["mode"], "manual")
                self.assertEqual(self.coordinator.abort("run-1"), 200)
                self.assertEqual(post({"sequence": "5.5"}, auth, "/loxone/manual"), 400)
                self.assertEqual(post({"sequence": "23"}, path="/loxone/manual"), 401)
                self.assertEqual(post({"sequence": "23.0"}, auth, "/loxone/manual"), 202)
                self.assertEqual(post({"sequence": "23"}, auth, "/loxone/manual"), 200)
                self.assertEqual(post({"sequence": "1"}, auth, "/loxone/legionella"), 409)
                self.assertEqual(post({"sequence": "0"}, auth, "/loxone/manual"), 200)
                with urlopen(url + "/loxone/status", timeout=3) as response:
                    status = json.load(response)
                self.assertEqual(status["manual_done"], 23)
                self.assertEqual(status["legionella_ready"], 0)
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def enable_installer(self):
        self.installer = InstallerStub(self.plant)
        self.plant.reading = replace(BASELINE, extra_target=540)
        self.coordinator = self.make_coordinator()

    def test_installer_sequence_restores_settings_at_compressor_start(self):
        self.enable_installer()
        self.start()
        self.assertEqual(self.coordinator.status()["phase"], "preparing")
        self.assertEqual(self.plant.writes, [])
        self.coordinator.tick()
        self.assertEqual(self.plant.writes, [True])
        self.finish_charge()
        self.assertEqual(self.installer.events, ["baseline", "hysteresis_2k", "party",
                                                 "hysteresis_restored", "user_role_restored",
                                                 "operating_mode_restored"])
        self.assertTrue(self.coordinator.status()["handover_ready"])

    def test_interrupted_installer_setup_only_restores_owned_fields(self):
        self.enable_installer()
        self.installer.interrupt_before_mode = True
        with self.assertRaises(KeyboardInterrupt):
            self.start("manual")
        self.coordinator = self.make_coordinator()
        self.coordinator.tick()
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "interrupted_installer_setup")
        self.assertEqual(self.installer.events, ["baseline", "hysteresis_2k",
                                                 "hysteresis_restored", "user_role_restored"])
        self.assertEqual(self.plant.writes, [])

    def test_installer_setup_leaves_external_extra_untouched(self):
        self.enable_installer()
        self.start()
        self.plant.reading = replace(self.plant.reading, extra=1, extra_remaining_min=120)
        self.coordinator.tick()
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "controller_state_changed_during_setup")
        self.assertEqual(self.plant.writes, [])
        self.assertIn("operating_mode_restored", self.installer.events)

    def test_installer_refuses_preset_that_setting_save_would_clamp(self):
        self.enable_installer()
        self.plant.reading = replace(self.plant.reading, extra_target=550)
        self.start()
        self.assertEqual(self.coordinator.status()["reason"], "controller_extra_preset_mismatch")
        self.assertEqual(self.installer.events, [])
        self.assertEqual(self.plant.writes, [])

    def test_installer_cleanup_survives_extended_outage_and_restart(self):
        self.enable_installer()
        self.installer.mode_restore_available = False
        self.start()
        self.coordinator.tick()
        self.clock += 30
        self.coordinator.tick()
        self.coordinator.tick()
        self.coordinator.tick()
        self.clock += 180
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["reason"], "installer_restore_unverified")
        self.assertEqual(self.coordinator.start("run-2", "manual"), 409)
        self.assertEqual(self.plant.writes, [True, False])
        self.coordinator = self.make_coordinator()
        self.installer.mode_restore_available = True
        self.coordinator.tick()
        self.assertFalse(self.coordinator.status()["installer_cleanup_error"])
        self.assertEqual(self.coordinator.start("run-2", "manual"), 202)


if __name__ == "__main__":
    unittest.main()
