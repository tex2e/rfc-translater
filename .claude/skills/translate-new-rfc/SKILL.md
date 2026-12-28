---
name: translate-new-rfc
description: 未翻訳の最新RFCを1件選び、取得・翻訳（rfc-translator サブエージェント）・検証・要約作成・対訳HTML生成・PR作成までを行う定例作業の手順。定期実行のルーティンから、または「新しいRFCを翻訳して」と依頼されたときに使う。引数にRFC番号を渡すと、そのRFCを対象にする。
---

# 最新RFCの翻訳（定例作業）

未翻訳のRFCを1件翻訳し、対訳HTMLを生成してPRを作成します。

## 実行モード

- 全工程を確認なしで最後まで実行します。途中で「進めてよいか」を尋ねません。
- 1回の実行で翻訳するRFCは1件です。
- `main` へ直接pushしません。成果は必ずブランチとPRで提出します。
- 途中で継続できない問題が起きたら、中途半端な成果をpushせず、何が起きたかを報告して終了します。

## 1. 準備

```sh
python3 -c "import requests, lxml, bs4, mako, xml2rfc" || pip install -r requirements.txt
git fetch origin
```

作業は最新の `origin/main` を起点にします。

## 2. 翻訳対象の選定

引数でRFC番号が指定されていれば、そのRFCを対象にします。指定がなければ次の手順で選びます。

```sh
python3 main.py --list-untranslated --begin 9000     # 未翻訳のRFC番号（昇順）
git ls-remote --heads origin 'claude/translate-rfc*'  # 翻訳済みでPRが未マージのもの
```

- 未翻訳の一覧から、`claude/translate-rfcN` というブランチがすでにリモートにある番号を除きます（PRがマージ待ちのRFCを重複して翻訳しないため）。
- 残った中で最も番号の小さいRFCを対象 `N` とします。
- 対象がなければ、翻訳はせずに「12. 翻訳対象がないときの状態の更新」だけを行って終了します。

対象が決まったら、作業ブランチを作成します。

```sh
git switch -c claude/translate-rfcN origin/main
```

## 3. 取得と作業ファイルの作成

```sh
python3 main.py --rfc N --fetch
python3 main.py --rfc N --trans-prepare
```

- `--fetch` が `RFCNotFound` になったとき（本文がまだ公開されていないなど）は、そのRFCを飛ばして次の候補で「2.」からやり直します。3件続けて取得できなければ報告して終了します。
- `--trans-prepare` の出力の `batches` が、翻訳を依頼する単位（段落番号の範囲）です。

## 4. タイトルの翻訳と用語表の作成

サブエージェントは担当範囲しか読まないため、RFC全体で訳語がぶれないように、先に用語表を作ります。

1. 冒頭（概要・導入・用語定義の節まで）を読みます。

   ```sh
   python3 main.py --rfc N --trans-export --offset 0 --limit 60
   ```

2. このRFCで繰り返し使われる用語とその訳語を、用語表としてレポジトリの外（一時ディレクトリ）に書き出します（例: `$TMPDIR/rfcN/glossary.md`）。
   - `AGENTS.md` の「9. 用語集」にある語は、その訳語をそのまま載せます。
   - プロトコルの識別子（フィールド名・メッセージ名・略語）は訳さず原文表記のまま使う語として載せます。
   - すでに翻訳済みの関連RFC（このRFCが更新・廃止するRFCなど）が `data/` にあれば、その訳語に合わせます。
3. タイトルを翻訳して適用します。`title_ja` は「RFC N - 」で始め、体言止めにします。

   ```json
   {"title_ja": "RFC N - 日本語タイトル", "items": []}
   ```

   ```sh
   python3 main.py --rfc N --trans-import <上記JSONのパス>
   ```

## 5. 本文の翻訳（サブエージェント）

`batches` の1要素ごとに、`rfc-translator` サブエージェントを1つ起動します。同時に起動するのは4つまでとします。各サブエージェントには次を伝えます。

- RFC番号 `N`、担当範囲の `offset` と `limit`
- 用語表のパス
- 訳文の出力先パス（一時ディレクトリ。例: `$TMPDIR/rfcN/batch-<offset>.json`）

