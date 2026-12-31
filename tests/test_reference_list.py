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
        self.assertEqual(reference_list.reference_indexes(contents), {2: reference_list.LABELLED})

    def _kinds(self, *entries):
        contents = [{'text': '9. References', 'ja': '9. 参考文献', 'section_title': True}]
        contents += [{'text': text, 'ja': ja or text, 'indent': indent} for indent, text, ja in entries]
        return {i - 1: kind for i, kind in reference_list.reference_indexes(contents).items()}

    def test_entries_following_a_label_are_continuations(self):
        self.assertEqual(self._kinds(
            (3, '[BCP13] Freed, N., "Media Types", BCP 13, RFC 4289, December 2005.', None),
            (14, 'Freed, N., "Media Type Specifications", BCP 13, RFC 6838, January 2013.', None),
            (14, '<https://www.rfc-editor.org/info/bcp13>', None),
            (3, 'The authors would like to thank "Someone Else" for RFC 2119.', None),
            (14, 'Not a continuation.', None),
        ), {0: 'labelled', 1: 'continued', 2: 'continued'})

    def test_labels_without_brackets(self):
        text = '%s Bradner, S., "Key words for use in RFCs", RFC 2119, March 1997.'
        for label in ('RFC 2119', '1.', '12', 'KEYWORDS', 'XML-C14N', 'URI-Literal', '[RFC-2119],'):
            with self.subTest(label=label):
                self.assertEqual(self._kinds((3, text % label, None)), {0: 'labelled'})
                dl = _render(text % label)
                self.assertEqual(dl.dt.text, label)
                self.assertEqual(reference_list.restore_text(dl), text % label)

    def test_entries_without_labels(self):
        text = 'Bradner, S., "Key words for use in RFCs", RFC 2119, March 1997.'
        self.assertEqual(self._kinds((3, text, None), (3, 'ITU-T Recommendation H.245 (1998): "Control".', None)),
                         {0: 'plain', 1: 'plain'})
        dl = BeautifulSoup(reference_list.render(text, lambda s: s, '', 'plain'), 'html.parser').dl
        self.assertIsNone(dl.dt)
        self.assertEqual(reference_list.restore_text(dl), text)

    def test_numbered_lists_in_the_body_are_not_references(self):
        self.assertEqual(self._kinds((3, '1. Fixed the "Hop Limit" field in RFC 2460.', None), (3, '2. Other.', None)), {})
        self.assertEqual(self._kinds((3, '1. Mills, D., "Network Time", RFC 1305, March 1992.', None),
                                     (3, '2. The Open Group. The Single UNIX Specification.', None)),
                         {0: 'labelled', 1: 'labelled'})

    def test_headings(self):
        for heading, expected in [('12.1. Normative References', True), ('8. Normative Reference', True),
                                  ('Appendix F: References', True), ('7. Bibliography', True),
                                  ('2.1.1 More on Reference', False), ('4.3.3 The Reference Element', False)]:
            with self.subTest(heading=heading):
                self.assertEqual(bool(reference_list.RE_HEADING.search(heading)), expected)


if __name__ == '__main__':
    unittest.main()
