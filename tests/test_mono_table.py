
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


if __name__ == '__main__':
    unittest.main()
