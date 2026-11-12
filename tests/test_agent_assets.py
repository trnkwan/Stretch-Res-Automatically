from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

from core.instalock import AGENTS
from core import resources


class AgentAssetTests(unittest.TestCase):
    def test_all_agents_have_small_transparent_bundled_cards(self):
        folder = Path(resources.get_resource_path("assets/agents/cards"))
        self.assertEqual({p.name for p in folder.glob("*.png")}, {name.replace("/", "") + ".png" for name in AGENTS})
        for name in AGENTS:
            with self.subTest(agent=name), Image.open(folder / (name.replace("/", "") + ".png")) as image:
                self.assertEqual(image.size, (360, 484))
                self.assertEqual(image.mode, "RGBA")
                self.assertIsNotNone(image.getbbox())

    def test_resource_path_uses_frozen_bundle_directory(self):
        root = Path(__file__).resolve().parent / "bundle"
        with patch.object(resources.sys, "frozen", True, create=True), patch.object(resources.sys, "_MEIPASS", str(root), create=True):
            self.assertEqual(Path(resources.get_resource_path("assets/agents/cards/Jett.png")), root / "assets/agents/cards/Jett.png")
