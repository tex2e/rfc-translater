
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
            ["Request ID", "直接の応答である場合、IDを含む整数。"], ["EID", "4バイトの整数。"], ["Type", "種別。"]])

    def test_one_item_per_line_list_is_not_merged(self):
        lines = ["| DTSTART  | 1      |", "| EXDATE   | 0+     |", "|          |        |", "| GEO      | 0 or 1 |",
                 "| LOCATION | 0 or 1 |", "|          |        |", "| URL      | 0 or 1 |"]
        self.assertEqual(len(parse_table(lines)["rows"]), 5)


OPEN = """First    | Second   | Ordering
Operation| Operation|
---------+----------+---------
Send     | RDMA     | Not
         | Write    |
         |          |
---------+----------+---------

---------+----------+---------
Atomic   | Send     | In Order
---------+----------+---------"""


class TestTableWithoutOuterBorder(unittest.TestCase):
    def test_open_table_is_one_table(self):
        segs = split_segments('前の文\n\n' + OPEN + '\n\n後の文')
        self.assertEqual([k for k, _ in segs], ['pre', 'table', 'pre'])
        t = parse_table(segs[1][1])
        self.assertEqual(t['header'], ['First Operation', 'Second Operation', 'Ordering'])
        self.assertEqual(t['rows'], [['Send', 'RDMA Write', 'Not'], ['Atomic', 'Send', 'In Order']])

    def test_open_table_with_top_border(self):
        lines = ('---------+----------+---------\n' + OPEN).split('\n')
        self.assertEqual(parse_table(lines)['header'], ['First Operation', 'Second Operation', 'Ordering'])

    def test_each_bordered_group_is_one_row(self):
        lines = ['操作   | A   | B', '-------+-----+-----', 'set    | ok  | ng', 'status |     |', '       |     | or', '       |     |',
                 '       |     | see 2', '-------+-----+-----', 'set    | ng  | ok', 'any    |     |', '-------+-----+-----', 'get    | ok  | ok']
        self.assertEqual(parse_table(lines)['rows'],
                         [['set status', 'ok', 'ng or see 2'], ['set any', 'ng', 'ok'], ['get', 'ok', 'ok']])

    def test_pipes_without_border_are_not_a_table(self):
        self.assertFalse(has_table('a = b | c\n  | d\nx = y | z'))


class TestTableWithNotes(unittest.TestCase):
    def test_notes_outside_the_table_become_a_column(self):
        text = ('  +-------+------+\n  | クラス | サイズ |\n  +-------+------+\n'
                '  | A     | 2    |  Checksum\n  | B     | 4    |\n  +-------+------+')
        segs = split_segments(text)
        self.assertEqual([k for k, _ in segs], ['table'])
        t = parse_table(segs[0][1])
        self.assertEqual(t['header'], ['クラス', 'サイズ', ''])
        self.assertEqual(t['rows'], [['A', '2', 'Checksum'], ['B', '4', '']])

    def test_part_of_a_figure_is_not_a_table(self):
        packet = ('+-------+-------+\n| Type  | Len   |\n+-------+-------+\n'
                  '| Alg   | Signature    /\n+-------+-------+\n/               | Pad   |\n+-------+-------+')
        self.assertFalse(has_table(packet))
        sequence = ('Client          Server\n  | GET            |\n  |                |\n'
                    '  |--------------->|\n  | 応答を\n  | 待つ\n  |                |\n  |                |')
        self.assertFalse(has_table(sequence))

    def test_vertically_centered_first_column(self):
        lines = ['+----+------+', '| ID | 説明 |', '+----+------+', '|    | 長い |', '| 1  | 説明 |', '|    | 文   |',
                 '+----+------+', '| 2  | 短い |', '+----+------+']
        self.assertEqual(parse_table(lines)['rows'], [['1', '長い説明文'], ['2', '短い']])


if __name__ == '__main__':
    unittest.main()
