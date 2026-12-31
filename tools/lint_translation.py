# ------------------------------------------------------------------------------
# 翻訳品質linter
#
# data/*/rfc*-trans.json の翻訳品質を、英語原文と照合して機械的に検査する。
# LLMを使わず決定的に判定できる欠陥のみを対象とするため、全RFCに対して
# 何度でも実行できる。判断を要する意訳の良し悪しは検査対象外。
#
# 使い方:
#   python3 tools/lint_translation.py                  # 全件検査
#   python3 tools/lint_translation.py --rfc 8446 9000  # 特定RFCのみ
#   python3 tools/lint_translation.py --check E001      # 特定チェックのみ
#   python3 tools/lint_translation.py --format summary  # 集計のみ
#   python3 tools/lint_translation.py --format json -o report.json
# ------------------------------------------------------------------------------

import argparse
import functools
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

# ------------------------------------------------------------------------------
# チェック定義
# ------------------------------------------------------------------------------

CHECKS = {
    "E001": "識別子の大小文字破壊 (CamelCase識別子が原文と異なる表記になっている)",
    "E002": "RFC2119キーワードの強度不一致 (原文と異なる規範強度で訳されている)",
    "W003": "RFC2119キーワードの強度未表現 (訳文に規範強度が読み取れない)",
    "E004": "raw段落に翻訳が入っている (図表・コードは翻訳しない)",
    "W009": "識別子の表記破壊(機械判定不可) 原文内で表記が揺れており自動修正できない",
    "W005": "本文の文体違反 (ですます調でない)",
    "W006": "見出しの体言止め違反 (section_titleがですます調)",
    "E007": "タイトルのprefix違反 (title.jaが 'RFC XXXX - ' で始まらない)",
    "E008": "JSONスキーマ違反 (必須フィールドの欠落・型不正)",
    "E009": "複合識別子の表記破壊 (/ + _ = を含む識別子の空白・大小文字が原文と異なる)",
    "E010": "MIME関連識別子の翻訳 (原文表記へ一意に復元可能)",
    "W010": "MIME関連識別子が訳文から消失 (自動復元不可)",
    "E011": "参考文献の著者名表記破壊 (人名のカンマ・ピリオドが「、」「。」になっている、または人名が誤訳されている)",
    "E012": "URLの表記破壊 (全角コロンや空白が含まれている)",
    "E013": "差分指示子の誤訳 (OLD:が「年：」「古い：」、NEW:が「新着：」「新しい：」などになっている)",
    "E014": "RFC2119キーワード注釈の不足 (訳文の (MUST) 等の併記が原文のキーワードより少ない)",
    "E015": "RFC2119キーワード注釈の過剰 (原文にないキーワードの注釈がある。小文字の should 等に規範性を付加している)",
    "E016": "mono段落の行の不一致 (mono=true の段落は原文と訳文の行数を揃える。表の行や説明付きコードを1行ずつ対訳にする)",
    "W012": "MUST/SHOULDを「必要があります」で訳している (MUSTかSHOULDか区別できない。スタイルガイドで禁止)",
    "W011": "RFC2119キーワード注釈の欠落 (原文にキーワードがあるのに訳文に (MUST) 等の併記が1つもない)",
    "W013": "訳文の捏造・欠落の疑い (原文の数値や識別子が訳文から大量に消えている)",
    "W014": "用語集違反 (AGENTS.md の用語集で禁止している訳語・既知の誤訳語を使っている)",
    "W015": "語順崩れ (文末の述語「ます/です」の後ろに名詞句がぶら下がっている。例: 上回っています標準スペース。)",
    "W016": "助詞連鎖の破壊 (「をに」「がで」「のの」など、名詞が抜け落ちて助詞が連続している)",
    "W017": "RFC2119注釈の原語不一致 (同じ規範強度でも SHALL/REQUIRED 等を原文どおりに併記していない)",
    "W018": "RECOMMENDEDの訳語不統一 (推奨されます / 推奨されませんに統一する)",
    "W019": "識別子の消失 (原文の CamelCase識別子 smLaunchOwner・メールアドレス・OID 等が訳文に大小文字を問わず残っていない。和訳・カタカナ化された疑い)",
    "W020": "全角文字による表記破壊 (urn:ietf:… や IPv6アドレス、メールアドレスのコロン等が全角になっている、または全角英数字がある)",
    "W021": "文脈誤訳語 (state=州、subject=被験者、challenge=挑戦 など、Google 翻訳由来の誤訳語を使っている)",
    "W022": "raw段落に英文の説明が含まれている (擬似コードの手順・コード中の英文コメントなどは raw にせず mono にして、英文の部分だけを訳す)",
    "W023": "参考文献の未訳 (参考文献の項目に英語の日付や Work in Progress が残っている、または raw のままになっている)",
}

# RFC2119キーワード -> 規範強度クラス
# 長いキーワードを先に並べる (MUST NOT を MUST より先に判定するため)
# (表示名, 正規表現, 規範強度)
# 否定語 NOT は大小文字を問わない。RFCによっては "MUST not" のように
# また、"MUST also not", "MUST therefore not" のように副詞が挟まるケースも
# 禁止・非推奨として扱う。
RFC2119 = [
    # RFC本文では *NOT* のようにMarkdownで強調されることがある。
    # 強調記号を許容しないと "MUST *NOT*" が MUST と NOT に分割される。
    ("MUST NOT", r"\bMUST\s+(?:(?:also|therefore)\s+)?\*{0,2}[Nn][Oo][Tt]\b\*{0,2}", "禁止"),
    ("SHALL NOT", r"\bSHALL\s+(?:(?:also|therefore)\s+)?\*{0,2}[Nn][Oo][Tt]\b\*{0,2}", "禁止"),
    ("SHOULD NOT", r"\bSHOULD\s+(?:(?:also|therefore)\s+)?\*{0,2}[Nn][Oo][Tt]\b\*{0,2}", "非推奨"),
    ("NOT RECOMMENDED", r"\bNOT\s+RECOMMENDED\b", "非推奨"),
    ("MUST", r"\bMUST\b", "必須"),
    ("SHALL", r"\bSHALL\b", "必須"),
    ("REQUIRED", r"\bREQUIRED\b", "必須"),
    ("RECOMMENDED", r"\bRECOMMENDED\b", "推奨"),
    ("SHOULD", r"\bSHOULD\b", "推奨"),
    ("OPTIONAL", r"\bOPTIONAL\b", "任意"),
    ("MAY", r"\bMAY\b", "任意"),
]
# 検出のたびに正規表現をコンパイルしないよう、あらかじめコンパイルしておく
RFC2119_COMPILED = [(kw, re.compile(pattern), strength) for kw, pattern, strength in RFC2119]

# 原文に含まれる否定表現。
# "MUST reject" / "MUST be absent" / "MUST X but not Y" のように、
# 肯定形のキーワードでも意味は禁止になる文がある。この場合に訳文が
# 「〜してはなりません」となるのは正しい訳であり、誤訳ではない。
EN_NEGATION = re.compile(
    r"\b(not|never|no longer|be no|no|absent|cannot|refrain|avoid|omit|exclude|without|"
    r"prohibit\w*|forbid\w*|reject\w*|disallow\w*|deny|denied)\b", re.IGNORECASE)

# 原文中に RFC2119キーワード以外の規範的な形容詞/副詞が含まれる場合、訳文の
# 規範語彙がその語に由来する可能性があり、キーワードとの対応を一意に断定
# できない (例: "others MAY be used" と同じ文中の "recommended")。
OTHER_NORMATIVE_WORDS = re.compile(
    r"\b(recommended|discouraged|desirable|undesirable|mandatory|preferred|advisable|"
    # "necessary"/"require(s)/requirement" はRFC2119キーワードではないが「必要な/
    # 必要です」等に訳されることが多く、STRENGTH_PATTERNSの「必要な」系パターンと
    # 衝突して無関係な節をE002の根拠に使ってしまう (2026-08-10, rfc2979/rfc9137で
    # 実証)。
    r"necessary|unnecessary|require[sd]?|requirement)\b",
    re.IGNORECASE)

# 規範強度クラス -> 日本語表現のパターン
#
# 「必要があります/がある」系は、このコーパスではMUST/SHOULDのどちらの訳にも
# 実際に使われており、語彙だけでは強度を一意に判別できない
# (W003調査で判明、2026-08-08)。両方のtierに登録し「強度不明だが規範性は
# ある」として扱う。ただし禁止/非推奨tierには入れない: 「持っている必要が
# あります」(誤訳=肯定) と「持たない必要があります」(正しい=二重否定でMUST
# NOT相当) を部分一致では区別できず、後者を許すと前者のような否定抜け誤訳を
# 隠してしまうため。禁止/非推奨側は個別レビューでE002として拾う運用とする。
# 「必要な」(連体形、「必要な属性」等) も同じ理由で禁止/非推奨には入れない:
# 「必要なく/必要ない」(不要、否定) に加え、「不必要な」(unnecessary) の部分
# 文字列としてマッチしてしまうのも誤り (2026-08-10実証) なので除外する。
_NECESSITY = [r"必要があ", r"必要です", r"(?<!不)必要な(?![くい])"]
# 「〜ないでください」は動詞語幹を問わず (送信し/含め/渡さ/変更し等) MUST NOT/
# SHOULD NOTの訳に広く使われるため、活用部分を含めない語尾一致にする。
_PROHIBITION_REQUEST = [r"ないでください"]
# 「ものとします」はSHALL/SHALL NOTどちらの訳にも使われる形式ばった言い回し
# だが、動詞側が既に否定形になっているケース (例:「〜されないものとします」
# =SHALL NOT) が大半のため、必要があ系と異なり両tierに登録して問題ない。
_SHALL_FORMAL = [r"ものとします"]

STRENGTH_PATTERNS = {
    "必須": [
        r"しなければなりません", r"なければなりません", r"ねばなりません",
        # 「しなければならない」は受身/他動詞語幹 (省略されなければならない 等) を
        # 拾えないため、し-プレフィックスなしの平叙形も登録する
        # (旧「しなければならない」を包含するため削除)。
        r"なければならない",
        # 「なければなりません/ならない」の連用中止形 (〜であり、なければならず、
        # 〜も禁止する 等、文中で他の節に接続する場合の活用)。「てはならず」
        # (禁止) と同様の理由で語尾のみのパターンにする。
        r"なければならず",
        r"必要とします",
        # 「必須」は日本語で「必須の/必須です/必須である」以外に「必須属性」
        # 「（必須）」のような名詞複合・ラベル形でも使われ、多義性が低く
        # 誤爆リスクも小さいため裸の部分一致で登録する。
        r"必須",
        *_NECESSITY, *_SHALL_FORMAL,
    ],
    # 注: 「禁止されています」「できます」は記述的な文でも多用され、規範表現の
    # 判定材料にすると誤検知が多発するため、意図的に含めない。
    "禁止": [
        r"てはなりません", r"てはいけません", r"てはならない", r"てはならず",
        # む/ぶ/ぬ語幹の動詞 (含む→含んで、読む→読んで 等) は音便でて形が
        # 「んで」になるため、「ては」パターンでは拾えない。
        r"んではなりません", r"んではいけません", r"んではならない", r"んではならず",
        r"しないものとします", *_PROHIBITION_REQUEST, *_SHALL_FORMAL,
    ],
    "推奨": [
        r"べきです", r"べきである",
        r"することが望ましい", r"のが望ましい", r"お勧めします",
        r"した方がよい", r"したほうがよい", r"はずです", r"はずである",
        # 「推奨」も「必須」と同様、名詞複合・ラベル形 (推奨値/推奨DSCP/(推奨) 等)
        # を拾うため裸の部分一致にする。
        r"推奨",
        *_NECESSITY,
    ],
    "非推奨": [
        r"べきではありません", r"べきではない", r"推奨されません",
        r"推奨されない", r"望ましくありません", *_PROHIBITION_REQUEST,
        # 「推奨」タイトルの「お勧めします」の否定形。低衝突リスクのため
        # 診断ループにも含めてよい直接タイトルに登録する。
        r"お勧めしません", r"おすすめしません",
    ],
    "任意": [
        # 「し」プレフィックス限定だと受身/他動詞語幹 (共有されてもよい 等) を
        # 拾えないため、語尾のみのパターンにする。
        r"てもよい", r"てもかまいません", r"ても構いません",
        r"任意です", r"任意である", r"選択できます", r"することもできます",
        r"場合があります", r"オプションです", *_NECESSITY,
    ],
}