全サブエージェントの完了後に進捗を確認します。

```sh
python3 main.py --rfc N --trans-status
```

- `remaining` が0でなければ、残った `batches` について再度サブエージェントを起動します。
- サブエージェントが報告した「新たに決めた訳語」は用語表に追記し、同じ原語に複数の訳語が当てられていたら1つに統一します（修正は「7.」の方法で適用します）。

## 6. 確定とlint

```sh
python3 main.py --rfc N --trans-finish
python3 -m json.tool data/<帯>/rfcN-trans.json > /dev/null
python3 tools/lint_translation.py --rfc N --format text
```

- `E` で始まるコードは全て修正します。`W` は内容を確認して、訳文の誤りであれば修正します。
- lintの検出が0件になる（または残りが誤検知であると個別に確認できる）まで繰り返します。

## 7. 訳文のレビュー

lintは、原文と照合して機械的に判定できる違反しか検出しません。翻訳した本人とは別の目で、次の観点を確認します。

```sh
python3 main.py --rfc N --trans-export --include-translated --offset <offset> --limit <limit>
```

- **RFC2119キーワードを含む段落は全件**、原文と訳文を突き合わせます。
  - 併記した原語が、そのキーワードが掛かる述語の直後にあるか（別の文や前置きの文に付いていないか）
  - 規範強度が訳語と一致しているか、肯定・否定が反転していないか
  - 段落内の文が欠落していないか
- それ以外の段落は、訳文が原文より極端に短いもの、原文と同じ文字列のままのものを確認します。
- 識別子の表記が原文と一致しているか、用語表の訳語が全体で統一されているかを確認します。
- **`raw` の段落も全件、原文を見ます。** `S01.` 番号付きの擬似コードの手順や、コード中の英文コメントなど、英文の説明を含む段落は `raw` のままにせず `mono` に直し、コードは残して英文だけを原文と同じ行数で訳します（`W022` で検出されます）。この確認を省かないこと。
- **参考文献の項目（`[ラベル]` から始まる段落）も `raw` のままにしません。** 1件ずつ `mono` に直し、文献タイトルと日付を原文と同じ行数で訳します（AGENTS.md の3.を参照）。`raw` のままだと対訳が表示されません。英語の日付や "Work in Progress" が残っていると `W023` で検出されます。

修正は、修正する段落だけを入れたJSONを作り、確定後の翻訳ファイルに適用します。

```sh
python3 main.py --rfc N --trans-import <修正JSONのパス>
```

修正したら「6.」のlintとJSONの構文検証を再実行します。

### 確認事項は人に回さず、自分で解消する

翻訳中・レビュー中に「自信がない」「揺れている」「解釈を選んだ」と感じた箇所は、PRに書いて人に確認を頼まず、この工程の中で自分で判断して解消します。人が確認する作業を残さないことが目的です。

- **訳語の揺れ**（サブエージェント間で同じ原語の訳が分かれた、「第N節」と「N節」が混在した、など）: 該当語を翻訳ファイル全体で `grep` し、用語表と `AGENTS.md` の用語集に照らして1つに統一し、全箇所を直します。
- **原文の解釈が分かれる箇所**: 前後の段落と、そのRFCの他の節・参照先を読んで解釈を1つに決め、訳文に反映します。
- **RFC2119キーワードを含む段落**: 「7.」の方法で全件を突き合わせ、自分で直します。「全件は見ていない」という状態でPRを出しません。
- **著作権表示（Copyright 行）**: 検証の都合で日本語を含める必要があるため、「すべての権利を留保します」を補う現状の形で確定します。確認事項にしません。
- 直したら「6.」のlintとJSONの構文検証を再実行します。

原文にない情報が必要で、どうしても自分では決められないときだけ、その理由を添えてPR本文に書きます。

## 8. 要約の作成

スキル summarize-rfc（`.claude/skills/summarize-rfc/SKILL.md`）の「2.」〜「5.」の手順で、`data/<帯>/rfcN-summary.json` を作成します。

