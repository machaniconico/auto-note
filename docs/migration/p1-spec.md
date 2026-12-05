# P1 SPEC: 記事の一覧・編集・保存・プレビュー・自動退避(サイドカー RPC)
リスク等級 **R3**(永続形式・並行処理・公開 API)。対象は `docs/migration/parity.csv` の phase=P1(32 行)。調査日 2026-12-05、ブランチ `feature/tauri-migration`。実装は含まない。S6b の指摘を反映済み(§15)。S9 の指摘を反映済み(§16)。
## 1. 採用案
- 保存は「内容ハッシュ(sha256)で競合を検出 → 変更があればリビジョン → `article.write_text_atomic`(`src/auto_note/article.py:129`)で書く」の 1 本道にし、書き込み系はプロセス内ロック 1 個で直列化する。mtime は同期ツールが内容を変えずに書き換えるため判定に使わず、表示用に返すだけにする。
- 既存の `article.py` / `history.py` / `autosave.py` / `workflow.py` / `scaffold.py` を呼ぶ薄い層にし、保存先・ファイル名・バイト列を Tkinter 版と同じにする。Tk 版と意図して変える点は §2 の D1〜D7 だけ。
- Markdown → HTML はフロント側で行う。Python 側の `preview.render` は未保存テキストからタイトル・本文・タグを取り出すだけにする(解釈を `article.py` の 1 か所に保つ)。
### 却下した案
| 案 | 却下理由 |
|---|---|
| mtime(`baseMtime`)で競合判定 | `st_mtime_ns` は JSON の数値で精度が落ちる。同期ツールや `os.utime` で内容が同じまま変わり、誤検出になる。FAT 系は 2 秒粒度で見逃す |
| 保存時に `force` フラグで上書き | 競合ダイアログで見た版と上書きする版がずれる。代わりに `details.currentHash` を `baseHash` にして再送させる |
| 無変更の保存では書かない | Tk 版は常に書き直す(`gui.py:5486`)。改行が混在したファイルで保存後のバイト列が Tk 版と変わる |
| Python 側で HTML を生成 | 依存は PyYAML だけで描画器がない(`pyproject.toml`)。打鍵ごとに IPC 往復が要る。サニタイズは結局フロントで要る |
| `history.revision_dir` の名前付けを直す | 履歴の保存先が変わり、既存の履歴が見えなくなる(データ移行になる)。API 層の絞り込み(D4)で足りる |
| 履歴の絞り込みを label の限定だけで行う(サブフォルダは許す) | `articles/日/a.md` と `articles/a.md` は履歴フォルダもリビジョンのファイル名も同じになり、名前では区別できない(実測)。記事を直下に限る(D7)のと組み合わせる |
| 自動退避に baseHash などのメタ情報を付ける | 形式が Tk 版と変わる。Tk 版は本文だけの UTF-8 テキスト(`autosave.py:26`) |
| OSError を kind `internal` で返す | ファイルのロックや権限は想定内の失敗で、再試行できる。kind `io` を足す |
## 2. Tk 版から意図して変える点
| ID | 新しい挙動 | Tk 版の挙動(根拠) |
|---|---|---|
| D1 | BOM 付きは BOM 付きのまま保存 | 読みは `utf-8-sig`、書きは `utf-8` 固定で BOM が消える(`gui.py:12666`、`article.py:129`。実測) |
| D2 | UTF-8 で読めないファイルは開かず、保存も拒否 | `errors="replace"` で化けた文字列を表示し、保存で上書きする(`gui.py:12666`、`gui.py:5486`) |
| D3 | 競合を検出する | 検出しない |
| D4 | 履歴は記事のファイル名と既知の label で絞る(§6) | `history.py:76` が非 ASCII を `-` に潰すので、同じフォルダの日本語名の記事が履歴フォルダを共有し、他記事の履歴が出て復元もできる(実測) |
| D5 | 壊れた YAML・空本文でも本文を返し、編集できる | 選択が解除される(`gui.py:5016`)。YAML エラーは `gui.py:4961` で捕まえておらず一覧更新が落ちる |
| D6 | 新規作成後に OS の既定エディタを開かない | `_open_path` で開く(`gui.py:5291`) |
| D7 | 扱う記事は `articles` 直下だけ。glob がサブフォルダのファイルを返したら、一覧にエラー行として出し、開かない | `article_glob` が返したものをすべて扱う(`gui.py:4913`)。既定は `*.md` で、作成・複製の出力先も常に直下 |
## 3. 共通規約
- 記事フォルダは `<project_dir>/articles`(`gui.py:1240`)、一覧の glob は `settings.load_settings(project_dir).article_glob`(`settings.py:73`)。設定は呼び出しごとに読む。
- `path` は project_dir からの相対パスで、区切りは `/`(例 `articles/記事A.md`)。サイドカーが返す `path` をそのまま送り返す。Unicode 正規化はしない。
- `hash` はディスク上の生バイト列の sha256(小文字 hex 64 桁)。`mtimeMs` は `st_mtime_ns // 1_000_000`。
- `text` は BOM を除き、改行を `\n` にそろえたファイル全文(frontmatter を含む)。受け取った `text` は `\r\n` と `\r` を `\n` に直し、先頭の U+FEFF を 1 個除いてから比較・保存する。ファイルの先頭に BOM が 2 個以上あるときは、`articles.get` の `text` が U+FEFF で始まる(除くのは 1 個だけ)。それをそのまま保存すると 2 個目が除かれ、`changed: true` でリビジョンが 1 件残り、ファイルは BOM 1 個になる(許容。元のバイト列は履歴に残る)。
- 上限は 4 MiB(4,194,304 バイト)で、ちょうどは通す。ファイルは生のバイト数、`text` は正規化後の UTF-8 のバイト数で数える。記事ファイルを作る・書き換えるメソッド(`articles.save` / `create` / `duplicate` / `setStatus` / `markPublished`、`history.restore`)は、書き込み後のバイト数(BOM、CRLF への変換、YAML の出し直しを含む)でも数える。超えたら `validation` / `too_large`、`details.maxBytes` を付け、呼び出し前の状態のままにする(既存の記事はバイト列不変でリビジョンも増えない。`create` / `duplicate` は新しいファイルを残さない)。`save` / `setStatus` / `markPublished` / `history.restore` は、上限を超えるバイト列を記事ファイルへ一時的にも書かない(書いてから戻す方式は不可)。保存できるのに開けないファイルを作らないための規則で、16 MiB の行上限に JSON エスケープ込みで収める意味もある。
- エラーは `ApiError`(`src/auto_note/api/errors.py`)、code -32000。スキーマ違反だけ pydantic に任せて -32602。`validation` と `article_parse` には `details.reason` を必ず付ける。
  | 原因 | kind / reason |
  |---|---|
  | パス違反(§5) | `validation` / §5 の reason |
  | 記事がない、履歴 id がない | `not_found` |
  | `UnicodeDecodeError` | `article_parse` / `encoding` |
  | `yaml.YAMLError` / frontmatter が辞書でない(`ArticleError("Frontmatter must be a mapping.")`)/ 本文が空(`ArticleError("… has no article body.")`)(解析が必須のメソッドだけ) | `article_parse` / `yaml` / `frontmatter` / `empty_body` |
  | 対象の記事がない(`ArticleError("No markdown files found in …")`、`articles.exportCsv` / `articles.dashboard`) | `validation` / `no_articles` |
  | 上の 3 つ以外の `ArticleError` | 対応表にない例外として `internal`(-32603)。`empty_body` に丸めない |
  | ハッシュ不一致 | `conflict`、`details = {baseHash, currentHash, currentMtimeMs, currentSizeBytes}`(ファイルがなければ後ろ 3 つは null) |
  | その他の `OSError` | `io`(**新設**、`retryable: true`)。例外: `articles.list` の 1 ファイル単位の失敗は行のエラー(§4)。`articles.get` の自動退避の失敗は get を失敗させない(§6) |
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
                -> {items: ListItem[], total, totalAll}     // total = 絞り込み後の件数、totalAll = 全件数(エラー行を含む)
   ListItem      = {path, name, mtimeMs, sizeBytes, title, status: Status|null, scheduled, tags, summary, bodyChars: int|null, issues: {errors, warnings}|null,
                    error: {reason: ParseError.reason|"encoding"|"too_large"|"unsupported_location"|"io", message}|null}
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
history.list       {path, ensureDir?: bool = false}        -> {revisions: [{id, label, createdAtMs, sizeBytes}], dirAbsPath}
history.read       {path, id}                              -> {id, text}
history.restore    {path, id}                              -> ArticleRef & {beforeRestoreId: string|null}
preview.render     {path, text}                            -> {title, bodyMarkdown, tags, hashtags, summary, cover, stats: {bodyChars, lines, readingMinutes},
                                                               issues: [{level, message}], parseError: ParseError|null}   // parseError があれば他は null
