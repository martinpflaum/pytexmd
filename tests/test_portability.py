import unittest

from pytexmd.filter.file_maker import string_to_filename


class CrossPlatformPathTests(unittest.TestCase):
    def test_windows_reserved_names_are_avoided_on_every_platform(self):
        self.assertEqual(string_to_filename("CON"), "section_con")
        self.assertEqual(string_to_filename("lpt1"), "section_lpt1")


if __name__ == "__main__":
    unittest.main()