# 「オプションの」「任意の」はOPTIONAL/MAY自身の段落 (例: "An OPTIONAL <X>
# element") を正しく識別する分には有用だが、他のキーワードの段落で
# 「any/arbitrary」や「オプション (RFC2119のOPTIONALとは無関係の一般名詞)」
# として無関係に現れ、E002の誤検知を招くことが実証済み (2026-08-08)。
# そのため、自分の期待強度を確認する has_expected でのみ使用し、他の強度
# との不一致を断定する診断ループ (STRENGTH_PATTERNS) には含めない。
CONFIRM_ONLY_PATTERNS = {
    # 「(オプション)」のような丸括弧付きの裸ラベルは、見出しや属性一覧で
    # "(OPTIONAL)" をそのまま訳した形として頻出する。括弧で囲まれている
    # ことで一般名詞の「オプション」との衝突リスクが低いため、確認専用
    # パターンとして追加する。
    # 「できます/することができます」はMAY/OPTIONALの最も一般的な訳し方だが、
    # 記述的な文でも多用される極めて一般的な表現のため、他のキーワードの段落
    # で誤って拾うとE002誤検知の原因になる (STRENGTH_PATTERNSのコメント参照)。
    # そのため診断ループには含めず、自分の期待強度(任意)の確認専用とする。
    "任意": [
        r"オプションの", r"任意の", r"[（(]オプション[）)]", r"できます",
        # 「〜ことがあります/可能性があります」もdekiru系と同じ理由(記述的な
        # 文でも多用され誤爆リスクが高い)で確認専用にする。「場合があります」
        # は既にSTRENGTH_PATTERNSにあるが「場合もあります」(助詞違い)は
        # 拾えないためここに追加する。
        r"ことがあります", r"可能性があります", r"場合もあります",
        # 「かもしれません」もMAYの自然な訳の一つだが、一般的な推量表現でも
        # 多用されるため確認専用にする。
        r"かもしれません",
        # 「場合があります」の連用中止形(〜であり、場合があり、〜も 等)。
        # 「なければならず」と同様の理由で語尾のみのパターンにする。
        r"場合があり(?!ます)",
        # 「可能性がある」の連体修飾形(「〜する可能性のある〜」)。
        r"可能性のある",
        # フィールド定義・パラメータ一覧などで「OPTIONAL.」がそのまま
        # 「オプション。」という裸ラベルで訳されることが多い。
        r"オプション[。.]",
    ],
    # 「してください」はSHOULDの依頼調の訳としてよく使われるが、文末の
    # 「詳細は〜を参照してください/ご覧ください」のような、キーワードと無関係の
    # 定型的な案内文でも頻出するため、それらは除外する。診断ループに含めると
    # 他の強度の段落で無関係にこの定型句を拾ってE002誤検知を招くため、確認専用。
    "推奨": [
        r"(?<!参照)(?<!ご覧)してください",
        # 「べき」は「べきです/べきである」以外に「〜すべき基準」のような連体
        # 修飾形でも使われるが、文中の無関係な節 (別の動詞の「〜べき」訳) を
        # 拾って診断ループでE002誤検知を招くことが実証された (2026-08-10、
        # rfc2852/rfc9174)。そのため確認専用にする。「べきではありません/
        # べきではない」(非推奨) と衝突しないよう直後を否定先読みで除外する。
        r"べき(?!ではあり|ではな)",
    ],
    # 「ことはできません」はMUST NOTの一般的な訳し方だが、「できます」の否定形
    # として記述的な文でも多用されるため (STRENGTH_PATTERNSのコメント参照)、
    # 診断ループには含めず確認専用とする。
    "禁止": [r"ことはできません"],
}

# 訳文中の明示注釈 (例: 「〜しなければなりません (MUST)」)
ANNOTATION_RE = re.compile(
    r"[（(]\s*(MUST NOT|SHALL NOT|SHOULD NOT|NOT RECOMMENDED|MUST|SHALL|REQUIRED|RECOMMENDED|SHOULD|OPTIONAL|MAY)\s*[）)]"
)

# 原文中の「非規範的な否定」表現。RFC2119の判定でノイズになるため検出したら
# その段落は E002/W003 の対象外にする (例: "Servers are not required to ...")
NON_NORMATIVE_NEGATION = re.compile(
    r"\b(not required|need not|no need|not necessary|is not mandatory|does not have to|do not have to)\b",
    re.IGNORECASE,
)

# 「a MUST」「a SHOULD NOT」のように冠詞つきで名詞的に使われるRFC2119キーワードは、
# その段落自身が発する規範的指示ではなく、他所のルールへの言及(例: "this would
# violate a SHOULD NOT in Section 3.5") であることが多い。この場合は訳文の強度と
# 比較する対象がそもそも存在しないため、検査対象から外す。ただし "a RECOMMENDED
# maximum discrepancy" のように冠詞の後の形容詞として要件を述べる用法は検査する。
# "the SHOULD in [RFC3261]" のような他RFCのキーワードへの明示的な言及も、当該段落の
# 指示ではないため同様に除外する。
REFERENTIAL_KEYWORD_RE = re.compile(
    r"\b(?:a|an)\s+[\"'\`]?(?:MUST\s+NOT|SHALL\s+NOT|SHOULD\s+NOT|NOT\s+RECOMMENDED|"
    r"MUST|SHALL|REQUIRED|RECOMMENDED|SHOULD|OPTIONAL|MAY)[\"'\`]?\b"
    r"(?=\s+(?:in|at|from|under|within|of|instead\s+of)\b|\s+[\(\[]|[.,;:?!)]|$)|"
    r"\b(?:vs\.?|versus)\s+[\"'\`]?(?:MUST\s+NOT|SHALL\s+NOT|SHOULD\s+NOT|NOT\s+RECOMMENDED|"
    r"MUST|SHALL|REQUIRED|RECOMMENDED|SHOULD|OPTIONAL|MAY)[\"'\`]?\b|"
    # 「at the SHOULD level」のように、キーワードを規範強度のラベルとして
    # 言及する形も同様に、その段落自身の指示ではなく強度分類への言及。
    r"\bat the\s+[\"'\`]?(?:MUST\s+NOT|SHALL\s+NOT|SHOULD\s+NOT|NOT\s+RECOMMENDED|"
    r"MUST|SHALL|REQUIRED|RECOMMENDED|SHOULD|OPTIONAL|MAY)[\"'\`]?\s+level\b|"
    r"\bthe\s+[\"'\`]?(?:MUST\s+NOT|SHALL\s+NOT|SHOULD\s+NOT|NOT\s+RECOMMENDED|"
    r"MUST|SHALL|REQUIRED|RECOMMENDED|SHOULD|OPTIONAL|MAY)[\"'\`]?\s+in\s+\[RFC\s?\d{3,5}\]"
)

# 文書が BCP 14 (RFC 2119 / RFC 8174) を参照しているか。大文字のキーワードが
# 規範的な意味を持つのは参照している文書だけなので、E014/W011はその文書に限る
# (参照しない文書では ASN.1 の OPTIONAL 等が一般語として現れる)。
# 判定基準は RFCページの強調表示 (src/application/usecase/make_html.py) と揃える。
BCP14_REFERENCE_RE = re.compile(r"RFC ?2119|RFC ?8174|BCP ?14\b")

# 引用符で囲まれたキーワード ("MUST" / 「MUST」)。定型文 (The key words "MUST",
# "MUST NOT", ... are to be interpreted ...) や用語説明での言及であり、
# 段落自身の規範的指示ではないため、E014/W011の数え上げから除外する。
QUOTED_KEYWORD_RE = re.compile(
    r"[\"'\u201c\u201d\u2018\u2019\u300c]\s*(?:MUST\s+NOT|SHALL\s+NOT|SHOULD\s+NOT|NOT\s+RECOMMENDED|"
    r"MUST|SHALL|REQUIRED|RECOMMENDED|SHOULD|OPTIONAL|MAY)\s*[\"'\u201c\u201d\u2018\u2019\u300d]")

# CamelCase識別子。
# 「2文字目以降に大文字が現れる」ことを必須にして、単に文頭が大文字なだけの
# 一般英単語 (Trust, License, Subject など) を識別子と誤認しないようにする。
#   digitalSignature / SignerInfo / smLaunchOwner / CertReqMsg -> 識別子
#   Trust / License / Subject / Password                       -> 対象外
CAMEL_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*[a-z0-9_][A-Z][A-Za-z0-9_]*\b")

# 表記ゆれ判定用。CamelCaseに限らず全ての英数字トークンを拾う。
# CAMEL_RE だけで判定すると、同じ識別子の全小文字版・全大文字版を見落とす。
#   例) "CMSG_DATA() ... the cmsg_data[] member ..."
#       CAMEL_RE は CMSG_DATA しか拾わないため、原文に小文字版が併存すること
#       に気づけず、訳文の cmsg_data を CMSG_DATA に誤変換してしまう。
ALL_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*\b")

# URL・メールアドレス。この中の文字列は識別子照合の対象外にする
# (例: trustee.ietf.org/license-info が "Trust" や "License" に誤マッチする)
URL_RE = re.compile(r"(https?://\S+|\b[\w.\-]+@[\w.\-]+\b|\b[\w\-]+\.(?:ietf|org|com|net|edu)\b\S*)")

# MIME型、プロトコル名、構文要素など、区切り記号を含む複合識別子。
# ハイフンだけを含む語は通常の英単語との区別が難しいため対象外にし、
# スタイルガイドで空白除去が明記されている / と +、および構文上重要な _ と =
# のいずれかを含むものだけを決定的に検査する。
COMPOUND_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"([A-Za-z0-9](?:[A-Za-z0-9.*]{0,62}[A-Za-z0-9])?"
    r"(?:[/+_=-][A-Za-z0-9](?:[A-Za-z0-9.*]{0,62}[A-Za-z0-9])?)+)"
    r"(?![A-Za-z0-9])"
)
COMPOUND_JA_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"([A-Za-z0-9](?:[A-Za-z0-9.*]{0,62}[A-Za-z0-9])?"
    r"(?:\s*[/+_=-]\s*[A-Za-z0-9](?:[A-Za-z0-9.*]{0,62}[A-Za-z0-9])?)+)"
    r"(?![A-Za-z0-9])"
)
SAFE_COMPOUND_SEPARATORS = frozenset("/+_=")

MIME_TOP_LEVEL_VARIANTS = {
    "application": ("application", "アプリケーション"),
    "audio": ("audio", "オーディオ"),
    "font": ("font", "フォント"),
    "image": ("image", "画像", "イメージ"),
    "message": ("message", "メッセージ"),
    "model": ("model", "モデル"),
    "multipart": ("multipart", "マルチパート"),
    "text": ("text", "テキスト"),
    "video": ("video", "ビデオ"),
}
MIME_CONTEXT_RE = re.compile(
    r"\b(?:MIME|media\s+types?|content[- ]types?|body\s+parts?|"
    r"payload\s+formats?|registrations?)\b",
    re.IGNORECASE,
)

# 識別子として扱わない一般英単語 (CamelCaseだが技術識別子ではないもの)
CAMEL_STOPWORDS = {
    "IPv4", "IPv6", "IPsec", "IDs", "OKs", "NACKs", "ACKs", "URIs", "URLs",
    "RFCs", "APIs", "MTUs", "TLVs", "PDUs", "OIDs", "CAs", "RAs",
}

# 本文がですます調でないと判定するパターン (文末)
PLAIN_FORM_RE = re.compile(r"(である|であった|だった|していた|(?<!ませ)んだ)。\s*$")

# 箇条書きの先頭記号。AGENTS.mdの規約上、箇条書きはですます調の対象外。
# trans_rfc.py が翻訳時に使うパターンと同じものを用いる。
BULLET_RE = re.compile(
    r"^([\-o\*\+\$.] |(?:[A-Z]\.)?(?:\d{1,2}\.)+(?:\d{1,2})? |\(?[0-9a-z]\) |"
    r"\[[0-9a-z]{1,2}\] |[a-z]\. )")

# 見出しがですます調になっているパターン
TITLE_MASU_RE = re.compile(r"(ます|です|ました|ません)。?\s*$")

JP_CHAR_RE = re.compile(r"[ぁ-んァ-ヶ一-龠]")


class Finding:
    __slots__ = ("code", "path", "rfc", "index", "detail", "en", "ja")

    def __init__(self, code, path, rfc, index, detail, en="", ja=""):
        self.code = code
        self.path = path
        self.rfc = rfc
        self.index = index
        self.detail = detail
        self.en = en
        self.ja = ja

    def to_dict(self):
        return {
            "code": self.code,
            "rfc": self.rfc,
            "path": self.path,
            "index": self.index,
            "detail": self.detail,
            "en": self.en[:200],
            "ja": self.ja[:200],
        }


# ------------------------------------------------------------------------------
# 個別チェック
# ------------------------------------------------------------------------------

def ambiguous_lowers(en_clean):
    """原文内で同じ綴りが複数の表記で現れるトークンの集合(小文字化キー)。
    どちらの表記に合わせるべきか決まらないため、検出・修正の対象外にする。
    例) CMSG_DATA と cmsg_data が併存する段落"""
    by_lower = {}
    for t in ALL_TOKEN_RE.findall(en_clean):
        by_lower.setdefault(t.lower(), set()).add(t)
    return {k for k, v in by_lower.items() if len(v) > 1}


def mono_translated_parts(en, ja):
    """mono 段落 (コメント・表のセルだけを訳した図表) から、訳した部分の原文と訳文を取り出す。

    行ごとに空白区切りの語で差分を取り、訳文で置き換わった部分だけを返す。
    コードや表の値など、原文のまま残っている部分は検査の対象にしない。
    """
    import difflib
    en_parts, ja_parts = [], []
    for e, j in zip(en.split("\n"), ja.split("\n")):
        if e == j:
            continue
        et, jt = e.split(), j.split()
        sm = difflib.SequenceMatcher(a=et, b=jt, autojunk=False)
        for op, a1, a2, b1, b2 in sm.get_opcodes():
            if op == "equal":
                continue
            if a2 > a1:
                en_parts.append(" ".join(et[a1:a2]))
            if b2 > b1:
                ja_parts.append(" ".join(jt[b1:b2]))
    return " ".join(en_parts), " ".join(ja_parts)


def check_identifier_case(en, ja):
    """E001: 原文のCamelCase識別子が、訳文で異なる大小文字表記になっていないか。

    誤検知を避けるため次を守る:
      - URL/メールアドレス内の文字列は照合対象から除く
      - 訳文側も語境界で一致した場合のみ「表記が壊れている」と判定する
        (例: 'Trust' が 'trustee' の一部にマッチするのを防ぐ)
      - 原文内で表記が揺れている識別子は対象外にする
        (例: CMSG_DATA と cmsg_data の併存)
    """
    en_clean = URL_RE.sub(" ", en)
    ja_clean = URL_RE.sub(" ", ja)
    ambiguous = ambiguous_lowers(en_clean)
    variants = {}
    for t in ALL_TOKEN_RE.findall(en_clean):
        variants.setdefault(t.lower(), set()).add(t)
    problems = []
    unresolvable = []
    for tok in dict.fromkeys(CAMEL_RE.findall(en_clean)):
        if tok in CAMEL_STOPWORDS or len(tok) < 4:
            continue
        if tok.lower() in ambiguous:
            # 原文内で表記が揺れているため、どの表記に直すべきか機械判定できない。
            # ただし訳文がどの表記とも一致しない場合は壊れているので別枠で報告する。
            m = re.search(
                r"(?<![A-Za-z0-9_])" + re.escape(tok) + r"(?![A-Za-z0-9_])",
                ja_clean, re.IGNORECASE)
            if m and m.group(0) not in variants[tok.lower()]:
                unresolvable.append((tok, m.group(0), sorted(variants[tok.lower()])))
            continue
        # 正しい表記で存在すればOK (語境界で確認)
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(tok) + r"(?![A-Za-z0-9_])", ja_clean):
            continue
        # 大小文字を無視すると語境界で一致する = 表記が壊れている
        m = re.search(
            r"(?<![A-Za-z0-9_])" + re.escape(tok) + r"(?![A-Za-z0-9_])", ja_clean, re.IGNORECASE
        )
        if m:
            problems.append((tok, m.group(0)))
    return problems, unresolvable


