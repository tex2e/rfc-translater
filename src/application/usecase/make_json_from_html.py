# ------------------------------------------------------------------------------
# PullReqで修正されたHTMLをJSONに反映するためのプログラム
# ------------------------------------------------------------------------------

import sys
import textwrap
from pprint import pprint
from bs4 import BeautifulSoup  # pip install beautifulsoup4
from ...domain.valueobject.rfc import IRfc, Rfc, RfcJsonElem
from ...infrastructure.repository.rfcjsontransrepository import IRfcJsonTransRepository
from ...infrastructure.repository.rfchtmlrepository import IRfcHtmlRepository
from ...domain.services.rfcutils import RfcUtils
from .reference_list import restore_text


def make_json_from_html(rfc: IRfc,
                        rfc_html_repo: IRfcHtmlRepository,
                        rfc_json_trans_repo: IRfcJsonTransRepository) -> None:
    """HTMLからJSONへ変換する"""

    assert isinstance(rfc, IRfc)
    assert isinstance(rfc, Rfc)  # Draft版以外のみ対応
    assert isinstance(rfc_html_repo, IRfcHtmlRepository)
    assert isinstance(rfc_json_trans_repo, IRfcJsonTransRepository)

    # RFCデータ(HTML)の読み込み
    html_text = rfc_html_repo.find(rfc)

    # 保存用JSONの構造
    data = {
        RfcJsonElem.TITLE: { RfcJsonElem.Title.TEXT: "", RfcJsonElem.Title.JA: "" },
        RfcJsonElem.NUMBER: 0,
        RfcJsonElem.CREATED_AT: str(RfcUtils.get_now()),
        RfcJsonElem.UPDATED_BY: "",
        RfcJsonElem.CONTENTS: []
    }

    soup = BeautifulSoup(html_text, "html.parser")
    # print(html_text)

    # 英語タイトル
    data[RfcJsonElem.TITLE][RfcJsonElem.Title.TEXT] = soup.find('title').text.replace(" 日本語訳", "")
    # 日本語タイトル
    data[RfcJsonElem.TITLE][RfcJsonElem.Title.JA] = soup.find(class_="title_ja").find("strong").text

    # RFC番号
    data[RfcJsonElem.NUMBER] = RfcUtils.get_rfc_number_int(data[RfcJsonElem.TITLE][RfcJsonElem.Title.TEXT])
    print(f"[*] RFC: {data[RfcJsonElem.NUMBER]}")

    # 更新者
    data[RfcJsonElem.UPDATED_BY] = soup.find(class_="updated_by").text.replace("翻訳編集 : ", "")
    print(f"[*] 更新者: {data[RfcJsonElem.UPDATED_BY]}")

    # 各段落
    for row in soup.find_all(class_='row'):
        # 各段落情報の新規作成
        row_data = {}

        # 要素数チェック
        texts = list(row.find_all(class_='text'))
        if len(texts) <= 0:
            continue

        # 対訳目次は表示用の派生データ。日本語側をrawのjaへ逆輸入しない。
        # 原文専用要素から、空白・改行・indentをそのまま復元する。
        if 'toc-source' in texts[0].get('class', []):
            toc_data = {
                RfcJsonElem.Contents.TEXT: texts[0].get_text(),
                RfcJsonElem.Contents.JA: '',
                RfcJsonElem.Contents.INDENT: int(texts[0]['data-indent']),
                RfcJsonElem.Contents.RAW: True,
                RfcJsonElem.Contents.TOC: True,
            }
            # 改ページで分かれていた目次をまとめた段落は、旧段落のアンカーを持つ
            toc_merged = len(row.find_all(class_='paragraph-anchor'))
            if toc_merged:
                toc_data[RfcJsonElem.Contents.MERGED_PARAGRAPHS] = toc_merged
            data[RfcJsonElem.CONTENTS].append(toc_data)
            continue

        tag_name = texts[0].name
        front_heading = 'front-heading' in row.get('class', [])

        # インデント
        row_data[RfcJsonElem.Contents.INDENT] = 0

        if row.get('data-list-continuation') == 'true':
            row_data[RfcJsonElem.Contents.LIST_CONTINUATION] = True
        merged_count = len(row.find_all(class_='paragraph-anchor'))
        if merged_count:
            row_data[RfcJsonElem.Contents.MERGED_PARAGRAPHS] = merged_count

        # 文章のとき、indent-N というクラス名から、インデントレベル N を取得する
        if tag_name in ('p', 'dl') or front_heading:
            for class_ in texts[0].attrs.get('class'):
                if class_.startswith('indent-'):
                    row_data[RfcJsonElem.Contents.INDENT] = int(class_.replace('indent-', ''))
                    break

        # 英文 (en)
        row_data[RfcJsonElem.Contents.TEXT] = _paragraph_text(texts[0])

        # 等幅の対訳 (mono) のとき、原文と訳文の行・インデントをそのまま取得する
        if 'mono-row' in row.get('class', []):
            en_data = texts[0].text.rstrip().strip("\n")
            dedent_en = textwrap.dedent(en_data)
            diff = len(en_data.split("\n")[0]) - len(dedent_en.split("\n")[0])
            ja_data = texts[1].text.rstrip().strip("\n") if len(texts) >= 2 else ""
            ja_lines = [line[diff:] if line[:diff].strip() == '' else line.lstrip() for line in ja_data.split("\n")]
            row_data[RfcJsonElem.Contents.INDENT] = diff
            row_data[RfcJsonElem.Contents.TEXT] = dedent_en.strip('\n')
            row_data[RfcJsonElem.Contents.JA] = "\n".join(ja_lines).strip('\n')
            row_data[RfcJsonElem.Contents.MONO] = True
            data[RfcJsonElem.CONTENTS].append(row_data)
            continue

        # 図表のとき、各要素を HTML から取得する
        if texts[0].name == 'pre':
            # 翻訳なしフラグ
            row_data[RfcJsonElem.Contents.RAW] = True
            # インデント
            indent_data = texts[0].text.strip("\n")
            dedent_data = textwrap.dedent(indent_data)
            diff = len(indent_data.split("\n")[0]) - len(dedent_data.split("\n")[0])
            row_data[RfcJsonElem.Contents.INDENT] = diff
            row_data[RfcJsonElem.Contents.TEXT] = dedent_data.strip('\n')
            # 目次フラグ
            if 'toc' in texts[0].attrs.get('class'):
                row_data[RfcJsonElem.Contents.TOC] = True
            # 翻訳文
            row_data[RfcJsonElem.Contents.JA] = ""

        # 見出しのとき、見出しフラグをTrueにする
        if tag_name in ('h2', 'h5') and row.has_attr('data-toc-heading-indent'):
            row_data[RfcJsonElem.Contents.INDENT] = int(row['data-toc-heading-indent'])
        elif tag_name in ('h2', 'h5') and not front_heading:
            row_data[RfcJsonElem.Contents.SECTION_TITLE] = True
            if row.get('data-preserve-paragraph-numbering') == 'true':
                row_data[RfcJsonElem.Contents.PRESERVE_PARAGRAPH_NUMBERING] = True

        # 翻訳文 (ja)
        if len(texts) >= 2:
            row_data[RfcJsonElem.Contents.JA] = _paragraph_text(texts[1])

        # HTMLに翻訳文が無い（消えてしまった）場合は、空文字を追加する
        if not (RfcJsonElem.Contents.JA in row_data):
            row_data[RfcJsonElem.Contents.JA] = ""

        # 各段落情報の追加
        data[RfcJsonElem.CONTENTS].append(row_data)

    # pprint(data)

    # RFCデータ(JSON)の書き込み
    rfc_json_trans_repo.save(rfc, data)


def _paragraph_text(element) -> str:
    """段落の文字列。<dl> で表示した参考文献は、ラベルと本文をつないで1つの文字列に戻す"""
    if element.name == 'dl':
        return restore_text(element)
    # 段落内の改行を元に戻す（make_html の my_replace_filter の逆変換）
    for br in element.find_all('br'):
        br.replace_with('\n' if 'line' in br.get('class', []) else '\n\n')
    return element.text.strip()


if __name__ == '__main__':
    rfc_number = Rfc(sys.argv[1])
    make_json_from_html(rfc_number)
