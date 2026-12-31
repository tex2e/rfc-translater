# ------------------------------------------------------------------------------
# 参考文献の項目（"[RFC2119]  Bradner, S., ..."）を、HTML の <dl> として表示する。
# JSON の持ち方（mono の改行・字下げなど）は変えず、表示のときだけ組み直す。
# ------------------------------------------------------------------------------

from __future__ import annotations

import re
from typing import Callable
import markupsafe
from ...domain.valueobject.rfc import RfcJsonElem

# 参考文献の節の見出し（"12.1. Normative References" など）。
# 単数形は "Normative Reference" のような見出しだけを対象にする（"More on Reference" などの本文の節を除く）
RE_HEADING = re.compile(
    r'(?:\b(?:References|Bibliography)|^[\dA-Z.]*\s*(?:(?:Normative|Informative)\s+)?Reference)\s*[:.]?\s*$', re.I)
# 項目の先頭の引用ラベル
RE_LABEL = re.compile(r'\s*(\[[^\[\]\n]{1,80}\])(?:\s+|$)')
# 角括弧のない、または直後にカンマがある古い形のラベル（"RFC 2119 Bradner, S."、"1. Bradner, S."、"MIME Freed, N."）
RE_AUTHOR = r"(?:[A-Z][\w'-]+(?: [A-Z][\w'-]+)?(?: 3rd)?, (?:\d\w+, )?[A-Z]\.|(?:[A-Z]\. ?)+[A-Z][a-z])"
RE_OLD_LABEL = re.compile(
    rf'(\[[^\[\]\n]{{1,80}}\],|RFC ?\d+(?: -)?(?= [A-Z])|\d{{1,3}}\.?(?= )|[A-Z][A-Z0-9]+(?:-[A-Za-z0-9]+)*(?= {RE_AUTHOR})) ')
RE_NUMBER = re.compile(r'\d{1,3}\.? ')
# ラベルのない項目の見分け方。本文の段落を拾わないように、書き出し・表題・発行年などがそろうものだけを対象にする
RE_ENTRY_START = re.compile(
    rf'(?:{RE_AUTHOR}|de [A-Z]|"|---,|(?:ITU-T|ISO|ATM Forum|IEEE|ANSI|ETSI|W3C|GOST|Library of Congress)\b)')
RE_TITLE = re.compile(r'"[^"]{6,}"')
RE_ISSUED = re.compile(r'\b(?:19|20)\d\d\b|\bRFC ?\d+|\bISO|\bITU-T|Work in Progress', re.I)

# 項目の種類
LABELLED = 'labelled'  # ラベルのある項目
CONTINUED = 'continued'  # 直前の項目の続き（1つのラベルに複数の文献があるときの2件目以降、補足、URL）
PLAIN = 'plain'  # ラベルのない項目

# エスケープ済みの "<https://...>"
RE_URL = re.compile(r'&lt;(https?://.+?)&gt;', re.S)
# 日本語の文字（全角の記号を含む）。この文字に接する改行は空白にしない
RE_CJK = re.compile(r'[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]')
# 全角の約物。英数字と接していても空白を入れない
RE_FULLWIDTH_PUNCT = re.compile(r'[\u3000-\u303f\uff00-\uffef・]')


def reference_indexes(contents: list[dict]) -> dict[int, str]:
    """参考文献の項目として <dl> で表示する段落の番号と、その種類（LABELLED / CONTINUED / PLAIN）"""
    indexes: dict[int, str] = {}
    start = None
    for i, p in enumerate(contents):
        if p.get(RfcJsonElem.Contents.SECTION_TITLE):
            if start is not None:
                _scan_section(contents, start, i, indexes)
            start = i + 1 if RE_HEADING.search(p[RfcJsonElem.Contents.TEXT]) else None
    if start is not None:
        _scan_section(contents, start, len(contents), indexes)
    return indexes


