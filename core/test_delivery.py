"""Offline delivery tests. No controller, device address or existing state required."""
import json
import secrets
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from http.client import HTTPConnection
from unittest.mock import patch

import service
import test_service as fake


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fake.CoordinatorTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.c = self.fixture.coordinator
        self.plant = self.fixture.plant

    def request(self, n, code=202, mode="legionella"):
        self.assertEqual(self.c.set_loxone_request(mode, n), code)

    def state(self, **expected):
        actual = self.c.loxone_status()
        self.assertEqual({key: actual[key] for key in expected}, expected)

    def test_receipt_precedes_start_and_handover(self):
        self.state(delivery_api=1, legionella_ack=0, legionella_started=0, legionella_ready=0)
        self.request(17)
        self.assertEqual(json.loads(self.fixture.file.read_text())["run"]["sequence"], 17)
        self.state(legionella_ack=17, legionella_started=0, legionella_ready=0, busy=1)
        self.assertFalse(self.plant.writes)
        self.c.tick()
        self.plant.reading = replace(self.plant.reading, mode=1, demand=3, generators=1)
        self.c.tick()
        self.state(legionella_started=0)
        self.c.tick()
        self.state(legionella_started=17, legionella_ready=0)
        self.fixture.clock += 16
        self.state(legionella_started=0, legionella_ready=0)
        self.c.tick()
        self.state(legionella_started=17)
        self.plant.available = False
        self.c.tick()
        self.state(legionella_started=0, legionella_ready=0)

    def test_unpersisted_request_is_not_acknowledged(self):
        with patch.object(service.os, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.c.set_loxone_request("legionella", 21)
        self.state(legionella_ack=0, legionella_ready=0)
        self.assertFalse(self.plant.writes)

    def test_lost_response_and_duplicates_do_not_reset_deadlines(self):
        self.plant.lose_reply = True
        self.request(19)
        self.c.tick()
        run = self.c.status()
        self.fixture.clock += 4
        self.request(19, 200)
        self.c.tick()
        self.request(19, 200)
        self.request(20, 409)
        self.assertEqual(self.c.status()["deliveries"], 3)
        for field in ("requested_at", "sent_at", "start_deadline", "run_deadline"):
            self.assertEqual(self.c.status()[field], run[field])
        self.assertEqual(self.plant.writes, [True])
        self.plant.lose_reply = False
        self.fixture.finish_charge()
        self.state(busy=0, legionella_ack=19, legionella_started=0, legionella_ready=19)
        self.fixture.clock += 16
        self.request(19, 200)
        self.state(legionella_ack=0, legionella_ready=0)
        self.assertEqual(self.plant.writes, [True, False])
        record, = self.c.status()["recent_runs"]
        self.assertNotIn("request_id", record)
        self.assertNotIn("installer_baseline", record)
        self.assertEqual(record["sequence"], 19)
        self.assertEqual(record["deliveries"], 3)
        self.assertEqual(record["phase"], "ready")
        self.assertEqual(record["last_sample_c"], 54)
        self.assertEqual(record["initial_temperature_c"], 44.2)
        for key in ("requested_at", "sent_at", "compressor_started_at", "target_reached_at",
                    "sampled_at", "finished_at"):
            self.assertIn(key, record)

    def test_concurrent_retries_only_queue_once(self):
        with ThreadPoolExecutor(3) as pool:
            replies = list(pool.map(lambda n: self.c.set_loxone_request("legionella", n), [6] * 3))
        self.assertEqual(sorted(replies), [200, 200, 202])
        self.c.tick()
        self.assertEqual(self.plant.writes, [True])
        self.assertEqual(self.c.status()["deliveries"], 3)

    def test_confirmation_and_retry_after_missing_compressor(self):
        self.request(4)
        self.c.tick()
        self.c.tick()
        self.fixture.clock += 30
        for _ in range(3):
            self.c.tick()
        self.state(legionella_ack=0, legionella_no_start=4, legionella_failed=4,
                   legionella_ready=0, retry_after=service.LEGIONELLA_RETRY_DELAY)
        self.request(4, 200)
        self.request(5, 409)
        self.fixture.clock += service.LEGIONELLA_RETRY_DELAY
        self.request(5)
        self.state(legionella_ack=5, legionella_no_start=0)
        self.request(4, 409)
        self.assertEqual(self.plant.writes, [True, False])
        self.assertEqual(self.c.status()["recent_runs"][0]["reason"], "no_compressor_dhw_start")

    def test_reboot_in_progress_never_repeats_controller_write(self):
        self.request(5)
        self.c.tick()
        self.c = self.fixture.make_coordinator()
        self.request(5, 200)
        self.c.tick()
        self.state(legionella_ack=5, legionella_ready=0)
        self.assertEqual(self.plant.writes, [True])

    def test_manual_receipt_cannot_arm_preheating(self):
        self.request(6, mode="manual")
        self.state(manual_ack=6, legionella_ack=0, legionella_started=0, legionella_ready=0)
        self.request(6, 409)
        self.c.tick()
        self.fixture.finish_charge(520)
        self.state(manual_ack=0, manual_done=6, legionella_ready=0, legionella_ack=0)

    def test_old_state_is_history_only(self):
        self.request(11)
        self.c.tick()
        self.fixture.finish_charge()
        data = json.loads(self.fixture.file.read_text())
        data.pop("history")
        data["run"].pop("deliveries")
        self.fixture.file.write_text(json.dumps(data))
        self.c = self.fixture.make_coordinator()
        self.state(legionella_ack=0, legionella_started=0, legionella_ready=0)
        self.request(11, 200)
        self.request(12)
        self.assertEqual([v["sequence"] for v in self.fixture.make_coordinator().status()["recent_runs"]], [11])

    def test_history_retention_is_independent_of_deduplication(self):
        self.plant.reading = replace(self.plant.reading, actual=545)
        for n in range(1, service.HISTORY_LIMIT + 3):
            self.request(n)
            self.c.tick()
        records = self.c.status()["recent_runs"]
        self.assertEqual(len(records), service.HISTORY_LIMIT)
        self.assertEqual(records[0]["sequence"], 3)
        self.assertEqual(records[-1]["reason"], "already_at_target")
        self.request(1, 409)
        self.assertFalse(self.plant.writes)
        self.state(legionella_started=0, legionella_ready=service.HISTORY_LIMIT + 2)

    def test_loopback_retry_endpoint_and_cancel(self):
        access = "Bearer " + secrets.token_hex(18)
        server = service.ThreadingHTTPServer(("127.0.0.1", 0), service.make_handler(self.c, access.encode()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def deliver(value, path="redeliver", allowed=True):
            with_connection = HTTPConnection(*server.server_address, timeout=3)
            try:
                headers = {"Authorization": access} if allowed else {}
                with_connection.request("POST", "/loxone/" + path, json.dumps({"sequence": value}), headers)
                reply = with_connection.getresponse()
                reply.read()
                return reply.status
            finally:
                with_connection.close()

        self.assertEqual(deliver("8", allowed=False), 401)
        self.assertEqual(deliver("8.2"), 400)
        self.assertEqual(deliver("0"), 200)
        self.state(legionella_ack=0)
        self.assertEqual(deliver("8.0"), 202)
        self.assertEqual(deliver("8,0"), 200)
        self.assertEqual(deliver("0"), 200)
        self.state(legionella_ack=8, busy=1)
        self.assertEqual(deliver("0", "legionella"), 200)
        self.state(legionella_failed=8, legionella_ack=0, busy=0)
        self.assertEqual(deliver("8"), 200)
        self.state(legionella_failed=8, busy=0)
        self.assertFalse(self.plant.writes)
