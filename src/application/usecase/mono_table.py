# ------------------------------------------------------------------------------
# mono 段落の訳文に含まれる罫線の表（ASCII の | と +--- で描いた表）を HTML の表にする。
# 日本語は全角で幅が倍になるため、等幅フォントでも縦の罫線がずれる。
# 訳文のデータは原文と同じ行構造のまま保存し、表示のときだけ <table> に組み直す。
# ------------------------------------------------------------------------------

import functools
import re

import markupsafe

_BORDER_RE = re.compile(r'^\s*[+|][-=+|:\s]*[+|]\s*$')
# 外枠のない表の罫線（---+---+---）
_OPEN_BORDER_RE = re.compile(r'^\s*[-=]+(?:\+[-=]+)+\+?\s*$')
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
    if a[-1] in '、。（「' or b[0] in '、。）」':
        return a + b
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


def _is_centered(group: list[list[str]]) -> bool:
    """先頭の列が上下の中央に1か所だけ書かれた、1項目分のまとまりか。"""
    filled = [cells[0] != '' for cells in group if any(cells)]
    return sum(filled) == 1 and not filled[0]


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


def _merge(group: list[list[str]]) -> list[str]:
    return [functools.reduce(_join, column) for column in zip(*group)]


def parse_table(lines: list[str]) -> dict | None:
    """罫線の表を {'header': [cells] | None, 'rows': [[cells], ...]} にする。表として読めなければ None。"""
    if any(_OPEN_BORDER_RE.match(line) for line in lines):
        # 外枠のない表は、外枠を補ってから読む
        lines = ['|' + ('-' if _OPEN_BORDER_RE.match(line) else line) + '|' for line in lines if line.strip()]
        return _parse_closed(lines, is_open=True)
    return _parse_closed(lines)


def _parse_closed(lines: list[str], is_open: bool = False) -> dict | None:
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
        if is_open and len(body) >= 3:
            # 外枠のない表で罫線が何本もあるときは、罫線が項目の区切りである
            return [_merge(group)]
        if one_row_per_block:
            return [_merge(block) for block in _blocks(group)]
        if _is_centered(group):
            return [_merge(group)]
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
    if is_open and len(groups) >= 2:
        # 外枠のない表は上端の罫線が省かれることがあるので、最初の罫線より上を見出しとする
        header = _merge(groups[0])
        groups = groups[1:]
    # 表の先頭が罫線で、最初のまとまりの後にも罫線があり、さらに続きがあれば、最初のまとまりを見出しにする
    elif len(groups) >= 2 and boundaries and boundaries[0] == 0 and 1 in boundaries:
        first = to_rows(groups[0])
        if len(first) == 1:
            header = first[0]
            groups = groups[1:]
    rows = [r for g in groups for r in to_rows(g)]
    if not rows:
        return None
    return {'header': header, 'rows': rows}


def _open_table_end(lines: list[str], start: int) -> int:
    """start 行目から始まる外枠のない表の終わり（次の行の番号）を返す。表でなければ start を返す。"""
    if not lines[start].strip():
        return start
    ncol = None
    for line in lines[start:]:
        if _OPEN_BORDER_RE.match(line):
            ncol = line.strip().strip('+').count('+') + 1
            break
        if '|' not in line:
            return start
    if ncol is None:
        return start

    end = start
    n_border = n_content = 0
    i = start
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            # 改ページの跡の空行は、続きが同じ列数の罫線から始まるときだけ表の途中とみなす
            following = next((l for l in lines[i:] if l.strip()), '')
            if not _OPEN_BORDER_RE.match(following):
                break
            i += 1
            continue
        if _OPEN_BORDER_RE.match(line):
            if line.strip().strip('+').count('+') + 1 != ncol:
                break
            n_border += 1
        elif line.count('|') == ncol - 1:
            n_content += 1
        else:
            break
        i += 1
        end = i
    return end if n_border and n_content >= 2 and parse_table(lines[start:end]) else start


def _with_notes(lines: list[str], edge: int) -> list[str] | None:
    """表の左右の外に注記がある行を、注記を列に加えた表の行にする。表でなければ None。"""
    ncol = None
    rows: list[tuple[str, list[str], str] | None] = []
    for line in lines:
        lead, rest = line[:edge].strip(), line[edge:].rstrip()
        if re.match(r'^[+|][-=+|:\s]*$', rest) and ('-' in rest or '=' in rest):
            if lead:
                return None
            rows.append(None)
            continue
        if rest[0] != '|' or '|' in lead:
            return None
        cells = rest[1:].split('|')
        if ncol is None:
            ncol = len(cells)
        if len(cells) != ncol:
            return None
        rows.append((lead, cells[:-1], cells[-1].strip()))
    contents = [r for r in rows if r]
    # 罫線のない縦線だけの並びは、シーケンス図などの一部とみなす
    if len(contents) < 2 or len(contents) == len(rows) or ncol < 3:
        return None
    has_lead = any(r[0] for r in contents)
    has_trail = any(r[2] for r in contents)
    result = []
    for r in rows:
        if r is None:
            result.append('|-|')
            continue
        cells = ([r[0]] if has_lead else []) + r[1] + ([r[2]] if has_trail else [])
        result.append('|' + '|'.join(cells) + '|')
    return result if parse_table(result) else None


def split_segments(text: str) -> list[tuple[str, list[str]]]:
    """訳文を ('pre', 行) と ('table', 行) のまとまりに分ける。"""
    segs: list[tuple[str, list[str]]] = []
    lines = text.split('\n')

    def push(kind: str, block: list[str]) -> None:
        if kind == 'pre' and segs and segs[-1][0] == 'pre':
            segs[-1][1].extend(block)
        elif block:
            segs.append((kind, block))

    done = 0   # ここまでの行は segs に入れた
    i = 0
    while i < len(lines):
        end = _open_table_end(lines, i)
        if end > i:
            push('pre', lines[done:i])
            push('table', lines[i:end])
            done = i = end
            continue
        if not _is_table_line(lines[i]):
            i += 1
            continue
        j = i
        while j < len(lines) and _is_table_line(lines[j]):
            j += 1
        # 表の左端の縦線が前後の行にも続いていれば、注記の付いた表か、図の一部である
        edge = len(lines[i]) - len(lines[i].lstrip())
        top, bottom = i, j
        while top > done and lines[top - 1][edge:edge + 1] in ('|', '+'):
            top -= 1
        while bottom < len(lines) and lines[bottom][edge:edge + 1] in ('|', '+'):
            bottom += 1
        extended = (top, bottom) != (i, j)
        # 上下に左端が「:」や波線の行が続くものは、可変長の欄を持つパケットの図などである
        around = [lines[k][edge:edge + 1] for k in (top - 1, bottom) if 0 <= k < len(lines)]
        is_figure = extended and any(c and c in ':~\\/' for c in around)
        noted = _with_notes(lines[top:bottom], edge) if extended and not is_figure else None
        if not noted and (j - i < 2 or not parse_table(lines[i:j])):
            i = j
            continue
        if not extended:
            push('pre', lines[done:i])
            push('table', lines[i:j])
        else:
            push('pre', lines[done:top])
            if noted:
                pad = ' ' * edge
                push('table', [pad + line for line in noted])
            else:
                push('pre', lines[top:bottom])
        done = i = bottom
    push('pre', lines[done:])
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
