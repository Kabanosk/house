"""Third-party skills vendored into house and installed into every contest by `house adapt`."""
import tempfile
import unittest
from pathlib import Path

from houselib import HOUSE_ROOT
from houselib.toolchain import adapters, scaffold
from tests.helpers import FAKE_TOOLS, make_root

VENDORED = {"codebase-design": "codebase-design", "frontend-design": "frontend-design",
            "webapp-testing": "webapp-testing", "no-ai-slop": "no-ai-slop",
            "video-director": "video-director", "ui-ux-pro-max": "ui-ux-pro-max", "design-system": "design-system",
            "slides": "slides", "product-marketing": "product-marketing", "copywriting": "copywriting",
            "launch": "launch", "copy-editing": "copy-editing", "humanizer": "humanizer"}
USERS = {"coder": "frontend-design", "judge": "webapp-testing", "pitch": "no-ai-slop",
         "coordinator": "codebase-design"}


class VendoredSkillsTest(unittest.TestCase):
    def test_vendored_with_license_and_attribution(self):
        for name in VENDORED:
            d = HOUSE_ROOT / "vendor/skills" / name
            self.assertTrue((d / "SKILL.md").is_file(), name)
            self.assertTrue((d / "ATTRIBUTION.md").is_file(), name)
            self.assertTrue(any(p.name.upper().startswith("LICENSE") for p in d.iterdir()), name)

    def test_profiles_point_at_their_skills(self):
        for agent, skill in USERS.items():
            body = (HOUSE_ROOT / "core/agents" / f"{agent}.md").read_text()
            self.assertIn(f"vendor/skills/{skill}/SKILL.md", body, agent)

    def test_ui_and_marketing_skills_in_profiles(self):
        expected = {"coder": ["vendor/skills/ui-ux-pro-max/SKILL.md", "~/.claude/skills/taste-skill/SKILL.md"],
                    "pitch": [f"vendor/skills/{s}/SKILL.md" for s in ("product-marketing", "copywriting", "launch",
                                                                       "slides", "design-system", "copy-editing",
                                                                       "humanizer")]}
        for agent, paths in expected.items():
            body = (HOUSE_ROOT / "core/agents" / f"{agent}.md").read_text()
            for path in paths:
                self.assertIn(path, body, agent)

    def test_attribution_names_source_and_commit(self):
        sources = {"ui-ux-pro-max": "nextlevelbuilder/ui-ux-pro-max-skill", "design-system": "nextlevelbuilder/",
                   "slides": "nextlevelbuilder/", "product-marketing": "coreyhaines31/marketingskills",
                   "copywriting": "coreyhaines31/", "launch": "coreyhaines31/", "copy-editing": "coreyhaines31/",
                   "humanizer": "blader/humanizer"}
        for name, src in sources.items():
            d = HOUSE_ROOT / "vendor/skills" / name
            self.assertIn(src, (d / "ATTRIBUTION.md").read_text(), name)
            self.assertIn("commit", (d / "ATTRIBUTION.md").read_text(), name)
            self.assertIn("MIT", (d / "LICENSE").read_text(), name)

    def test_slides_finds_design_system_next_to_it(self):
        # slides' references run ../design-system/scripts/search-slides.py
        self.assertTrue((HOUSE_ROOT / "vendor/skills/design-system/scripts/search-slides.py").is_file())

    def test_taste_skill_is_not_vendored(self):
        # its stock photographs (Unsplash, Wikimedia Commons) are not covered by MIT: fetched by `house setup`
        self.assertFalse((HOUSE_ROOT / "vendor/skills/taste-skill").exists())

    def test_adapt_does_not_copy_vendored_skills(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_root(Path(d))
            c = scaffold.new_contest("c1", None, root=root, detect=lambda: FAKE_TOOLS)
            adapters.adapt(c, root, detect=lambda: FAKE_TOOLS)
            for name in VENDORED:
                self.assertFalse((c / ".claude/skills" / name).exists(), name)

    def test_legacy_vendor_copies_cleaned(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            root = make_root(Path(d))
            c = scaffold.new_contest("c1", None, root=root, detect=lambda: FAKE_TOOLS)
            shutil.copytree(root / "vendor/skills/frontend-design", c / ".claude/skills/frontend-design")
            shutil.copytree(root / "vendor/skills/webapp-testing", c / ".claude/skills/webapp-testing")
            with (c / ".claude/skills/webapp-testing/SKILL.md").open("a") as f:
                f.write("\nlocal tweak\n")
            res = adapters.adapt(c, root, detect=lambda: FAKE_TOOLS)
            self.assertFalse((c / ".claude/skills/frontend-design").exists())
            self.assertTrue((c / ".claude/skills/webapp-testing/SKILL.md").is_file())
            self.assertTrue(any("webapp-testing" in w for w in res.warnings), res.warnings)

if __name__ == "__main__":
    unittest.main()