def _scan_section(contents: list[dict], start: int, end: int, indexes: dict[int, str]) -> None:
    texts = [contents[i][RfcJsonElem.Contents.TEXT] for i in range(start, end)]
    # "1. ..." の形の一覧は、[ラベル] がなく、文献と分かる項目を含む節だけを対象にする（本文の番号付きリストを除く）
    numbered = not any(RE_LABEL.match(t) for t in texts) and \
        any(RE_NUMBER.match(t) and _is_entry(RE_NUMBER.sub('', t)) for t in texts)
    entry_indent = None  # 直前から続いている項目の字下げ
    for i in range(start, end):
        p = contents[i]
        text, ja = p[RfcJsonElem.Contents.TEXT], p.get(RfcJsonElem.Contents.JA, '')
        indent = p.get(RfcJsonElem.Contents.INDENT, 0)
        if p.get(RfcJsonElem.Contents.RAW) or not ja.strip():
            entry_indent = None
            continue
        if entry_indent is not None and indent >= entry_indent + 4 and not RE_LABEL.match(text) \
                and not RE_HEADING.search(text):
            indexes[i] = CONTINUED
            continue
        entry_indent = indent
        label = _split_label(text)
        if RE_LABEL.match(text):
            if RE_LABEL.match(ja):
                indexes[i] = LABELLED
        elif label and (_is_entry(label[1]) or numbered and RE_NUMBER.match(text)):
            ja_label = _split_label(ja)
            indexes[i] = LABELLED if ja_label and ja_label[0] == label[0] else PLAIN
        elif _is_entry(text):
            indexes[i] = PLAIN
        else:
            entry_indent = None


def _is_entry(text: str) -> bool:
    """ラベルのない段落が文献の項目か（著者名か発行団体で始まり、引用符の表題と、年や文書番号がある）"""
    return len(text) < 700 and bool(RE_ENTRY_START.match(text) and RE_TITLE.search(text) and RE_ISSUED.search(text))


def _split_label(text: str) -> tuple[str, str] | None:
    """先頭のラベルと、それより後の本文に分ける"""
    m = RE_LABEL.match(text) or RE_OLD_LABEL.match(text)
    return (m[1], text[m.end():]) if m else None


def css_class(kind: str) -> str:
    """<dl class="ref-entry"> に加えるクラス"""
    return '' if kind == LABELLED else f' ref-{kind}'


def join_lines(text: str) -> str:
    """固定幅で折り返された行を1行につなぐ"""
    result = ''
    for line in (line.strip() for line in text.split('\n')):
        if not line:
            continue
        result += _separator(result, line) + line
    return result


def _separator(before: str, after: str) -> str:
    if not before:
        return ''
    # URL の途中（"<https://" から ">" まで）と、語中のハイフンの後の改行
    if re.search(r'<https?://[^\s>]*$', before) or re.search(r'\w-$', before):
        return ''
    a, b = before[-1], after[0]
    if RE_FULLWIDTH_PUNCT.match(a) or RE_FULLWIDTH_PUNCT.match(b):
        return ''
    if RE_CJK.match(a) and RE_CJK.match(b):
        return ''
    return ' '


def render(text: str, link: Callable[[str], str], attrs: str, kind: str = LABELLED) -> str:
    """項目を <dl> にする。空行で区切られた続きの段落は、別の <dd> にする"""
    label, body = _split_label(text) if kind == LABELLED else ('', text)
    dt = f'<dt>{link(str(markupsafe.escape(label)))}</dt>' if label else ''
    items = [join_lines(part) for part in re.split(r'\n[ \t]*\n', body)]
    dds = ''.join(f'<dd>{_link_urls(link(str(markupsafe.escape(item))))}</dd>' for item in items if item)
    return f'<dl {attrs}>{dt}{dds}</dl>'


def _link_urls(html: str) -> str:
    # データに残っている URL 途中の空白は、表示はそのままにしてリンク先からだけ除く
    return RE_URL.sub(lambda m: f'&lt;<a href="{"".join(m[1].split())}">{m[1]}</a>&gt;', html)


def restore_text(dl) -> str:
    """render() で作った <dl>（BeautifulSoup の要素）を、元の1つの文字列に戻す"""
    body = '\n\n'.join(dd.get_text().strip() for dd in dl.find_all('dd'))
    dt = dl.find('dt')
    return f'{dt.get_text().strip()} {body}'.strip() if dt else body
