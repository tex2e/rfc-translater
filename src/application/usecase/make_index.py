# ------------------------------------------------------------------------------
# トップページを作成するためのプログラム
# ------------------------------------------------------------------------------

import hashlib
import os
from pathlib import Path
from mako.lookup import TemplateLookup
from ...domain.services.rfcfile import RfcFile
from ...infrastructure.repository.rfchtmlrepository import IRfcHtmlRepository
from ...infrastructure.repository.indexhtmlrepository import IIndexHtmlRepository


# 一覧に表示するRFCステータスの略称（html/index.js と master.css でも同じ略称を使う）
RFC_STATUS_CODES = {
    'Internet Standard': 'IS',
    'Draft Standard': 'DS',
    'Proposed Standard': 'PS',
    'Best Current Practice': 'BCP',
    'Informational': 'INF',
    'Experimental': 'EXP',
    'Historic': 'HIS',
}


def make_index(index_html_repo: IIndexHtmlRepository,
               rfc_html_repo: IRfcHtmlRepository) -> None:
    """トップページ作成"""

    assert isinstance(index_html_repo, IIndexHtmlRepository)
    assert isinstance(rfc_html_repo, IRfcHtmlRepository)

    print(f'[*] make_index()')

    files = rfc_html_repo.findall()

    # 一覧でステータスの表示・絞り込みと、廃止されたRFCの区別をするための情報
    statuses = {}
    if os.path.isfile(RfcFile.OUTPUT_HTML_RFC_LIST_JSON_FILE):
        statuses = RfcFile.read_json_file(RfcFile.OUTPUT_HTML_RFC_LIST_JSON_FILE)

    titles_ja = {}
    if os.path.isfile(RfcFile.OUTPUT_HTML_RFC_TITLE_JSON_FILE):
        titles_ja = RfcFile.read_json_file(RfcFile.OUTPUT_HTML_RFC_TITLE_JSON_FILE)

    mylookup = TemplateLookup(directories=["./"], input_encoding='utf-8', output_encoding='utf-8')
    mytemplate = mylookup.get_template(RfcFile.TEMPLATE_HTML_INDEX)
    # 一覧の構造を変えたときに古い検索処理やスタイルが使われるのを防ぐ。
    assets = Path(RfcFile.OUTPUT_HTML_INDEX_FILE).parent
    version = hashlib.sha256()
    for filename in ('index.js', 'master.css'):
        version.update((assets / filename).read_bytes())
    output = mytemplate.render_unicode(ctx={'files': files}, is_draft=False,
                                       asset_version=version.hexdigest()[:12],
                                       statuses=statuses, titles_ja=titles_ja,
                                       status_codes=RFC_STATUS_CODES)

    # HTMLファイル出力
    index_html_repo.save(output)
