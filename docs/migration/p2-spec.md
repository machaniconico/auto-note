# P2 SPEC: チェック系(quality / inspect / review / publish_ready / meta / images)

等級は R2。完了条件(計画書): 同じ記事に対して、レポートの text が Tkinter 版と一致する。

## 1. 方針

- **Tk 版と同じ文字列を返す。** サイドカーは gui.py と同じ整形関数(`format_*`)を同じ引数で呼び、その戻り値を `text` として返す。`include_private` は既定の True のままにする。
- **gui.py にしかない判定は `src/auto_note/api/services/checks.py` に純粋関数として切り出す。** 対象は通知の重要度、レビューの並べ順と空のときの文言、publish_ready の「次の操作」の対応表、メタ編集の手順。gui.py はこの段階では書き換えない(strangler の差し替えは P7 の前に行う)。そのため切り出した関数は、gui.py の該当メソッドと**同じ入力で同じ出力になること**をテストで固定する。
- 書き込みを伴うメソッドは P1 と同じ規則に従う。対象は `publishReady.mark`、`publishReady.generateHelper`、`articles.updateMeta`、`images.insert`、`images.setCover`。規則は次の 5 つ。
  - `lock` を取る。
  - `baseHash` で衝突を検出する。対象は記事ファイルを書き換えるメソッドだけ。
  - 4 MiB の上限を書く前に確かめる。対象は記事ファイル(テキスト)の書き込みだけで、`images.insert` がコピーする画像には上限をかけない(Tk 版と同じ。スマホの写真は 4 MiB を超えることが多い)。
  - 書く前に履歴リビジョンを作る。ラベルは Tk 版と同じで、`before-meta` と `before-cover` を使う。`mark` も `set_article_status` で書き換えるので、`before-status` で作る。
  - リンク経由の読み書きを拒否する(P1 の `articles_directory` と P03 / L05 に合わせる)。
- ブラウザを開く処理(`open_helper`)は P2 に含めない。`runNext` が「ヘルパーを開く」を返したら、画面側が `openPath` で開く(Rust の許可範囲に `.auto-note/publish-ready/*.html` と `.auto-note/helpers/*.html` を足す)。
- どのメソッドもジョブにはせず、同期で返す。例外として、`quality.run` は実測で 2 秒を超えたら P3 のジョブ基盤に回し、P2 では同期のまま実測値を記録する。

## 2. メソッド(`docs/migration/ipc-protocol.md` §4 に P2 として追記する)

params はすべて `extra="forbid"`、`strict=True`。`path` は P1 と同じく articles 直下の `.md` の相対パスとする。

| メソッド | params | result | 呼ぶ関数(Tk 版と同じ) |
|---|---|---|---|
| `quality.run` | なし | `{text, level, counts:{ok,warn,fail}}` | `run_quality_checks(project)` → `format_quality_report` |
| `check.article` | `{path}` | `{text, level, ok}` | `inspect_article` → `format_reports([r])` |
| `check.all` | なし | `{text, level, count}` | `inspect_path(articles, pattern, append_tags)` → `format_reports` |
| `review.article` | `{path}` | `{text, level, item}` | `review_article` → `format_review_report([r])` |
| `review.all` | なし | `{text, level, items:[…]}`(並べ順は Tk 版と同じ) | `review_path` → 並べ替え → `format_review_report` |
| `review.improvementPlan` | `{path}` | `{text, level, ready}` | `build_improvement_plan` → `format_improvement_plan` |
| `review.actionPlan` | なし | `{text, level}` | `build_action_plan(project)` → `format_action_plan` |
| `publishReady.check` | `{path, helper?: bool=false}` | `{text, level, verdict, items:[{name,status,label,next}], helperAbsPath?}` | `run_publish_ready(..., smoke_helper=helper, mark_ready=False)` → `format_publish_ready_report` |
| `publishReady.list` | なし | `{items:[{path,title,verdict,level}]}` | 各記事に `run_publish_ready(smoke_helper=False)` |
| `publishReady.generateHelper` | `{path}` | `publishReady.check` と同じ、`helperAbsPath` 必須 | `smoke_helper=True` |
| `publishReady.mark` | `{path, baseHash}` | `{text, level, newHash}` | `mark_ready=True`(書く前に履歴 `before-status`) |
| `publishReady.runNext` | `{path}` | `{action:{id, params}}` | 切り出した「次の操作」の対応表 |
| `publishReady.queue` | なし | `{text, level}` | `build_publish_queue` → `format_publish_queue_report` |
| `articles.updateMeta` | `{path, baseHash, title, summary, tags:string, cover}` | `{newHash}` | 履歴 `before-meta` → `update_article_metadata(path, title.strip(), summary, parse_tags(tags), cover)` |
| `images.check` | `{path}` | `{text, level, missing}` | `collect_article_images` → `format_image_report` |
| `images.checkAll` | なし | `{text, level}` | `inspect_images_path` → `format_image_report` |
| `images.insert` | `{path, sourceAbsPath, altText, optimize?: bool}` | `{markdown, relativePath}` | `import_image_for_article`(optimize の既定値と max_width / quality は settings から) |
| `images.setCover` | `{path, baseHash, relativePath}` | `{newHash}` | 履歴 `before-cover` → `set_article_cover` |

