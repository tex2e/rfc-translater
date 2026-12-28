import unittest

from bs4 import BeautifulSoup

from src.application.usecase import reference_list


def _render(text):
    return BeautifulSoup(reference_list.render(text, lambda s: s, 'class="ref-entry"'), 'html.parser').dl


class TestReferenceList(unittest.TestCase):

    def test_mono_lines_are_joined(self):
        dl = _render('[RFC2104]  Krawczyk, H., "HMAC: Keyed-\n           Hashing for Message\n           Authentication",\n'
                     '           <https://example.com/a-\n           b/\n           c?x=1&y=2>.')
        self.assertEqual(dl.dt.text, '[RFC2104]')
        self.assertEqual(dl.dd.text, 'Krawczyk, H., "HMAC: Keyed-Hashing for Message Authentication", '
                                     '<https://example.com/a-b/c?x=1&y=2>.')
        self.assertEqual(dl.a['href'], 'https://example.com/a-b/c?x=1&y=2')

    def test_japanese_lines_are_joined_without_spaces(self):
        self.assertEqual(reference_list.join_lines('「DNS\n  セキュリティ拡張の\n  概要」、\n  RFC 1'),
                         '「DNS セキュリティ拡張の概要」、RFC 1')

    def test_blank_line_starts_another_dd_and_is_restored(self):
        dl = _render('[BCP137] Best Current Practice 137.\n\nKlensin, J.')
        self.assertEqual([dd.text for dd in dl.find_all('dd')], ['Best Current Practice 137.', 'Klensin, J.'])
        self.assertEqual(reference_list.restore_text(dl), '[BCP137] Best Current Practice 137.\n\nKlensin, J.')

    def test_only_translated_entries_in_reference_sections(self):
        entry = {'text': '[A] Foo.', 'ja': '[A] フー。'}
        contents = [
            entry,
            {'text': '9. References', 'ja': '9. 参考文献', 'section_title': True},
            entry,
            {'text': '[A] Foo.', 'ja': '', 'raw': True},
            {'text': 'See below.', 'ja': '以下を参照。'},
            {'text': '10. Security', 'ja': '10. セキュリティ', 'section_title': True},
            entry,
        ]
        self.assertEqual(reference_list.reference_indexes(contents), {2})

    def test_headings(self):
        for heading, expected in [('12.1. Normative References', True), ('8. Normative Reference', True),
                                  ('Appendix F: References', True), ('7. Bibliography', True),
                                  ('2.1.1 More on Reference', False), ('4.3.3 The Reference Element', False)]:
            with self.subTest(heading=heading):
                self.assertEqual(bool(reference_list.RE_HEADING.search(heading)), expected)


if __name__ == '__main__':
    unittest.main()
