import re
import shutil
import tempfile
import unittest
from pathlib import Path

import check_errors

DOC = """## demo
### Errors
| 1 | `Alpha` | x |
#### Limits
| 7 | `Other` | y |
"""


class TableBoundsTest(unittest.TestCase):
    def test_table_stops_at_subheading(self):
        section = re.search(r"^## demo\s*$([\s\S]*?)(?=^## |\Z)", DOC, re.MULTILINE)
        import inspect
        src = inspect.getsource(check_errors.check_error_tables)
        pat = re.search(r're\.search\(r"(\^###\[.*?)", section', src).group(1)
        table = re.search(pat, section.group(1), re.MULTILINE)
        names = [n for _, n in check_errors.ROW.findall(table.group(1))]
        self.assertEqual(names, ["Alpha"])


class FencedExampleTest(unittest.TestCase):
    def _make_docs(self, tmpdir, extra_section):
        docs = Path(tmpdir) / "docs"
        docs.mkdir()
        (docs / "demo.md").write_text(
            "## demo\n### Errors\n| 1 | `Alpha` | x |\n" + extra_section,
            encoding="utf-8",
        )
        return docs

    def test_fenced_example_ignored_and_wrong_row_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            docs = self._make_docs(
                tmpdir,
                "```text\n| 99 | `Fake` | x |\n```\n",
            )
            errors = check_errors.check_error_tables(docs)
            self.assertEqual(errors, [])

        with tempfile.TemporaryDirectory() as tmpdir:
            docs = self._make_docs(
                tmpdir,
                "| 99 | `Fake` | x |\n",
            )
            errors = check_errors.check_error_tables(docs)
            self.assertTrue(errors)


if __name__ == "__main__":
    unittest.main()