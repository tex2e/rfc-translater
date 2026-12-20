import unittest

from tools.lint_translation import check_raw_prose


class RawProseLintTests(unittest.TestCase):
    def test_pseudo_code_steps_with_english_sentences_are_detected(self):
        text = ('S01. If (the prefix limit for VPN1 VRF is exceeded){\n'
                'S02.     PE1 sends a VPN Prefix ORF message to the\n'
                '         RR and a warning message to the operator.\n'
                '         The RR processes the overload VPN routes\n'
                '         and controls the number of VPN routes based\n'
                'S03. } else {\n'
                'S04.     PE1 does not trigger the VPN Prefix ORF\n'
                '         mechanism and only performs VPN route\n'
                'S05. }')
        self.assertGreaterEqual(check_raw_prose(text), 2)

    def test_figures_and_code_are_not_detected(self):
        for text in (
            '+-------+      +-------+\n|  PE1  +------+  RR   |\n+-------+      +-------+',
            'struct {\n    uint16 version;\n    opaque data<0..2^16-1>;\n} Message;',
        ):
            self.assertEqual(check_raw_prose(text), 0)

    def test_long_definitions_are_skipped(self):
        text = '\n'.join(['    the quick brown fox jumps over the lazy dog again'] * 60)
        self.assertEqual(check_raw_prose(text), 0)


if __name__ == '__main__':
    unittest.main()