test.pause / test.resume {point: "history.restore"}        -> {ok: true}            // --enable-test-methods のときだけ登録。通知 test.paused {point}
```
- `articles.list`: 絞り込みは `gui.py:4980` と同じ。status は未設定を `draft` とみなす。query は `title / ファイル名 / summary / tags / status / scheduled` を空白でつないだ文字列への、小文字化した部分一致。`title_asc` は title を casefold した昇順。どの並びでも同点は `path` 昇順。`bodyChars` と `issues` は `inspect.inspect_file_cached(path, append_tags=settings.append_tags_by_default)` から取る。読めないファイルは `error` 付きの行にし(`title` はファイル名、`status` / `bodyChars` / `issues` は null、`mtimeMs` と `sizeBytes` は lstat の値)、絞り込みにかかわらず必ず含め、`totalAll` にも数える。「読めない」には、そのファイルの読み込みで出た `OSError`(権限なし、Windows の共有ロック、オフラインの OneDrive プレースホルダなど)を含み、`error.reason` は `io` にする。1 ファイルの失敗で一覧全体を失敗させない。例外は 2 つ。glob から読み込みまでの間に消えたファイル(lstat か読み込みが `FileNotFoundError`)は行にせず、`totalAll` にも数えない。`articles` フォルダの列挙そのもの(glob、または lstat の `FileNotFoundError` 以外の `OSError`)が失敗したら、応答全体を kind `io` にする。`io` の行は一時的な失敗なので、`articles.get` は通常どおり試みる(読めなければ kind `io`)。glob が返したサブフォルダのファイルは `unsupported_location` の行にする(D7)。symlink、通常ファイルでないもの、拡張子が `.md` でないものは含めない。`articles` がなければ空の一覧を返し、フォルダは作らない。
- `articles.get`: 解析できなくても `text` を返し、`parseError` を立てる(D5)。エラーにするのは、ファイルなし・UTF-8 でない・上限超えだけ。`newline` は `article._detect_newline` と同じ規則(先頭 8192 バイトに `\r\n` があれば crlf)。自動退避の情報(`autosave`)は補助で、退避側の失敗では get を失敗させない(§6)。
- `articles.create`: 書く前に検証する。空白だけの title は `validation` / `empty_title`、`scaffold.list_article_templates()` にない template は `validation` / `unknown_template`(`scaffold.py:144` は黙って standard に落とすので、RPC 側で弾く)。通れば `scaffold.create_article(title, articles_dir=…, tags=tags または settings.default_tags, template=…)`。`settings.default_status` が `ready` / `scheduled` / `published` なら続けて `workflow.set_article_status`(`gui.py:5288`)。`draft` と、Status の 4 種でない値(手で書いた設定の誤りなど)では呼ばず、`draft` のまま作成に成功する(設定の誤りで記事を作れなくしない)。作ったファイルが上限を超えたら、そのファイルを消して `validation` / `too_large`(§3)。作成後の status 設定が `OSError` で失敗したら kind `io` で、作成済みのファイル(`draft`)は残す。
- `articles.duplicate`: `workflow.duplicate_article(source, articles_dir=…)`(`workflow.py:127`)。出力は元の改行・BOM によらず LF・BOM なしになる(Tk 版と同じ。実測)。複製先が上限を超えたら、複製先を消して `validation` / `too_large`(§3)。元の記事は変えない。
- `articles.setStatus` / `markPublished`: baseHash を確認してから `workflow.set_article_status` / `workflow.mark_article_published`。frontmatter を YAML で出し直すので、フロントは未保存の変更がある間は呼ばない。リビジョンは作らない(Tk 版と同じ)。書き込み後のサイズが上限を超えるなら、記事を書き換える前に `validation` / `too_large` を返す(§3。`url` の長さもこの規則で抑える)。
- `articles.copyText`: ディスク上の記事から作る(`gui.py:6379`)。`s = settings.append_tags_by_default` として、body = `body_with_tags(article)`(s が偽なら `article.body`)、tags = `hashtags_for(article)`(s によらない)、full = `text_bundle(article, append_tags=s)`。クリップボードへはフロントが書く。OS で開く操作(ファイル・履歴フォルダ)は Rust 側の opener で行い、サイドカーは `absPath` / `dirAbsPath` を返すだけにする。`history.list` は `ensureDir: true` のときだけ履歴フォルダを作る(`gui.py:5590`)。
- `test.pause` は 1 回分の停止を予約する。`history.restore` はロックを取った後、`restore_revision` を呼ぶ直前に、予約があれば通知 `test.paused` を送り、`test.resume` が来るまで待つ(最大 10 秒)。`test.*` はロックを取らない。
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
すべてのメソッドの `path` に、上から順に適用する。違反は `validation`、ファイルシステムは変えない。`path` を取らない `articles.list` / `articles.create` / `articles.exportCsv` / `articles.dashboard` も、`articles` 自体が symlink なら `validation` / `symlink` を返す(空の一覧にはしない。記事が消えたように見えるため)。
| 順 | reason | 条件 | テストで使う入力 |
|---|---|---|---|
| 1 | `malformed` | 空、NUL などの制御文字を含む | `""`、`"articles/a.md\u0000"` |
| 2 | `absolute` | 先頭が `/` か `\`、またはドライブ文字 | `"/etc/passwd"`、`"C:/a.md"`、`"\\\\srv\\s\\a.md"` |
| 3 | `malformed` | `\` か `:` を含む、空のセグメント、`.` のセグメント | `"articles\\a.md"`、`"articles//a.md"`、`"articles/./a.md"`、`"articles/a.md:x"` |
| 4 | `traversal` | `..` のセグメントがある(解決後に中へ戻る場合も) | `"../outside.md"`、`"articles/../../outside.md"`、`"articles/../articles/a.md"` |
| 5 | `outside_articles` | 先頭のセグメントが `articles` でない | `"a.md"`、`"notes/a.md"`、`".auto-note/history/x/a.md"` |
| 6 | `not_direct_child` | セグメントが 2 個でない(D7) | `"articles/sub/a.md"`、`"articles/linkdir/a.md"` |
| 7 | `extension` | 拡張子が `.md` でない(大文字小文字は問わない) | `"articles/a.txt"`、`"articles/a.md.autosave"` |
| 8 | `symlink` | `articles` 自体か対象のファイルが symlink(Windows は junction も)。リンク先が中でも拒否 | `"articles/link.md"`、`"articles/inlink.md"` |
| 9 | `not_file` | 存在するが通常ファイルでない | `"articles/dir.md"`(ディレクトリ) |
- 最後に、解決後のパスが `project_dir.resolve() / "articles"` の配下にあることを確かめる(違えば `outside_articles`)。
- `history.restore` / `history.read` の `id` は、`history.list` が返す `id`(ファイル名)との完全一致でだけ使う。`id` からパスを組み立てない。`/` か `\` を含む id と、`.` / `..` そのものは `validation` / `malformed_id`。それ以外で `history.list` に出ない id は(空文字列や制御文字を含むものも)`not_found`。名前の途中に `..` を含むだけの id は拒否しない(`articles/a..b.md` のリビジョン名は `…-save-a..b.md`)。
## 6. 自動退避と履歴
- 保存先は `autosave.autosave_path(project_dir, <絶対パス>)` = `.auto-note/autosaves/<stem 先頭 48 字>-<sha1(小文字化した絶対パス) 先頭 12 桁>.md.autosave`(`autosave.py:20`)。中身はエディタ全文の UTF-8・LF・BOM なし。読み書きは `autosave.py` の関数だけを使う。退避のパスにあるものが通常ファイルでなければ、`exists: false` として扱う。
- `autosave.write`: 記事があって内容が `text` と同じなら、書かずに退避を消す(`written: false, cleared: true`、`gui.py:5102`)。違えば `write_autosave`。記事本体と履歴には触れない。
- `restorable`(自動で復元を提案する条件)= 退避がある、かつ 0 バイトでない、かつ退避の mtime が記事の mtime より新しい(記事がなければ新しいとみなす。ここまで `autosave.has_newer_autosave` と同じ)、かつ内容が記事と違う。`restorable` が false でも `autosave.read` は `text` を返す(手動で復元できる)。復元は「エディタに読み込んで未保存状態にする」だけで、記事ファイルは保存するまで変えない(`gui.py:5133`)。未保存の破棄を選んでも退避は消さない(Tk 版と同じ。次に開いたときに提案される)。
- 退避や記事を読めないときの扱い。`articles.get` の `autosave` は次のとおりにする。(a) 退避の stat が `OSError`(`.auto-note/autosaves` が通常ファイルの場合など)なら、退避なしと同じ値(`exists: false, sizeBytes: 0, updatedAtMs: null, newerThanArticle: false, restorable: false`)。(b) 退避はあるが内容の読み込みが `OSError` なら、`exists: true` で、`restorable` は内容比較を省いた Tk 版の条件(`newerThanArticle` かつ `sizeBytes > 0`)。一時的な失敗で提案を落とすと、次の保存で退避が消えて未保存の内容を失うので、提案する側に倒す。(c) 退避が UTF-8 でない・上限超えなら `exists: true, restorable: false`。`autosave.read` は、退避ファイル自体が原因の失敗だけをエラーにする(stat・読み込みの `OSError` は `io`、UTF-8 でなければ `article_parse` / `encoding`、上限超えは `validation` / `too_large`)。記事側が原因で内容を比べられないとき(記事が UTF-8 でない、上限超え、読み込みが `OSError`)はエラーにせず `text` を返し、`restorable` は Tk 版の条件で決める。`autosave.write` は比較のために記事を読むので、記事が UTF-8 でない・上限超えなら §3 のエラーを返して何も書かない(アプリで開けない記事に退避は作らない)。
- 履歴の `id` はリビジョンのファイル名。その記事のものと認めるのは、通常ファイルで、名前が `^[0-9]{8}-[0-9]{6}-<label>-<記事のファイル名から拡張子を除いたもの>(-[0-9]+)?\.md$` に一致するものだけ。数字は ASCII の `0`〜`9` に限る(`history.py` が作る名前は `strftime` と連番で、ASCII の数字しか出ない。Python の `\d` は全角数字などにも一致するので使わない。パターン全体に `re.ASCII` を付ける方法は採らない)。末尾の `.md` は、記事の拡張子と同じく大文字小文字を問わない(`articles/u.MD` のリビジョンは `…-save-u.MD`)。label は `save`、`before-restore`、`before-meta`、`before-cover`、`before-image-insert` の 5 種に限る(`history.create_revision` の呼び出し元が実際に使うもの。`gui.py:5485`、`history.py:57`、`gui.py:5453`、`gui.py:5633`、`__main__.py:1003`)。並びは mtime の降順(`history.py:45`)。
- この規則で D4 が成り立つ理由: 記事を直下に限ると(D7)、履歴フォルダを共有する 2 つの記事はファイル名が必ず違い、一方の名前に `-数字` を足しても他方にならない(足すと履歴フォルダの名前も変わる)。label を固定の 5 種にすると、名前から label と記事名を一意に切り分けられる。履歴フォルダの命名とリビジョンのファイル名は変えないので、既存の履歴はそのまま読める。5 種以外の label のファイルは一覧に出さない(消しもしない)。
- `history.restore` は `history.restore_revision`(`history.py:48`)を呼ぶ。現在の内容を label `before-restore` で残してから、リビジョンをバイト単位で複製する。自動退避は消さない。`history.read` は `errors="replace"` で読み、改行を `\n` にそろえる(表示専用)。リビジョンが上限を超えていれば、`history.read` も `history.restore` も `validation` / `too_large` で、記事もリビジョンも変えない(`before-restore` も作らない)。
## 7. プレビュー
- `preview.render` は `text` を `article.py` の規則で解析する(frontmatter の分離、title がなければ最初の H1 を title にして本文から除く、`settings.append_tags_by_default` なら `body_with_tags`)。このために `article._load_article_uncached` から `parse_article_text(text, source) -> Article` を切り出す(挙動は変えない)。ファイルは読まない・書かない・存在も調べない。`issues` は `inspect.inspect_article(article, append_tags=…, check_images=False)` から取り、画像ファイルの存在確認を含めない(未保存のテキストに書かれた任意のパスの有無を返さないため)。一覧の `issues`(§4)はディスク上の記事が対象なので、画像の確認を含む。このために `inspect_article` に `check_images: bool = True` を足す(既定は従来の挙動で、既存の呼び出し元は変えない)。
- フロントは `bodyMarkdown` を HTML にする。生 HTML は無効にし、出力をサニタイズする。リンクは外部ブラウザで開く。入力から 300 ms 待って呼ぶ。対応する記法は見出し(h2 / h3)、太字、取り消し線、箇条書き、番号付きリスト、引用、コードブロック、リンク、水平線。**note の対応記法は未検証の仮定**。
## 8. 受け入れテスト(`tests/acceptance/p1/`、実装者は編集禁止)
- 実サイドカーを子プロセスで起動する。`conftest.py` に `tests/api/conftest.py` の `Sidecar` と同等のヘルパを置く(期限は 30 秒。H10 だけ `--enable-test-methods` を付ける)。`P = tmp_path.resolve()`、`O` = P の外に作る別の一時フォルダ。未実装の状態では全件が落ちること(メソッド未登録で -32601 になる)。skip / xfail は使わない。symlink を作れない環境では、そのテストだけ本体の前で return する。
- 記法: `OK` = `result` がある。`ERR(kind, reason)` = code -32000、`error.data.kind`、`error.data.details.reason` が一致。`H(b)` = sha256 hex。`disk(p)` = ファイルのバイト列。`revs(p)` = `auto_note.history.revision_dir(P, P/p)` 内のファイル。既定の記事は `A = "articles/記事A.md"`。入力で `path` を省いたら A、`baseHash` を省いたら直前の get の hash。
- フィクスチャはコード中のバイト列リテラルで作る(git の改行変換を避ける)。
  `LF = "---\ntitle: 記事A\nstatus: draft\ntags:\n  - x\n---\n\n本文A\n"` の UTF-8、`CRLF = LF の \n を \r\n に`、`BOM = EF BB BF`、`NOFM = "# 見出し\n\n本文\n"`、`BADYAML = "---\ntitle: [a\n---\n\n本文\n"`、`CP932 = "---\ntitle: 日本語\n---\n\n本文です\n"` の cp932、`MIXED = b"a\r\nb\nc\n"`、`NOTRAIL = b"a\nb"`、`BIG = "---\ntitle: big\n---\n\n" + "あ" × 1,000,000 + "\n"`、`HUGE = b"a" × 4,194,305`、`T4 = "あ" × 1,398,101 + "a"`(UTF-8 でちょうど 4,194,304 バイト)、`T4P = T4 + "a"`、`JP = "articles/日本語 の記事（１）.md"`。`T(x)` = x を utf-8-sig で読み改行を `\n` にした文字列、`E(t)` = `t.replace("本文A", "本文B")`。

| ID / テスト名 | 前提 | 入力 | 期待 |
|---|---|---|---|
| L01 `test_list_sorted_by_mtime_desc` | a.md, b.md, c.md = LF。mtime を 1000 / 2000 / 3000 秒に | `articles.list {}`、続けて `{limit: 2, offset: 1}` | path の順が c, b, a。`total == totalAll == 3`。mtimeMs が 3000000, 2000000, 1000000。error はすべて null。2 回目は b, a の 2 件で `total == 3` |
| L02 `test_list_status_filter_treats_missing_as_draft` | d.md(draft)、r.md(ready)、n.md = NOFM | `{status: "draft"}` | path の集合が {d, n}。`total == 2`、`totalAll == 3` |
| L03 `test_list_query_case_insensitive` | p.md(title `Python入門`、tags `[TagX]`)、q.md(title `別`) | `{query: "python"}` / `"tagx"` / `"Q.MD"` | [p] / [p] / [q] |
| L04 `test_list_broken_files_are_error_items` | ok.md = LF、e.md = 空、y.md = BADYAML、c.md = CP932 | `{}` と `{status: "published"}` | `{}`: 4 件、error.reason は e = empty_body、y = yaml、c = encoding、ok = null。published: {e, y, c} だけ。どちらも OK |
| L05 `test_list_excludes_symlink_and_non_md` | `articles/link.md` → 外の .md、`articles/memo.txt` | `{}` | items が空、`total == 0` |
| L06 `test_list_invalid_params` | なし | `{status: "bogus"}`、`{limit: 0}`、`{limit: 1001}`、`{x: 1}` | どれも code -32602、kind validation |
| L07 `test_list_reloads_glob_and_sorts_ties_by_path` | `articles/x-1.md`、`articles/y-1.md`、`articles/sub/x-2.md` = LF。mtime はすべて 1000 秒。設定ファイルなし | (1) `{sort: "mtime_asc"}` と `{sort: "title_asc"}` (2) 起動したまま `.auto-note/settings.json` に `{"article_glob": "x-*.md"}` を書いて `{}` (3) `{"article_glob": "**/*.md"}` に書き換えて `{}` | (1) どちらも path の順が x-1, y-1 (2) x-1 だけ、`totalAll == 1` (3) 3 件。`articles/sub/x-2.md` は `error.reason == "unsupported_location"`、他は error null |
| G01 `test_get_lf` | A = LF | `articles.get {path: A}` | `text == T(LF)`、`hash == H(LF)`、newline lf、bom false、`sizeBytes == len(LF)`、meta.title `記事A`、meta.status draft、meta.tags `["x"]`、parseError null、`path == A` |
| G02 `test_get_bom_crlf` | A = BOM + CRLF | 同上 | `text == T(LF)`(`\r` も U+FEFF も含まない)、newline crlf、bom true、`hash == H(BOM + CRLF)` |
| G03 `test_get_no_frontmatter` | A = NOFM | get | meta.title `見出し`、meta.status draft、parseError null、text は原文 |
| G04 `test_get_empty_file` | A = 空 | get | OK、text `""`、`hash == H(b"")`、meta null、parseError.reason empty_body |
| G05 `test_get_broken_yaml` | A = BADYAML | get | OK、text は原文、meta null、parseError.reason yaml |
| G06 `test_get_cp932_rejected` | A = CP932 | get | `ERR(article_parse, encoding)`、disk 不変 |
| G07 `test_get_too_large_and_missing` | A = HUGE / ファイルなし | get | `ERR(validation, too_large)` で `details.maxBytes == 4194304` / kind not_found |
| P01 `test_path_rejected[method, case]` | §5 の表の各入力に合う状態。メソッドは `articles.get / save / duplicate / setStatus / markPublished / copyText`、`autosave.read / write / clear`、`history.list / read / restore`、`preview.render` | §5 の各入力(他の引数は妥当な値) | 全組み合わせで `ERR(validation, <表の reason>)` |
| P02 `test_rejected_write_has_no_side_effect` | `P.parent/outside.md` = `b"keep"`、`articles/link.md` → outside.md | `articles.save` と `autosave.write` を `../outside.md` と `articles/link.md` に | outside.md が `b"keep"` のまま。P 配下のファイル一覧(ログを除く)が呼び出し前と同じ |
| P03 `test_articles_root_symlink_rejected` | `O/real/記事A.md` = LF。`P/articles` は `O/real` への symlink | `articles.list {}`、`articles.get {path: A}`、`articles.create {title: "x"}`、`articles.save {path: A, text: "x", baseHash: H(LF)}`、`articles.save {path: "articles/新規.md", text: "x", baseHash: null}` | 5 つとも `ERR(validation, symlink)`。`O/real` の中身は `記事A.md`(バイト列 LF)だけのまま |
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
| S12 `test_save_null_base_means_new_file` | `articles/新規.md` なし | `save {path: "articles/新規.md", text: "x\n", baseHash: null}` | `disk == b"x\n"`、revisionId null、revs が空。同じ入力をもう一度送ると kind conflict で、`details.currentHash == H(b"x\n")`、disk 不変 |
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
| S24 `test_save_succeeds_when_autosave_cleanup_fails` | A = LF。`auto_note.autosave.autosave_path(P, P/A)` の位置にディレクトリを作る | (1) `articles.get` (2) `save {text: E(T(LF)), baseHash: H(LF)}` (3) `autosave.clear` | (1) OK で `autosave.exists == false` (2) OK、`disk(A) == E(T(LF)).encode()`、`autosaveCleared == false`、`revs(A)` が 1 件 (3) kind io、`error.data.retryable == true`、ディレクトリは残る |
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
| H01 `test_history_list_sorted_desc` | A = LF | 保存前に `history.list`、違う text で 2 回保存した後にもう一度、最後に `{ensureDir: true}` | 保存前は `revisions == []` で `dirAbsPath` のフォルダは作られない。保存後は 2 件、新しい順。label `save`、`sizeBytes` が各リビジョンのサイズ、`id` がファイル名。`ensureDir: true` の後は `dirAbsPath` が存在する |
| H02 `test_history_read` | A = CRLF → save(E) | `history.read {id}` | `text == T(CRLF)` |
| H03 `test_history_excludes_other_article_sharing_dir` | `articles/日本語.md` と `articles/別記事.md`(前提として `revision_dir` が同じであることを assert)。両方を保存 | 各記事で list | それぞれ 1 件で、id の末尾が `-日本語.md` / `-別記事.md` |
| H04 `test_history_restore_bytes` | A = CRLF(v1)→ save(E)(v2) | `history.restore {id: v1 のリビジョン}` | `disk(A) == CRLF`(バイト一致)、`result.hash == H(CRLF)`、label `before-restore` のリビジョンが増え、そのバイト列が v2。beforeRestoreId がその名前 |
| H05 `test_history_restore_rejects_foreign_revision` | H03 の状態 | 日本語.md に、別記事の id で restore | kind not_found、`disk(日本語.md)` 不変 |
| H06 `test_history_restore_rejects_bad_id` | A = LF | id `"../../../articles/記事A.md"` / `"nope.md"` | `ERR(validation, malformed_id)` / kind not_found。disk 不変 |
| H07 `test_history_restore_keeps_autosave` | 退避あり、リビジョンあり | restore | 退避ファイルが残る |
| H08 `test_history_symlink_revision_ignored` | `revs(A)` に、名前が規則に合う symlink | list / restore | 一覧に出ない / kind not_found |
| H09 `test_history_read_rejects_invalid_path_and_unlisted_ids` | H03 の状態 | `history.read` に (1) `{path: "../outside.md", id: "x"}` (2) `{path: "articles/日本語.md", id: "../x.md"}` (3) 同じ path で `id: "nope.md"` (4) 同じ path で別記事の id | (1) `ERR(validation, traversal)` (2) `ERR(validation, malformed_id)` (3) kind not_found (4) kind not_found |
| H10 `test_restore_serializes_get_and_save` | `--enable-test-methods` で起動。A = CRLF(v1)→ save(E)(v2、`h2 = result.hash`)。`test.pause {point: "history.restore"}` | `history.restore {id: v1 のリビジョン}` を送り、通知 `test.paused` を待つ → 応答を待たずに `articles.get` と `articles.save {text: "x\n", baseHash: h2}` を送る → 0.5 秒待つ → `test.resume {point: "history.restore"}` | resume の前は get と save の応答が来ない。resume の後、restore は OK、get は `hash == H(CRLF)` で `text == T(CRLF)`、save は kind conflict で `details.currentHash == H(CRLF)`。`disk(A) == CRLF` |
| H11 `test_history_ignores_unknown_labels` | A = LF を 1 回保存。`revs(A)` に通常ファイル `20260101-000000-custom-記事A.md`、`20260101-000001-save-x-記事A.md`、`20260101-000002-before-image-insert-記事A.md` を置く | list、続けて前の 2 つの id で `history.read` と `history.restore` | list は 2 件(保存で出来たものと、label `before-image-insert` のもの)。前の 2 つの id は read も restore も kind not_found、disk 不変、置いたファイルは残る |
| C01 `test_templates_and_create` | 空の project | `articles.templates`、続けて `articles.create {title: "テスト 記事: A/B", tags: ["a", "b"]}` | templates の key の順が standard, howto, review, announcement, diary。name が `^\d{4}-\d{2}-\d{2}-テスト-記事-a-b\.md$`。バイト列が別フォルダで呼んだ `scaffold.create_article("テスト 記事: A/B", articles_dir=…, tags=["a", "b"], template="standard")` と一致。先頭が `---\ntitle: "テスト 記事: A/B"\n`。`\r` と BOM がない |
| C02 `test_create_collision_suffix` | C01 の後 | 同じ入力 | name の末尾が `-2.md`、1 件目は不変 |
| C03 `test_create_invalid` | 空の project(`articles/` なし) | `articles.list {}`、続けて `articles.create {title: "   "}` / `{title: "x", template: "nope"}` | list は items が空で、`articles/` は作られない。create はどちらも kind validation で、記事ファイルが出来ない |
| C04 `test_create_uses_settings_defaults` | `.auto-note/settings.json` = `{"default_status": "ready", "default_tags": ["既定"]}` | `{title: "x"}` | `articles.get` の meta.status が ready、meta.tags が `["既定"]` |
| C05 `test_duplicate_bytes` | `articles/元.md` = `BOM + "---\r\ntitle: 元\r\nstatus: published\r\ncustom: 1\r\n---\r\n\r\n本文\r\n"` | `articles.duplicate` | name `元のコピー.md`、バイト列 `"---\ntitle: 元のコピー\nstatus: draft\ncustom: 1\n---\n\n本文\n"`、元は不変 |
| C06 `test_duplicate_collision_and_broken` | C05 の後 / A = BADYAML | duplicate | name `元のコピー-02.md` / `ERR(article_parse, yaml)` でファイルが増えない |
| C07 `test_copy_text_modes_follow_tag_setting` | A = LF。設定ファイルなし(`append_tags_by_default` は既定で true) | (1) `articles.copyText` を part = body / tags / full で (2) 起動したまま `.auto-note/settings.json` に `{"append_tags_by_default": false}` を書いて同じ 3 つ (3) `{part: "bogus"}` (4) A を BADYAML にして `{part: "body"}` | (1) `"本文A\n\n#x"` / `"#x"` / `"記事A\n\n本文A\n\n#x"` (2) `"本文A"` / `"#x"` / `"記事A\n\n本文A"` (3) code -32602 (4) `ERR(article_parse, yaml)` |
| M01 `test_set_status_matches_workflow` | A = CRLF を X と Y に | X: `workflow.set_article_status(p, "ready")`。Y: `articles.setStatus {path: A, baseHash: H(CRLF), status: "ready"}` | バイト列が一致、`result.hash == H(disk)` |
| M02 `test_set_status_conflict_and_invalid` | A = LF、外部で変更 / A = LF | `articles.setStatus` に古い baseHash / `status: "bogus"` | kind conflict で disk 不変 / code -32602 |
| M03 `test_mark_published_sets_url` | A = LF | `articles.markPublished {path: A, baseHash: H(LF), url: "https://note.com/x/n/abc"}` | get の meta.status が published、meta.publishedUrl が url、meta.publishedAt が `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$` |
| M04 `test_mark_published_checks_hash_and_preserves_history` | A = LF | (1) `articles.markPublished {path: A, baseHash: H(b"old"), url: "https://note.com/x/n/abc"}` (2) 同じ入力で `baseHash: H(LF)` | (1) kind conflict、`details.currentHash == H(LF)`、`disk(A) == LF` (2) OK、get の meta.status が published。どちらの後も `revs(A)` が空 |
| V01 `test_preview_uses_unsaved_text` | A = LF | `preview.render {path: A, text: "---\ntitle: 新題\ntags:\n  - x\n---\n\n新本文\n"}` | title `新題`、`bodyMarkdown == "新本文\n\n#x"`(既定で `append_tags_by_default` が true)、hashtags `#x`、`disk(A) == LF` |
| V02 `test_preview_first_h1_becomes_title` | A = LF | text = NOFM の文字列 | title `見出し`、`bodyMarkdown == "本文"` |
| V03 `test_preview_parse_errors` | A = LF | text = BADYAML / `""` | OK、parseError.reason が yaml / empty_body、title null |
| X01 `test_utf8_size_limit_across_rpc_methods` | A = LF。`articles/big.md` = T4 の UTF-8、`articles/huge.md` = HUGE、`articles/c.md` = `b"\r\n"`。この順で実行 | (1) `autosave.write {text: T4}`、続けて `{text: T4P}` (2) `preview.render {text: T4}` / `{text: T4P}` (3) `articles.list {}` (4) `articles.save {text: T4, baseHash: H(LF)}` (5) `articles.save {path: "articles/c.md", text: "\n" × 2,097,153, baseHash: H(b"\r\n")}` | (1) written true、次は `ERR(validation, too_large)` で退避のバイト列は T4 のまま (2) OK で `bodyMarkdown == T4` / `ERR(validation, too_large)` (3) big.md は error null、huge.md は `error.reason == "too_large"` (4) OK、`len(disk(A)) == 4194304` (5) `ERR(validation, too_large)`(CRLF にすると 4,194,306 バイト)、`disk == b"\r\n"` |
- ロックの外に置くテスト(実装前から通るため): `tests/api/test_tk_save_contract.py::test_tk_save_sequence_unchanged`。`src/auto_note/gui.py` をテキストとして読み、`save_editor` に `_read_text(article.source) != text`、`create_revision(self.project_dir, article.source)`、`write_text_atomic(article.source, text)` があり、`_read_text` が `read_text(encoding="utf-8-sig", errors="replace")` であることを確かめる。落ちたら K01 の手順と §4.1 を見直す。
- S9 で足したテスト。落ちる 11 件は新規ファイル `tests/acceptance/p1/test_p1_s9.py` に置く(ロック対象。既存の 7 ファイルと `conftest.py` は 1 バイトも変えず、補助関数はこのファイルの中に書く)。`gate.py red` はこのファイルだけを対象にする(既存ファイルは実装済みで通るため)。すでに通る回帰固定は、ロックの外の `tests/api/test_p1_pins.py` と `tests/test_inspect.py` に置く。
- 追加の記法: `PAD4 = b"---\ntitle: t\nstatus: draft\n---\n\n" + b"a" × 4,194,271 + b"\n"`(ちょうど 4,194,304 バイト。テスト内で `len` を assert する)。「読めなくする」= POSIX は `chmod(0)`(euid が 0 なら本体の前で return)、Windows はテスト側で `msvcrt.locking` により全バイトをロックしたまま呼ぶ(**未検証の仮定**。効かなければ Windows では本体の前で return)。

