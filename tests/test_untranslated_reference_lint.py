import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "tools")
from lint_translation import check_untranslated_reference, lint_file  # noqa: E402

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
