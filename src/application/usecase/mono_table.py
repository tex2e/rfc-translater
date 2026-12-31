# ------------------------------------------------------------------------------
# mono 段落の訳文に含まれる罫線の表（ASCII の | と +--- で描いた表）を HTML の表にする。
# 日本語は全角で幅が倍になるため、等幅フォントでも縦の罫線がずれる。
# 訳文のデータは原文と同じ行構造のまま保存し、表示のときだけ <table> に組み直す。
# ------------------------------------------------------------------------------

import functools
import re

import markupsafe

_BORDER_RE = re.compile(r'^\s*[+|][-=+|:\s]*[+|]\s*$')
_CJK_RE = re.compile(r'[　-ヿ㐀-鿿＀-￯]')


def _is_table_line(line: str) -> bool:
    s = line.strip()
    return len(s) >= 2 and s[0] in '+|' and s[-1] in '+|'


def _is_border(line: str) -> bool:
    return bool(_BORDER_RE.match(line)) and ('-' in line or '=' in line)


def _cells(line: str) -> list[str]:
    s = line.strip()
    return [c.strip() for c in s[1:-1].split('|')]


def _join(a: str, b: str) -> str:
    if not a:
        return b
    if not b:
        return a
    sep = '' if _CJK_RE.search(a[-1]) and _CJK_RE.search(b[0]) else ' '
    return a + sep + b


def _blocks(group: list[list[str]]) -> list[list[list[str]]]:
    """空行（すべてのセルが空の行）で区切ったまとまりに分ける。"""
    blocks: list[list[list[str]]] = [[]]
    for cells in group:
        if any(cells):
            blocks[-1].append(cells)
        elif blocks[-1]:
            blocks.append([])
    return [b for b in blocks if b]


def _is_one_row_per_block(blocks: list[list[list[str]]]) -> bool:
    """空行や罫線で1項目ずつ区切られ、先頭の列も折り返している表か。

    1行に1項目を並べた一覧と区別するため、どのまとまりも先頭の列が上から詰めて書かれ、
    半数以上が先頭の列より下まで続いていることを条件にする。"""
    if len(blocks) < 3:
        return False
    longer = 0
    for block in blocks:
        filled = [b[0] != '' for b in block]
        n = sum(filled)
        if not 1 <= n <= 5 or not all(filled[:n]):
            return False
        longer += len(block) > n
    return longer * 2 >= len(blocks)


def parse_table(lines: list[str]) -> dict | None:
    """罫線の表を {'header': [cells] | None, 'rows': [[cells], ...]} にする。表として読めなければ None。"""
    groups: list[list[list[str]]] = []   # 罫線で区切ったまとまりごとの行
    boundaries: list[int] = []           # 罫線の直後に来るまとまりの番号
    current: list[list[str]] = []
    ncol = None
    for line in lines:
        if _is_border(line):
            if current:
                groups.append(current)
                current = []
            boundaries.append(len(groups))
            continue
        cells = _cells(line)
        if ncol is None:
            ncol = len(cells)
        if len(cells) != ncol:
            return None
        current.append(cells)
    if current:
        groups.append(current)
    if not groups or not ncol or ncol < 2:
        return None

    body = groups[1:] if len(groups) >= 2 else groups
    one_row_per_block = _is_one_row_per_block([b for g in body for b in _blocks(g)])

    def to_rows(group: list[list[str]]) -> list[list[str]]:
        if one_row_per_block:
            return [[functools.reduce(_join, column) for column in zip(*block)] for block in _blocks(group)]
        rows: list[list[str]] = []
        start_new = True
        for cells in group:
            if all(c == '' for c in cells):
                start_new = True
                continue
            # 先頭の列が空の行は、直前の行のセルの続き（複数行にまたがるセル）とみなす
            if start_new or not rows or cells[0] != '':
                rows.append(list(cells))
            else:
                rows[-1] = [_join(a, b) for a, b in zip(rows[-1], cells)]
            start_new = False
        return rows

    header = None
    # 表の先頭が罫線で、最初のまとまりの後にも罫線があり、さらに続きがあれば、最初のまとまりを見出しにする
    if len(groups) >= 2 and boundaries and boundaries[0] == 0 and 1 in boundaries:
        first = to_rows(groups[0])
        if len(first) == 1:
            header = first[0]
            groups = groups[1:]
    rows = [r for g in groups for r in to_rows(g)]
    if not rows:
        return None
    return {'header': header, 'rows': rows}


def split_segments(text: str) -> list[tuple[str, list[str]]]:
    """訳文を ('pre', 行) と ('table', 行) のまとまりに分ける。"""
    segs: list[tuple[str, list[str]]] = []
    buf: list[str] = []
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        if _is_table_line(lines[i]):
            j = i
            while j < len(lines) and _is_table_line(lines[j]):
                j += 1
            block = lines[i:j]
            if j - i >= 2 and parse_table(block):
                if buf:
                    segs.append(('pre', buf))
                    buf = []
                segs.append(('table', block))
            else:
                buf.extend(block)
            i = j
        else:
            buf.append(lines[i])
            i += 1
    if buf:
        segs.append(('pre', buf))
    return segs


def has_table(text: str) -> bool:
    return any(kind == 'table' for kind, _ in split_segments(text))


def render(text: str, indent: int, link=lambda s: s) -> str:
    """訳文を表示用の HTML にする。表は <table>、それ以外は <pre> にする。"""
    out = []
    pad = ' ' * indent
    for kind, lines in split_segments(text):
        if kind == 'pre':
            body = '\n'.join(pad + l if l else l for l in lines)
            out.append(f'<pre class="mono-seg">{link(str(markupsafe.escape(body)))}</pre>')
            continue
        t = parse_table(lines)
        lead = min(len(l) - len(l.lstrip(' ')) for l in lines) + indent
        rows_html = []
        if t['header']:
            rows_html.append('<thead><tr>' + ''.join(
                f'<th>{link(str(markupsafe.escape(c)))}</th>' for c in t['header']) + '</tr></thead>')
        rows_html.append('<tbody>' + ''.join(
            '<tr>' + ''.join(f'<td>{link(str(markupsafe.escape(c)))}</td>' for c in r) + '</tr>'
            for r in t['rows']) + '</tbody>')
        out.append(f'<table class="mono-table" style="margin-left: {lead}ch">{"".join(rows_html)}</table>')
    return ''.join(out)
