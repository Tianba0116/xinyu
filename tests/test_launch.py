"""Check that startup does not mistake an old or unrelated service for this version."""
import errno
import unittest
from unittest.mock import MagicMock, patch

import launch


class LaunchTests(unittest.TestCase):
    @patch("launch.webbrowser.open")
    @patch("launch.running")
    @patch("launch.load_adapter")
    def test_reuses_current_service_without_loading_model(self, load, running, browser):
        running.side_effect = lambda port: port == 8766
        launch.main()
        load.assert_not_called()
        browser.assert_called_once_with("http://127.0.0.1:8766/")

    @patch("launch.webbrowser.open")
    @patch("launch.running", return_value=False)
    @patch("launch.load_adapter", return_value="adapter")
    @patch("launch.Server")
    def test_skips_occupied_ports(self, server, load, running, browser):
        http = MagicMock()
        http.__enter__.return_value = http
        server.side_effect = [OSError(errno.EADDRINUSE, "in use"), http]
        launch.main()
        self.assertEqual(server.call_args_list[0].args, (8765, "adapter"))
        self.assertEqual(server.call_args_list[1].args, (8766, "adapter"))
        browser.assert_called_once_with("http://127.0.0.1:8766/")
        http.serve_forever.assert_called_once()

    @patch("launch.webbrowser.open")
    @patch("launch.running", return_value=False)
    @patch("launch.load_adapter", return_value=None)
    @patch("launch.Server", side_effect=OSError(errno.EACCES, "denied"))
    def test_unexpected_bind_error_is_not_hidden(self, server, load, running, browser):
        with self.assertRaises(OSError):
            launch.main()
        browser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