S9 追加テストの入力と期待値(テスト名 / 入力 / 期待値):
**落ちる 11 件(`tests/acceptance/p1/test_p1_s9.py`、ロック対象)**。どれも HEAD 780a901 で落ちることを実測済みです。
- L08 `test_list_unreadable_file_is_io_row` / `articles/ok.md` = LF、`articles/bad.md` = LF を「読めなくする」。その後はじめての呼び出しとして `articles.list {}`、続けて `{status: "published"}`、`{query: "zzz"}`、`articles.get {path: "articles/bad.md"}` / `{}` は OK で 2 件、`total == totalAll == 2`。bad は `error.reason == "io"`、`error.message` が空でない文字列、`title == "bad.md"`、`status` / `bodyChars` / `issues` が null、`sizeBytes == len(LF)`。ok は error null。published と zzz はどちらも [bad] だけで `totalAll == 2`。get は kind io で `retryable == true`。
- H12 `test_history_article_name_with_dotdot` / `articles/a..b.md` = LF、save(E)。`history.list`、その id で `history.read`、id を `".."` / `"."` / `"x..y.md"` にした `history.read`、最後に最初の id で `history.restore` / list は 1 件で id の末尾が `-save-a..b.md`。read は OK で `text == T(LF)`。`".."` と `"."` は `ERR(validation, malformed_id)`、`"x..y.md"` は kind not_found。restore は OK で `disk == LF`。
- H13 `test_history_ignores_non_ascii_digit_names` / A = LF を 1 回保存。`revs(A)` に通常ファイル `２０２６０１０１-000000-save-記事A.md` と `20260101-000000-save-記事A-２.md` を置く。list、続けてその 2 つの id で read と restore / list は 1 件(保存で出来たもの)。2 つの id は read も restore も kind not_found、disk 不変、置いたファイルは残る。
- M05 `test_set_status_too_large_result_keeps_article` / `articles/s.md` = PAD4。前提として別フォルダの複製に `workflow.set_article_status(copy, "scheduled")` を実行し、`len > 4194304` を assert。(1) `setStatus {baseHash: H(PAD4), status: "ready"}` (2) `setStatus {baseHash: (1) の hash, status: "scheduled"}` (3) `articles.get` / (1) OK で `sizeBytes == 4194304`。(2) `ERR(validation, too_large)`、`details.maxBytes == 4194304`、`disk` は (1) の後と同じ、`articles/` は `s.md` だけ。(3) OK。
- M06 `test_mark_published_too_large_url_keeps_article` / A = LF。`markPublished {baseHash: H(LF), url: "https://note.com/" + "a" × 4,194,304}` / `ERR(validation, too_large)`、`disk(A) == LF`、`revs(A)` が空、`articles/` は `記事A.md` だけ。
- C08 `test_duplicate_too_large_result_leaves_no_file` / `articles/s.md` = PAD4。前提として別フォルダで `workflow.duplicate_article` の結果が `> 4194304` を assert。`articles.duplicate {path: "articles/s.md"}` / `ERR(validation, too_large)`、`articles/` は `s.md` だけ、`disk == PAD4`。
- C09 `test_create_too_large_leaves_no_file` / 空の project、設定ファイルなし。`articles.create {title: "y", tags: ["a" × 4,194,304]}` / `ERR(validation, too_large)`、`articles/` にファイルが 1 つもない(フォルダの有無は問わない)。
- C10 `test_create_invalid_default_status_falls_back_to_draft` / `.auto-note/settings.json` = `{"default_status": "bogus"}`。`articles.create {title: "x"}`、続けて結果の path で `articles.get` / create は OK。`articles/` のファイルは 1 件。get の `meta.status == "draft"`、parseError null。
- A11 `test_get_ok_when_autosave_dir_unusable` / A = LF。`.auto-note/` を作り、`.auto-note/autosaves` を通常ファイルとして作る。`articles.get` / OK で `autosave == {exists: false, sizeBytes: 0, updatedAtMs: null, newerThanArticle: false, restorable: false}`。Linux では現状 io で落ちる。Windows では現状でも通る見込み(未検証)。
- A12 `test_get_offers_restore_when_autosave_unreadable` / A = LF。`auto_note.autosave.write_autosave(P, P/A, "退避")`、退避の mtime を記事 + 100 秒にし、退避を「読めなくする」。`articles.get`、続けて `autosave.read` / get は OK で `autosave.exists == true`、`sizeBytes == 6`、`newerThanArticle == true`、`restorable == true`。read は kind io で `retryable == true`。
- A13 `test_autosave_read_ok_when_article_unreadable` / (1) A = CP932、退避 `"退避"`(mtime は記事 + 100 秒)(2) 同じ状態で退避の mtime を記事 − 10 秒に (3) A = HUGE、退避 `"退避"`(記事 + 100 秒)。それぞれ `autosave.read` / (1) OK、`text == "退避"`、exists true、newerThanArticle true、restorable true。(2) OK、text は返る、restorable false。(3) OK、`text == "退避"`、restorable true。
**すでに通る回帰固定 9 件(ロックの外、`gate.py red` の対象外)**
- N01 `tests/api/test_p1_pins.py::test_save_double_bom_collapses_to_single_with_revision` / `articles/d.md` = `BOM + BOM + b"# t\n\nx\n"`。get → `save {text: get.text, baseHash: get.hash}` / `get.text == "\ufeff# t\n\nx\n"`、`get.bom == true`。save は changed true、revisionId が null でない、`disk == BOM + b"# t\n\nx\n"`、revs が 1 件でバイト列が元のまま。
- N02 `…::test_preview_issues_skip_image_existence_but_list_counts_it` / `IMG = "---\ntitle: 記事A\n---\n\n本文A\n\n![x](missing.png)\n"`、A = IMG。`preview.render {path: A, text: IMG}` と `articles.list {}` / preview の issues に level error がなく、message に `画像` を含むものがない。list の `items[0].issues.errors == 1`。
- N03 `…::test_default_log_dir_not_created_until_first_record` / 空のフォルダを project に、`--log-dir` なしで起動。`system.ping`、`articles.get {path: "../x.md"}`、`articles.list {}` / 順に OK、`ERR(validation, traversal)`、OK。その後も project フォルダが空(`.auto-note` がない)。
- N04 `…::test_history_restore_and_read_reject_oversized_revision` / A = LF を 1 回保存(`disk == b"x\n"`)。`revs(A)` に `20260101-000000-save-記事A.md` = HUGE を置く。その id で restore と read / どちらも `ERR(validation, too_large)`、`disk(A) == b"x\n"`、`revs(A)` のファイル名の集合が不変。
- N05 `…::test_autosave_write_rejected_when_article_not_utf8` / A = CP932、退避 `"退避"` あり。`autosave.write {text: "新"}` / `ERR(article_parse, encoding)`、退避のバイト列は `"退避".encode()` のまま。
- N06 `…::test_get_reports_invalid_utf8_autosave_as_not_restorable` / A = LF、退避ファイル = `b"\xff\xfe"`(mtime は記事 + 100 秒)。`articles.get` / OK、`autosave.exists == true`、`newerThanArticle == true`、`restorable == false`。
- N07 `…::test_history_accepts_uppercase_md_extension` / `articles/u.MD` = LF。`save {text: "x\n", baseHash: H(LF)}` → `history.list` → その id で read / list は 1 件で id の末尾が `-save-u.MD`。read は `text == T(LF)`。
- N08 `…::test_create_validation_reasons` / 空の project。`articles.create {title: "   "}` と `{title: "x", template: "nope"}` / `ERR(validation, empty_title)` と `ERR(validation, unknown_template)`。
- `tests/test_inspect.py::test_inspect_article_checks_images_by_default` / `a = article.parse_article_text(IMG, tmp_path/"a.md")`。`inspect_article(a)` と `inspect_article(a, check_images=False)` / 前者は issues に level error が 1 件あり、message が `画像ファイルが見つかりません` で始まる。後者は level error が 0 件。
## 9. フロント側の受け入れ基準
単体(vitest + testing-library。`app/web/src/rpc/mock.ts` を P1 メソッドの偽サイドカーに広げる。OS で開く処理は `app/web/src/lib/opener.ts` の `openPath(absPath)` と `openExternal(url)` に集約し、テストはこの 2 つを差し替える):
| テスト名 | 期待 |
|---|---|
| `editor marks dirty only when text differs from loaded text` | 入力で未保存の表示が出て、元の文字列に戻すと消える |
| `ctrl+s saves with baseHash and clears dirty` | Ctrl+S で `articles.save` が 1 回、`baseHash` は直前の get / save の hash。成功後に未保存の表示が消え、次の保存は新しい hash を使う。ブラウザの既定動作は止める |
| `ctrl+s during IME composition saves committed text` | 変換中の Ctrl+S は、確定後のテキストで保存する |
| `switching article with unsaved changes asks save/discard/cancel` | 保存 = save の成功後に移動(失敗したら移動しない)、破棄 = 移動(退避は消さない)、キャンセル = 選択を元に戻す。確認の前に `autosave.write` を呼ぶ(`gui.py:5210`)。別のルートへの移動と、ウィンドウを閉じる操作でも同じ確認が出る |
| `conflict dialog offers reload, overwrite, cancel` | kind conflict でダイアログを出す。読み込む = 自分の text を `autosave.write` してから get し直す。上書き = `details.currentHash` で再送。キャンセル = 未保存のまま。`currentHash` が null なら「ファイルが削除されています」と出す |
| `autosave fires 2s after last input, at most every 30s` | 入力が止まって 2 秒後、入力が続く間は 30 秒ごとに `autosave.write`。未保存の変更がなければ呼ばない |
| `restore offer appears when autosave.restorable` | get の `autosave.restorable` が true なら復元を提案する。はい = text を読み込み未保存にする。いいえ = 同じ起動中は、その退避を再提案しない(`gui.py:5131`)。ただし、いいえの後に空でない退避を新たに書けたとき(または履歴の復元に成功した後に書けたとき)は、その新しい退避を次に開いたときに提案する(§16) |
| `parse error shows banner but keeps editor usable` | `parseError` があるとバナーを出し、編集と保存はできる。`article_parse / encoding` と一覧の `unsupported_location` は読み取り不可の案内を出し、エディタを開かない |
| `preview sanitizes html` | `<script>`、`onerror=`、`javascript:` のリンクが DOM に入らない |
| `filters call articles.list and clear resets both` | 検索語と状態の変更で `articles.list` を呼び直し、絞り込み解除で `query: ""`、`status: "all"` に戻る |
| `test_preview_debounces_renders_markdown_and_opens_external_links` | 300 ms 以内に 3 回入力すると、最後の入力から 300 ms 後に `preview.render` が 1 回だけ、最後の text で呼ばれる。`bodyMarkdown` が `"## 見出し\n\n**太字** [l](https://example.com)"` なら h2、strong、a が DOM に出る。リンクをクリックすると `openExternal("https://example.com")` が 1 回呼ばれ、画面は遷移しない |
| `test_create_skips_default_editor_and_explicit_open_uses_rust_opener` | 新規作成で `articles.create` → 一覧を更新 → 新しい記事を選んでエディタに表示する。この間 `openPath` は呼ばれない(D6)。「ファイルを開く」で `openPath(get の absPath)` が 1 回。「履歴フォルダ」で `history.list {ensureDir: true}` の後に `openPath(dirAbsPath)` が 1 回 |
| `io error row tries get and offers retry` | 一覧の行が `error.reason: "io"`、mock の `articles.get` が 1 回目は kind io、2 回目は成功。行を選び、「再試行」を押す。選択で `articles.get` が 1 回呼ばれ、再試行の案内が出てエディタは開かない。再試行でもう 1 回呼ばれ、エディタが開く(`unsupported_location` と違い、読み取り不可の扱いにしない) |
| `restore offer survives autosave.read failure` | get の `autosave.restorable` が true、mock の `autosave.read` が kind io。提案で「はい」を押す。エラーの案内が出る。エディタは記事の text のままで、未保存にならない。`autosave.clear` は呼ばれない |