def compound_identifier_variants(en):
    """原文の複合識別子を小文字化したキーごとに返す。URL内は対象外。"""
    variants = defaultdict(set)
    for token in COMPOUND_TOKEN_RE.findall(URL_RE.sub(" ", en)):
        if len(token) > 128 or not (set(token) & SAFE_COMPOUND_SEPARATORS):
            continue
        variants[token.lower()].add(token)
    return variants


def check_compound_identifier_format(en, ja):
    """E009: / + _ = を含む複合識別子の空白・大小文字の破壊を検出する。

    空白を除去して大小文字を無視したときに原文と一致し、かつ原文側の表記が
    一意に決まるものだけを返す。原文内に表記揺れがあるものは誤修正防止のため
    対象外とする。
    """
    variants = compound_identifier_variants(en)
    problems = []
    for actual in COMPOUND_JA_RE.findall(URL_RE.sub(" ", ja)):
        compact = re.sub(r"\s+", "", actual)
        originals = variants.get(compact.lower())
        if not originals or actual in originals or len(originals) != 1:
            continue
        problems.append((next(iter(originals)), actual))
    return problems


def _flex_identifier_pattern(text):
    """識別子内の区切り記号の周囲だけ空白を許すパターンを返す。"""
    return "".join(
        r"\s*" + re.escape(char) + r"\s*"
        if char in "+_=-" else re.escape(char)
        for char in text
    )


def missing_mime_context_identifiers(en, ja):
    """MIME関連文脈で訳文に原文表記が存在しない識別子を返す。"""
    if not MIME_CONTEXT_RE.search(en):
        return []
    ja_tokens = {
        re.sub(r"\s+", "", token).lower()
        for token in COMPOUND_TOKEN_RE.findall(URL_RE.sub(" ", ja))
    }
    missing = []
    seen = set()
    for token in COMPOUND_TOKEN_RE.findall(URL_RE.sub(" ", en)):
        key = re.sub(r"\s+", "", token).lower()
        exact = re.search(
            r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])",
            ja,
        )
        if key in seen or key in ja_tokens or exact or "/" not in token:
            continue
        if token.split("/", 1)[0].lower() not in MIME_TOP_LEVEL_VARIANTS:
            continue
        seen.add(key)
        missing.append(token)
    return missing


def recoverable_mime_context_identifiers(en, ja):
    """日本語化されたトップレベル名を含み、一意に直接復元できる識別子を返す。"""
    recovered = []
    for token in missing_mime_context_identifiers(en, ja):
        top_level, subtype = token.split("/", 1)
        variants = MIME_TOP_LEVEL_VARIANTS[top_level.lower()]
        pattern = re.compile(
            r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, variants)) + r")"
            r"\s*/\s*" + _flex_identifier_pattern(subtype) + r"(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
        matches = list(pattern.finditer(ja))
        if len(matches) == 1:
            recovered.append((token, matches[0].group(0), pattern))
    return recovered


# ------------------------------------------------------------------------------
# 参考文献エントリの著者名抽出・検査 (E011)
# ------------------------------------------------------------------------------
# 参考文献セクションの開始見出し
REF_START_RE = re.compile(
    r"^(?:[0-9A-Za-z.]+\s+)?(?:"
    r"references?|normative\s+references?|informative\s+references?|"
    r"non-normative\s+references?|external\s+references?|bibliography|citations?"
    r")\s*[:.]?\s*$|"
    r"^(?:参考文献|引用文献|参考引用)\s*$",
    re.I,
)

# 参考文献セクションの終了見出し（次のセクション）
REF_END_RE = re.compile(
    r"^(?:[0-9A-Za-z.]+\s+)?(?:"
    r"security\s+considerations?|iana\s+considerations?|author\x27?s?\s+address(?:es)?|"
    r"acknowledg(?:e?ments?)?|contributors?|editor\x27?s?\s+address(?:es)?|"
    r"full\s+copyright\s+statement|intellectual\s+property|"
    r"appendix\s+[a-z0-9.]*|index|"
    r"著者の連絡先|セキュリティに関する考慮事項|ianaの考慮事項|謝辞"
    r")\b",
    re.I,
)


def update_reference_section_state(in_ref, text, is_section_title):
    """段落を走査しながら参考文献セクションの内外を追跡する"""
    t = text.strip()
    if is_section_title:
        return bool(REF_START_RE.match(t))
    if len(t) < 80:
        if REF_START_RE.match(t):
            return True
        elif in_ref and REF_END_RE.match(t):
            return False
    return in_ref


# 原文: [TAG] Authors, "Title" ... または [TAG] Authors. "Title" ...
REF_EN_PATTERN = re.compile(
    r"^(\[[A-Za-z0-9\-_.+/ ]+\])[,\s]*"
    r"((?:(?!\s*[\"“]).)+?)"
    r"(?:[,.]\s*)([\"“].*)$",
    re.DOTALL,
)

# 訳文: [TAG] 著者名 「タイトル」... / "タイトル"...
REF_JA_PATTERN = re.compile(
    r"^(\[[^\]]+\])[,\s]*"
    r"(.*?)"
    r"(?:[、,.]\s*|\s*)([「\"“].*)$",
    re.DOTALL,
)


def is_valid_reference_entry(en_authors, en_rest, ja_authors, ja_rest=""):
    """参考文献エントリの妥当性を厳格に検査し、本文中の言及段落などの誤判定を防ぐ"""
    en_authors = en_authors.strip()
    ja_authors = ja_authors.strip()

    # 1. 著者名の長さ制限 (文献エントリの著者名は通常180文字以内、共著者が多くても250文字以内)
    if len(en_authors) > 250 or len(ja_authors) > 250:
        return False

    # 2. ja_authors に日本語の助詞・文脈語が含まれている場合は本文
    # (本物の参考文献の著者名に「は」「を」「が」「に」「では」「として」等が含まれることは絶対にない)
    if re.search(r"(?:は|を|が|に|へ|で|から|より|では|には|について|において|として|により|によって|とともに)(?:[、\s]|$)", ja_authors):
        return False

    # 3. 著者名に Section, セクション, RFC 等が含まれている場合は本文言及
    if re.search(r"\b(?:Section|Appendix|RFC|Page)\b|\[", en_authors, re.I):
        return False
    if re.search(r"(?:セクション|章|節|項|ページ|RFC|\[)", ja_authors):
        return False

    # 4. 著者名の中に文末ピリオド (イニシャルや略語以外) がある場合は通常の英文
    # イニシャルは JP. や JL. のように複数文字のこともある
    clean = re.sub(r"\b(?:[A-Z]{1,3}|[A-Z][a-z]|Eds|al|kc|Inc|Corp|Ltd|approx)\.", "", en_authors)
    if "." in clean:
        return False

    # 5. 本文段落特有の動詞・前置詞句・助動詞を含む場合は除外
    if re.search(r"\b(?:defines?|defined|describes?|described|specif(?:y|ies|ied)|provides?|provided|"
                 r"uses?|used|discuss(?:es|ed)?|presents?|presented|shows?|showed|contains?|contained|"
                 r"allows?|allowed|requires?|required|states?|stated|notes?|noted|suggests?|suggested|"
                 r"makes?|made|replaces?|replaced|considers?|considered|includes?|included|"
                 r"updates?|updated|indicates?|indicated|clarif(?:y|ies|ied)|extends?|extended|"
                 r"is|are|was|were|have|has|had|will|would|can|could|should|must|"
                 r"from the|to the|in the|of the|for the|that|which|into)\b", en_authors, re.I):
        return False

    # 6. ja_rest の引用符の直後に助詞が続く場合は本文（例: 「タイトル」と定義、など）
    if ja_rest:
        clean_rest = ja_rest.strip()
        if re.search(r'^[「\"“].*?[」\"”][）\)]*\s*(?:と|を|に|は|が|で|から|として|について|という|とする)', clean_rest):
            return False

    # 7. タイトル以降に書誌情報キーワードが含まれること
    if not re.search(r"(?:RFC\s*\d+|BCP\s*\d+|STD\s*\d+|DOI|https?://|19\d\d|20\d\d|"
                     r"Work in Progress|Internet-Draft|Vol\.|pp\.|ISBN|ISSN|IEEE|ANSI|NIST|ISO)", en_rest, re.I):
        return False

    return True


def check_reference_author_format(en, ja, in_reference_section=True):
    """E011: 参考文献エントリの著者名における表記破壊・誤訳を検出する。
    復元可能な場合は (en_authors, ja_authors, fixed_ja) を返す。"""
    if not in_reference_section:
        return None

    en_s = en.strip()
    ja_s = ja.strip()
    if not en_s.startswith("[") or not ja_s.startswith("["):
        return None

    em = REF_EN_PATTERN.match(en_s)
    if not em:
        return None
    jm = REF_JA_PATTERN.match(ja_s)
    if not jm:
        return None

    en_tag = re.sub(r"\s+", " ", em.group(1)).strip()
    en_authors = re.sub(r"\s+", " ", em.group(2)).strip().lstrip(",").rstrip(",")
    en_rest = em.group(3).strip()
    ja_tag = re.sub(r"\s+", " ", jm.group(1)).strip()
    ja_authors = re.sub(r"\s+", " ", jm.group(2)).strip().lstrip(",").rstrip("、,")
    ja_rest = jm.group(3).strip()

    if not is_valid_reference_entry(en_authors, en_rest, ja_authors, ja_rest):
        return None

    # 表題より前に日付がある項目では、日付だけは日本語にする規約なので比較から除く (W023)
    if (ja_tag == en_tag and REF_ENGLISH_DATE_RE.search(en_authors) and
            REF_ENGLISH_DATE_RE.sub("", en_authors) == REF_JAPANESE_DATE_RE.sub("", ja_authors)):
        return None

    if ("、" in ja_authors or "。" in ja_authors or
            ja_authors != en_authors or ja_tag != en_tag):
        if ja_rest.startswith("「"):
            fixed_ja = f"{en_tag} {en_authors}、{ja_rest}"
        else:
            fixed_ja = f"{en_tag} {en_authors}, {ja_rest}"
        fixed_ja = fix_url_format(en, fixed_ja)
        return en_authors, ja_authors, fixed_ja
    return None


# ------------------------------------------------------------------------------
# URL表記の抽出・検査・修正 (E012)
# ------------------------------------------------------------------------------
URL_ISSUE_RE = re.compile(
    r"(?:https?|ftps?|tftp|ahttp)[\s　]*：[\s　]*//|"
    r"(?:https?|ftps?|tftp|ahttp):\s+//|"
    r"(?:https?|ftps?|tftp|ahttp)\s+://|"
    r"(?:https?|ftps?|tftp|ahttp)://\s+|"
    r"<[\s　]+(?:https?|ftps?|tftp|ahttp)://|"
    r"(?:https?|ftps?|tftp|ahttp)://[^>\s]+[\s　]+>",
    re.I,
)


def check_url_format(en, ja):
    """E012: URL内の全角コロンや不正な空白を検出する。"""
    m = URL_ISSUE_RE.search(ja)
    if m:
        return m.group(0)
    return None


DIFF_INDICATOR_BAD_MAPPINGS = [
    (re.compile(r"^(?:_|\*|o\s+)?OLD:\s*(?:_)?$"), re.compile(r"^(?:_|\*|o\s+)?(?:年|古い)[：:](?:_)?$")),
    (re.compile(r"^(?:_|\*|o\s+)?NEW:\s*(?:_)?$"), re.compile(r"^(?:_|\*|o\s+)?(?:新着|新しい)[：:](?:_)?$")),
    (re.compile(r"^PROPOSED/NEW:\s*$"), re.compile(r"^提案/新規[：:]$")),
]


def check_diff_indicator(en, ja):
    """E013: 差分指示子 (OLD:/NEW:) の文脈誤訳を検出する。"""
    en_clean = en.strip()
    ja_clean = ja.strip()
    for en_pat, ja_pat in DIFF_INDICATOR_BAD_MAPPINGS:
        if en_pat.match(en_clean) and ja_pat.match(ja_clean):
            return f"差分指示子 '{en_clean}' が誤訳 '{ja_clean}' になっている ('旧：' または '新：' にすべき)"
    return None



