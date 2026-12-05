import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import poe2_level_memory as level_memory  # noqa: E402
import server  # noqa: E402

LOG = """\
2026/12/05 21:25:30 1818718 3ef23348 [INFO Client 24544] : DjihFoerster (Oracle) is now level 64
2026/12/05 22:05:57 4245375 3ef23348 [INFO Client 24544] : DjihFoerster (Oracle) is now level 65
2026/12/06 10:00:00 1000 3ef23348 [INFO Client 31337] ***** LOG FILE OPENING *****
2026/12/06 10:00:05 6000 3ef23348 [INFO Client 31337] [SCENE] Set Source [Transcendent Hideout]
"""


class LevelMemoryTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        level_memory.configure(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def test_level_survives_a_game_restart(self):
        result = server._read_client_events(LOG.splitlines(), None, None, None, None)
        character_level = result[4]
        self.assertIsNone(character_level)                    # the new game session knows no level yet
        self.assertEqual(level_memory.last(), {"character": "DjihFoerster", "level": 65})

    def test_level_survives_a_runbook_restart(self):
        level_memory.remember("DjihFoerster", 65)
        level_memory.configure(self.directory.name)           # read again from userdata
        self.assertEqual(level_memory.last(), {"character": "DjihFoerster", "level": 65})
        self.assertTrue((Path(self.directory.name) / level_memory.FILE_NAME).exists())

    def test_another_character_replaces_it(self):
        level_memory.remember("DjihFoerster", 65)
        level_memory.remember("Twink", 12)
        self.assertEqual(level_memory.last(), {"character": "Twink", "level": 12})

    def test_nonsense_is_ignored(self):
        level_memory.remember("X", 0)
        level_memory.remember("X", 101)
        (Path(self.directory.name) / level_memory.FILE_NAME).write_text("kaputt", encoding="utf-8")
        level_memory.configure(self.directory.name)
        self.assertEqual(level_memory.last(), {})


if __name__ == "__main__":
    unittest.main()
