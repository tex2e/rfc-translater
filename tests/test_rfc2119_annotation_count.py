import sys
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "tools")
from lint_translation import (  # noqa: E402
    check_rfc2119,
    check_rfc2119_annotation_count,
    check_rfc2119_annotation_spelling,
    count_rfc2119_annotations,
    count_rfc2119_keywords,
    lint_file,
    normative_source,
)


class TestRfc2119AnnotationCount(unittest.TestCase):
    def test_keyword_split_across_table_rows_is_one_keyword(self):
        en = "| RECURRENCE-ID | Otherwise, it MUST |\n|               | NOT be present.    |"
        self.assertEqual(count_rfc2119_keywords(en), {"MUST NOT": 1})
        # 別々のセルの MUST と NOT は結合しない
        self.assertEqual(count_rfc2119_keywords("| MUST | a |\n| NOT  | b |"), {"MUST": 1})

    def test_keyword_only_cells_kept_as_is_need_no_annotation(self):
        en = "| Attribute |MUST| MAY |\n| a | M | P |\nThe value MUST be set."
        ja = "| 属性      |MUST| MAY |\n| a | M | P |\n値を設定しなければならない (MUST)。"
        self.assertEqual(check_rfc2119_annotation_count(en, ja), [])
        # セルの外の付け漏れは引き続き検出する
        self.assertTrue(check_rfc2119_annotation_count(
            en + " It MAY be zero.", ja + "ゼロでもよい。"))

    def test_glossary_bullets_do_not_add_normative_requirements(self):
        en = "o MUST: This word, or the terms REQUIRED or SHALL, means an absolute requirement."
        self.assertEqual(check_rfc2119_annotation_count(en, "必須要件を示す用語です。"), [])
        self.assertEqual(check_rfc2119_annotation_count(
            "o The implementation MUST use this word.", "この語を使います。")[0][0], "W011")

    def test_terms_intro_still_counts_requirement_in_same_paragraph(self):
        en = ("Throughout this document, the terms MUST, MUST NOT, SHOULD and MAY are used in capital letters. "
              "Software that claims compliance MUST provide the capabilities indicated by the "
              "MUST, MUST NOT, SHOULD and MAY terms.")
        source = normative_source(en, "rfc2876")
        self.assertEqual(count_rfc2119_keywords(source), {"MUST": 1})
        self.assertEqual(check_rfc2119_annotation_count(source, "機能を提供します。")[0][0], "W011")
        self.assertEqual(check_rfc2119_annotation_count(
            source, "機能を提供しなければなりません (MUST)。"), [])

    def test_schema_and_keyword_mentions_keep_actual_requirements(self):
        ldap = "( 2.5.6.2 NAME 'country' SUP top STRUCTURAL MUST c MAY ( searchGuide $ description ) )"
        self.assertEqual(count_rfc2119_keywords(normative_source(ldap, "rfc2256")), {})
        source = normative_source(ldap + " The client MUST accept it.", "rfc2256")
        self.assertEqual(count_rfc2119_keywords(source), {"MUST": 1})
        source = normative_source(
            "The client MUST NOT rely on this behavior; the SHOULD mentioned above still applies.", "rfc4551")
        self.assertEqual(count_rfc2119_keywords(source), {"MUST NOT": 1})
        self.assertEqual(check_rfc2119_annotation_count(
            source, "この動作に依存してはなりません (MUST NOT)。"), [])

    def test_mixed_case_not_preserves_annotation_spelling(self):
        en = "The client MUST not send X. It MAY not receive X."
        ja = "Xを送信してはなりません (MUST not)。Xを受信しない場合があります (MAY not)。"
        self.assertEqual(check_rfc2119_annotation_count(en, ja), [])
        self.assertIsNone(check_rfc2119_annotation_spelling(en, ja))
        self.assertEqual(check_rfc2119_annotation_count(
            "The client MUST transmit X.", ja)[0][0], "W011")

    def test_handling_values_are_not_bcp14_requirements(self):
        en = ('If the field is OPTIONAL, the gateway MUST NOT notify. '
              'If it is REQUIRED, it MAY notify.')
        source = normative_source(en, 'rfc3459')
        self.assertEqual(count_rfc2119_keywords(source), {'MUST NOT': 1, 'MAY': 1})
        ja = '値がOPTIONALなら通知してはなりません (MUST NOT)。REQUIREDなら通知してもよい (MAY)。'
        self.assertEqual(check_rfc2119_annotation_count(source, ja), [])
        self.assertEqual(check_rfc2119_annotation_count(source, '通知を処理します。')[0][0], 'W011')
        self.assertEqual(normative_source(en, 'rfc1234'), en)

    def test_handling_exception_is_used_by_file_lint(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'rfc3459-trans.json'
            obj = {'title': {'text': 'RFC 3459 - Test', 'ja': 'RFC 3459 - テスト'},
                   'contents': [
                       {'text': 'Keywords follow RFC 2119.', 'ja': 'RFC 2119に従います。'},
                       {'text': 'The default Handling value is REQUIRED.', 'ja': 'Handlingのデフォルト値はREQUIREDです。'},
                       {'text': 'The gateway MUST reject REQUIRED content.', 'ja': 'REQUIREDの内容を拒否しなければなりません (MUST)。'},
                       {'text': 'The gateway SHALL reject OPTIONAL content.', 'ja': 'OPTIONALの内容を拒否します。'}]}
            path.write_text(json.dumps(obj), encoding='utf-8')
            findings = lint_file(str(path), {'E002', 'W003', 'E014', 'E015', 'W011', 'W012', 'W017'})
            self.assertEqual([(f.code, f.index) for f in findings], [('W003', 3), ('W011', 3)])

    def test_reference_label_and_month_are_not_keywords(self):
        label = '[MUST] Bradner, S., "Key words for use in RFCs", BCP 14, RFC 2119, March 1997.'
        self.assertEqual(count_rfc2119_keywords(normative_source(label, 'rfc5273')), {})
        month = '[SHA2-2] NIST, "Descriptions of SHA-256", 2001 MAY, <http://csrc.nist.gov/>.'
        self.assertEqual(count_rfc2119_keywords(normative_source(month, 'rfc4868')), {})
        # 本文の指示は除外しない
        for en in ('[MUST] The client sends X.', 'Servers compliant with RFC 2001 MAY send X.'):
            self.assertEqual(sum(count_rfc2119_keywords(normative_source(en, 'rfc1234')).values()), 1)

    def test_literal_may_not_annotation_is_not_a_missing_may(self):
        en = 'A packet MAY NOT contain X. It MUST NOT split Y. It MAY contain Z.'
        ja = 'Xを含めることはできません (MAY NOT)。Yを分割してはなりません (MUST NOT)。Zを含めてもよいです (MAY)。'
        self.assertEqual(check_rfc2119_annotation_count(en, ja), [])
        self.assertIsNone(check_rfc2119_annotation_spelling(en, ja))

    def test_literal_may_not_does_not_hide_other_missing_or_replaced_keywords(self):
        en = 'A packet MAY NOT contain X. It SHALL contain Y. It MAY contain Z.'
        ja = 'Xを含められません (MAY NOT)。Yを含めなければなりません (MUST)。'
        self.assertEqual(check_rfc2119_annotation_count(en, ja)[0][0], 'E014')
        self.assertEqual(check_rfc2119_annotation_spelling(
            en, ja + 'Zを含めてもよいです (MAY)。')[0], 'W017')

    def test_may_not_normalization_is_limited_to_source_occurrences(self):
        for en in ['It MAY use X. It MAY use Y.', 'It MAY NOT use X. It MAY use Y.']:
            ja = 'Xを使えません (MAY NOT)。Yを使えません (MAY NOT)。'
            self.assertEqual(check_rfc2119_annotation_count(en, ja)[0][0],
                             'W011' if 'NOT' not in en else 'E014')

    def test_same_strength_synonyms_preserve_original_spelling(self):
        for source, annotation in [('SHALL', 'MUST'), ('SHALL NOT', 'MUST NOT'),
                                   ('REQUIRED', 'MUST'), ('RECOMMENDED', 'SHOULD'),
                                   ('NOT RECOMMENDED', 'SHOULD NOT'), ('OPTIONAL', 'MAY'),
                                   ('MUST', 'SHALL')]:
            with self.subTest(source=source, annotation=annotation):
                en = f'The client {source} use this option.'
                ja = f'クライアントはこのオプションを使うものとします ({annotation})。'
                self.assertEqual(check_rfc2119_annotation_count(en, ja), [])
                self.assertEqual(check_rfc2119_annotation_spelling(en, ja)[0], 'W017')
                self.assertIsNone(check_rfc2119_annotation_spelling(
                    en, ja.replace(f'({annotation})', f'({source})')))

    def test_spelling_check_handles_mixed_keywords(self):
        en = 'The client MUST use X. The server SHALL use Y. It SHALL use Z.'
        self.assertEqual(check_rfc2119_annotation_spelling(
            en, 'Xを使わなければなりません (MUST)。YもZも使わなければなりません (MUST) (MUST)。')[0],
            'W017')
        self.assertIsNone(check_rfc2119_annotation_spelling(
            en, 'Xを使わなければなりません (MUST)。YもZも使わなければなりません (SHALL) (SHALL)。'))

    def test_spelling_warning_does_not_duplicate_strength_or_count_findings(self):
        for en, ja in [('It SHALL use X.', 'Xを使うべきです (SHOULD)。'),
                       ('It SHALL use X and SHALL use Y.', 'Xを使わなければなりません (MUST)。'),
                       ('It should use X.', 'Xを使うべきです (SHOULD)。'),
                       ('Use "SHALL" in this sentence.', '「MUST」を使います。'),
                       ('The key word "SHALL" is to be interpreted as described in [RFC2119].',
                        '「SHALL」を解釈します。')]:
            with self.subTest(en=en):
                self.assertIsNone(check_rfc2119_annotation_spelling(en, ja))

    def test_spelling_check_runs_in_file_lint_and_excludes_raw(self):
        obj = {'title': {'text': 'RFC 9999 - Test', 'ja': 'RFC 9999 - テスト'},
               'contents': [
                   {'text': 'The key words are interpreted as described in RFC2119.',
                    'ja': 'RFC2119に従います。'},
                   {'text': 'The client SHALL send X.',
                    'ja': 'クライアントはXを送信しなければなりません (MUST)。'},
                   {'text': 'The client SHALL send X.', 'ja': '', 'raw': True},
               ]}
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'rfc9999-trans.json'
            path.write_text(json.dumps(obj), encoding='utf-8')
            findings = lint_file(str(path), {'W017'})
        self.assertEqual([(f.code, f.index) for f in findings], [('W017', 1)])

    def test_single_keyword_definition_does_not_add_an_obligation(self):
        en = ('The key word "SHALL" in this document is to be interpreted '
              'as described in [RFC2119].')
        ja = '本文書のキーワード「SHALL」は、[RFC2119]で説明するとおりに解釈します。'
        self.assertIsNone(check_rfc2119(en, ja))
        self.assertEqual(check_rfc2119_annotation_count(en, ja), [])
        # A genuine requirement remains subject to the strength check.
        self.assertEqual(check_rfc2119(
            'The server SHALL interpret the status value.',
            'サーバーは状態値を無視してもよい (MAY)。')[0], 'E002')

    def test_count_keywords_excludes_quoted_and_referential(self):
        en = 'Use "MUST" here; this violates a SHOULD in Section 3, and it MAY fail.'
        self.assertEqual(count_rfc2119_keywords(en), {"MAY": 1})

    def test_count_keywords_excludes_requirement_labels(self):
        # RFC 9293 の要件番号ラベル (MUST-15) はキーワードではない
        en = "TCP implementations MUST assume a default send MSS of 536 (MUST-15)."
        self.assertEqual(count_rfc2119_keywords(en), {"MUST": 1})

    def test_count_keywords_negation_variants(self):
        en = "It MUST also not send X and SHOULD NOT send Y."
        self.assertEqual(count_rfc2119_keywords(en), {"MUST NOT": 1, "SHOULD NOT": 1})

    def test_count_annotations_half_and_full_width(self):
        ja = "送信しなければなりません (MUST)。送信してはなりません（MUST NOT）。"
        self.assertEqual(count_rfc2119_annotations(ja), {"MUST": 1, "MUST NOT": 1})

    def test_matching_counts_is_ok(self):
        en = "It MUST do X and MAY do Y."
        ja = "Xしなければなりません (MUST)。Yしてもよい (MAY)。"
        self.assertEqual(check_rfc2119_annotation_count(en, ja), [])

    def test_missing_all_annotations_is_w011(self):
        [(code, _)] = check_rfc2119_annotation_count("It MUST do X.", "Xしなければなりません。")
        self.assertEqual(code, "W011")

    def test_partially_missing_is_e014(self):
        [(code, detail)] = check_rfc2119_annotation_count(
            "It MUST do X and MAY do Y.", "Xしなければなりません (MUST)。Yしてもよいです。")
        self.assertEqual(code, "E014")
        self.assertIn("不足 MAY", detail)

    def test_surplus_annotation_is_e015(self):
        # 小文字の should は規範キーワードではないため、(SHOULD) の注釈は過剰
        [(code, detail)] = check_rfc2119_annotation_count(
            "The client MUST ignore it. The client should avoid assumptions.",
            "無視しなければなりません (MUST)。仮定を避けるべきです (SHOULD)。")
        self.assertEqual(code, "E015")
        self.assertIn("過剰 SHOULD", detail)

    def test_wrong_keyword_is_both_missing_and_surplus(self):
        codes = [code for code, _ in check_rfc2119_annotation_count(
            "It MUST do X and MUST do Y.", "Xしなければなりません (MUST)。Yすべきです (SHOULD)。")]
        self.assertEqual(codes, ["E014", "E015"])

    def test_single_keyword_mismatch_is_left_to_e002(self):
        # キーワード1個・注釈1個で種類だけ違う場合は E002 (注釈不一致) の担当
        self.assertEqual(check_rfc2119_annotation_count(
            "It MUST do X.", "Xしてはなりません (MUST NOT)。"), [])

    def test_bcp14_boilerplate_is_skipped(self):
        en = ('The key words "MUST", "MUST NOT", "REQUIRED" in this document are to be '
              'interpreted as described in BCP 14 [RFC2119] [RFC8174].')
        self.assertEqual(check_rfc2119_annotation_count(en, "本文書のキーワード…"), [])

    def test_hyphenated_identifiers_are_not_keywords(self):
        # RFC 4120 のフラグ名は名前の一部であり、規範的指示ではない
        en = ("The MAY-POSTDATE flag tells the TGS that a postdated ticket MAY be issued, "
              "and MUTUAL-REQUIRED asks for mutual authentication.")
        self.assertEqual(count_rfc2119_keywords(en), {"MAY": 1})

    def test_keyword_followed_by_lowercase_level_is_counted(self):
        self.assertEqual(count_rfc2119_keywords("This requirement is MUST-level."), {"MUST": 1})

    def test_plural_should_nots_is_not_keyword(self):
        en = "It gives reasons for its recommendations -- especially for the SHOULD NOTs."
        self.assertEqual(count_rfc2119_keywords(en), {})

    def test_unquoted_keyword_list_boilerplate_is_skipped(self):
        en = ("The keywords MUST, MUST NOT, SHOULD, and MAY, when they appear in this document, "
              "are to be interpreted as described in [KEYWORDS].")
        self.assertEqual(check_rfc2119_annotation_count(en, "キーワード…"), [])

    def test_extended_keyword_definition_is_skipped(self):
        en = ("SHOULD- This term means the same as SHOULD. However, a requirement marked as "
              "SHOULD- will be demoted to a MAY.")
        self.assertEqual(check_rfc2119_annotation_count(en, "SHOULD- この用語は…"), [])

    def test_extended_keyword_is_not_counted_as_plain_keyword(self):
        # SHOULD-/SHOULD+/MUST- はRFC 4307系の拡張ラベルで、通常のキーワードとは数えない
        self.assertEqual(
            check_rfc2119_annotation_count(
                "- SHOULD- support RSA with SHA-1.", "- SHA-1を用いるRSAをサポートします。"),
            [])

    def test_not_required_is_not_keyword(self):
        en = ("Applications are REQUIRED to process complete CRLs. "
              "They are NOT REQUIRED to support delta CRLs.")
        self.assertEqual(count_rfc2119_keywords(en), {"REQUIRED": 1})

    def test_rfc2119_definition_copy_is_skipped(self):
        en = ('1. MUST - This word, or the terms "REQUIRED" or "SHALL", means that '
              "the definition is an absolute requirement of the specification.")
        self.assertEqual(check_rfc2119_annotation_count(en, "1. MUST - この単語は…"), [])


if __name__ == "__main__":
    unittest.main()
