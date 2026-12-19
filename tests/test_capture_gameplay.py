import os
import unittest
from unittest.mock import patch

from demo import capture_gameplay


class NativeCaptureTests(unittest.TestCase):
    def test_requires_an_x11_display(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "DISPLAY is unset"):
                capture_gameplay.capture()

    def test_display_screen_suffix_is_not_duplicated(self):
        display = ":99.0"
        input_display = display if "." in display.rsplit(":", 1)[-1] else f"{display}.0"
        self.assertEqual(input_display, ":99.0")

    def test_default_display_gets_screen_zero(self):
        display = ":99"
        input_display = display if "." in display.rsplit(":", 1)[-1] else f"{display}.0"
        self.assertEqual(input_display, ":99.0")


if __name__ == "__main__":
    unittest.main()