- `level` は `"success" | "info" | "warning" | "error"`。gui.py の `*_notify_level` を切り出した関数で決める。
- 記事がない場合の `ArticleError` は、P1 と同じく `validation/no_articles` にする。`check.all` と `images.checkAll` で Tk 版がポップアップを出す場面がこれにあたる。
- `images.insert` はエディタに挿入しない。返した `markdown` を画面側がカーソル位置に入れ、エディタを未保存の状態にする(Tk 版と同じ)。
- `images.insert` の `sourceAbsPath` は、ユーザーがファイル選択で選んだ任意の場所でよい。親フォルダがリンクやジャンクションでも構わない(読むだけなので)。書き込み先はプロジェクト内(`import_image_for_article` が決める場所)に限り、書き込み先側のリンクは拒否する。画像でないファイルや存在しないファイルは validation にする。
- `publishReady.check {helper:true}` と `generateHelper` でヘルパーの書き込みに失敗した場合は、Tk 版と同じく RPC エラーにせず、レポートの「投稿ヘルパー」項目を NG にして返す。
- `publishReady.runNext` は Tk 版の `run_selected_publish_ready_action` と同じ分岐を返す。ヘルパーを開く(`openHelper`)のは Tk 版が `open_helper()` を呼ぶ場面だけで、Tk 版がレポートを表示する場面は `showReport` を返す。
- 読み取り専用のチェック(inspect・images・review・quality)は、画像参照の存在確認で `OSError`(`NotADirectoryError`、Windows の不正な文字による WinError 123 など)が出ても io エラーにせず、Tk 版と同じく「画像が見つからない」として扱う。

## 3. 受け入れ基準(テスト名に 1 対 1 で対応させる)

テストファイルは `tests/api/test_p2_checks.py`(サイドカー)、`tests/api/test_p2_services.py`(切り出した関数)、`app/web/src/features/checks/*.test.tsx`(画面)。

### 文字列の一致(完了条件)

テスト用プロジェクトは `tests/api/` の既存 fixture の作り方に倣う。記事は 3 件で、内訳は「完成した記事」「タイトルが空で本文の短い記事」「存在しない画像を参照する記事」とする。

- `test_text_parity_<method>`: 上の表の text を返すメソッドについて、同じ fixture に対して、RPC の `text` と、gui.py と同じ関数を同じ引数で直接呼んだ戻り値が完全に一致する。対象のメソッドは `quality.run`、`check.article`、`check.all`、`review.article`、`review.all`、`review.improvementPlan`、`review.actionPlan`、`publishReady.check`、`publishReady.queue`、`images.check`、`images.checkAll`。日時など実行ごとに変わる部分があれば、両方を同じ時刻に固定して比べる。

### 切り出した判定(gui.py との一致)

- `test_notify_level_matches_gui_<name>`: 次の各関数について、gui.py のメソッドと切り出した関数に同じ入力の組(少なくとも各分岐を 1 回ずつ)を与え、同じ値になる。gui.py 側は Tk を起動せず、メソッドを未束縛の関数として呼ぶか、ロジックを写した期待表で比べる。
  - `_improvement_plan_notify_level`
  - `_action_plan_notify_level`
  - `_publish_ready_notify_level`
  - quality の重要度
  - inspect の重要度
  - review の重要度
  - images の重要度
  - publish queue の重要度
- `test_review_sort_matches_gui`: 並べ順は `(ready, not needs_fix, score, title)` で、Tk 版と同じ。0 件のときの text は「記事レビュー対象がありません。」。
- `test_publish_ready_next_action_table`: `run_selected_publish_ready_action` の分岐を、`item.name` から `{id, params}` への対応表として固定する。全分岐と、未知の名前の場合を含める。
- `test_publish_ready_verdict_summary_label_match_gui`: `_publish_ready_verdict`、`_publish_ready_summary`、`_publish_ready_item_label` が Tk 版と同じ文字列を返す。

### 書き込み

