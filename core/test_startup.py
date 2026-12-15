"""Cold-start routing tests without a running service or controller writes."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import service


class StartupTests(unittest.TestCase):
    def check_route(self, override):
        config = SimpleNamespace(lux_host="heatpump.invalid", api_token="test",
                                 web_password="test", installer_code="test")
        env = {} if override is None else {"LUX_HOST": override}

        class BeforeStart(Exception):
            pass

        with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", ["service.py"]), \
                patch.object(service, "Coordinator", side_effect=BeforeStart) as init:
            with self.assertRaises(BeforeStart):
                service.main(lambda: config)
        plant = init.call_args.args[0]
        ws = init.call_args.kwargs["installer"]
        self.assertEqual((plant.host, plant.port), (config.lux_host, 502))
        self.assertEqual((ws.host, ws.port), (config.lux_host, 8214))

    def test_cold_start_uses_configured_controller(self):
        self.check_route(None)

    def test_configured_controller_wins_over_environment(self):
        self.check_route("other.invalid")
