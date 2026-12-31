
# python3 -m unittest discover -s tests -p "test_*.py"

import unittest
from src.application.usecase.mono_table import has_table, parse_table, render, split_segments


TABLE = """+-----------+----------+
| Extension | TLS 1.3  |
+-----------+----------+
| foo       | CH, EE   |
|           |          |
| bar       | CH       |
+-----------+----------+"""

MULTILINE = """+------+------------------+
| 値   | 説明             |
+------+------------------+
| 1    | 長い説明の       |
|      | 続き             |
| 2    | short            |
+------+------------------+"""


class TestMonoTable(unittest.TestCase):

    def test_header_and_rows(self):
        t = parse_table(TABLE.split('\n'))
        self.assertEqual(t['header'], ['Extension', 'TLS 1.3'])
        self.assertEqual(t['rows'], [['foo', 'CH, EE'], ['bar', 'CH']])

    def test_multiline_cell_is_joined(self):
        t = parse_table(MULTILINE.split('\n'))
        self.assertEqual(t['rows'], [['1', '長い説明の続き'], ['2', 'short']])

    def test_segments_keep_code_around_table(self):
        text = 'code before\n' + TABLE + '\ncode after'
        self.assertEqual([k for k, _ in split_segments(text)], ['pre', 'table', 'pre'])
        self.assertTrue(has_table(text))
        self.assertFalse(has_table('| a |\nplain'))

    def test_render_escapes_and_builds_table(self):
        html = render('<x>\n' + TABLE, 3)
        self.assertIn('<pre class="mono-seg">   &lt;x&gt;</pre>', html)
        self.assertIn('<th>Extension</th>', html)
        self.assertIn('<td>CH, EE</td>', html)


class TestWrappedFirstColumn(unittest.TestCase):
    def test_blank_separated_items_become_one_row_each(self):
        lines = ["| Request | 直接の応答である場合、 |", "| ID      | IDを含む               |", "|         | 整数。                 |",
                 "|         |                        |", "| EID     | 4バイトの              |", "|         | 整数。                 |",
                 "|         |                        |", "| Type    | 種別。                 |"]
        self.assertEqual(parse_table(lines)["rows"], [
            ["Request ID", "直接の応答である場合、 IDを含む整数。"], ["EID", "4バイトの整数。"], ["Type", "種別。"]])

    def test_one_item_per_line_list_is_not_merged(self):
        lines = ["| DTSTART  | 1      |", "| EXDATE   | 0+     |", "|          |        |", "| GEO      | 0 or 1 |",
                 "| LOCATION | 0 or 1 |", "|          |        |", "| URL      | 0 or 1 |"]
        self.assertEqual(len(parse_table(lines)["rows"]), 5)


if __name__ == '__main__':
    unittest.main()
