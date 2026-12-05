# P1 SPEC: 記事の一覧・編集・保存・プレビュー・自動退避(サイドカー RPC)
リスク等級 **R3**(永続形式・並行処理・公開 API)。対象は `docs/migration/parity.csv` の phase=P1(32 行)。調査日 2026-12-05、ブランチ `feature/tauri-migration`。実装は含まない。
## 1. 採用案
- 保存は「内容ハッシュ(sha256)で競合を検出 → 変更があればリビジョン → `article.write_text_atomic`(`src/auto_note/article.py:129`)で書く」の 1 本道にし、書き込み系はプロセス内ロック 1 個で直列化する。mtime は同期ツールが内容を変えずに書き換えるため判定に使わず、表示用に返すだけにする。
- 既存の `article.py` / `history.py` / `autosave.py` / `workflow.py` / `scaffold.py` を呼ぶ薄い層にし、保存先・ファイル名・バイト列を Tkinter 版と同じにする。Tk 版と意図して変える点は §2 の D1〜D6 だけ。
- Markdown → HTML はフロント側で行う。Python 側の `preview.render` は未保存テキストからタイトル・本文・タグを取り出すだけにする(解釈を `article.py` の 1 か所に保つ)。
### 却下した案
| 案 | 却下理由 |
|---|---|
| mtime(`baseMtime`)で競合判定 | `st_mtime_ns` は JSON の数値で精度が落ちる。同期ツールや `os.utime` で内容が同じまま変わり、誤検出になる。FAT 系は 2 秒粒度で見逃す |
| 保存時に `force` フラグで上書き | 競合ダイアログで見た版と上書きする版がずれる。代わりに `details.currentHash` を `baseHash` にして再送させる |
| 無変更の保存では書かない | Tk 版は常に書き直す(`gui.py:5486`)。改行が混在したファイルで保存後のバイト列が Tk 版と変わる |
| Python 側で HTML を生成 | 依存は PyYAML だけで描画器がない(`pyproject.toml`)。打鍵ごとに IPC 往復が要る。サニタイズは結局フロントで要る |
| `history.revision_dir` の名前付けを直す | 履歴の保存先が変わり、既存の履歴が見えなくなる(データ移行になる)。API 層の絞り込み(D4)で足りる |
| 自動退避に baseHash などのメタ情報を付ける | 形式が Tk 版と変わる。Tk 版は本文だけの UTF-8 テキスト(`autosave.py:26`) |
| OSError を kind `internal` で返す | ファイルのロックや権限は想定内の失敗で、再試行できる。kind `io` を足す |
## 2. Tk 版から意図して変える点
| ID | 新しい挙動 | Tk 版の挙動(根拠) |
|---|---|---|
| D1 | BOM 付きは BOM 付きのまま保存 | 読みは `utf-8-sig`、書きは `utf-8` 固定で BOM が消える(`gui.py:12666`、`article.py:129`。実測) |
| D2 | UTF-8 で読めないファイルは開かず、保存も拒否 | `errors="replace"` で化けた文字列を表示し、保存で上書きする(`gui.py:12666`、`gui.py:5486`) |
| D3 | 競合を検出する | 検出しない |
| D4 | 履歴は記事のファイル名で絞る | `history.py:76` が非 ASCII を `-` に潰すので、同じフォルダの日本語名の記事が履歴フォルダを共有し、他記事の履歴が出て復元もできる(実測) |
| D5 | 壊れた YAML・空本文でも本文を返し、編集できる | 選択が解除される(`gui.py:5016`)。YAML エラーは `gui.py:4961` で捕まえておらず一覧更新が落ちる |
| D6 | 新規作成後に OS の既定エディタを開かない | `_open_path` で開く(`gui.py:5291`) |
## 3. 共通規約
- 記事フォルダは `<project_dir>/articles`(`gui.py:1240`)、一覧の glob は `settings.load_settings(project_dir).article_glob`(`settings.py:73`)。設定は呼び出しごとに読む。
- `path` は project_dir からの相対パスで、区切りは `/`(例 `articles/記事A.md`)。サイドカーが返す `path` をそのまま送り返す。Unicode 正規化はしない。
- `hash` はディスク上の生バイト列の sha256(小文字 hex 64 桁)。`mtimeMs` は `st_mtime_ns // 1_000_000`。
- `text` は BOM を除き、改行を `\n` にそろえたファイル全文(frontmatter を含む)。受け取った `text` は `\r\n` と `\r` を `\n` に直し、先頭の U+FEFF を 1 個除いてから比較・保存する。
- 上限は UTF-8 で 4 MiB(4,194,304 バイト)。ファイルも `text` も、超えたら `validation` / `too_large`、`details.maxBytes` を付ける(16 MiB の行上限に JSON エスケープ込みで収めるため)。
- エラーは `ApiError`(`src/auto_note/api/errors.py`)、code -32000。スキーマ違反だけ pydantic に任せて -32602。`details.reason` を必ず付ける。
  | 原因 | kind / reason |
  |---|---|
  | パス違反(§5) | `validation` / §5 の reason |
  | 記事がない、履歴 id がない | `not_found` |
  | `UnicodeDecodeError` | `article_parse` / `encoding` |
  | `yaml.YAMLError` / frontmatter が辞書でない / 本文が空(解析が必須のメソッドだけ) | `article_parse` / `yaml` / `frontmatter` / `empty_body` |
  | ハッシュ不一致 | `conflict`、`details = {baseHash, currentHash, currentMtimeMs, currentSizeBytes}`(ファイルがなければ後ろ 3 つは null) |
  | その他の `OSError` | `io`(**新設**、`retryable: true`) |
