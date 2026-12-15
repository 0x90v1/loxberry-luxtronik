"""Offline regression tests. No controller or network connection is used."""

import json
import unittest
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import MagicMock, patch

import test_service as fixtures
from installer import BaselineError, FIRMWARE, Installer
from service import LEGIONELLA_RETRY_DELAY


class RecoveryTests(unittest.TestCase):
    setUp = fixtures.CoordinatorTests.setUp
    make_coordinator = fixtures.CoordinatorTests.make_coordinator
    reach_target = fixtures.CoordinatorTests.reach_target
    finish_charge = fixtures.CoordinatorTests.finish_charge
    enable_installer = fixtures.CoordinatorTests.enable_installer

    def ready(self):
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 25), 202)
        self.coordinator.tick()
        self.finish_charge()

    def test_delayed_sensor_and_poll_alignment(self):
        self.ready()
        for elapsed in range(5, 306, 5):
            self.clock += 5
            self.coordinator.tick()
            result = self.coordinator.loxone_status()
            if elapsed in (60, 70, 120, 300):
                self.assertEqual(result["legionella_ready"], 25)
            if elapsed == 305:
                self.assertEqual(result["legionella_ready"], 0)
        self.assertEqual(self.plant.writes, [True, False])

    def test_restart_does_not_republish_a_finished_release(self):
        self.ready()
        self.clock += 2
        self.coordinator = self.make_coordinator()
        self.assertFalse(self.coordinator.status()["handover_ready"])
        self.coordinator.tick()
        self.assertEqual(self.coordinator.loxone_status()["legionella_ready"], 0)

    def test_late_fault_revokes_release_until_new_run(self):
        self.ready()
        for _ in range(12):
            self.clock += 10
            self.coordinator.tick()
        self.assertTrue(self.coordinator.status()["handover_ready"])
        self.plant.reading = replace(self.plant.reading, mode=1)
        self.coordinator.tick()
        self.assertEqual(self.coordinator.loxone_status()["legionella_failed"], 25)
        self.assertFalse(self.coordinator.status()["handover_ready"])

    def test_handover_duration_cannot_extend_controller_run(self):
        self.coordinator.run_timeout = 10800
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 42), 202)
        self.coordinator.tick()
        self.assertEqual(self.coordinator.run["run_deadline"] - self.clock, 7200)

    def test_new_fault_revokes_handover(self):
        self.ready()
        self.plant.reading = replace(self.plant.reading, fault=1)
        self.coordinator.tick()
        self.assertEqual(self.coordinator.loxone_status()["legionella_failed"], 25)
        self.assertFalse(self.coordinator.status()["handover_ready"])

    def test_falling_temperature_revokes_handover(self):
        self.ready()
        self.plant.reading = replace(self.plant.reading, actual=539)
        self.coordinator.tick()
        self.assertFalse(self.coordinator.status()["handover_ready"])

    def test_communication_failure_cannot_rearm(self):
        self.ready()
        self.plant.available = False
        self.coordinator.tick()
        self.plant.available = True
        self.coordinator.tick()
        self.assertEqual(self.coordinator.loxone_status()["legionella_ready"], 0)

    def test_restart_stale_cooldown_and_new_sequence(self):
        self.ready()
        self.clock += 16
        self.coordinator = self.make_coordinator()
        self.coordinator.tick()
        self.assertFalse(self.coordinator.status()["handover_ready"])
        self.coordinator = self.make_coordinator()
        for sequence in range(26, 126):
            self.assertEqual(self.coordinator.set_loxone_request("legionella", sequence), 409)
        self.assertEqual(len(json.loads(self.file.read_text())["seen"]), 1)
        self.clock += LEGIONELLA_RETRY_DELAY + 1
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 126), 202)

    def test_failure_feedback_for_manual_mode(self):
        self.plant.reading = replace(self.plant.reading, fault=1)
        self.coordinator.set_loxone_request("manual", 5)
        self.coordinator.tick()
        status = self.coordinator.loxone_status()
        self.assertEqual(status["manual_failed"], 5)
        self.assertEqual(status["manual_done"], 5)
        self.assertEqual(status["legionella_failed"], 0)

    def test_retry_reads_only_then_stop(self):
        self.enable_installer()
        self.installer.baseline = MagicMock(side_effect=BaselineError("baseline_display_unavailable", True))
        self.coordinator.set_loxone_request("legionella", 1)
        for _ in range(7):
            self.coordinator.tick()
            self.clock += 5
        self.assertEqual(self.installer.baseline.call_count, 3)
        self.assertEqual(self.coordinator.status()["reason"], "baseline_display_unavailable")
        self.assertEqual(self.plant.writes, [])
        self.assertEqual(self.installer.events, [])
        self.assertEqual(self.coordinator.set_loxone_request("legionella", 2), 409)

    def test_transient_recovers(self):
        self.enable_installer()
        self.installer.baseline = MagicMock(side_effect=[
            BaselineError("baseline_firmware_unavailable", True), {"hysteresis": 100, "mode": 0}])
        self.coordinator.set_loxone_request("legionella", 1)
        self.coordinator.tick()
        self.clock += 10
        self.coordinator.tick()
        self.assertEqual(self.coordinator.status()["phase"], "preparing")
        self.assertEqual(self.installer.baseline.call_count, 2)

    def test_wrong_role_never_retries(self):
        self.enable_installer()
        self.installer.baseline = MagicMock(side_effect=BaselineError("installer_session_active"))
        self.coordinator.set_loxone_request("legionella", 1)
        self.coordinator.tick()
        self.clock += 10
        self.coordinator.tick()
        self.assertEqual(self.installer.baseline.call_count, 1)
        self.assertEqual(self.plant.writes, [])

    def test_verified_format_and_contradictory_raw_setting(self):
        session = MagicMock()
        session.nav = {"name": "Zugang: Benutzer"}
        session.page.return_value = {"name": "Softwarestand", "value": FIRMWARE}
        session.hot_water_mode.return_value = {"raw": 0}

        @contextmanager
        def stub(_self):
            yield session

        with patch.object(Installer, "session", stub), patch("installer.Display"):
            device = Installer("test.invalid", "", "")
            for value in ("10.0 K", "10,0 K", "10 K"):
                session.hysteresis.return_value = {"value": value}
                self.assertEqual(device.baseline()["hysteresis"], 100)
            for bad in ({"value": "10.0 K", "raw": 20}, {"value": "2.0 K"}, {}):
                session.hysteresis.return_value = bad
                with self.assertRaisesRegex(BaselineError, "hysteresis_mismatch"):
                    device.baseline()
