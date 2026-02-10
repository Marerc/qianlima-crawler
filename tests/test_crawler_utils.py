import unittest
from pathlib import Path

from app.services.crawler import _file_type, _relative_to_root


class CrawlerUtilsTests(unittest.TestCase):
    def test_file_type(self) -> None:
        self.assertEqual(_file_type("a.pdf"), "pdf")
        self.assertEqual(_file_type("archive.tar.gz"), "gz")
        self.assertEqual(_file_type("noext"), "file")

    def test_relative_to_root(self) -> None:
        root = Path("D:/tmp/root").resolve()
        inside = (root / "a" / "b.txt").resolve()
        outside = Path("D:/tmp/other/x.txt").resolve()

        rel = _relative_to_root(root, inside)
        abs_or_rel_out = _relative_to_root(root, outside)

        self.assertEqual(rel.replace("\\", "/"), "a/b.txt")
        self.assertIn("/tmp/other/x.txt".replace("/", "\\"), abs_or_rel_out.replace("/", "\\"))


if __name__ == "__main__":
    unittest.main()