- 書き込み系(`articles.save/create/duplicate/setStatus/markPublished`、`autosave.write/clear`、`history.restore`)と `articles.get` は、同じ `threading.Lock` の中で実行する(`server.py` はスレッドプールで並行に dispatch する)。外部プロセスとの競合は、ハッシュ確認から置き換えまでの間だけ検出できない(許容)。
## 4. メソッド
```
Status     = "draft" | "ready" | "scheduled" | "published"
ArticleRef = {path, name, absPath, hash, mtimeMs, sizeBytes}
Meta       = {title, status, scheduled, tags: string[], summary, cover, publishedAt, publishedUrl}
ParseError = {reason: "yaml" | "frontmatter" | "empty_body", message}
Autosave   = {exists, sizeBytes, updatedAtMs: int|null, newerThanArticle, restorable}

articles.list      {query?: string = "", status?: "all"|Status = "all", sort?: "mtime_desc"|"mtime_asc"|"title_asc" = "mtime_desc",
                    limit?: int 1..1000 = 500, offset?: int >= 0 = 0}
                -> {items: ListItem[], total, totalAll}     // total = 絞り込み後の件数、totalAll = 全件数
   ListItem      = {path, name, mtimeMs, sizeBytes, title, status: Status|null, scheduled, tags, summary, bodyChars: int|null,
                    issues: {errors, warnings}|null, error: {reason: ParseError.reason|"encoding"|"too_large", message}|null}
articles.get       {path}                                  -> ArticleRef & {text, newline: "lf"|"crlf", bom: bool, meta: Meta|null, parseError: ParseError|null, autosave: Autosave}
articles.save      {path, text, baseHash: hex64|null}      -> ArticleRef & {changed: bool, revisionId: string|null, autosaveCleared: bool, meta: Meta|null, parseError}
articles.create    {title, tags?: string[]|null = null, template?: string = "standard"} -> ArticleRef
articles.duplicate {path}                                  -> ArticleRef            // 新しい記事を指す
articles.templates {}                                      -> {templates: [{key, label}]}
articles.setStatus     {path, baseHash: hex64, status: Status}  -> ArticleRef
articles.markPublished {path, baseHash: hex64, url?: string = ""} -> ArticleRef
articles.copyText  {path, part: "body"|"tags"|"full"}      -> {text}
autosave.read      {path}                                  -> Autosave & {text: string|null}
autosave.write     {path, text}                            -> {written: bool, cleared: bool, sizeBytes, updatedAtMs: int|null}
autosave.clear     {path}                                  -> {cleared: bool}
history.list       {path}                                  -> {revisions: [{id, label, createdAtMs, sizeBytes}], dirAbsPath}
history.read       {path, id}                              -> {id, text}
history.restore    {path, id}                              -> ArticleRef & {beforeRestoreId: string|null}
preview.render     {path, text}                            -> {title, bodyMarkdown, tags, hashtags, summary, cover, stats: {bodyChars, lines, readingMinutes},
                                                               issues: [{level, message}], parseError: ParseError|null}   // parseError があれば他は null
```
- `articles.list`: 絞り込みは `gui.py:4980` と同じ。status は未設定を `draft` とみなす。query は `title / ファイル名 / summary / tags / status / scheduled` を空白でつないだ文字列への、小文字化した部分一致。並びの同点は `path` 昇順。`bodyChars` と `issues` は `inspect.inspect_file_cached(path, append_tags=settings.append_tags_by_default)` から取る。読めないファイルは `error` 付きの行にし(`title` はファイル名、`status` は null)、絞り込みにかかわらず必ず含める。symlink と通常ファイルでないものは含めない。
- `articles.get`: 解析できなくても `text` を返し、`parseError` を立てる(D5)。エラーにするのは、ファイルなし・UTF-8 でない・上限超えだけ。`newline` は `article._detect_newline` と同じ規則(先頭 8192 バイトに `\r\n` があれば crlf)。
- `articles.create`: `scaffold.create_article(title, articles_dir=…, tags=tags または settings.default_tags, template=…)`。`settings.default_status` が `draft` 以外なら `workflow.set_article_status`(`gui.py:5288`)。空白だけの title と、`scaffold.list_article_templates()` にない template は `validation`(`scaffold.py:144` は黙って standard に落とすので、RPC 側で弾く)。
- `articles.duplicate`: `workflow.duplicate_article(source, articles_dir=…)`(`workflow.py:127`)。出力は元の改行・BOM によらず LF・BOM なしになる(Tk 版と同じ。実測)。
- `articles.setStatus` / `markPublished`: baseHash を確認してから `workflow.set_article_status` / `workflow.mark_article_published`。frontmatter を YAML で出し直すので、フロントは未保存の変更がある間は呼ばない。リビジョンは作らない(Tk 版と同じ)。
- `articles.copyText`: `gui.py:6379` と同じ(`body_with_tags` / `hashtags_for` / `text_bundle`)。クリップボードへはフロントが書く。 OS で開く操作(ファイル・履歴フォルダ)は Rust 側の opener で行い、サイドカーは `absPath` / `dirAbsPath` を返すだけにする。
### 4.1 `articles.save` の手順(ロック内)
1. パス検証(§5)、`text` の正規化と上限確認。
2. 現在のバイト列を読み、ハッシュを `baseHash` と比べる。`baseHash: null` は「ファイルがないこと」を期待する。不一致は `conflict` で、何も書かない。
3. 既存ファイルを厳密な `utf-8-sig` で読む。読めなければ `article_parse` / `encoding` で、何も書かない(D2)。
4. 既存の内容(改行を `\n` にそろえたもの)と `text` が違えば `history.create_revision(project_dir, path)`(label `save`、保存前のバイト列の複製、`history.py:17`)。同じなら作らない。新規ファイルも作らない。条件は `gui.py:5484` と同じ。
5. `write_text_atomic(path, text, encoding="utf-8-sig" if 元に BOM else "utf-8")`。内容が同じでも必ず書く。改行は関数が既存ファイルの先頭 8192 バイトから決める(新規は LF)。末尾の改行は足しも削りもしない。
6. `autosave.clear_autosave`。失敗しても保存は成功とし、`autosaveCleared: false` で返す(`gui.py:5491`)。
7. 保存後のファイルから `hash / mtimeMs / sizeBytes / meta / parseError` を返す。`changed` は手順 4 の比較結果。解析できない `text` でも保存は通す。
- 手順 4 が失敗したら 5 へ進まない(本体は変えない)。上書きしたいときは、フロントが `details.currentHash` を `baseHash` にして再送する。上書きされる側は手順 4 で履歴に残る。
## 5. パスの安全性
すべてのメソッドの `path` に、上から順に適用する。違反は `validation`、ファイルシステムは変えない。
| 順 | reason | 条件 | テストで使う入力 |
|---|---|---|---|
| 1 | `malformed` | 空、NUL などの制御文字を含む | `""`、`"articles/a.md\u0000"` |
| 2 | `absolute` | 先頭が `/` か `\`、またはドライブ文字 | `"/etc/passwd"`、`"C:/a.md"`、`"\\\\srv\\s\\a.md"` |
| 3 | `malformed` | `\` か `:` を含む、空のセグメント、`.` のセグメント | `"articles\\a.md"`、`"articles//a.md"`、`"articles/./a.md"`、`"articles/a.md:x"` |
| 4 | `traversal` | `..` のセグメントがある(解決後に中へ戻る場合も) | `"../outside.md"`、`"articles/../../outside.md"`、`"articles/../articles/a.md"` |
| 5 | `outside_articles` | 先頭のセグメントが `articles` でない | `"a.md"`、`"notes/a.md"`、`".auto-note/history/x/a.md"` |
| 6 | `extension` | 拡張子が `.md` でない(大文字小文字は問わない) | `"articles/a.txt"`、`"articles/a.md.autosave"` |
| 7 | `symlink` | `articles` 以下のどれかの要素が symlink(Windows は junction も)。リンク先が中でも拒否 | `"articles/link.md"`、`"articles/inlink.md"`、`"articles/linkdir/a.md"` |
| 8 | `not_file` | 存在するが通常ファイルでない | `"articles/dir.md"`(ディレクトリ) |
- 最後に、解決後のパスが `project_dir.resolve() / "articles"` の配下にあることを確かめる(違えば `outside_articles`)。
- `history.restore` / `history.read` の `id` はファイル名だけを受ける。`/`、`\`、`..` を含めば `validation` / `malformed_id`。`history.list` に出ない id は `not_found`。
## 6. 自動退避と履歴
- 保存先は `autosave.autosave_path(project_dir, <絶対パス>)` = `.auto-note/autosaves/<stem 先頭 48 字>-<sha1(小文字化した絶対パス) 先頭 12 桁>.md.autosave`(`autosave.py:20`)。中身はエディタ全文の UTF-8・LF・BOM なし。読み書きは `autosave.py` の関数だけを使う。
- `autosave.write`: 記事があって内容が `text` と同じなら、書かずに退避を消す(`written: false, cleared: true`、`gui.py:5102`)。違えば `write_autosave`。記事本体と履歴には触れない。
- `restorable`(自動で復元を提案する条件)= 退避がある、かつ 0 バイトでない、かつ退避の mtime が記事の mtime より新しい(記事がなければ新しいとみなす。ここまで `autosave.has_newer_autosave` と同じ)、かつ内容が記事と違う。`restorable` が false でも `autosave.read` は `text` を返す(手動で復元できる)。 復元は「エディタに読み込んで未保存状態にする」だけで、記事ファイルは保存するまで変えない(`gui.py:5133`)。未保存の破棄を選んでも退避は消さない(Tk 版と同じ。次に開いたときに提案される)。
- 履歴の `id` はリビジョンのファイル名。その記事のものと認めるのは `^\d{8}-\d{6}-<label>-<記事の stem>(-\d+)?\.md$`(label は `[A-Za-z0-9_.-]+`)に一致する通常ファイルだけ(D4)。並びは mtime の降順(`history.py:45`)。
- `history.restore` は `history.restore_revision`(`history.py:48`)を呼ぶ。現在の内容を label `before-restore` で残してから、リビジョンをバイト単位で複製する。自動退避は消さない。`history.read` は `errors="replace"` で読み、改行を `\n` にそろえる(表示専用)。
## 7. プレビュー
- `preview.render` は `text` を `article.py` の規則で解析する(frontmatter の分離、title がなければ最初の H1 を title にして本文から除く、`settings.append_tags_by_default` なら `body_with_tags`)。このために `article._load_article_uncached` から `parse_article_text(text, source) -> Article` を切り出す(挙動は変えない。既存コードへの変更はこれだけ)。ファイルは読まない・書かない。
- フロントは `bodyMarkdown` を HTML にする。生 HTML は無効にし、出力をサニタイズする。リンクは外部ブラウザで開く。入力から 300 ms 待って呼ぶ。対応する記法は見出し(h2 / h3)、太字、取り消し線、箇条書き、番号付きリスト、引用、コードブロック、リンク、水平線。**note の対応記法は未検証の仮定**。
## 8. 受け入れテスト(`tests/acceptance/p1/`、実装者は編集禁止)
- 実サイドカーを子プロセスで起動する。`conftest.py` に `tests/api/conftest.py` の `Sidecar` と同等のヘルパを置く(期限は 30 秒)。`P = tmp_path.resolve()`。 未実装の状態では全件が落ちること(メソッド未登録で -32601 になる)。skip / xfail は使わない。symlink を作れない環境では、そのテストだけ本体の前で return する。
- 記法: `OK` = `result` がある。`ERR(kind, reason)` = code -32000、`error.data.kind`、`error.data.details.reason` が一致。`H(b)` = sha256 hex。`disk(p)` = ファイルのバイト列。`revs(p)` = `auto_note.history.revision_dir(P, P/p)` 内のファイル。既定の記事は `A = "articles/記事A.md"`。
- フィクスチャはコード中のバイト列リテラルで作る(git の改行変換を避ける)。
  `LF = "---\ntitle: 記事A\nstatus: draft\ntags:\n  - x\n---\n\n本文A\n"` の UTF-8、`CRLF = LF の \n を \r\n に`、`BOM = EF BB BF`、`NOFM = "# 見出し\n\n本文\n"`、`BADYAML = "---\ntitle: [a\n---\n\n本文\n"`、`CP932 = "---\ntitle: 日本語\n---\n\n本文です\n"` の cp932、`MIXED = b"a\r\nb\nc\n"`、`NOTRAIL = b"a\nb"`、`BIG = "---\ntitle: big\n---\n\n" + "あ" × 1,000,000 + "\n"`、`HUGE = b"a" × 4,194,305`、`JP = "articles/日本語 の記事（１）.md"`。`T(x)` = x を utf-8-sig で読み改行を `\n` にした文字列、`E(t)` = `t.replace("本文A", "本文B")`。

| ID / テスト名 | 前提 | 入力 | 期待 |
|---|---|---|---|
| L01 `test_list_sorted_by_mtime_desc` | a.md, b.md, c.md = LF。mtime を 1000 / 2000 / 3000 秒に | `articles.list {}`、続けて `{limit: 2, offset: 1}` | path の順が c, b, a。`total == totalAll == 3`。mtimeMs が 3000000, 2000000, 1000000。error はすべて null。2 回目は b, a の 2 件で `total == 3` |
| L02 `test_list_status_filter_treats_missing_as_draft` | d.md(draft)、r.md(ready)、n.md = NOFM | `{status: "draft"}` | path の集合が {d, n}。`total == 2`、`totalAll == 3` |
| L03 `test_list_query_case_insensitive` | p.md(title `Python入門`、tags `[TagX]`)、q.md(title `別`) | `{query: "python"}` / `"tagx"` / `"Q.MD"` | [p] / [p] / [q] |
| L04 `test_list_broken_files_are_error_items` | ok.md = LF、e.md = 空、y.md = BADYAML、c.md = CP932 | `{}` と `{status: "published"}` | `{}`: 4 件、error.reason は e = empty_body、y = yaml、c = encoding、ok = null。published: {e, y, c} だけ。どちらも OK |
| L05 `test_list_excludes_symlink_and_non_md` | `articles/link.md` → 外の .md、`articles/memo.txt` | `{}` | items が空、`total == 0` |
| L06 `test_list_invalid_params` | なし | `{status: "bogus"}`、`{limit: 0}`、`{limit: 1001}`、`{x: 1}` | どれも code -32602、kind validation |
| G01 `test_get_lf` | A = LF | `articles.get {path: A}` | `text == T(LF)`、`hash == H(LF)`、newline lf、bom false、`sizeBytes == len(LF)`、meta.title `記事A`、meta.status draft、meta.tags `["x"]`、parseError null、`path == A` |
| G02 `test_get_bom_crlf` | A = BOM + CRLF | 同上 | `text == T(LF)`(`\r` も U+FEFF も含まない)、newline crlf、bom true、`hash == H(BOM + CRLF)` |
| G03 `test_get_no_frontmatter` | A = NOFM | get | meta.title `見出し`、meta.status draft、parseError null、text は原文 |
| G04 `test_get_empty_file` | A = 空 | get | OK、text `""`、`hash == H(b"")`、meta null、parseError.reason empty_body |
| G05 `test_get_broken_yaml` | A = BADYAML | get | OK、text は原文、meta null、parseError.reason yaml |
| G06 `test_get_cp932_rejected` | A = CP932 | get | `ERR(article_parse, encoding)`、disk 不変 |
| G07 `test_get_too_large_and_missing` | A = HUGE / ファイルなし | get | `ERR(validation, too_large)` で `details.maxBytes == 4194304` / kind not_found |
| P01 `test_path_rejected[method, case]` | §5 の表の各入力に合う状態。メソッドは `articles.get / save / duplicate / setStatus / markPublished / copyText`、`autosave.read / write / clear`、`history.list / restore`、`preview.render` | §5 の各入力(他の引数は妥当な値) | 全組み合わせで `ERR(validation, <表の reason>)` |
| P02 `test_rejected_write_has_no_side_effect` | `tmp/outside.md` = `b"keep"`、`articles/link.md` → outside.md | `articles.save` と `autosave.write` を `../outside.md` と `articles/link.md` に | outside.md が `b"keep"` のまま。`tmp` 配下のファイル一覧(ログを除く)が呼び出し前と同じ |
| S01 `test_save_lf_bytes` | A = LF | get → `save {text: E(get.text), baseHash: get.hash}` | `disk(A) == E(T(LF)).encode()`、`result.hash == H(disk(A))`、changed true。`articles/` 内のファイルが `記事A.md` だけ(一時ファイルが残らない) |
| S02 `test_save_crlf_preserved` | A = CRLF | 同上 | `disk(A) == E(T(LF)).encode().replace(b"\n", b"\r\n")` |
| S03 `test_save_bom_preserved` | A = BOM + LF / BOM + CRLF | 同上 | `BOM + E(T(LF)).encode()` / その CRLF 版 |
| S04 `test_save_crlf_input_normalized` | A = LF | text = `E(T(LF))` の `\n` を `\r\n` にしたもの | `disk(A) == E(T(LF)).encode()`(`\r` を含まない) |
| S05 `test_save_mixed_newlines_follow_head` | A = MIXED | text = get.text(無変更) | `disk(A) == b"a\r\nb\r\nc\r\n"`、changed false |
| S06 `test_save_trailing_newline_untouched` | A = NOTRAIL | text `"a\nb2"` / `"a\nb\n\n"` | `b"a\nb2"` / `b"a\nb\n\n"` |
| S07 `test_save_japanese_filename` | JP = CRLF | get → save(E) | get の name が `日本語 の記事（１）.md`。保存後は S02 と同じバイト列。`revs(JP)` が 1 件で、名前の末尾が `-save-日本語 の記事（１）.md` |
| S08 `test_save_conflict_on_external_change` | A = LF。get の後に A へ `X = b"external\n"` を書く。退避 `b"as"` を置く | save(baseHash = 古い hash) | kind conflict、`details.currentHash == H(X)`、`details.baseHash == H(LF)`、`details.currentMtimeMs == st_mtime_ns // 10**6`、`details.currentSizeBytes == 9`、`disk(A) == X`、`revs(A)` が空、退避は残る |
| S09 `test_save_ignores_mtime_only_change` | A = LF。get の後に `os.utime` で +100 秒 | save(E) | OK |
| S10 `test_save_conflict_when_deleted` | A = LF。get の後に削除 | save | kind conflict、`details.currentHash` と `currentMtimeMs` が null、A は作られない |
| S11 `test_save_overwrite_with_current_hash` | S08 の続き | save(baseHash = `details.currentHash`) | OK、`disk(A)` が自分の text、`revs(A)` が 1 件でバイト列が X |
| S12 `test_save_null_base_means_new_file` | `articles/新規.md` なし | `save {text: "x\n", baseHash: null}` | `disk == b"x\n"`、revisionId null、revs が空。同じ入力をもう一度送ると kind conflict で、`details.currentHash == H(b"x\n")`、disk 不変 |
| S13 `test_save_big_file` | A = BIG | get → save(最初の `あ` を `い` に) | OK、`disk(A)` が期待どおり、`len` が BIG と同じ |
| S14 `test_save_creates_revision_when_changed` | A = CRLF | save(E) | `revs(A)` が 1 件、名前が `^\d{8}-\d{6}-save-記事A\.md$`、バイト列が CRLF、`result.revisionId` がその名前 |
| S15 `test_save_unchanged_creates_no_revision` | A = BOM + CRLF | text = get.text | changed false、revisionId null、`disk(A) == BOM + CRLF`、revs が空 |
| S16 `test_save_twice_keeps_both_revisions` | A = LF | 違う text で 2 回続けて保存 | `revs(A)` が 2 件で、名前が重ならない。バイト列は LF と 1 回目の保存結果 |
| S17 `test_save_clears_autosave` | A = LF、`autosave.write` 済み | save(E) | 退避ファイルがない、autosaveCleared true |
| S18 `test_save_empty_text` | A = LF / A = BOM + LF | text `""` | `disk(A) == b""` / `disk(A) == BOM`。どちらも revs が 1 件 |
| S19 `test_save_broken_yaml_allowed` | A = LF | text = BADYAML の文字列 | OK、`disk(A) == BADYAML`、result.parseError.reason yaml、meta null |
| S20 `test_save_cp932_rejected_untouched` | A = CP932 | `save {text: "x", baseHash: H(CP932)}` | `ERR(article_parse, encoding)`、`disk(A) == CP932`、revs が空 |
| S21 `test_save_too_large_text` | A = LF | text = `"a"` × 4,194,305 | `ERR(validation, too_large)`、disk 不変 |
| S22 `test_save_concurrent_same_base_one_wins` | A = LF | 同じ baseHash、違う text の save を、応答を待たずに 2 件送る | 一方が OK、もう一方が kind conflict。`disk(A)` は OK だった方の text。`revs(A)` が 1 件 |
| S23 `test_save_revision_failure_keeps_article` | A = LF。`.auto-note/history` を通常ファイルとして作る | save(E) | kind io、`disk(A) == LF`、`articles/` 内は `記事A.md` だけ |
| K01 `test_golden_matches_tk[case]` | case = (LF, E) (CRLF, E) (NOFM, 末尾に `"追記\n"`) (MIXED, 無変更) (NOTRAIL, 無変更) (JP = CRLF, E) (LF, 無変更) (BIG, 1 字置換)。同じフィクスチャを X と Y の 2 プロジェクトに置く | X は Tk 版の手順を直接実行: `t = p.read_text(encoding="utf-8-sig", errors="replace")`、`new = edit(t)`、`t != new` なら `history.create_revision(X, p)`、`article.write_text_atomic(p, new)`。Y は RPC で get → save | 記事のバイト列が X と Y で一致。リビジョンの件数と各バイト列も一致 |
| K02 `test_golden_bom_is_tk_plus_bom` | (BOM + LF, E) (BOM + CRLF, E) | K01 と同じ | `disk_Y == BOM + disk_X`(D1) |
| A01 `test_autosave_write_tk_compatible_path` | A = LF | `autosave.write {path: A, text: "退避\n本文"}` | `auto_note.autosave.autosave_path(P, P/"articles"/"記事A.md")` にファイルがある。名前が `"記事A-" + sha1(str(P/"articles"/"記事A.md").lower().encode()).hexdigest()[:12] + ".md.autosave"`。バイト列が `"退避\n本文".encode()`。written true。`disk(A) == LF`。revs が空 |
| A02 `test_autosave_equal_text_clears` | A = CRLF、退避あり | `write {text: T(CRLF)}` | written false、cleared true、退避ファイルがない |
| A03 `test_autosave_read_roundtrip` | A01 の後 | `autosave.read` | text 一致、exists true、newerThanArticle true、restorable true。`articles.get` の autosave.restorable も true |
| A04 `test_autosave_invalid_utf8` | 退避ファイルに `b"\xff\xfe"` | read | `ERR(article_parse, encoding)` |
| A05 `test_autosave_not_restorable_when_article_newer` | 退避あり。A の mtime を退避 + 10 秒に | read | exists true、restorable false、text は返る |
| A06 `test_autosave_not_restorable_when_empty_or_equal` | 退避が 0 バイト / 退避が `T(LF)` と同じ内容で mtime が新しい | read | どちらも restorable false |
| A07 `test_autosave_interop_with_tk_functions` | A = LF | RPC で write → `auto_note.autosave.read_autosave(P, P/A)`。逆に `write_autosave` → RPC read | 双方向で一致。`has_newer_autosave(P, P/A) == result.restorable`(内容が記事と違う場合) |
| A08 `test_autosave_clear` | 退避あり | clear を 2 回、続けて read | cleared が true、次に false。read は exists false、text null、restorable false |
| A09 `test_autosave_survives_kill` | A = LF | write → `process.kill()` → 同じ P で起動し直す → read | text 一致、restorable true |
| A10 `test_autosave_io_error` | `.auto-note/autosaves` を通常ファイルとして作る | write | kind io、`disk(A) == LF` |
| H01 `test_history_list_sorted_desc` | A = LF | 保存前に `history.list`、違う text で 2 回保存した後にもう一度 | 保存前は `revisions == []`。保存後は 2 件、新しい順。label `save`、`sizeBytes` が各リビジョンのサイズ、`id` がファイル名 |
| H02 `test_history_read` | A = CRLF → save(E) | `history.read {id}` | `text == T(CRLF)` |
| H03 `test_history_excludes_other_article_sharing_dir` | `articles/日本語.md` と `articles/別記事.md`(前提として `revision_dir` が同じであることを assert)。両方を保存 | 各記事で list | それぞれ 1 件で、id の末尾が `-日本語.md` / `-別記事.md` |
| H04 `test_history_restore_bytes` | A = CRLF(v1)→ save(E)(v2) | `history.restore {id: v1 のリビジョン}` | `disk(A) == CRLF`(バイト一致)、`result.hash == H(CRLF)`、label `before-restore` のリビジョンが増え、そのバイト列が v2。beforeRestoreId がその名前 |
| H05 `test_history_restore_rejects_foreign_revision` | H03 の状態 | 日本語.md に、別記事の id で restore | kind not_found、`disk(日本語.md)` 不変 |
| H06 `test_history_restore_rejects_bad_id` | A = LF | id `"../../../articles/記事A.md"` / `"nope.md"` | `ERR(validation, malformed_id)` / kind not_found。disk 不変 |
| H07 `test_history_restore_keeps_autosave` | 退避あり、リビジョンあり | restore | 退避ファイルが残る |
| H08 `test_history_symlink_revision_ignored` | `revs(A)` に、名前が規則に合う symlink | list / restore | 一覧に出ない / kind not_found |
| C01 `test_templates_and_create` | 空の project | `articles.templates`、続けて `articles.create {title: "テスト 記事: A/B", tags: ["a", "b"]}` | templates の key の順が standard, howto, review, announcement, diary。name が `^\d{4}-\d{2}-\d{2}-テスト-記事-a-b\.md$`。バイト列が別フォルダで呼んだ `scaffold.create_article("テスト 記事: A/B", articles_dir=…, tags=["a", "b"], template="standard")` と一致。先頭が `---\ntitle: "テスト 記事: A/B"\n`。`\r` と BOM がない |
| C02 `test_create_collision_suffix` | C01 の後 | 同じ入力 | name の末尾が `-2.md`、1 件目は不変 |
| C03 `test_create_invalid` | 空の project | `{title: "   "}` / `{title: "x", template: "nope"}` | どちらも kind validation、`articles/` が空 |
| C04 `test_create_uses_settings_defaults` | `.auto-note/settings.json` = `{"default_status": "ready", "default_tags": ["既定"]}` | `{title: "x"}` | `articles.get` の meta.status が ready、meta.tags が `["既定"]` |
| C05 `test_duplicate_bytes` | `articles/元.md` = `BOM + "---\r\ntitle: 元\r\nstatus: published\r\ncustom: 1\r\n---\r\n\r\n本文\r\n"` | `articles.duplicate` | name `元のコピー.md`、バイト列 `"---\ntitle: 元のコピー\nstatus: draft\ncustom: 1\n---\n\n本文\n"`、元は不変 |
| C06 `test_duplicate_collision_and_broken` | C05 の後 / A = BADYAML | duplicate | name `元のコピー-02.md` / `ERR(article_parse, yaml)` でファイルが増えない |
| M01 `test_set_status_matches_workflow` | A = CRLF を X と Y に | X: `workflow.set_article_status(p, "ready")`。Y: `articles.setStatus {status: "ready", baseHash}` | バイト列が一致、`result.hash == H(disk)` |
| M02 `test_set_status_conflict_and_invalid` | A = LF、外部で変更 / A = LF | 古い baseHash / `status: "bogus"` | kind conflict で disk 不変 / code -32602 |
| M03 `test_mark_published_sets_url` | A = LF | `articles.markPublished {url: "https://note.com/x/n/abc"}` | get の meta.status が published、meta.publishedUrl が url、meta.publishedAt が `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$` |
| V01 `test_preview_uses_unsaved_text` | A = LF | `preview.render {path: A, text: "---\ntitle: 新題\ntags:\n  - x\n---\n\n新本文\n"}` | title `新題`、`bodyMarkdown == "新本文\n\n#x"`(既定で `append_tags_by_default` が true)、hashtags `#x`、`disk(A) == LF` |
| V02 `test_preview_first_h1_becomes_title` | A = LF | text = NOFM の文字列 | title `見出し`、`bodyMarkdown == "本文"` |
| V03 `test_preview_parse_errors` | A = LF | text = BADYAML / `""` | OK、parseError.reason が yaml / empty_body、title null |
- ロックの外に置くテスト(実装前から通るため): `tests/api/test_tk_save_contract.py::test_tk_save_sequence_unchanged`。`src/auto_note/gui.py` をテキストとして読み、`save_editor` に `_read_text(article.source) != text`、`create_revision(self.project_dir, article.source)`、`write_text_atomic(article.source, text)` があり、`_read_text` が `read_text(encoding="utf-8-sig", errors="replace")` であることを確かめる。落ちたら K01 の手順と §4.1 を見直す。
## 9. フロント側の受け入れ基準
単体(vitest + testing-library。`app/web/src/rpc/mock.ts` を P1 メソッドの偽サイドカーに広げる):
| テスト名 | 期待 |
|---|---|
| `editor marks dirty only when text differs from loaded text` | 入力で未保存の表示が出て、元の文字列に戻すと消える |
| `ctrl+s saves with baseHash and clears dirty` | Ctrl+S で `articles.save` が 1 回、`baseHash` は直前の get / save の hash。成功後に未保存の表示が消え、次の保存は新しい hash を使う。ブラウザの既定動作は止める |
| `ctrl+s during IME composition saves committed text` | 変換中の Ctrl+S は、確定後のテキストで保存する |
| `switching article with unsaved changes asks save/discard/cancel` | 保存 = save の成功後に移動(失敗したら移動しない)、破棄 = 移動(退避は消さない)、キャンセル = 選択を元に戻す。確認の前に `autosave.write` を呼ぶ(`gui.py:5210`)。別のルートへの移動と、ウィンドウを閉じる操作でも同じ確認が出る |
| `conflict dialog offers reload, overwrite, cancel` | kind conflict でダイアログを出す。読み込む = 自分の text を `autosave.write` してから get し直す。上書き = `details.currentHash` で再送。キャンセル = 未保存のまま。`currentHash` が null なら「ファイルが削除されています」と出す |
| `autosave fires 2s after last input, at most every 30s` | 入力が止まって 2 秒後、入力が続く間は 30 秒ごとに `autosave.write`。未保存の変更がなければ呼ばない |
| `restore offer appears when autosave.restorable` | get の `autosave.restorable` が true なら復元を提案する。はい = text を読み込み未保存にする。いいえ = 同じ起動中は再提案しない(`gui.py:5131`) |
| `parse error shows banner but keeps editor usable` | `parseError` があるとバナーを出し、編集と保存はできる。`article_parse / encoding` は読み取り不可の案内を出し、エディタを開かない |
| `preview sanitizes html` | `<script>`、`onerror=`、`javascript:` のリンクが DOM に入らない |
| `filters call articles.list and clear resets both` | 検索語と状態の変更で `articles.list` を呼び直し、絞り込み解除で `query: ""`、`status: "all"` に戻る |