E2E(実サイドカー + 一時 project。**実行手段は 2026-12-05 に変更**: Playwright の Chromium + Vite + WebSocket 中継 `app/e2e/bridge.mjs` + 実サイドカー。テスト専用トランスポートは `VITE_E2E_BRIDGE` のときだけ有効。Tauri シェル本体の経路(invoke → Rust、閉じる確認の Tauri 分岐、`open_project_path`、実 IME、`\\?\` と junction)は、P2 着手前に Windows の `tauri dev` で下の 5 シナリオを手動で 1 回確認する。実アプリでの自動 E2E は P7 までに入れる):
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
| `src/auto_note/api/schemas.py` / `server.py` / `errors.py` / `methods/system.py` | params のモデルを追加 / `_serve` で登録 / `ErrorKind.IO = "io"` を追加 / `register_test_methods` に `test.pause`・`test.resume` を追加 |
| `src/auto_note/article.py` | `parse_article_text` の切り出しだけ。`tests/test_article.py` で守る |
| `docs/migration/ipc-protocol.md` | §3 に kind `io`、§4 に P1 メソッドと `test.pause` / `test.resume` を追加。プロトコルは 1 のまま(未知の kind は `app/web/src/rpc/error.ts` が `internal` に落とす) |
| `app/web/src/rpc/error.ts`、`app/src-tauri/src/error.rs` | kind `io` を追加。Rust の `ErrorKind` は serde の閉じた enum なので、足さないと応答を読めない見込み(**失敗時の挙動は未確認**) |
| `app/web/src/rpc/mock.ts`、`app/web/src/lib/opener.ts`(新規)、記事ルートの画面一式(新規) | §9 |
| `docs/migration/parity.csv` | P1 行の api_method を §4 の名前に直す(`articles.getBody` → `articles.copyText`、`articles.restoreHistory` → `history.restore`、`articles.history` → `history.list`、`autosave.list` / `autosave.offerRestore` → `autosave.read`、`autosave.save` → `autosave.write`、`mark_published` → `articles.markPublished`、`app.close` は空欄)。完了した行を done に |
| `tests/acceptance/p1/*`、`tests/api/test_tk_save_contract.py` | §8 |
| `src/auto_note/inspect.py` | `inspect_article` に `check_images: bool = True` を追加(§7)。既定は従来どおりで、Tk 版・CLI の呼び出し元は変えない。`tests/test_inspect.py` で守る |
| `src/auto_note/api/logging_setup.py`(と `server.py` の呼び出し) | `--log-dir` を省いたときの既定のログ(`<project>/.auto-note/logs`)は、最初のログ記録のときにフォルダとファイルを作る(`configure_logging(log_dir, delay=True)`)。起動しただけ、または失敗した呼び出しだけでは project に何も作らない。`--log-dir` を指定したときは従来どおり起動時に作る |
| `tests/acceptance/p1/test_p1_s9.py`(新規、ロック対象)、`tests/api/test_p1_pins.py`(新規)、`tests/test_inspect.py`(新規) | §8 の S9 追加分 |
| `app/web/src/rpc/` の型と `mock.ts` | `ListItem.error.reason` に `io` を追加 |
- 変えない: `history.py`、`autosave.py`、`workflow.py`、`scaffold.py`、`settings.py`、`gui.py`。P0 以前からある既存コードへの変更は、この表に載せたものだけ(`article.py`、`inspect.py`、`api/logging_setup.py`、`api/server.py`、`api/schemas.py`、`api/errors.py`、`api/methods/system.py`)。
## 11. 壊れうる箇所と検知
| 箇所 | 検知 |
|---|---|
| Tk 版の保存手順が変わり、golden の基準がずれる | `test_tk_save_sequence_unchanged` |
| 薄い層が改行・BOM・末尾の改行をいじる | S01〜S06、K01、K02 |
| 同時の保存で後勝ちになる。復元の途中の内容を読む | S22、H10 |
| 記事どうしで履歴が混ざる(既存の不具合) | H03、H05、H09、H11 |
| `history.create_revision` に新しい label が増えると、そのリビジョンが一覧に出なくなる | 検知なし。label を足すときは §6 の 5 種と H11 を直す |
| 自動退避のパスが Tk 版とずれる(絶対パスの作り方の違い) | A01、A07 |
| `history.restore_revision` は `shutil.copy2` で、原子的でない。mtime がリビジョンの時刻に戻るため、古い退避が「新しい」と判定されうる | 直前に `before-restore` が残る(H04)。提案は内容比較で抑える(A06) |
| Tk 版と Tauri 版を同時に開くと、Tk 版は競合を検出せずに上書きする | Tauri 側は次の保存で conflict になる(S08) |
| 1 ファイルの読み取り失敗で一覧全体が落ちる | L08 |
| 書き込み系がエラーを返したのに、ファイルが変わっている・残っている | M05、M06、C08、C09 |
| サイズ確認を「書いてから戻す」で実装する | テストでは検知できない。レビューで §3 と照合する |
| 退避や記事の読み取り失敗が、別の操作のエラーになる | A11、A12、A13 |
| 新しい `ArticleError` が `empty_body` に化ける | テストなし(届く入力がない)。レビューで `file_errors` の対応を確認する |
| `inspect_article` の既定挙動が変わり、Tk 版の画像チェックが消える | `tests/test_inspect.py` |
| setStatus / markPublished の空実行と本番で結果のサイズが変わる | 起きない想定(status と url は同じ、`published_at` は固定幅)。M01 がバイト一致を守る |
## 12. 範囲外
- CSV 出力(`export_inventory_action`)とダッシュボード(`open_dashboard`)。§14 の決定 4 を参照。メタ情報ダイアログ、公開予定の保存・削除、画像挿入、カバー設定(P1 の行にない)。プレビューでのローカル画像の表示、note の表示との厳密な一致。
- サブフォルダにある記事の編集(D7)。ファイル監視による外部変更の即時通知、差分表示、3 者マージ。リビジョンの上限・間引き、`history.revision_dir` の命名の修正、既存履歴の移行。
- fsync による電源断への耐久性(`write_text_atomic` は fsync しない)、POSIX の権限の保持(保存後は 0600 になる。Tk 版と同じ)、macOS の NFD ファイル名、Windows の予約名。
- cp932 など UTF-8 以外の読み書き(§14 の決定 2)。
- 長すぎる title(ファイル名の上限超え)は kind `io` になる(Tk 版も OSError。実測: `あ` × 300 で `io`、ファイルは出来ない)。文字数の上限は P1 では設けない。
- 先頭に BOM が 2 個以上あるファイルの厳密な往復(§3 のとおり 1 個に収束する)。
## 13. 未決だった点(§14 で決定済み)
1. **BOM**: 「BOM を保持」と「Tk 版とバイト一致」は両立しない(Tk 版は BOM を消す)。 (a) 保持する / (b) Tk 版に合わせて消す。
2. **cp932 の既存ファイル**: (a) 開かず、保存も拒否する / (b) cp932 として開き、cp932 のまま保存する / (c) 開いて、保存時に UTF-8 へ変換する。
3. **`articles/` 自体が symlink の環境**: (a) 拒否する / (b) `articles` 直下の 1 段だけ許し、その下の symlink は拒否する。
4. **CSV 出力とダッシュボード**: (a) 既存関数を呼ぶだけの R2 の別チケットにして P1 中に済ませる / (b) parity.csv の phase を P2 に移す。

## 14. 決定(2026-12-05 ユーザー回答)
- 未決 1(BOM): **(a) 保持する**。S03 / S15 / S18 / K02 をこのまま使う。
- 未決 2(cp932): **(a) 開かず、保存も拒否する**。G06 / S20 をこのまま使う。
- 未決 3(articles 自体が symlink): **(a) 拒否する**(symlink は使っていない)。P03 で確かめる。
- 未決 4(CSV 出力とダッシュボード): **(a) R2 の別チケットにして P1 の期間中に済ませる**。この SPEC の受け入れテストには含めない。
## 15. 変更点(S6b 反映、2026-12-05)
- 履歴の矛盾は (iii) で解いた。記事を `articles` 直下に限り(D7、§5 の `not_direct_child`)、label を既存の 5 種に限る(§6)。label の限定だけでは `articles/日/a.md` と `articles/a.md` を区別できないことを実測したため。履歴フォルダの命名は変えていない。
- D7 の影響: `article_glob` でサブフォルダを使っている場合、その記事は一覧にエラー行として出るだけで開けない。使っているならユーザーの確認が要る。
- テストを 11 件追加: L07、P03、S24、H09、H10、H11、C07、M04、X01(以上 §8)と、フロントの 2 件(§9)。H11 は (iii) の label 限定を確かめるために足した。
- `articles` 自体が symlink のとき、一覧は空にせず `validation` / `symlink` を返すと決めた(§5)。
- テスト専用の `test.pause` / `test.resume` と通知 `test.paused` を定義した(§4)。H10 が使う。
- 上限の数え方を明確にした(§3)。ちょうど 4 MiB は通す。save は CRLF・BOM に変換した後のバイト数でも数える(保存できるのに開けないファイルを作らないため)。
- `articles.copyText` の出力を設定ごとに明記(§4)。`history.list` に `ensureDir` を追加。退避のパスが通常ファイルでなければ `exists: false`(§6)。
- M01〜M03 の入力に `path` と `baseHash` を明記。P01 の対象に `history.read` を追加。`details.reason` が必須なのは `validation` と `article_parse` だけに直した。
## 16. 変更点(S9 実装レビュー反映、2026-12-05)
- B1: 1 ファイルの `OSError` は一覧の行のエラー(`error.reason: "io"`)にした。全体が `io` になるのはフォルダの列挙が失敗したときだけ(§3、§4)。
- m1: 履歴 id の拒否を「`/` か `\` を含む、または `.` / `..` そのもの」に狭めた。id は一覧との完全一致でしか使わないと明記(§5)。`articles/a..b.md` の履歴を読めなかったため。
- m3: 履歴名の数字を ASCII の `[0-9]` に限定。拡張子は大文字小文字を問わないと明記(§6)。
- m5: 書き込み後のサイズ確認を `create` / `duplicate` / `setStatus` / `markPublished` / `history.restore` にも広げ、超えるなら何も変えないと決めた(§3、§4、§6)。実測で、エラーを返した時点で記事が書き換わっていた。
- m6: `articles.get` は退避側の失敗で失敗しない。`autosave.read` のエラーは退避自体が原因のときだけ。内容を比べられないときは Tk 版の条件で `restorable` を決める(§6)。
- m7: `default_status` が Status の 4 種でなければ `draft` とみなす。`create` の reason 名(`empty_title`、`unknown_template`)を明記。対応表にない `ArticleError` は `internal`(§3、§4)。
- m8: `inspect.inspect_article(check_images=)` と、既定ログの遅延作成を、変更対象として認めた(§7、§10)。
- m2: BOM が 2 個以上あるファイルは、無変更の保存で 1 個に収束する(現状のまま。§3、§12)。
- テストを追加: 落ちる 11 件(L08、H12、H13、M05、M06、C08、C09、C10、A11、A12、A13)、回帰固定 9 件(N01〜N08、`test_inspect_article_checks_images_by_default`)、フロント 2 件。ロック済みテストの意味は変えていない。
- フロント(S9 レビュー 3 回目): 「いいえ」で再提案を止めるのは、断ったその退避に限る。その後に空でない退避を書けたら、次に開いたときに提案する。Tk 版はセッション中に二度と提案しないので、ここは Tk 版と違う。理由は、破棄の確認で「次に開いたときに復元できます」と案内した内容を守るため(§9)。