def fix_url_format(en, ja):
    """E012: 全角コロンや空白を含むURL表記を半角・正しい形式に修正する。"""
    new_ja = ja

    # 1. 原文に <https?://...> が含まれており、訳文側の対応する <...> が壊れている場合、
    # 原文のURLで直接復元する (最も安全かつ完全。行折り返しの空白は除去して正規化)
    en_bracket_urls = [re.sub(r"\s+", "", u) for u in re.findall(r"<[a-zA-Z]+://[^>]+>", en)]
    ja_bracket_matches = list(re.finditer(r"<[\s　]*[a-zA-Z]+[\s　]*[：:][^>]+>", new_ja))

    if len(en_bracket_urls) == len(ja_bracket_matches) and len(en_bracket_urls) > 0:
        for en_u, jm in reversed(list(zip(en_bracket_urls, ja_bracket_matches))):
            new_ja = new_ja[:jm.start()] + en_u + new_ja[jm.end():]

    # 2. 残りの全角コロン・空白の正規化
    new_ja = re.sub(r"(?<![a-zA-Z0-9])(https?|ftps?|tftp|ahttp)[\s　]*[：:][\s　]*//", r"\1://", new_ja, flags=re.I)
    new_ja = re.sub(r"(?<![a-zA-Z0-9])(https?|ftps?|tftp|ahttp)\s+://", r"\1://", new_ja, flags=re.I)
    new_ja = re.sub(r"(?<![a-zA-Z0-9])(https?|ftps?|tftp|ahttp):\s+//", r"\1://", new_ja, flags=re.I)
    new_ja = re.sub(r"((?:https?|ftps?|tftp|ahttp)://)[\s　]+", r"\1", new_ja, flags=re.I)
    new_ja = re.sub(r"<[\s　]+((?:https?|ftps?|tftp|ahttp)://)", r"<\1", new_ja)
    new_ja = re.sub(r"((?:https?|ftps?|tftp|ahttp)://[^>\s]+)[\s　]+>", r"\1>", new_ja)

    return new_ja


# キーワードをハイフンで連結した大文字の識別子 (RFC 4120 の MAY-POSTDATE /
# MUTUAL-REQUIRED フラグ、RFC 8120 の AUTH-REQUIRED 状態など)。名前の一部であって
# 規範的指示ではない。RFC 9293 の要件番号ラベル (MUST-15) もこの形に含まれる。
# 「MUST-level」のように小文字が続くものは対象外 (規範強度への言及として数える)。
HYPHENATED_KEYWORD_IDENT_RE = re.compile(
    r"(?<![\w-])(?:[A-Z0-9]+-)*(?:MUST|SHALL|SHOULD|MAY|REQUIRED|RECOMMENDED|OPTIONAL)"
    r"(?:-[A-Z0-9]+)*(?![\w-])")
EXTENDED_KEYWORD_RE = re.compile(r"\b(?:MUST|SHALL|SHOULD|MAY)[+-](?!\w)")


def _mask_hyphenated_identifiers(en):
    masked = HYPHENATED_KEYWORD_IDENT_RE.sub(lambda m: " " if "-" in m.group(0) else m.group(0), en)
    # RFC 4307系の拡張キーワード (SHOULD+, SHOULD-, MUST-) は通常の
    # RFC 2119キーワードとして数えない。語尾の +/- は識別子の一部。
    return EXTENDED_KEYWORD_RE.sub(" ", masked)


def detect_rfc2119(en):
    """原文に含まれるRFC2119キーワードを検出し、(キーワード, 強度)のリストを返す。
    長いキーワードを優先し、重複カウントを避ける。"""
    return list(_detect_rfc2119_cached(en))


# 罫線の表のセルの中で改行され、"MUST |" と "| NOT" に分かれたキーワード
TABLE_SPLIT_NOT_RE = re.compile(r"\b(MUST|SHALL|SHOULD) *\|[ |]*\n[ |]*NOT\b")


# 同じ段落の原文を複数のチェックが繰り返し解析するため、結果をキャッシュする
@functools.lru_cache(maxsize=65536)
def _detect_rfc2119_cached(en):
    found = []
    masked = _mask_hyphenated_identifiers(TABLE_SPLIT_NOT_RE.sub(r"\1 NOT", en))
    for kw, pattern, strength in RFC2119_COMPILED:
        if kw.split()[0] not in masked:
            continue  # キーワードの先頭語が含まれなければ正規表現を走らせない
        for _ in pattern.finditer(masked):
            found.append((kw, strength))
        masked = pattern.sub("_" * 4, masked)
    return tuple(found)


def is_single_sentence(en):
    """原文が単文か。略語のピリオド (e.g. / i.e. / Sec. / RFC 2119.) を除いて
    文末ピリオドが1つだけなら単文とみなす。
    " -- " やセミコロンで繋がれた独立節も、キーワードと無関係な節の規範語彙
    を拾って誤検知するため単文として扱わない。"""
    if " -- " in en or ";" in en:
        return False
    s = re.sub(r"\b(?:e\.g|i\.e|etc|vs|cf|Sec|Fig|No|Dr|Mr|Ms|St|approx)\.", " ", en)
    s = re.sub(r"\b[A-Z]\.", " ", s)          # 頭文字 (J. Smith)
    s = re.sub(r"\d+\.\d+", " ", s)           # バージョン・節番号
    return len(re.findall(r"[.!?](?:\s|$)", s.strip())) <= 1


def check_rfc2119(en, ja):
    """E002/W003: 規範強度が正しく訳文に反映されているか。
    誤検知を避けるため、原文にRFC2119キーワードがちょうど1個だけの段落に限定する。"""
    if NON_NORMATIVE_NEGATION.search(en):
        return None
    if REFERENTIAL_KEYWORD_RE.search(en):
        return None
    if KEYWORD_DEFINITION_RE.search(en):
        return None
    # MUST-/SHOULD+/- はRFC 4307系の拡張レベル。段落内に併存する
    # RFC 2119キーワードと注釈の対応を単一キーワード判定で比較しない。
    if EXTENDED_KEYWORD_RE.search(en):
        return None
    found = detect_rfc2119(en)
    if len(found) != 1:
        return None
    kw, expected = found[0]

    # 明示注釈があれば、それが正しいか見るだけでよい
    ann = ANNOTATION_RE.search(annotations_for_comparison(en, ja))
    if ann:
        ann_kw = re.sub(r"\s+", " ", ann.group(1)).upper()
        if canonical_rfc2119_annotation(ann_kw) == canonical_rfc2119_annotation(kw):
            return None
        return ("E002", f"注釈不一致: 原文 {kw} に対し訳文の注釈は ({ann_kw})")

    confirm_patterns = STRENGTH_PATTERNS[expected] + CONFIRM_ONLY_PATTERNS.get(expected, [])
    has_expected = any(re.search(p, ja) for p in confirm_patterns)
    if has_expected:
        return None

    # 「強度不一致(E002)」と断定できるのは、原文が単文で、訳文中の規範表現が
    # そのキーワードに対応すると一意に決まる場合に限る。複数文の段落や、
    # "recommended"/"discouraged" のようなRFC2119キーワード以外の規範的な語を
    # 含む段落では、別の語の訳を誤って拾うため、断定せず W003 に落とす。
    if is_single_sentence(en) and not OTHER_NORMATIVE_WORDS.search(en):
        for strength, patterns in STRENGTH_PATTERNS.items():
            if strength == expected:
                continue
            # 「必須」と「任意」は表現が重なりやすいので誤検知を避ける
            if expected == "必須" and strength == "任意":
                continue
            # 肯定形キーワード + 原文の否定表現 -> 訳文が禁止/非推奨になるのは正しい。
            # 例) "MUST be absent" -> 「存在してはいけません」
            #     "MUST signal X but not execute Y" -> 「実行してはなりません」
            # 「MAY NOT」はRFC2119上未定義の組み合わせで、"MAY"として検出されるが
            # 実質「〜しないことが許容される」という弱い禁止/非推奨に近い意味で
            # 使われることが多いため、任意(MAY)もこの許容対象に含める。
            if (expected in ("必須", "推奨", "任意") and strength in ("禁止", "非推奨")
                    and EN_NEGATION.search(en)):
                continue
            if any(re.search(p, ja) for p in patterns):
                return ("E002", f"強度不一致: 原文 {kw}({expected}) に対し訳文は{strength}相当")

    return ("W003", f"強度未表現: 原文 {kw}({expected}) の規範強度が訳文から読み取れない")


REQUIREMENT_LABEL_RE = re.compile(r"\b(?:MUST|SHOULD|SHLD|MAY|REC)-\d+\b")

# 「the SHOULD NOTs」のような複数形の名詞用法。キーワードそのものへの言及であり指示ではない。
PLURAL_KEYWORD_RE = re.compile(r"\b(?:MUST|SHALL|SHOULD)\s+NOTs\b")

# 「NOT REQUIRED」はRFC 2119のキーワードではない (「要求されない」という非規範的な記述)。
# REQUIRED として数えると、訳文に (REQUIRED) を付けるよう誤って促すことになる。
NOT_REQUIRED_RE = re.compile(r"\bNOT\s+REQUIRED\b")
# PRECISの派生プロパティ名。ここでの REQUIRED は要件キーワードではなく
# 固有の分類ラベルなので、注釈数に含めない。
CONTEXTUAL_RULE_LABEL_RE = re.compile(r"\bCONTEXTUAL RULE REQUIRED\b")

# 段落自身の指示ではなく、キーワードの定義・解釈を述べる段落。
# - 引用符なしでキーワードを列挙する定型文 (... are to be interpreted as described in [KEYWORDS])
# - RFC 4307 / 4835 / 5751 などの拡張キーワード (SHOULD+ / SHOULD- / MUST-) の定義
#   (「SHOULD- support RSA with SHA-1」のような規範的な使用は対象外)
KEYWORD_DEFINITION_RE = re.compile(
    r"\b(?:are|is) to be interpreted as (?:described|defined) (?:in|by)\b|"
    r"^\s*(?:MUST|SHOULD|MAY)[+-]\s+This term means\b|"
    r"\bdefinitions? (?:for|of)\s+(?:MUST|SHOULD|MAY)[+-]|"
    # RFC 2119 本文の定義をそのまま引き写した段落 (1. MUST - This word, or the terms ...)
    r"^\s*(?:[o*+-]\s+|\d+\.\s*)?(?:MUST NOT|SHALL NOT|SHOULD NOT|MUST|SHALL|SHOULD|MAY)\s*[-:]?\s*"
    r"This (?:word|phrase)\b")


def count_rfc2119_keywords(en):
    """原文の規範的なキーワードを原文の表記で数える (キーワード -> 個数)。
    呼び出し側が結果を変更しても影響しないよう、キャッシュの複製を返す。"""
    return Counter(_count_rfc2119_keywords_cached(en))


@functools.lru_cache(maxsize=65536)
def _count_rfc2119_keywords_cached(en):
    """原文の規範的なキーワードを原文の表記で数える (キーワード -> 個数)。
    引用符付きの言及 ("MUST") や冠詞付きの名詞的用法 (a MUST) は段落自身の指示では
    ないため除外する。"MUST also not" 等は MUST NOT として数える (訳文の注釈と揃える)。"""
    masked = QUOTED_KEYWORD_RE.sub(" ", en)
    masked = REFERENTIAL_KEYWORD_RE.sub(" ", masked)
    # RFC 9293 などの要件番号ラベル (MUST-15)、(SHLD-3) はキーワードではない
    masked = REQUIREMENT_LABEL_RE.sub(" ", masked)
    masked = PLURAL_KEYWORD_RE.sub(" ", masked)
    masked = NOT_REQUIRED_RE.sub(" ", masked)
    masked = CONTEXTUAL_RULE_LABEL_RE.sub(" ", masked)
    # SHOULD+/SHOULD-/MUST- はRFC 2119キーワードそのものではなく、
    # RFC 4307系で定義された拡張ラベル。通常キーワードと混同しない。
    masked = _mask_hyphenated_identifiers(masked)
    return Counter(kw for kw, _ in detect_rfc2119(masked))


def canonical_rfc2119_annotation(keyword):
    """RFC2119/RFC8174の同義キーワードを翻訳規約の注釈表記へ正規化する。

    REQUIRED/SHALL は MUST、RECOMMENDED は SHOULD、OPTIONAL は MAY と同じ
    規範強度として比較するための内部表現。訳文には原文のキーワードを残す。
    """
    keyword = re.sub(r"\s+", " ", keyword.upper().strip())
    return {
        "SHALL NOT": "MUST NOT",
        "NOT RECOMMENDED": "SHOULD NOT",
        "SHALL": "MUST",
        "REQUIRED": "MUST",
        "RECOMMENDED": "SHOULD",
        "OPTIONAL": "MAY",
    }.get(keyword, keyword)


def count_rfc2119_annotations(ja):
    """訳文の注釈 (MUST) / （MUST） を数える (キーワード -> 個数)"""
    return Counter(canonical_rfc2119_annotation(m.group(1)) for m in ANNOTATION_RE.finditer(ja))


def annotations_for_comparison(en, ja):
    """原文どおりに併記した混在表記を、照合時だけ既存の強度区分に揃える。"""
    variant = r"MAY\s+(?:NOT|not)|(?:MUST|SHALL|SHOULD)\s+not"
    variants = Counter(" ".join(m.split()) for m in re.findall(rf"\b(?:{variant})\b", en))

    def normalize(match):
        literal = " ".join(match[1].split())
        if variants[literal] == 0:
            return match[0]
        variants[literal] -= 1
        return "(MAY)" if literal.startswith("MAY ") else f"({literal.upper()})"

    if not variants:
        return ja
    return re.sub(rf"[（(]\s*({variant})\s*[）)]", normalize, ja)


def _format_keyword_counts(counts):
    return ", ".join(f"{kw}\u00d7{n}" if n > 1 else kw
                     for kw, n in sorted(counts.items(), key=lambda x: -x[1])) or "なし"


KEYWORD_CELL_RE = re.compile(
    r"(?<=\|) *(MUST(?: NOT)?|SHALL(?: NOT)?|SHOULD(?: NOT)?|REQUIRED|(?:NOT )?RECOMMENDED|MAY|OPTIONAL) *(?=\|)")


def drop_untranslated_keyword_cells(en, ja):
    """罫線の表で、キーワードだけのセル (AVPフラグ規則の見出しなど) が訳文の同じ行に
    そのまま残っている場合、文としての指示ではないため注釈の照合から外す。"""
    en_lines, ja_lines = en.split("\n"), ja.split("\n")
    if len(en_lines) != len(ja_lines):
        return en
    return "\n".join(
        KEYWORD_CELL_RE.sub(" ", e)
        if KEYWORD_CELL_RE.findall(e) == KEYWORD_CELL_RE.findall(j) else e
        for e, j in zip(en_lines, ja_lines))


