import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch


def settings(**variables):
    # Читаем настройки как при новом запуске, не меняя окружение сервера.
    with patch.dict(os.environ, variables, clear=True):
        return runpy.run_path(str(Path(__file__).resolve().parents[1] / "server/settings.py"))


class OriginTests(unittest.TestCase):
    def test_local_http(self):
        self.assertIsNone(settings()["PUBLIC_ORIGIN"])
        self.assertFalse(settings(TESTRO_HTTPS_PROXY="0")["SECURE_COOKIE"])
        self.assertEqual(settings(TESTRO_PUBLIC_ORIGIN="http://127.0.0.1:8000/")["PUBLIC_ORIGIN"],
                         "http://127.0.0.1:8000")

    def test_https_is_required_before_start(self):
        for flag in ("RAILWAY_PROJECT_ID", "RAILWAY_ENVIRONMENT_ID", "RAILWAY_PUBLIC_DOMAIN", "RAILWAY_SERVICE_ID",
                     "TESTRO_HTTPS_PROXY", "TESTRO_SECURE_COOKIE"):
            for value in ("", "  ", "http://shop.example.com"):
                with self.subTest(flag=flag, origin=value), self.assertRaisesRegex(ValueError, "TESTRO_PUBLIC_ORIGIN"):
                    settings(**{flag: "1"}, TESTRO_PUBLIC_ORIGIN=value)

    def test_railway_https(self):
        config = settings(RAILWAY_ENVIRONMENT_ID="test", TESTRO_PUBLIC_ORIGIN="https://Shop.Example.com:443/")
        self.assertEqual(config["PUBLIC_ORIGIN"], "https://shop.example.com")
        self.assertTrue(config["SECURE_COOKIE"])
        origin = "https://shop.example.com:8443"
        self.assertEqual(settings(TESTRO_HTTPS_PROXY="1", TESTRO_PUBLIC_ORIGIN=origin)["PUBLIC_ORIGIN"], origin)
        with self.assertRaises(ValueError):
            settings(TESTRO_PUBLIC_ORIGIN=origin, TESTRO_SECURE_COOKIE="0")

    def test_invalid_configuration(self):
        for value in ("bad", "https://", "https://${{RAILWAY_PUBLIC_DOMAIN}}", "https://a..b",
                      "https://localhost", "https://127.0.0.1", "https://[::1]",
                      "https://host:0", "https://host:99999", "https://host/abc", "https://host?q=1",
                      "https://host#abc", "https://user@host", "https://ex ample.com", "https://host:"):
            with self.subTest(origin=value), self.assertRaisesRegex(ValueError, "TESTRO_PUBLIC_ORIGIN"):
                settings(TESTRO_HTTPS_PROXY="1", TESTRO_PUBLIC_ORIGIN=value)
        with self.assertRaises(ValueError):
            settings(TESTRO_HTTPS_PROXY="maybe")