E2E(実アプリ + 実サイドカー + 一時 project。**実行手段は tauri-driver を想定、この環境で動くかは未検証**):
| シナリオ名 | 手順と期待 |
|---|---|
| `e2e_list_edit_save_reload` | 一覧で CRLF の記事を選ぶ → 1 行足す → 保存 → 再読込。エディタの内容が保存した内容と一致し、ディスクは CRLF のまま。一覧の先頭にその記事が来る |
| `e2e_ctrl_s` | 編集して Ctrl+S。未保存の表示が消え、保存の通知が出て、ディスクが変わる |
| `e2e_kill_and_restore` | 編集して 3 秒待つ → アプリのプロセスを kill → 起動し直して同じ記事を選ぶ。復元の提案が出て、「はい」で編集内容が戻る。保存するまで記事ファイルは変わらない。保存後は退避ファイルが消える |
| `e2e_unsaved_guard` | 編集したまま、別の記事・別のタブ・ウィンドウを閉じる、の 3 通り。どれも確認が出て、キャンセルでは何も失われない |
| `e2e_conflict` | 編集中に外部からファイルを書き換える → 保存。競合ダイアログが出る。上書きを選ぶと自分の内容になり、外部の内容が保存履歴に 1 件残る。読み込むを選ぶと外部の内容が表示され、自分の内容は自動退避から戻せる |
## 10. 変更対象ファイル
| ファイル | 内容 |
|---|---|
| `src/auto_note/api/methods/{articles,autosave,history,preview}.py`(新規) | §4 のメソッド。`register_*_methods(rpc)` の形(`methods/system.py` に合わせる) |
| `src/auto_note/api/paths.py`(新規) | §5 のパス検証と、ハッシュ・stat の補助 |
| `src/auto_note/api/schemas.py` / `server.py` / `errors.py` | params のモデルを追加 / `_serve` で登録 / `ErrorKind.IO = "io"` を追加 |
| `src/auto_note/article.py` | `parse_article_text` の切り出しだけ。`tests/test_article.py` で守る |
| `docs/migration/ipc-protocol.md` | §3 に kind `io`、§4 に P1 メソッドを追加。プロトコルは 1 のまま(未知の kind は `app/web/src/rpc/error.ts` が `internal` に落とす) |
| `app/web/src/rpc/error.ts`、`app/src-tauri/src/error.rs` | kind `io` を追加。Rust の `ErrorKind` は serde の閉じた enum なので、足さないと応答を読めない見込み(**失敗時の挙動は未確認**) |
| `app/web/src/rpc/mock.ts`、記事ルートの画面一式(新規) | §9 |
| `docs/migration/parity.csv` | P1 行の api_method を §4 の名前に直す(`articles.getBody` → `articles.copyText`、`articles.restoreHistory` → `history.restore`、`articles.history` → `history.list`、`autosave.list` / `autosave.offerRestore` → `autosave.read`、`autosave.save` → `autosave.write`、`mark_published` → `articles.markPublished`、`app.close` は空欄)。完了した行を done に |
| `tests/acceptance/p1/*`、`tests/api/test_tk_save_contract.py` | §8 |
- 変えない: `history.py`、`autosave.py`、`workflow.py`、`scaffold.py`、`settings.py`、`gui.py`。
## 11. 壊れうる箇所と検知
| 箇所 | 検知 |
|---|---|
| Tk 版の保存手順が変わり、golden の基準がずれる | `test_tk_save_sequence_unchanged` |
| 薄い層が改行・BOM・末尾の改行をいじる | S01〜S06、K01、K02 |
| 同時の保存で後勝ちになる | S22 |
| 日本語名の記事どうしで履歴が混ざる(既存の不具合) | H03、H05 |
| 自動退避のパスが Tk 版とずれる(絶対パスの作り方の違い) | A01、A07 |
| `history.restore_revision` は `shutil.copy2` で、原子的でない。mtime がリビジョンの時刻に戻るため、古い退避が「新しい」と判定されうる | 直前に `before-restore` が残る(H04)。提案は内容比較で抑える(A06) |
| Tk 版と Tauri 版を同時に開くと、Tk 版は競合を検出せずに上書きする | Tauri 側は次の保存で conflict になる(S08) |
## 12. 範囲外
- CSV 出力(`export_inventory_action`)とダッシュボード(`open_dashboard`)。未決 4 を参照。 メタ情報ダイアログ、公開予定の保存・削除、画像挿入、カバー設定(P1 の行にない)。プレビューでのローカル画像の表示、note の表示との厳密な一致。
- ファイル監視による外部変更の即時通知、差分表示、3 者マージ。リビジョンの上限・間引き、`history.revision_dir` の命名の修正、既存履歴の移行。
- fsync による電源断への耐久性(`write_text_atomic` は fsync しない)、POSIX の権限の保持(保存後は 0600 になる。Tk 版と同じ)、macOS の NFD ファイル名、Windows の予約名。
- cp932 など UTF-8 以外の読み書き(未決 2)。
## 13. 未決(ユーザーの判断が要るもの)
1. **BOM**: 「BOM を保持」と「Tk 版とバイト一致」は両立しない(Tk 版は BOM を消す)。 (a) 保持する(この SPEC。S03 / S15 / S18 / K02 が前提)/ (b) Tk 版に合わせて消す。推奨は (a)。
2. **cp932 の既存ファイル**: (a) 開かず、保存も拒否する(この SPEC)/ (b) cp932 として開き、cp932 のまま保存する / (c) 開いて、保存時に UTF-8 へ変換する(変換前はリビジョンに残る)。Tk 版は化けた内容で上書きするので、選択肢にしない。推奨は (a)。
3. **`articles/` 自体が symlink の環境**: 要件どおりなら全操作を拒否する。 (a) 拒否する(この SPEC)/ (b) `articles` 直下の 1 段だけ許し、その下の symlink は拒否する。記事フォルダを別ドライブへリンクしているなら (b) が要る。
4. **CSV 出力とダッシュボード**: P1 の行だが、編集の流れと関係がない。 (a) 既存関数を呼ぶだけの R2 の別チケットにして P1 中に済ませる / (b) parity.csv の phase を P2 に移す。推奨は (a)。

## 14. 決定(2026-12-05 ユーザー回答)
- 未決 1(BOM): **(a) 保持する**。S03 / S15 / S18 / K02 をこのまま使う。
- 未決 2(cp932): **(a) 開かず、保存も拒否する**。G06 / S20 をこのまま使う。
- 未決 3(articles 自体が symlink): **(a) 拒否する**(symlink は使っていない)。
- 未決 4(CSV 出力とダッシュボード): **(a) R2 の別チケットにして P1 の期間中に済ませる**。この SPEC の受け入れテストには含めない。