def check_rfc2119_annotation_count(en, ja):
    """E014/E015/W011: 訳文の (MUST) 等の注釈が、原文のキーワードと種類・個数で一致するか。
    スタイルガイドは全キーワードへの注釈の併記を求めているため、個数の不一致は
    言い回しの判断を介さずに決定的に判定できる。検出は (コード, 詳細) のリストで返す。
    - 訳文に注釈が1つもない -> W011 (件数が膨大な既存の欠陥。E002/W003の強度判定とは別軸)
    - 原文のキーワードより注釈が少ない -> E014 (付け漏れ。読者が規範を見落とす)
    - 原文にないキーワードの注釈がある -> E015 (原文が小文字の should 等なのに (SHOULD) を
      付けたもの。原文にない規範性を足しており、意味の誤りなので E014 より重い)
    1つの段落で E014 と E015 が両方出ることがある (例: MUST の注釈を SHOULD と取り違えた)。
    キーワードと注釈がともに1個で種類だけが異なる場合は E002 (注釈不一致) の対象なので
    二重に報告しない。"""
    if re.search(r"2119|8174|BCP ?14\b", en):
        return []  # BCP 14 の定型文・参照の説明はキーワードを列挙するだけで指示ではない
    if KEYWORD_DEFINITION_RE.search(en):
        return []
    en = drop_untranslated_keyword_cells(en, ja)
    # 原文のキーワードは原文の表記で数え、注釈との比較だけ同義語を正規形に揃える
    expected = Counter()
    for kw, n in count_rfc2119_keywords(en).items():
        expected[canonical_rfc2119_annotation(kw)] += n
    if not expected:
        return []
    actual = count_rfc2119_annotations(annotations_for_comparison(en, ja))
    if not actual:
        return [("W011", f"注釈なし: 原文 {_format_keyword_counts(expected)} に対し訳文に注釈がない")]
    if actual == expected:
        return []
    if sum(expected.values()) == 1 and sum(actual.values()) == 1:
        return []  # E002 の「注釈不一致」で報告される
    summary = f"原文 {_format_keyword_counts(expected)} / 訳文 {_format_keyword_counts(actual)}"
    findings = []
    if expected - actual:
        findings.append(("E014", f"注釈の不足 {_format_keyword_counts(expected - actual)}: {summary}"))
    if actual - expected:
        findings.append(("E015", f"注釈の過剰 {_format_keyword_counts(actual - expected)}: {summary}"))
    return findings


def check_rfc2119_annotation_spelling(en, ja):
    """W017: 強度・個数は同じでも、注釈に原文と異なる同義語を使っている。"""
    if re.search(r"2119|8174|BCP ?14\b", en) or KEYWORD_DEFINITION_RE.search(en):
        return None
    expected = count_rfc2119_keywords(en)
    actual = Counter(m.group(1) for m in ANNOTATION_RE.finditer(annotations_for_comparison(en, ja)))
    if not expected or expected == actual:
        return None
    normalize = lambda counts: Counter(
        canonical_rfc2119_annotation(kw)
        for kw, n in counts.items() for _ in range(n))
    if normalize(expected) != normalize(actual):
        return None  # 強度や個数の違いは既存の E002/E014/E015/W011 で扱う。
    return ("W017", f"同義語への置換: 原文 {_format_keyword_counts(expected)} / "
            f"訳文 {_format_keyword_counts(actual)}。注釈は原文の表記に揃える")


# 規範強度ごとの、スタイルガイドに沿った (強度を一意に表す) 述語
PROPER_PREDICATES = {
    # 「必須です (REQUIRED)」のように「必須」+注釈で述語にしている訳も必須の強度を一意に表す
    "必須": re.compile(r"なければな|ねばなりません|(?<!ない)ものとします|必要とします|(?<!不)必須(?:です|となります|とします|\s*\()"),
    "推奨": re.compile(r"べき(?!ではあり|ではな)|お勧めします|望ましい|推奨(?:され|し)ます"),
}
NECESSITY_RE = re.compile(r"(?<!不)必要があ")


def check_recommendation_style(en, ja):
    """注釈に直接対応する推奨表現の、決定的な表記違反を検出する。"""
    if re.search(r"2119|8174|BCP ?14\b", en) or KEYWORD_DEFINITION_RE.search(en):
        return []
    keywords = count_rfc2119_keywords(en)
    if not (keywords.get("RECOMMENDED") or keywords.get("NOT RECOMMENDED")):
        return []
    findings = []
    previous_end = 0
    for annotation in ANNOTATION_RE.finditer(ja):
        phrase = ja[previous_end:annotation.start()].rsplit("。", 1)[-1].rstrip()
        previous_end = annotation.end()
        keyword = annotation.group(1)
        if keyword not in {"RECOMMENDED", "NOT RECOMMENDED"}:
            continue
        if re.search(
            r"べき(?:です|である|であり|だ|ではありません|ではない(?:こと)?|ではなく|ですが)?$|"
            r"(?:お勧め|おすすめ|推奨)(?:します|しません|できません)(?:が)?$|望ましいです$",
            phrase,
        ):
            expected = "推奨されません" if keyword == "NOT RECOMMENDED" else "推奨されます"
            findings.append(("W018", f"{keyword} は「{expected}」で表現する: 「{phrase[-45:]}」"))
    return findings


def check_necessity_translation(en, ja):
    """W012: MUST/SHALL/REQUIRED/SHOULD/RECOMMENDED を「〜する必要があります」で訳しているか。
    「必要があります」は MUST と SHOULD のどちらの訳にも使われており、読者は強度を区別できない
    (スタイルガイド1章で禁止)。キーワードが1個で、訳文にその強度を一意に表す述語がなく
    「必要があ」を含む段落に限る (複数のキーワードがあると、どの節の訳か決まらないため)。"""
    if re.search(r"2119|8174|BCP ?14\b", en) or NON_NORMATIVE_NEGATION.search(en):
        return None
    keywords = count_rfc2119_keywords(en)
    if sum(keywords.values()) != 1:
        return None
    keyword = next(iter(keywords))
    strength = dict((kw, st) for kw, _, st in RFC2119)[keyword]
    if strength not in PROPER_PREDICATES:
        return None
    if not NECESSITY_RE.search(ja) or PROPER_PREDICATES[strength].search(ja):
        return None
    return ("W012", f"原文 {keyword}({strength}) を「必要があります」で訳している")


# 原文から抜き出す「訳文にもそのまま残るはずの語」(アンカー)。
# 角括弧の参照 ([RFC2119] など)、大文字や数字を含む語 (識別子・略語・番号)、数値。
ANCHOR_RE = re.compile(r"\[[A-Za-z0-9\-\.]+\]|\b[A-Za-z]*[A-Z0-9][A-Za-z0-9_\-\.]*[A-Za-z0-9]\b|\b\d+\b")
ANCHOR_STOP = {"I", "A", "OLD", "NEW", "MUST", "SHOULD", "MAY", "NOT", "SHALL",
               "REQUIRED", "RECOMMENDED", "OPTIONAL"}
NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?$")


def _anchor_norm(s):
    # 桁区切りのカンマ (9,984) と空白の違いは、同じ値とみなす
    return re.sub(r"(?<=\d)[,，](?=\d{3})", "", s).lower().replace(" ", "")


def extract_anchors(en):
    # 文頭が大文字なだけの一般語 (The, Figure など) は識別子ではないので除く
    return {t for t in ANCHOR_RE.findall(en)
            if t not in ANCHOR_STOP and not (t[0].isupper() and t[1:].islower())}


def check_anchor_loss(en, ja):
    """W013: 訳文が原文と無関係な文に置き換わっている・途中で切れている疑い。
    機械翻訳 (特にLLMによる一括再翻訳) は、同じRFCの別の箇所の内容で訳文を捏造したり、
    段落の後半を落としたりする。そうした訳文では原文の数値や識別子が消える。
    識別子が単に訳されてしまっただけの段落 (これも誤りだが別問題) と区別するため、
    次のどちらかに当たる場合に限る。
      (a) 原文の数値が2個以上消えている、または原文の数値がすべて消えている
      (b) 訳文が原文の1/4未満の長さしかなく、アンカーの6割以上が消えている
    """
    # 全文が大文字の段落 (TABLE OF CONTENTS、ライセンスの免責文など) は、
    # 大文字の英単語がすべてアンカー扱いになり、正しい訳でも消えて見えるため除く
    if not re.search(r"[a-z]", en):
        return None
    anchors = extract_anchors(en)
    if len(anchors) < 2:
        return None
    normalized_ja = _anchor_norm(ja)
    missing = sorted(a for a in anchors if _anchor_norm(a) not in normalized_ja)
    numbers = [a for a in anchors if NUMBER_RE.match(a)]
    missing_numbers = [a for a in numbers if a in missing]
    lost_numbers = len(missing_numbers) >= 2 or (
        numbers and len(missing_numbers) == len(numbers)
        and len(anchors) >= 3 and len(missing) * 2 > len(anchors))
    truncated = (len(anchors) >= 3 and len(missing) * 10 >= len(anchors) * 6
                 and len(ja) * 4 < len(en))
    if not (lost_numbers or truncated):
        return None
    reason = "数値が消えている" if lost_numbers else "訳文が極端に短い"
    return ("W013", f"{reason}: 原文の {', '.join(missing[:6])} が訳文にない "
                    f"({len(missing)}/{len(anchors)})")


# 用語集 (AGENTS.md「9. 用語集」) と既知の誤訳語。
# (原文に含まれる語の正規表現, 訳文で使ってはならない語の正規表現, 正しい訳語)
# 原文にその語があるときだけ検査する (原文と無関係な「混雑」等は対象外)。
GLOSSARY = [
    (re.compile(r"shared[- ]secret[- ]keying[- ]material", re.I),
     re.compile(r"共有秘密鍵(?:の素材|素材|材料|マテリアル|イングマテリアル)"), "共有シークレット鍵素材"),
    (re.compile(r"shared[- ]secret[- ]keys?\b", re.I),
     re.compile(r"共有シークレットキー|共有秘密キー|共有秘密の鍵|共有シークレット鍵(?!素材)"), "共有秘密鍵"),
    (re.compile(r"shared[- ]secret(?![- ]key)", re.I),
     re.compile(r"共有秘密(?!鍵)"), "共有シークレット"),
    (re.compile(r"\bcongest", re.I), re.compile(r"混雑|渋滞|うっ血"), "輻輳"),
    (re.compile(r"\bingress", re.I), re.compile(r"侵入"), "イングレス/入口"),
    (re.compile(r"\btraffic", re.I), re.compile(r"交通"), "トラフィック"),
    (re.compile(r"\bcells?\b", re.I), re.compile(r"細胞"), "セル"),
    (re.compile(r"\bsalt", re.I), re.compile(r"(?<![食岩])塩(?!基|化|素|水)"), "ソルト/salt"),
    (re.compile(r"handshake", re.I), re.compile(r"握手"), "ハンドシェイク"),
    (re.compile(r"\bpeers?\b", re.I), re.compile(r"仲間"), "ピア"),
    (re.compile(r"\b(?:torn|tear|tearing) down", re.I), re.compile(r"取り壊|引き裂"), "切断/解放"),
]
# 訳文の語が正しい訳になる原文の文脈。
# ingress の「侵入」は、原文が本当に侵入 (intrusion 等) を述べている段落では正しい。
# traffic の「交通」は、道路・航空・車両の往来を述べている段落では正しい (航空交通管制、交通事故など)。
# cell の「細胞」は、生物学の文脈では正しい。
GLOSSARY_EXCEPTIONS = {
    "侵入": re.compile(r"intru|invasi|penetrat|break[- ]?in", re.I),
    "交通": re.compile(r"\b(?:road|roads|vehicular|aircraft|aviation|highway|pedestrians?)\b"
                       r"|\bair[- ]traffic\b|\brush hour\b|\bstuck in traffic\b|\bintelligent (?:transport|traffic)"
                       r"|\btraffic[- ](?:lights?|signals?|signs?|accidents?|incidents?|cameras?|jams?|police|safety|control|congestion|monitoring|rules?|load)\b", re.I),
    "細胞": re.compile(r"biolog", re.I),
}
# 道路の congestion は「渋滞」が正しい
GLOSSARY_EXCEPTIONS["渋滞"] = GLOSSARY_EXCEPTIONS["混雑"] = GLOSSARY_EXCEPTIONS["交通"]


def check_glossary(en, ja):
    """W014: 用語集で禁止している訳語や、既知の誤訳語 (cell=細胞 など) を使っているか。"""
    found = []
    for en_re, bad_re, correct in GLOSSARY:
        if not en_re.search(en):
            continue
        m = bad_re.search(ja)
        if not m:
            continue
        exc = GLOSSARY_EXCEPTIONS.get(m.group(0))
        if exc and exc.search(en):
            continue
        found.append(("W014", f"「{m.group(0)}」は用語集違反 (原文 '{en_re.search(en).group(0)}' → {correct})"))
    return found


# ------------------------------------------------------------------------------
# 機械翻訳由来の語順崩れ (W015) と助詞連鎖の破壊 (W016)
# ------------------------------------------------------------------------------

# W015: 英語の後置修飾句を訳し損ね、文末の述語の後ろに名詞句が残っている。
#   例) コストがメリットを上回っています標準スペース。
#       …変更を許可する権利を付与していない可能性がありますIETF標準プロセス外。
# 述語の直後から「。」まで、述語を挟まずに名詞句 (漢字・カタカナで終わる) が続く場合に検出する。
# 誤検知を避けるため、次は対象外にする。
#   - 「ますます」「すでに」「すべて」「すぐ」などの語の一部 (後続文字で判定)
#   - 「ますが」「ますか」「ますので」「ですし」など、述語に接続助詞・終助詞が続く場合
#   - 「なりすます」「だます」など、動詞の語幹に「ます/まし」を含む場合 (直前の文字で判定)
_DANGLING_FRAG = r"[ぁ-んァ-ヶ一-龠ーA-Za-z0-9・\-]"
DANGLING_PREDICATE_RE = re.compile(
    r"(?<![ましすだ])(?:ます|ました|ません|です|でした)"
    r"(?!ます|でした|でに|べて|ぐ|ので|から|が|か|し|ね|よ|と|け|ら|て|で)"
    r"(?:(?!ます|です|ません|ました)" + _DANGLING_FRAG + r")*?"
    r"[一-龠ァ-ヶー][一-龠ァ-ヶーA-Za-z0-9]*(?=。)"
)