```sh
python3 main.py --rfc N --summary-check
```

## 9. HTMLの生成

```sh
python3 main.py --rfc N --make   # 対訳HTML
python3 main.py --fetch-status   # 廃止・更新の関係、WG、発行年月、Errata の一覧と内容
python3 main.py --make-all       # 全ページとトップページ（他ページからのリンク先を更新）
python3 -m unittest discover -s tests -p "test_*.py"
```

`html/rfcN.html` が生成されたこと、`git status` に意図しない変更がないことを確認します。
- `--fetch-status` は、翻訳対象以外のRFCの `data/<帯>/rfcNXXX-errata.json` も追加・更新・削除します。これは意図した変更です。
- それ以外の `data/` の変更（翻訳対象と無関係な `-trans.json` など）は意図しない変更です。

## 10. コミットとPR

```sh
git add data/<帯>/rfcN-trans.json data/<帯>/rfcN-summary.json html/
git add -A -- ':(glob)data/*/rfc*-errata.json'   # Errata の内容（削除されたファイルも含む）
git commit -m "翻訳: RFC N を追加"
git push -u origin claude/translate-rfcN
```

`main` 向けのPRを作成します（`gh pr create`、または利用できるGitHub連携のツール）。PRの本文には次を書きます。

- RFC番号と原題・邦題
- 対訳HTMLのプレビューURL（GitHub上で `html/rfcN.html` をレビューできるようにするため）
- 段落数（翻訳した段落数／全段落数）
- lintの最終結果（検出数。残したものがあれば、その理由）
- 原文が曖昧で解釈を選んだ箇所（段落番号と理由）
- 用語表（主要な訳語）

プレビューURLは、ブランチ名 `claude/translate-rfcN` と `html/rfcN.html` から次の形式で組み立てます。

```
https://htmlpreview.github.io/?https://raw.githubusercontent.com/tex2e/rfc-translater/refs/heads/claude/translate-rfcN/html/rfcN.html
```

PR本文の雛形は次のとおりです。

```markdown
## 翻訳したRFC
- RFC N - 原題
- 邦題: RFC N - 日本語タイトル

## 対訳HTMLのプレビュー
https://htmlpreview.github.io/?https://raw.githubusercontent.com/tex2e/rfc-translater/refs/heads/claude/translate-rfcN/html/rfcN.html

## 段落数
- 翻訳した段落 X / 全段落 Y（残りは図表・コードなどの raw 段落）

## lint
- `tools/lint_translation.py --rfc N`: 検出 0 件
- `unittest` OK、`--summary-check` OK

## 解釈を選んだ箇所（判断済みの記録）
- idx ...: 選んだ解釈と理由

## 主要な訳語
原語 / 訳語 / ...

人が確認したほうがよい箇所: 特になし（確認事項は「7.」で解消済み）。決められなかったものがあるときだけ、箇所と理由を書く。
```

PRを作成する手段がないときは、pushしたブランチ名を報告します。

## 11. 報告

翻訳したRFC、PRのURL、lintの結果を簡潔に報告します。確認事項は「7.」で解消済みなので、報告には書きません。決められずに残したものがあるときだけ、その箇所と理由を書きます。

## 12. 翻訳対象がないときの状態の更新

翻訳対象がない回も、廃止・更新の関係と Errata を最新にします。

```sh
git switch -c claude/update-status-$(date +%Y%m%d) origin/main
python3 main.py --fetch-status
python3 main.py --make-all
python3 -m unittest discover -s tests -p "test_*.py"
git add html/
git add -A -- ':(glob)data/*/rfc*-errata.json'
```

- `git diff --cached --quiet` で差分がなければ、ブランチを作っただけで終了します（pushもPRもしません）。
- 差分があれば `git commit -m "状態の更新: 廃止・更新の関係と Errata"` でコミットし、pushして `main` 向けのPRを作ります。PRの本文には、変更されたファイルの数と、新しく Errata が報告されたRFC（`html/data-rfc-errata/` の差分から読み取れるもの）を書きます。
- 報告は「翻訳対象なし」と、PRのURL（作らなかったときはその旨）です。