- `test_update_meta_creates_revision_then_updates`: `history.list` に `before-meta` が 1 件増え、frontmatter が更新され、本文がバイト単位で変わらない。
- `test_update_meta_conflict`: 古い `baseHash` では `conflict` になり、ファイルも履歴も変わらない。
- `test_update_meta_empty_title_rejected`: title が空白だけなら validation になり、何も書かない。
- `test_mark_ready_sets_status_with_revision`: status が `ready` になり、履歴 `before-status` が 1 件増える。古い baseHash なら conflict になる。
- `test_generate_helper_writes_inside_project`: `helperAbsPath` がプロジェクトの `.auto-note/publish-ready/` 配下にある。
- `test_images_insert_copies_and_returns_markdown`: 返る `markdown` と `relativePath` が `import_image_for_article` と同じで、コピー先がプロジェクト内にある。記事ファイルは変わらない。
- `test_images_insert_rejects_non_image_and_missing`
- `test_set_cover_creates_revision`: 履歴 `before-cover` が 1 件増え、cover が設定される。古い baseHash なら conflict になる。
- `test_p2_write_methods_reject_symlinks`: 書き込み系の 5 メソッドについて、記事ファイルがリンクの場合と `.auto-note` がリンクの場合に `validation/symlink` を返し、外部に何も書かない。
- `test_p2_write_methods_size_limit`: 記事ファイルを書き換えるメソッド(`updateMeta`、`mark`、`setCover`)で、書いた結果が 4 MiB を超える場合は `too_large` になり、何も書かない。
- `test_images_insert_large_image_allowed`: 5 MiB の画像を optimize なしで挿入できる。
- `test_checks_tolerate_bad_image_refs`: 本文に `![x](a.md/x.png)` を持つ記事があっても、`check.article`、`check.all`、`quality.run`、`images.checkAll`、`review.all` が成功し、text が Tk 版の関数を直接呼んだ結果と一致する。
- `test_generate_helper_failure_reported_as_ng`: ヘルパーの書き込み先が書けない場合に、RPC エラーにならず「投稿ヘルパー」項目が NG になる。
- `test_text_parity_respects_settings`: `append_tags_by_default=False` と既定以外の `article_glob` の設定で、text の一致を確かめる。

### 共通

- `test_p2_params_strict`: 余分な params、型違い、`..` を含む path、絶対パスは -32602 か validation になる。
- `test_p2_no_articles`: `check.all`、`review.all`、`images.checkAll`、`publishReady.list` は、記事が 0 件なら Tk 版と同じ扱いになる。Tk 版が空の text を出す場面なら同じ text を返し、ポップアップを出す場面なら `validation/no_articles` を返す。
- `test_quality_run_timing_recorded`: 3 件の fixture で `quality.run` の所要時間を測って出力する(合否には使わない)。
- `check_parity.py --phase P2` が exit 0 になる。UI だけで完結する行(TreeviewSelect のイベント 3 行、`open_selected_review_article_editor`、`_set_check_text`)は、画面で実装すれば done、そうでなければ理由を付けて dropped にする。

### 画面(`app/web/src/features/checks/`)

- 「チェック」画面を 1 つ追加する。各ボタンは parity の label のとおりにする。結果の text は等幅フォントでそのまま表示する(整形し直さない)。`level` に応じて通知の色を変える。
- 記事画面には次のボタンを置く: 選択記事チェック、改善プラン、画像チェック、画像挿入、メタ編集、publish_ready、公開準備 OK にする。
- テスト:
  - `checks page shows report text verbatim`: 改行と空白を保ったまま、等幅で表示する。
  - `level maps to notify tone`
  - `meta edit dialog validates title and sends baseHash`
  - `image insert puts markdown at cursor and marks dirty`
  - `publish ready next action dispatches`: `runNext` の各 id ごとに画面の動作が決まる。ヘルパーを開く場合は `openPath` を呼ぶ。
  - `conflict on meta edit shows reload guidance`
- mock.ts に P2 の全メソッドを足す。mock が本物と合わせるのは **params の検査、result の形、エラーの kind / reason** だけにする。レポートの文言や判定(NG かどうか)まで本物と一致させることは求めない。mock はブラウザでの開発と単体テスト用で、本物との一致は下の E2E で確かめる。
- E2E(`app/e2e/p2-*.spec.ts`、本物のサイドカー)を 3 本足す。
  - `e2e_p2_check_article_text`: 記事画面の「選択記事チェック」で表示された text が、同じ記事に対する Tk 版の関数の戻り値と一致する。期待値は、テストの中でサイドカーと同じ Python から直接取る。
  - `e2e_p2_meta_edit_roundtrip`: メタ編集でタイトルと複数行の要約とタグを変えると、ディスク上の frontmatter が更新され、本文が変わらず、履歴に `before-meta` が 1 件増える。
  - `e2e_p2_mark_blocked`: 予約日時のない `scheduled` の記事で「公開準備OKにする」を押すと、ファイルが変わらず、NG のレポートが表示される。

## 4. やらないこと

- gui.py の書き換え(strangler の差し替え)。
- ブラウザでの公開、ログイン、予約公開。これらは P3 で扱う。
- quality の中身や整形関数の文言を変えること。
- 画像の最適化処理そのものを変えること。