METHOD_IN_REFERENCE_RE = re.compile(
    r"\b(?:in the (?:manner|way)|using the method)\s+"
    r"(?:described|specified|defined)\s+in\b", re.I
)
DETACHED_REFERENCE_METHOD_RE = re.compile(
    r"(?<=。)\s*(?:\[[\w.:-]+\]|(?:第\s*)?\d+(?:\.\d+)*\s*[節項])"
    r"\s*[でに]\s*(?:記載|説明|規定|定義)され(?:ている|た)\s*(?:方法|方式|手順)。"
)

# W016: 名詞が抜け落ちて格助詞が連続している。
#   例) メッセージをに転送します / 属性値がに設定されている / Counter64のの使用
# 直前がひらがなの場合 (「ものの」「にに」を含む活用形など) は対象外にする。
PARTICLE_CHAIN_PATTERNS = [
    re.compile(r"(?<![ぁ-ん])(?:を|が)(?:に|を|が|へ|で)(?=[一-龠ァ-ヶ])"),
    re.compile(r"(?<![ぁ-ん])にに(?=[一-龠ァ-ヶぁ-ん])"),
    # 「のれん」「ののしる」などの語は除外する
    re.compile(r"(?<=[A-Za-z0-9ァ-ヶー一-龠])のの(?!しる|しり|れん|み|ち|め)"),
    re.compile(r"(?<![もの])のへの"),
]


def _snippet(ja, start, end, before=15, after=3):
    return ja[max(0, start - before):end + after]


def check_dangling_predicate(ja):
    """W015: 文末の述語の後ろに名詞句がぶら下がっている箇所を返す。"""
    return [("W015", f"述語の後ろに名詞句がある: 「{_snippet(ja, m.start(), m.end(), after=1)}」")
            for m in DANGLING_PREDICATE_RE.finditer(ja)]


def check_particle_chain(ja):
    """W016: 「をに」「のの」など、助詞が連続している箇所を返す。"""
    found = []
    for pat in PARTICLE_CHAIN_PATTERNS:
        for m in pat.finditer(ja):
            found.append((m.start(), "W016",
                          f"助詞「{m.group(0)}」が連続している: 「{_snippet(ja, m.start(), m.end(), 10, 8)}」"))
    return [(code, detail) for _, code, detail in sorted(found)]


# ------------------------------------------------------------------------------
# Google 翻訳由来の識別子消失 (W019)・全角化 (W020)・文脈誤訳語 (W021)
# ------------------------------------------------------------------------------

# W019: smLaunchOwner, nextUpdate, iPAddress のような小文字始まりのCamelCase識別子。
# 訳文に大小文字を問わず残っていなければ、和訳・カタカナ化・分割されている
# (大小文字だけが崩れているものは E001 で扱う)。
CAMEL_IDENT_RE = re.compile(r"(?<![\w.\-/])[a-z][a-z0-9]*(?:[A-Z][a-z0-9]+)+[A-Z]?(?![\w\-/])")


# メールアドレスとOID (1.3.6.1.4.1 など) も、訳文で原文どおりに残るべき識別子として扱う
EMAIL_IDENT_RE = re.compile(r"(?<![\w.\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
OID_IDENT_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+){3,}(?![\w])")


def check_camel_identifier_loss(en, ja):
    """W019: 原文の CamelCase 識別子・メールアドレス・OID が訳文から消えているものを返す。"""
    ja_lower = ja.lower()
    idents = {t for t in CAMEL_IDENT_RE.findall(en) if len(t) >= 6}
    idents |= set(EMAIL_IDENT_RE.findall(en)) | set(OID_IDENT_RE.findall(en))
    # 複数形 (vCards, securityNames) は、訳文では単数形で書かれることが多いので単数形でも可とする
    lost = sorted(t for t in idents if t.lower() not in ja_lower
                  and not (t.endswith("s") and t[:-1].lower() in ja_lower))
    if not lost:
        return None
    return ("W019", f"識別子が訳文にない: {', '.join(lost[:6])}")


# W020: urn:ietf:params:..., 2001:db8::1, a=rtpmap:0, user@example.com など、
# 原文で ASCII の記号でつながった字句が、訳文では全角記号・空白入りになっているもの。
# 「図2：」「付録F：」のような日本語の表記慣習は、原文の字句と照合して対象外にする。
COLON_TOKEN_RE = re.compile(r"[A-Za-z0-9][\w.\-+=/@]*[:@][\w.\-+=/@:]*[A-Za-z0-9]")
FULLWIDTH_ALNUM_RE = re.compile(r"[Ａ-Ｚａ-ｚ０-９＠]+")
_ZENKAKU_TO_ASCII = str.maketrans(
    {"：": ":", "．": ".", "＠": "@", "／": "/", "＝": "=", "＋": "+", "－": "-"}
    | {chr(0xFF10 + i): str(i) for i in range(10)}
    | {chr(0xFF21 + i): chr(0x41 + i) for i in range(26)}
    | {chr(0xFF41 + i): chr(0x61 + i) for i in range(26)})


def check_fullwidth_breakage(en, ja):
    """W020: 原文の字句が全角化・空白混入で壊れている箇所を返す。"""
    normalized = None
    for t in sorted(set(COLON_TOKEN_RE.findall(en))):
        if len(t) < 5 or t in ja:
            continue
        if normalized is None:
            normalized = re.sub(r"\s+", "", ja.translate(_ZENKAKU_TO_ASCII))
        if t in normalized:
            return ("W020", f"原文の '{t}' が全角化・空白混入で壊れている")
    # 原文自体が全角文字を例示している場合 (PRECIS の幅マッピングなど) は対象外
    m = next((m for m in FULLWIDTH_ALNUM_RE.finditer(ja) if m.group(0) not in en), None)
    if m:
        return ("W020", f"全角英数字がある: 「{ja[max(0, m.start() - 10):m.end() + 5]}」")
    return None


# W021: 多義語を一般語の意味で訳した Google 翻訳由来の誤訳語。
# (原文に含まれる語, 訳文の誤訳語, 誤訳語が正しくなる原文の文脈 or None, 正しい訳語の例)
MISTRANSLATIONS = [
    (r"\bstates?\b", r"(?<![各欧本豪九])州(?!立)",
     r"\b(?:United States|U\.S\.|states? of (?:the )?(?:US|America)|California|Virginia|Massachusetts|provinces?|count(?:y|ies)|state,? (?:and|or) local|local,? state|state,? or national|state governments?|city|country|civic)\b",
     "状態"),
    (r"\bsubjects?\b", r"被験者", None, "サブジェクト/主体"),
    (r"\bchalleng", r"挑戦", None, "チャレンジ"),
    (r"\benvelopes?\b", r"封筒", r"\b(?:media|paper|printers?|postal|print(?:ing)? jobs?)\b", "エンベロープ"),
    (r"\bflags?\b", r"旗", None, "フラグ"),
    (r"\bdigests?\b", r"消化", None, "ダイジェスト"),
    (r"\bhosts?\b", r"宿主|主催者", r"biolog|parasit", "ホスト"),
    (r"\bports?\b", r"(?<![空漁])港", r"harbo|airport|seaport", "ポート"),
    (r"\bbearer", r"持参人|無記名", None, "ベアラー"),
    (r"\btraps?\b", r"罠|わな", None, "トラップ"),
    (r"\bfields?\b", r"畑|田畑|野原", None, "フィールド"),
    (r"\bdrop", r"滴|しずく", None, "破棄/ドロップ"),
    (r"\bpart(?:y|ies)\b", r"宴会|政党", None, "当事者/パーティ"),
    (r"\bframes?\b", r"額縁", None, "フレーム"),
    (r"\bhandles?\b", r"取っ手", None, "ハンドル"),
    (r"\bmailbox", r"郵便受け|郵便箱|郵便ポスト", None, "メールボックス"),
    (r"\bpadd", r"詰め物", None, "パディング"),
    (r"\bshells?\b", r"貝殻", None, "シェル"),
    (r"\bkernels?\b", r"穀粒", None, "カーネル"),
    (r"\bleases?\b", r"賃貸", None, "リース"),
    (r"\bresolvers?\b", r"解決者", None, "リゾルバー"),
    (r"\bsinks?\b", r"流し台", None, "シンク"),
    (r"\bworms?\b", r"(?<!寄生)虫", None, "ワーム"),
    (r"^\s*Abstract\s*$", r"抽象", None, "概要"),
    # 証明書の subject は「件名」ではない (電子メールの Subject ヘッダーの文脈は除く)
    (r"\bsubject\b(?=[\s\S]*(?:certificat|X\.509|\bissuer\b|\bPKI\b|subjectAltName|\bDN\b))", r"件名",
     r"\bSubject:|Subject (?:header|line)|e-?mail|\bmail\b|message subject|RFC ?5322|RFC ?2822", "サブジェクト"),
    (r"distinguished names?", r"著名な名前|区別された名前|識別された名前|際立った名前", None, "識別名"),
    (r"\bcommonName\b|\bcommon names?\b(?=.*(?:certificat|X\.509|\bCN\b|attribute|subject))",
     r"通称|一般的な名前|共通の名前", r"\bmost common name|common name(?:space|s? for)", "commonName/コモンネーム"),
    (r"resource records?", r"リソース記録|資源記録", None, "リソースレコード"),
    (r"care-of", r"ケアの|お手入れ|世話", None, "気付 (care-of) アドレス"),
    (r"\bwindows?\b", r"(?<!出)窓(?!口)", r"Microsoft|Windows (?:XP|NT|9\d|2000|Vista|Server|\d+)|a window through|yonder window|\bdoors?\b", "ウィンドウ"),
    (r"\bstreams?\b", r"小川", None, "ストリーム"),
    (r"\bbinding", r"拘束", r"legally|binding (?:agreement|contract|obligation|on|for|both|intent|negotiation|standards|position|requirements?)|non-?binding|(?:not|non-?|final and) binding|binding\.|\b(?:license|licence|contract|terms|IPR)\b",
     "バインディング/結び付け"),
    (r"\bFinished\b", r"完成したメッセージ|仕上げメッセージ", None, "Finished メッセージ"),
    (r"\bpayloads?\b", r"積載|搭載量", None, "ペイロード"),
    (r"\bneighbou?rs?\b", r"近所", None, "近隣/ネイバー"),
    (r"\bcertificat\w* authorit", r"証明書当局|認定機関の当局", None, "認証局"),
    (r"\brecord layer|\bTLS record", r"記録層|記録レイヤ", None, "レコード層"),
    (r"\btrailers?\b", r"予告編", None, "トレーラー"),
    (r"plain ?text", r"平易なテキスト|平易な文章", None, "プレーンテキスト/平文"),
    # 謝辞 (Acknowledgements 節・貢献者への謝意) と区別するため、プロトコルの確認応答の文脈に限る
    (r"\bACKs?\b|\b(?:duplicate|cumulative|selective|negative|positive|delayed|partial|immediate|explicit|implicit|"
     r"binding|TCP|DCCP|SCTP|QUIC|link-layer|end-to-end|hop-by-hop|transport|separate)\s+acknowledge?ments?"
     r"|acknowledge?ments? (?:numbers?|packets?|messages?|frames?|ranges?|delay|timers?|of (?:the|a|data|each|receipt)|"
     r"for (?:the|a|data|each|every|packets?|segments?)|(?:is|are|was|were) (?:sent|received|lost|delayed|generated))", r"謝辞",
     r"^\s*(?:Appendix\s+[A-Z]\.?\s*|[A-Z](?:\.\d+)*\.\s*|[A-Z]?\d+(?:\.\d+)*\.?\s*)?(?:[\w ]+ and )?Acknowledge?ments?\s*$|Acknowledge?ments? (?:section|sections)\b|\bthank|grateful|contribut|review|comments? (?:from|by|on)|\bhelp",
     "確認応答"),
]
MISTRANSLATIONS = [(re.compile(a, re.I | re.M), re.compile(b), re.compile(c, re.I) if c else None, d)
                   for a, b, c, d in MISTRANSLATIONS]


def check_mistranslation(en, ja):
    """W021: 多義語の誤訳 (state=州 など) を返す。"""
    found = []
    for en_re, bad_re, exc_re, correct in MISTRANSLATIONS:
        m_en = en_re.search(en)
        if not m_en:
            continue
        m = bad_re.search(ja)
        if not m or (exc_re and exc_re.search(en)):
            continue
        found.append(("W021", f"「{m.group(0)}」は誤訳の疑い (原文 '{m_en.group(0)}' → {correct}): "
                              f"「{_snippet(ja, m.start(), m.end(), 12, 8)}」"))
    return found


# W022: raw 段落の中の英文 (擬似コードの手順 S01. ... など)
# 行頭の手順番号・コメント記号を除いた後で、英単語が6語以上空白だけで連なる行を英文とみなす。
RAW_PROSE_LINE_RE = re.compile(r"(?<![\w.:/<>=-])(?:[A-Za-z][A-Za-z0-9]*[,;]?\s+){5,}[A-Za-z][A-Za-z0-9]*")
RAW_PROSE_WORD_RE = re.compile(r"\b[a-z]{3,}\b")
RAW_PROSE_LABEL_RE = re.compile(r"^\s*(?:S\d+[a-z]?\.|//|#|--|;|\*)\s*")


