import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "tools")
from lint_translation import (  # noqa: E402
    check_reference_author_format,
    check_untranslated_reference,
    lint_file,
)

EN = '[RFC2119]  Bradner, S., "Key words for use in RFCs",\n           BCP 14, RFC 2119, March 1997.'
JA = '[RFC2119]  Bradner, S., 「RFC で使用するキーワード」,\n           BCP 14, RFC 2119, 1997年3月.'


class UntranslatedReferenceTests(unittest.TestCase):
    def test_untranslated_entries_are_detected(self):
        wip = '[X] Doe, J., "A Protocol", Work in\n    Progress, draft-doe-x-01, 3 May 2020.'
        for en, ja, raw in (
            (EN, EN, False),      # 原文のまま
            (EN, '', False),      # 訳文が空
            (EN, '', True),       # raw のまま
            (EN, JA.replace('1997年3月', 'March 1997'), False),
            (EN, JA.replace('1997年3月', 'Mar。 1997'), False),
            (wip, '[X] Doe, J., 「プロトコル」, Work in\n    Progress, draft-doe-x-01, 2020年5月3日.', False),
        ):
            self.assertIsNotNone(check_untranslated_reference(en, ja, raw), (ja, raw))

    def test_translated_or_untranslatable_entries_are_not_detected(self):
        for en, ja in (
            (EN, JA),
            ('[Node] "Node.js", <https://nodejs.org/>.',) * 2,
            ('[URL] <https://example.com/>',) * 2,
            ('[M] Doe, J., "Minutes of May 2020", 2020.', '[M] Doe, J., "Minutes of May 2020", 2020年.'),
            ('The document was published in March 1997.',) * 2,
        ):
            self.assertIsNone(check_untranslated_reference(en, ja), ja)

    def test_translated_date_before_title_is_not_an_author_error(self):
        en = '[9] Mills, D.L., Technical Report 06-6-1, NDSS, June 2006, "Reference Guide", 2006.'
        ja = '[9] Mills, D.L., Technical Report 06-6-1, NDSS, 2006年6月, 「リファレンスガイド」, 2006.'
        self.assertIsNone(check_reference_author_format(en, ja))
        self.assertIsNotNone(check_reference_author_format(en, ja.replace('Mills', 'ミルズ')))

    def test_broken_authors_with_long_initials_are_detected(self):
        cases = [
            ('Vasseur, JP., Ed.', 'Vasseur、JP。、Ed。'),
            ('Le Roux, JL. and A. Farrel', 'ルルー、JL。およびA.ファレル'),
            ('D. Crocker et al.', 'D. Crocker et al。'),
            ('Apple Inc.', 'Apple Inc。'),
        ]
        for authors, broken in cases:
            with self.subTest(authors=authors):
                en = f'[X] {authors}, "Title", RFC 5440, March 2009.'
                self.assertIsNone(check_reference_author_format(
                    en, f'[X] {authors}, 「題名」, RFC 5440, 2009年3月.'))
                self.assertIsNotNone(check_reference_author_format(
                    en, f'[X] {broken}、「題名」、RFC 5440、2009年3月。'))

    def test_only_reference_sections_are_checked(self):
        def p(text, **kw):
            return {'text': text, 'ja': kw.pop('ja', text), 'indent': 0, **kw}
        contents = [
            p('1. Introduction', ja='1. はじめに', section_title=True),
            p(EN),
            p('9.1. Normative References', ja='9.1. 引用規格', section_title=True),
            p(EN, mono=True),
            p(EN, ja='', raw=True),
            p(EN, ja=JA, mono=True),
            p('Appendix A. History', ja='付録A. 履歴', section_title=True),
            p(EN),
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'rfc9999-trans.json'
            path.write_text(json.dumps({'title': {'text': 'RFC 9999 - T', 'ja': 'RFC 9999 - T'},
                                        'contents': contents}), encoding='utf-8')
            self.assertEqual([(f.code, f.index) for f in lint_file(str(path), {'W023'})],
                             [('W023', 3), ('W023', 4)])


if __name__ == '__main__':
    unittest.main()
