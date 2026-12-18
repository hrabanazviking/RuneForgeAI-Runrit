import os
import pathlib
import tempfile
import unittest
from unittest import mock

from runrit.config import Config, ConfigError, ensure_dirs, load_config


class ConfigTests(unittest.TestCase):
    def _write(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = pathlib.Path(tmp.name) / "runrit.toml"
        path.write_text(text, encoding="utf-8")
        return tmp, path

    def test_round_trip_full(self):
        tmp, path = self._write(
            'host = "localhost"\nport = 8765\ndata_root = "/tmp/runrit-data"\n'
            "session_days = 7\ncookie_secure = true\n"
            "lockout_threshold = 3\nlockout_minutes = 5\n"
        )
        cfg = load_config(path)
        self.assertEqual(cfg.host, "localhost")
        self.assertEqual(cfg.port, 8765)
        self.assertEqual(cfg.data_root, pathlib.Path("/tmp/runrit-data"))
        self.assertEqual(cfg.session_days, 7)
        self.assertTrue(cfg.cookie_secure)
        self.assertEqual(cfg.lockout_threshold, 3)
        self.assertEqual(cfg.lockout_minutes, 5)

    def test_round_trip_defaults_for_optional_keys(self):
        tmp, path = self._write('host = "localhost"\nport = 0\ndata_root = "data"\n')
        cfg = load_config(str(path))
        self.assertEqual(cfg.session_days, 30)
        self.assertFalse(cfg.cookie_secure)
        self.assertEqual(cfg.lockout_threshold, 10)
        self.assertEqual(cfg.lockout_minutes, 15)

    def test_env_var_path(self):
        tmp, path = self._write('host = "localhost"\nport = 0\ndata_root = "data"\n')
        with mock.patch.dict(os.environ, {"RUNRIT_CONFIG": str(path)}):
            cfg = load_config()
        self.assertEqual(cfg.host, "localhost")

    def test_missing_key_raises_config_error_naming_key(self):
        tmp, path = self._write('host = "localhost"\ndata_root = "data"\n')
        with self.assertRaises(ConfigError) as ctx:
            load_config(path)
        self.assertIn("port", str(ctx.exception))

    def test_missing_all_required_keys_named(self):
        tmp, path = self._write("session_days = 3\n")
        with self.assertRaises(ConfigError) as ctx:
            load_config(path)
        for key in ("host", "port", "data_root"):
            self.assertIn(key, str(ctx.exception))

    def test_missing_file_raises_config_error(self):
        with self.assertRaises(ConfigError):
            load_config(pathlib.Path("/tmp/definitely-not-here-runrit.toml"))

    def test_no_path_and_no_env_raises_config_error(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ConfigError):
                load_config()

    def test_data_root_string_coerced_to_path(self):
        cfg = Config(host="localhost", port=0, data_root="/tmp/runrit-data")
        self.assertIsInstance(cfg.data_root, pathlib.Path)
        self.assertEqual(cfg.data_root, pathlib.Path("/tmp/runrit-data"))
        # load_config behaviour is unchanged: it still yields a Path.
        tmp, path = self._write(
            'host = "localhost"\nport = 0\ndata_root = "/tmp/runrit-data"\n'
        )
        loaded = load_config(path)
        self.assertIsInstance(loaded.data_root, pathlib.Path)
        self.assertEqual(loaded.data_root, pathlib.Path("/tmp/runrit-data"))

    def test_ensure_dirs_creates_data_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "deep" / "data"
            cfg = Config(host="localhost", port=0, data_root=root)
            ensure_dirs(cfg)
            self.assertTrue(root.is_dir())
            ensure_dirs(cfg)  # idempotent


if __name__ == "__main__":
    unittest.main()
