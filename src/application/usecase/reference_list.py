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
# エスケープ済みの "<https://...>"
RE_URL = re.compile(r'&lt;(https?://.+?)&gt;', re.S)
# 日本語の文字（全角の記号を含む）。この文字に接する改行は空白にしない
RE_CJK = re.compile(r'[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]')
# 全角の約物。英数字と接していても空白を入れない
RE_FULLWIDTH_PUNCT = re.compile(r'[\u3000-\u303f\uff00-\uffef・]')


def reference_indexes(contents: list[dict]) -> set[int]:
    """参考文献の項目として <dl> で表示する段落の番号"""
    indexes = set()
    in_references = False
    for i, p in enumerate(contents):
        text = p[RfcJsonElem.Contents.TEXT]
        if p.get(RfcJsonElem.Contents.SECTION_TITLE):
            in_references = bool(RE_HEADING.search(text))
        elif in_references and not p.get(RfcJsonElem.Contents.RAW) and RE_LABEL.match(text) \
                and RE_LABEL.match(p.get(RfcJsonElem.Contents.JA, '')):
            indexes.add(i)
    return indexes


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


def render(text: str, link: Callable[[str], str], attrs: str) -> str:
    """項目を <dl> にする。空行で区切られた続きの段落は、別の <dd> にする"""
    m = RE_LABEL.match(text)
    label, body = m[1], text[m.end():]
    items = [join_lines(part) for part in re.split(r'\n[ \t]*\n', body)]
    dds = ''.join(f'<dd>{_link_urls(link(str(markupsafe.escape(item))))}</dd>' for item in items if item)
    return f'<dl {attrs}><dt>{link(str(markupsafe.escape(label)))}</dt>{dds}</dl>'


def _link_urls(html: str) -> str:
    # データに残っている URL 途中の空白は、表示はそのままにしてリンク先からだけ除く
    return RE_URL.sub(lambda m: f'&lt;<a href="{"".join(m[1].split())}">{m[1]}</a>&gt;', html)


def restore_text(dl) -> str:
    """render() で作った <dl>（BeautifulSoup の要素）を、元の1つの文字列に戻す"""
    body = '\n\n'.join(dd.get_text().strip() for dd in dl.find_all('dd'))
    return f"{dl.find('dt').get_text().strip()} {body}".strip()
