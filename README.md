# 御手洗グループのホームページ

- 公開先: https://mitarai.qc.ee.es.osaka-u.ac.jp/
- 管理: mitarailab organization
- Qubit Factory 日本語版: https://mitarailab.github.io/the-qubit-factory-jp/

`main` に変更をpushすると、GitHub ActionsがJekyllでビルドしてGitHub Pagesへ公開します。

## 論文の自動更新

`Update Publications` は毎日 9:17（日本時間）に実行予定です。
ResearchMap の論文一覧とニュースに変更があれば、まとめて1回のコミットで
`main` に push し、Pages の公開処理を呼び出します。
変更がないときは再公開しません。手動で再取得するには Actions の
`Update Publications` を `main` で実行します。公開だけをやり直す場合は
`Deploy research group website` を実行します。
更新にはリポジトリの `GITHUB_TOKEN` を使い、個人のSSH鍵は必要ありません。

プレプリントは arXiv ID、査読論文は DOI ごとに1件ずつニュースを作ります。
同じ題名でも査読誌への掲載は別途告知します。巻・ページが未登録の場合は
その項目を省きます。公開日が年月までの新着論文は一覧にだけ載せ、
日付が確定したときにニュースを作ります。解説・総説は一覧のみです。

ResearchMapのメンテナンスや一時的な接続障害時は最大3回再試行し、
取得できなければ既存の論文一覧・ニュースを保持して更新を見送ります。
実行サマリーに理由を残し、翌日の定期実行で再取得します。
不正なJSONや想定外のデータ形式は、引き続きエラーとして検出します。

ローカルでの検証には Python 3.9 以上、Bash、curl、jq を使います。
リポジトリ直下で `python3 -B -m unittest discover -s .github/scripts -v` を実行すると
通信なしでテストできます。`python3 .github/scripts/update_publications.py` は
実データを取得して `publications.md` と `_posts/` を更新します。自動で push はしません。

## ページの編集

Jekyllの [Minima](https://github.com/jekyll/minima) をベースにしています。
ニュースは `_posts/` 以下に新しいMarkdownファイルを作成します。
主な静的ページは `index.md`（トップ）、`about.md`（研究内容）、
`publications.md`（論文一覧）、`members.md`（メンバー）、`archive.md`（教材など）です。
論文自動更新の元データは [ResearchMap](https://researchmap.jp/kosuke-mitarai) です。

## 大学ドメインへの切り替え

大学ドメインのDNSを切り替えるまでは、旧リポジトリ
`kosukemtr/kosukemtr.github.io` と旧Qubit Factoryリポジトリの公開を維持します。
今後の開発はorganization側で行います。

切り替え時は、旧HPの独自ドメイン設定・所有確認を確認して移行し、
このリポジトリのPages設定に `mitarai.qc.ee.es.osaka-u.ac.jp` を登録します。
大学側DNSのCNAMEを `mitarailab.github.io` に変更し、HTTPSを確認します。
`_config.yml` の `url` とQubit Factory READMEの公開URLも更新します。
既存のプロジェクトサイトはorganization側の同名リポジトリに揃えてから切り替えます。