def check_raw_prose(en):
    """W022: raw 段落に含まれる英文の行数を返す。

    YANG・MIB・ASN.1 の長い定義は英文の説明を含んでも raw のままとする規約なので、
    短い段落 (40行以下) で、空でない行の半分以上が英文のものだけを検出する。
    """
    lines = [x for x in en.split("\n") if x.strip()]
    if len(lines) > 40:
        return 0
    def is_prose(line):
        line = RAW_PROSE_LABEL_RE.sub("", line)
        m = RAW_PROSE_LINE_RE.search(line)
        return bool(m) and len(RAW_PROSE_WORD_RE.findall(m.group(0))) >= 3

    n = sum(1 for line in lines if is_prose(line))
    return n if n >= 2 and n * 2 >= len(lines) else 0


# W023: 参考文献の項目に残った英語の日付と "Work in Progress"。
# 表題は固有名だけのこともあり未訳かを決定的に判定できないため、必ず日本語にする部分だけを見る。
REF_ENTRY_LABEL_RE = re.compile(r"\s*\[[^\[\]\n]{1,80}\]\s")
REF_ENGLISH_DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b[.。]?[,、]?\s*(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(?:19|20)\d\d\b", re.I)
REF_JAPANESE_DATE_RE = re.compile(r"(?:19|20)\d\d年\d{1,2}月(?:\d{1,2}日)?")
REF_WORK_IN_PROGRESS_RE = re.compile(r"\bworks?\s+in\s+progress\b", re.I)
# URL と表題の中の日付や語句は対象外 (表題は原文のまま残すことがある)
REF_IGNORED_RE = re.compile(r"<[^>]*>|https?://\S+|「[^」]*」|\"[^\"]*\"|“[^”]*”")


def check_untranslated_reference(en, ja, is_raw=False):
    """W023: 参考文献の項目 ("[ラベル] ...") が英語のまま残っていれば、その内容を返す。"""
    if not REF_ENTRY_LABEL_RE.match(en):
        return None
    # raw や訳文が空の項目は原文がそのまま表示される
    shown = REF_IGNORED_RE.sub(" ", en if is_raw or not ja.strip() else ja)
    m = REF_ENGLISH_DATE_RE.search(shown) or REF_WORK_IN_PROGRESS_RE.search(shown)
    if not m:
        return None
    rest = " ".join(m.group(0).split())
    if is_raw:
        return f"参考文献の項目が raw のまま (mono にして表題と日付を訳す): '{rest}'"
    return f"参考文献の項目に英語が残っている (表題も未訳でないか確認する): '{rest}'"


# ------------------------------------------------------------------------------
# ファイル単位の検査
# ------------------------------------------------------------------------------

# 固有の分類名やキーワードへの言及と、規範的な指示が混在する文書。
# RFCと原文の文言の両方を限定し、その段落の規範的な指示は検査に残す。
NON_NORMATIVE_PHRASES = {
    "rfc2252": ("The MAY attribute list of this class",),
    "rfc2440": (
        "MUST-implement",
    ),
    "rfc2829": (
        "this is a SHOULD to allow",
    ),
    "rfc2981": (
        "Notification Log MIB is REQUIRED",
    ),
    "rfc3680": (
        "at SHOULD strength",
        "not MUST strength",
        "a MUST requirement",
    ),
    "rfc4104": ("optional (MAY) attributes",),
    "rfc4324": (
        "there is no requirement that a person's UPN MUST be",
    ),
    "rfc4452": ("MAY not always be dereferenceable",),
    "rfc4551": (
        "the SHOULD recommendation in Section 6.4.6",
        "the SHOULD mentioned above",
    ),
    "rfc5025": (
        "is not a MUST is that",
    ),
    "rfc5106": (
        "\"MUST/MUST-\"",
    ),
    "rfc5435": (
        "violation of this SHOULD NOT may result",
    ),
    "rfc5590": (
        "This is a SHOULD rather than a MUST only",
    ),
    "rfc5705": (
        "This is not a MUST because",
    ),
    "rfc5754": (
        "loss of the OPTIONAL associated",
        "the OPTIONAL was recovered",
    ),
    "rfc7146": (
        "(replaces RFC 3723's \"MUST implement\" requirement)",
        "(replaces RFC 3723's \"SHOULD implement\" requirement)",
        "changes requirements for both to \"MAY implement\"",
        "Adds a \"MUST implement\" requirement for AES CBC",
    ),
    "rfc7974": (
        "uses SHOULD rather than MUST because",
    ),
    "rfc9142": (
        "suitability for implementation of MUST, SHOULD, MAY, SHOULD NOT, and MUST NOT",
    ),
    "rfc9754": (
        "currently REQUIRED flags and OPTIONAL flags that become REQUIRED",
        "mark REQUIRED flags",
        "from OPTIONAL to REQUIRED when",
    ),
    "rfc2301": ("the SHOULD's and MAY's of these guidelines become SHALL's",),
    "rfc2311": ("the terms MUST, MUST NOT, SHOULD, and SHOULD NOT",),
    "rfc2312": ("the terms MUST, MUST NOT, SHOULD, and SHOULD NOT",),
    "rfc2506": ("uses the terms MUST, MUST NOT, SHOULD, SHOULD NOT and MAY",),
    "rfc2535": ("expect the above SHOULD to be a MUST",),
    "rfc2581": (
        "an ACK \"SHOULD\" be generated",
        "in one place as a SHOULD and another as a MUST",
        "state it is a SHOULD",
        "this is a SHOULD, meaning",
    ),
    "rfc2779": (
        "The terms MUST and SHOULD",
        "MUST: A proposed solution",
        "SHOULD: A proposed solution",
    ),
    "rfc2876": (
        "the terms MUST, MUST NOT, SHOULD and MAY",
        "the MUST, MUST NOT, SHOULD and MAY terms",
    ),
    "rfc2886": ("capitalize the word SHOULD",),
    "rfc2895": ("Section 2.1 MUST, SHOULD text added per template",),
    "rfc3058": ("the terms MUST, MUST NOT, SHOULD, and SHOULD NOT",),
    "rfc3348": ("MAY NOT be able to determine",),
    "rfc3585": ("the MUST/MAY/SHOULD status",),
    "rfc3715": (
        "the MUST or MUST NOT requirements",
        "all the MUST, MUST NOT, SHOULD, and SHOULD NOT requirements",
        "all the MUST and MUST NOT requirements",
        "the SHOULD or SHOULD NOT requirements",
    ),
    "rfc3720": ("the mandating terms (MUST, SHOULD, MAY, etc.)",),
    "rfc3853": ("(normative SHOULD)",),
    "rfc4037": ("\"MUST satisfy or MUST have a reason to violate\"",),
    "rfc4084": ("The terms SHOULD, MUST, or MAY",),
    "rfc4250": ("SPECIFICATION REQUIRED -",),
    "rfc4387": (
        "a SHOULD NOT rather than a MUST NOT because",
        "better to make this a MUST NOT",
    ),
    "rfc4538": (
        "at SHOULD strength per RFC 3261",
        "the SHOULD would not be followed",
    ),
    "rfc4549": ("\"SHOULD language\"",),
    "rfc4614": (
        "the various features that MUST, SHOULD, MAY, SHOULD NOT, and MUST NOT be present",
    ),
    "rfc4826": (
        "at SHOULD strength",
        "the SHOULD recommendation",
    ),
    "rfc5008": (
        "the OPTIONAL associated with the AlgorithmIdentifier parameters",
        "the OPTIONAL was recovered via a defect report",
    ),
    "rfc5162": ("violates this last SHOULD",),
    "rfc5672": ("IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE",),
    "rfc5759": (
        "MUST-level requirements of RFC 5280",
        "a MUST-level requirement is repeated",
        "MAY-level options in RFC 5280 to SHOULD-level and MUST-level",
        "SHOULD-level options in RFC 5280 to MUST-level",
    ),
    "rfc5961": (
        "tagged as SHOULD, SHOULD, and MAY",
        "DATA mitigation is tagged as MAY",
    ),
    "rfc6071": (
        "128-bit keys are MUST; the other sizes are MAY",
        "ICV sizes of 64 and 128 bits are MUST; 96 bits is MAY",
        "An ICV size of 128 bits is a MUST; 64 and 96 bits are MAY",
        "IKEv1 - MUST [RFC4109]",
    ),
    "rfc6122": ("Whether the feature MUST or SHOULD be implemented, where the capitalized terms",),
    "rfc6157": ("normative strength of the text above is left at a SHOULD",),
    "rfc6298": ("from a SHOULD to a MUST",),
    "rfc6421": (
        "the MUST or MUST NOT statements",
        "all the MUST, MUST NOT, SHOULD, and SHOULD NOT statements",
        "all the MUST and MUST NOT statements",
        "the SHOULD or SHOULD NOT requirements",
    ),
    "rfc6709": ("from a MAY/SHOULD to a MUST",),
    "rfc6733": (
        "in the MUST column of the AVP flag table",
        "in the MAY column of the AVP flag table",
    ),
    "rfc6885": (
        "may change this requirement to MUST",
        "the SHOULD is used",
    ),
    "rfc6919": (
        "MUST (BUT WE KNOW YOU WON'T)",
        "SHOULD CONSIDER",
        "REALLY SHOULD NOT",
        "we were unable to make MUST NOT",
    ),
    "rfc7088": ("a SHOULD-level proscription",),
    "rfc7143": ("the mandating terms (MUST, SHOULD, MAY, etc.)",),
    "rfc7243": ("an attacker MAY drive the endpoint",),
    "rfc7456": ("that implements TRILL PM MUST/SHOULD/MAY/...",),
    "rfc7643": ("\"REQUIRED.\"",),
    "rfc7930": (
        "stated at the SHOULD level",
        "relaxed to the MAY level",
    ),
    "rfc7959": ("MUST/ SHOULD soup",),
    "rfc8020": ("these rules use SHOULD and not MUST",),
    "rfc8062": ("reduced from a MUST to a SHOULD",),
    "rfc8088": ("no MUST, SHOULDs etc.",),
    "rfc8603": (
        "MUST-level requirements of RFC 5280",
        "a MUST-level requirement is repeated",
        "elevate some SHOULD-level options in RFC 5280 to MUST-level",
        "elevate some MAY-level options in RFC 5280 to SHOULD-level or MUST-level",
    ),
    "rfc8994": ("this is only a MAY because",),
    "rfc8996": ("by changing SHOULD NOT to MUST NOT",),
    "rfc9077": ("use the SHOULD requirement level",),
    "rfc9271": ("The SHOULD, rather than MUST, in Section 6.2",),
    "rfc9303": ("the key word SHOULD across this memo",),
    "rfc9580": ("Simple hash MUST/MAY clarification",),
    "rfc9904": ("the recommendation status (MUST, MAY, RECOMMENDED, etc.)",),
    "rfc9908": ("adding OPTIONAL to the 'value' field of SingleAttributeTemplate",),
}

LDAP_OBJECT_CLASS_RE = re.compile(
    r"^\s*\(\s*\d+(?:\.\d+)+\s+NAME\s+"
    r"(?:'[^']*'|\(\s*(?:'[^']*'\s*)+\))"
    r"(?:\s+(?:DESC\s+'[^']*'|OBSOLETE|SUP\s+[^()\s]+|ABSTRACT|STRUCTURAL|AUXILIARY|"
    r"(?:MUST|MAY)\s+(?:[^()\s]+|\([^()]*\))))*\s*\)"
)

# 参考文献の引用ラベル ("[MUST] Bradner, S., ...")。文献の名前であり指示ではない。
# 本文の "[MUST] The client ..." を除外しないよう、著者名が続くものに限る。
REFERENCE_KEYWORD_LABEL_RE = re.compile(
    r"^\s*\[(?:MUST|SHALL|SHOULD|REQUIRED|RECOMMENDED|OPTIONAL|MAY)\](?=\s+[A-Z][\w'-]+,\s+[A-Z]\.)")
# 大文字で書かれた日付の5月 ("2001 MAY," / "MAY 2001")
MONTH_MAY_RE = re.compile(r"\b(?:19|20)\d\d MAY\b(?=\s*[,.])|\bMAY (?:19|20)\d\d\b")


def normative_source(en, rfc):
    """文書内で規範語と明確に区別された構文・言及を検査用にマスクする。"""
    # RFC 3459 section 1 explicitly excludes REQUIRED from RFC 2119 usage.
    # REQUIRED / OPTIONAL throughout this RFC name Handling parameter values;
    # retain them in source/translation and identifier checks, not BCP 14 counts.
    if rfc == "rfc3459":
        return re.sub(r"\b(?:REQUIRED|OPTIONAL)\b", "parameter_value", en)
    if rfc in {"rfc2256", "rfc2307", "rfc4104", "rfc4523", "rfc4524"}:
        en = LDAP_OBJECT_CLASS_RE.sub(" ", en)
    for phrase in NON_NORMATIVE_PHRASES.get(rfc, ()):
        en = en.replace(phrase, " ")
    en = REFERENCE_KEYWORD_LABEL_RE.sub(" ", en)
    return MONTH_MAY_RE.sub(" ", en)


def lint_file(path, enabled):
    findings = []
    rfc = os.path.basename(path).replace("-trans.json", "")
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except Exception as e:
        return [Finding("E008", path, rfc, -1, f"JSONパース失敗: {e}")]

    # --- タイトル ---
    title = obj.get("title")
    if not isinstance(title, dict):
        findings.append(Finding("E008", path, rfc, -1, "title オブジェクトがない"))
    else:
        ja_title = title.get("ja", "")
        num = re.sub(r"\D", "", rfc)
        if "E007" in enabled and ja_title and not ja_title.startswith(f"RFC {num} - "):
            findings.append(Finding("E007", path, rfc, -1,
                                    "title.ja が 'RFC %s - ' で始まらない" % num, "", ja_title))

    contents = obj.get("contents")
    if not isinstance(contents, list):
        findings.append(Finding("E008", path, rfc, -1, "contents 配列がない"))
        return findings

    # BCP 14 を参照する文書か (E014/W011の対象判定)
    uses_bcp14 = any(isinstance(c, dict) and BCP14_REFERENCE_RE.search(c.get("text", "") or "")
                     for c in contents)

    in_ref_section = False
    for i, c in enumerate(contents):
        if not isinstance(c, dict):
            findings.append(Finding("E008", path, rfc, i, "contents要素がオブジェクトでない"))
            continue
        en = c.get("text", "") or ""
        ja = c.get("ja", "") or ""
        is_raw = c.get("raw") is True
        is_title = c.get("section_title") is True
        is_mono = c.get("mono") is True

        in_ref_section = update_reference_section_state(in_ref_section, en, is_title)

        if "E008" in enabled and "text" not in c:
            findings.append(Finding("E008", path, rfc, i, "text フィールドがない"))

        # --- 参考文献の未訳 ---
        if "W023" in enabled and in_ref_section and not is_title:
            detail = check_untranslated_reference(en, ja, is_raw)
            if detail:
                findings.append(Finding("W023", path, rfc, i, detail, en, ja))

        # --- raw段落 ---
        if is_raw:
            if "W022" in enabled and not c.get("toc") and not ja.strip():
                n = check_raw_prose(en)
                if n:
                    findings.append(Finding("W022", path, rfc, i,
                                            f"raw段落に英文とみられる行が {n} 行ある (mono にして英文だけ訳す)", en, ja))
            if "E004" in enabled and ja.strip():
                findings.append(Finding("E004", path, rfc, i,
                                        "raw=true の段落に翻訳が入っている", en, ja))
            continue

        if not en or not ja:
            continue

        # --- mono段落 (等幅・行単位の対訳) ---
        if is_mono and "E016" in enabled:
            en_lines = en.strip("\n").split("\n")
            ja_lines = ja.strip("\n").split("\n")
            if len(en_lines) != len(ja_lines):
                findings.append(Finding("E016", path, rfc, i,
                                        f"mono段落の行数が原文 {len(en_lines)} 行・訳文 {len(ja_lines)} 行で一致しない", en, ja))
        if is_mono:
            # コードや表の値は原文のまま残るので、訳した部分だけを比べる
            en, ja = mono_translated_parts(en, ja)
            if not en or not ja:
                continue

        # --- 複合識別子 ---
        # 参考文献など日本語を含まない段落でも、区切り文字や大小文字が壊れて
        # いれば原文のままではないため、JP_CHAR_REによる除外より先に検査する。
        if "E009" in enabled:
            for tok, actual in check_compound_identifier_format(en, ja):
                findings.append(Finding(
                    "E009", path, rfc, i,
                    f"複合識別子 '{tok}' が訳文で '{actual}' になっている", en, ja))

        if "E010" in enabled or "W010" in enabled:
            recoverable = recoverable_mime_context_identifiers(en, ja)
            recoverable_tokens = {token.lower() for token, _, _ in recoverable}
            if "E010" in enabled:
                for token, actual, _ in recoverable:
                    findings.append(Finding(
                        "E010", path, rfc, i,
                        f"MIME関連識別子 '{token}' が訳文で '{actual}' になっている", en, ja))
            if "W010" in enabled:
                for token in missing_mime_context_identifiers(en, ja):
                    if token.lower() not in recoverable_tokens:
                        findings.append(Finding(
                            "W010", path, rfc, i,
                            f"MIME関連識別子 '{token}' を原文表記へ自動復元できない", en, ja))

        # --- 参考文献の著者名 ---
        if "E011" in enabled and in_ref_section and not is_title:
            ref_issue = check_reference_author_format(en, ja, in_reference_section=True)
            if ref_issue:
                en_authors, ja_authors, _ = ref_issue
                findings.append(Finding(
                    "E011", path, rfc, i,
                    f"参考文献の著者名表記破壊 ('{en_authors}' が '{ja_authors}' になっている)", en, ja))

        # --- URLの表記破壊 ---
        if "E012" in enabled:
            bad_url = check_url_format(en, ja)
            if bad_url:
                findings.append(Finding(
                    "E012", path, rfc, i,
                    f"URLの表記破壊 ('{bad_url}')", en, ja))

        # --- 差分指示子の誤訳 ---
        if "E013" in enabled:
            bad_diff = check_diff_indicator(en, ja)
            if bad_diff:
                findings.append(Finding(
                    "E013", path, rfc, i,
                    bad_diff, en, ja))


        if not JP_CHAR_RE.search(ja):
            continue  # 参考文献・著者情報など、原文のまま残すのが正しい段落

        # --- 識別子 ---
        if "E001" in enabled or "W009" in enabled:
            problems, unresolvable = check_identifier_case(en, ja)
            if "E001" in enabled:
                for tok, actual in problems:
                    findings.append(Finding("E001", path, rfc, i,
                                            f"識別子 '{tok}' が訳文で '{actual}' になっている", en, ja))
            if "W009" in enabled:
                for tok, actual, variants in unresolvable:
                    findings.append(Finding(
                        "W009", path, rfc, i,
                        f"識別子が訳文で '{actual}' になっているが、原文に "
                        f"{variants} が併存するため自動判定不可", en, ja))

        # --- RFC2119 ---
        normative_en = normative_source(en, rfc)
        if "E002" in enabled or "W003" in enabled:
            r = check_rfc2119(normative_en, ja)
            if r and r[0] in enabled:
                findings.append(Finding(r[0], path, rfc, i, r[1], en, ja))

        # --- RFC2119 注釈の数 ---
        if uses_bcp14 and not is_title and enabled & {"E014", "E015", "W011"}:
            for code, detail in check_rfc2119_annotation_count(normative_en, ja):
                if code in enabled:
                    findings.append(Finding(code, path, rfc, i, detail, en, ja))
        if uses_bcp14 and not is_title and "W012" in enabled:
            r = check_necessity_translation(normative_en, ja)
            if r:
                findings.append(Finding(r[0], path, rfc, i, r[1], en, ja))
        if uses_bcp14 and not is_title and "W017" in enabled:
            r = check_rfc2119_annotation_spelling(normative_en, ja)
            if r:
                findings.append(Finding(r[0], path, rfc, i, r[1], en, ja))
        if uses_bcp14 and not is_title and "W018" in enabled:
            for code, detail in check_recommendation_style(normative_en, ja):
                findings.append(Finding(code, path, rfc, i, detail, en, ja))

        # --- 捏造・欠落の疑い ---
        if "W013" in enabled and not is_title:
            r = check_anchor_loss(en, ja)
            if r:
                findings.append(Finding(r[0], path, rfc, i, r[1], en, ja))

        # --- 用語集 ---
        if "W014" in enabled:
            for code, detail in check_glossary(en, ja):
                findings.append(Finding(code, path, rfc, i, detail, en, ja))

        # --- 語順崩れ・助詞連鎖 ---
        if "W015" in enabled and not is_title:
            for code, detail in check_dangling_predicate(ja):
                findings.append(Finding(code, path, rfc, i, detail, en, ja))
            if (not in_ref_section and not BULLET_RE.match(en.lstrip())
                    and METHOD_IN_REFERENCE_RE.search(en)):
                for fragment in DETACHED_REFERENCE_METHOD_RE.finditer(ja):
                    findings.append(Finding(
                        "W015", path, rfc, i,
                        f"参照先が示す方法が本文の述語から分離している: 「{fragment[0].strip()}」",
                        en, ja))
        if "W016" in enabled and not is_title:
            for code, detail in check_particle_chain(ja):
                findings.append(Finding(code, path, rfc, i, detail, en, ja))

        # --- 識別子消失・全角化・文脈誤訳語 (参考文献エントリと raw 段落は対象外) ---
        if not is_raw and ja and not (in_ref_section and not is_title):
            if "W019" in enabled:
                r = check_camel_identifier_loss(en, ja)
                if r:
                    findings.append(Finding(r[0], path, rfc, i, r[1], en, ja))
            if "W020" in enabled:
                r = check_fullwidth_breakage(en, ja)
                if r:
                    findings.append(Finding(r[0], path, rfc, i, r[1], en, ja))
            if "W021" in enabled:
                for code, detail in check_mistranslation(en, ja):
                    findings.append(Finding(code, path, rfc, i, detail, en, ja))

        # --- 文体 ---
        if is_title:
            if "W006" in enabled and TITLE_MASU_RE.search(ja):
                findings.append(Finding("W006", path, rfc, i,
                                        "見出しが体言止めでない", en, ja))
        else:
            # 箇条書きは規約上ですます調の対象外なので除外する
            if ("W005" in enabled and not is_mono and len(ja) >= 30 and PLAIN_FORM_RE.search(ja)
                    and not BULLET_RE.match(en) and not BULLET_RE.match(ja)):
                findings.append(Finding("W005", path, rfc, i,
                                        "本文がですます調でない", en, ja))

    return findings


# ------------------------------------------------------------------------------
# エントリポイント
# ------------------------------------------------------------------------------

def _lint_one(job):
    path, enabled = job
    return lint_file(path, enabled)


def lint_files(paths, enabled, jobs=0):
    """各ファイルの検出結果を paths の順に返す。ファイル数が多いときはプロセスを分けて並列に検査する。"""
    jobs = jobs or os.cpu_count() or 1
    if jobs <= 1 or len(paths) < 8:
        return [lint_file(path, enabled) for path in paths]
    with Pool(min(jobs, len(paths))) as pool:
        return pool.map(_lint_one, [(path, enabled) for path in paths], chunksize=8)


def collect_paths(rfcs, dirs=None):
    if dirs:
        paths = []
        for d in dirs:
            paths.extend(glob.glob(f"data/{d}/rfc*-trans.json"))
        return sorted(paths)
    if rfcs:
        paths = []
        for n in rfcs:
            n = str(n)
            hit = glob.glob(f"data/*/rfc{n}-trans.json")
            if not hit:
                print(f"[-] not found: rfc{n}", file=sys.stderr)
            paths.extend(hit)
        return sorted(paths)
    return sorted(glob.glob("data/*/rfc*-trans.json"))


def main():
    p = argparse.ArgumentParser(description="RFC翻訳品質linter")
    p.add_argument("--rfc", nargs="*", help="対象RFC番号 (省略時は全件)")
    p.add_argument("--dir", nargs="*", help="対象データディレクトリ (例: 8000 9000)")
    p.add_argument("--check", nargs="*", help="有効にするチェックコード (省略時は全件)")
    p.add_argument("--format", choices=["text", "summary", "json"], default="summary")
    p.add_argument("-o", "--output", help="出力先ファイル")
    p.add_argument("--max-examples", type=int, default=5, help="text形式で表示する件数/チェック")
    p.add_argument("--fail-on-error", action="store_true",
                   help="Eコードの検出があれば終了コード1を返す (CI用)")
    p.add_argument("-j", "--jobs", type=int, default=0,
                   help="並列に検査するプロセス数 (0: CPU数。対象が少ないときは1プロセス)")
    p.add_argument("--root", help="data/ を含むディレクトリ (既定: カレントディレクトリ)。"
                                 "マージベースから取り出したファイルの検査に使う")
    args = p.parse_args()
    if args.output:
        args.output = os.path.abspath(args.output)
    if args.root:
        os.chdir(args.root)

    enabled = set(args.check) if args.check else set(CHECKS)
    unknown = enabled - set(CHECKS)
    if unknown:
        print(f"[-] 未知のチェックコード: {sorted(unknown)}", file=sys.stderr)
        return 2

    paths = collect_paths(args.rfc, args.dir)
    if not paths:
        print("[-] 対象ファイルがありません", file=sys.stderr)
        return 2

    all_findings = []
    per_rfc = Counter()
    for path, fs in zip(paths, lint_files(paths, enabled, args.jobs)):
        all_findings.extend(fs)
        if fs:
            per_rfc[os.path.basename(path).replace("-trans.json", "")] = len(fs)

    by_code = Counter(f.code for f in all_findings)
    by_bucket = defaultdict(Counter)
    for f in all_findings:
        num = re.sub(r"\D", "", f.rfc)
        if num:
            by_bucket[(int(num) // 1000) * 1000][f.code] += 1

    out = []
    if args.format == "json":
        payload = {
            "files_scanned": len(paths),
            "total_findings": len(all_findings),
            "by_code": dict(by_code),
            "findings": [f.to_dict() for f in all_findings],
        }
        out.append(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        out.append(f"検査ファイル数: {len(paths)}")
        out.append(f"検出総数: {len(all_findings)}")
        out.append("")
        out.append("== チェック別 ==")
        for code in sorted(CHECKS):
            if code in enabled:
                out.append(f"  {code} {by_code.get(code, 0):>7}  {CHECKS[code]}")
        if by_bucket:
            out.append("")
            out.append("== RFC番号帯別 ==")
            codes = [c for c in sorted(CHECKS) if by_code.get(c)]
            out.append("  " + "帯".ljust(8) + "".join(c.rjust(9) for c in codes))
            for b in sorted(by_bucket):
                row = "  " + str(b).ljust(8)
                row += "".join(str(by_bucket[b].get(c, 0)).rjust(9) for c in codes)
                out.append(row)
        if per_rfc:
            out.append("")
            out.append("== 検出件数の多いRFC (上位15) ==")
            for name, n in per_rfc.most_common(15):
                out.append(f"  {name}: {n}")

        if args.format == "text":
            out.append("")
            shown = Counter()
            for f in all_findings:
                if shown[f.code] >= args.max_examples:
                    continue
                shown[f.code] += 1
                out.append(f"[{f.code}] {f.rfc} #{f.index}: {f.detail}")
                if f.en:
                    out.append(f"    EN: {f.en[:160]}")
                if f.ja:
                    out.append(f"    JA: {f.ja[:160]}")

    text = "\n".join(out)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fp:
            fp.write(text + "\n")
        print(f"[+] wrote {args.output}")
    else:
        print(text)

    if args.fail_on_error and any(c.startswith("E") for c in by_code):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
