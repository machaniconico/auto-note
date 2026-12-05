# auto-note IPC プロトコル v1(Tauri ⇄ Python サイドカー)

Tauri(Rust)が Python サイドカーを子プロセスとして起動し、stdin/stdout で JSON-RPC 2.0 をやり取りする。

## 1. 伝送
- 1 メッセージ = 1 行の JSON(NDJSON)。改行は `\n`。エンコーディングは常に UTF-8 で、OS のロケールに依存しない。
  - Rust は起動時に `PYTHONUTF8=1` と `PYTHONIOENCODING=utf-8` を設定する。サイドカーは入力を UTF-8 としてデコードする。
  - JSON は `ensure_ascii=False` で直列化し、孤立サロゲートを U+FFFD に置き換えてから UTF-8 で送る。
- **親が受け取る stdout はプロトコル専用。** サイドカーは起動時に fd 1 を複製してプロトコル出力に確保し、fd 1 を fd 2 に差し替える。通常の stdout 出力は stderr に流れる。サイドカーのログは stderr とログファイルに出す。既定のログファイルは初回のログ記録時に作る。
- プロトコル出力の書き込みまたは flush が `OSError` で失敗したら、ログに記録し、終了コード 1 で終了する。
- 1 メッセージの上限は 16 MiB。これを超える行を受け取ったら、その行を捨てて `-32700` を返す。
- 起動コマンド(開発時): `<python> -m auto_note.api.server --project-dir <dir> [--log-dir <dir>]`
  - `<python>` は環境変数 `AUTO_NOTE_PYTHON` で指定する。未設定なら Windows は `python`、それ以外は `python3`。
  - Windows で `AUTO_NOTE_PYTHON` を指定する場合は、venv の `Scripts\python.exe` ランチャーを避け、auto-note と依存パッケージを読み込めるベースインストールの `python.exe` を推奨する。
  - `test.*` メソッドはテスト起動時に `--enable-test-methods` を明示した場合だけ登録する。Rust はこの引数を付けずに起動する。
  - 配布時は同梱の python-build-standalone を使う(P0 では未実装)。

## 2. メッセージ
- リクエスト: `{"jsonrpc":"2.0","id":<int>,"method":"<ns.name>","params":{...}}`。params は省略可で、省略時は `{}` と同じ。
- 応答: `{"jsonrpc":"2.0","id":<int>,"result":...}` か `{"jsonrpc":"2.0","id":<int>,"error":{...}}`
- 通知(サイドカーから Rust へ): `{"jsonrpc":"2.0","method":"<ns.name>","params":{...}}`。id は付けない。
- 応答はリクエストの順番どおりとは限らない。対応は id で取る。

## 3. エラー
```
error = {"code": <int>, "message": "<日本語>", "data": {
  "kind": "<Kind>", "message": "<日本語>", "hint": "<日本語>|null",
  "retryable": <bool>, "traceId": "<32 hex>", "details": {...}|null }}
```
| code | kind | 用途 |
|---|---|---|
| -32700 | `parse` | JSON として読めない、または行が大きすぎる |
| -32600 | `validation` | JSON-RPC として不正(`jsonrpc` / `id` / `method` がない) |
| -32601 | `not_found` | メソッドが存在しない |
| -32602 | `validation` | params がスキーマに合わない |
| -32000 | 業務エラー(下の一覧) | `ApiError` として送出される |
| -32603 | `internal` | 想定していない例外。traceback はログにだけ残し、message には出さない |

業務 kind の一覧: `validation` `not_found` `conflict` `article_parse` `io` `browser_login_required` `browser_selector` `browser_timeout` `cancelled` `sidecar_restarted` `internal`

- `io` はファイル操作の失敗を示す。P1 メソッドでは `retryable: true` を返す。
- `sidecar_restarted` は Rust だけが生成する。サイドカーが再起動したとき、処理中だったリクエストをこれで失敗させる。
- id が読めないリクエストへの応答は `"id": null` にする。
- サイドカーが応答を JSON に直列化できない場合は、同じ id で `-32603` を返す。Rust が壊れた JSON 応答を受信した場合、トップレベルの id を復元できれば、対応するリクエストを kind `internal` で直ちに失敗させる。

## 4. メソッド

### P0
| method | params | result |
|---|---|---|
| `system.hello` | `{"clientProtocol": 1, "clientVersion": "<str>"}` | `{"protocolVersion": 1, "appVersion": "<auto_note のバージョン>", "pid": <int>, "projectDir": "<絶対パス>"}`。`clientProtocol` が 1 でなければ kind `validation` |
| `system.status` | `{}` | `system.hello` と同じ接続情報を返す。フロントの接続表示に使う |
| `system.ping` | `{}` | `{"ok": true}` |
| `system.shutdown` | `{}` | `{"ok": true}`。応答を送ってから終了コード 0 で終わる。実行中のジョブには cancel を立て、最大 2 秒待つ |
| `job.list` | `{}` | `{"jobs": [{"jobId","kind","state","startedAt"}]}`。state は `running` / `done` / `failed` / `cancelled` |
| `job.cancel` | `{"jobId": "<str>"}` | `{"ok": true}`。jobId が存在しなければ kind `not_found`。すでに終わったジョブには何もしない |
| `system.demoJob` | `{"steps": <int 1..100>, "intervalMs": <int 0..1000>}` | `{"jobId": "<str>"}` をすぐ返す。ジョブ基盤の検証用で、P3 で実ジョブに置き換えたら削除する |

### ジョブの通知

- `job.cancel` はキャンセルフラグを立てる。ジョブの処理がキャンセルを表す `ApiError` を送出したときに `cancelled` となり、処理が返した結果や別のエラーは保持する。終了処理の待機期限までに停止しないジョブは `failed` (kind `internal`) とする。
- `job.progress` `{"jobId","step":<int>,"total":<int>|null,"message":"<日本語>"}`
- `job.log` `{"jobId","level":"info|warn|error","message"}`
- `job.done` `{"jobId","state":"done|failed|cancelled","result":...|null,"error":<error.data>|null}`。1 ジョブにつき必ず 1 回だけ送る。

### P1

型、エラーの詳細、保存と復元の手順は [P1 SPEC §3〜§7](p1-spec.md#3-共通規約) を参照。

| method | params | result |
|---|---|---|
| `articles.list` | `{query?, status?, sort?, limit?, offset?}` | `{items, total, totalAll}` |
| `articles.get` | `{path}` | `ArticleRef & {text, newline, bom, meta, parseError, autosave}` |
| `articles.save` | `{path, text, baseHash}` | `ArticleRef & {changed, revisionId, autosaveCleared, meta, parseError}` |
| `articles.create` | `{title, tags?, template?}` | `ArticleRef` |
| `articles.duplicate` | `{path}` | 複製先の `ArticleRef` |
| `articles.templates` | `{}` | `{templates: [{key, label}]}` |
| `articles.setStatus` | `{path, baseHash, status}` | `ArticleRef` |
| `articles.markPublished` | `{path, baseHash, url?}` | `ArticleRef` |
| `articles.copyText` | `{path, part: "body" \| "tags" \| "full"}` | `{text}` |
| `articles.exportCsv` | `{}` | `{absPath, relPath, name}` |
| `articles.dashboard` | `{}` | `{absPath, relPath, count}` |
| `autosave.read` | `{path}` | `Autosave & {text}` |
| `autosave.write` | `{path, text}` | `{written, cleared, sizeBytes, updatedAtMs}` |
| `autosave.clear` | `{path}` | `{cleared}` |
| `history.list` | `{path, ensureDir?}` | `{revisions: [{id, label, createdAtMs, sizeBytes}], dirAbsPath}` |
| `history.read` | `{path, id}` | `{id, text}` |
| `history.restore` | `{path, id}` | `ArticleRef & {beforeRestoreId}` |
| `preview.render` | `{path, text}` | `{title, bodyMarkdown, tags, hashtags, summary, cover, stats, issues, parseError}` |
| `test.pause` | `{point: "history.restore"}` | `{ok: true}`。次の復元を 1 回停止する |
| `test.resume` | `{point: "history.restore"}` | `{ok: true}`。停止中の復元を再開する |

- `ArticleRef` は `{path, name, absPath, hash, mtimeMs, sizeBytes}`。ハッシュはファイルの生バイト列の SHA-256。
- `articles.save` の `baseHash: null` は、保存先に記事が存在しないことを要求する。
- `test.pause` と `test.resume` は `--enable-test-methods` 指定時だけ使える。停止時に通知 `test.paused {point: "history.restore"}` を送り、最大 10 秒待つ。
- `articles.list` の `items[].error.reason` は `yaml` / `frontmatter` / `empty_body` / `encoding` / `too_large` / `unsupported_location` / `io`。`io` はそのファイルだけを読めなかったことを示し(ロック中、権限なし、オフラインのプレースホルダなど)、応答全体は成功する。`articles` フォルダの列挙に失敗したときだけ、応答全体が kind `io` になる。
- `articles.get` の `autosave` は補助情報で、自動退避を読めなくても `articles.get` は失敗しない。退避自体のエラーは `autosave.read` が返す。
- `history.read` / `history.restore` の `id` には、`history.list` が返した `id` をそのまま送る。`/` か `\` を含む id と、`.` / `..` は `validation` / `malformed_id`。一覧にない id は `not_found`。
- 記事を作る・書き換えるメソッド(`articles.save` / `create` / `duplicate` / `setStatus` / `markPublished`、`history.restore`)は、結果が 4 MiB を超えるなら `validation` / `too_large`(`details.maxBytes`)を返し、ファイルを変えない。
- `articles.create` の `validation` の reason は `empty_title` / `unknown_template` / `too_large`。`settings.default_status` が不正な値のときは `draft` で作る。
- `articles.exportCsv` は `.auto-note/reports/` に記事一覧 CSV を出力する。`articles.dashboard` は `.auto-note/dashboard.html` と `.auto-note/helpers/` の補助ページを生成し、`count` に対象記事数を返す。ブラウザで開く処理はフロントエンドが行う。
- 両メソッドの `relPath` はプロジェクトからの相対パスで、区切りは `/`。対象の記事がない場合は `validation` と `details.reason: "no_articles"` を返す。

### P2

詳細は [P2 SPEC](p2-spec.md) を参照。params の型は厳密に検証し、余分なキーは拒否する。`path` は P1 と同じく `articles/` 直下の `.md` を指定する。

| method | params | result |
|---|---|---|
| `quality.run` | `{}` | `{text, level, counts: {ok, warn, fail}}` |
| `check.article` | `{path}` | `{text, level, ok}` |
| `check.all` | `{}` | `{text, level, count}` |
| `review.article` | `{path}` | `{text, level, item: ReviewRow}` |
| `review.all` | `{}` | `{text, level, items: [ReviewRow]}` |
| `review.improvementPlan` | `{path}` | `{text, level, ready}` |
| `review.actionPlan` | `{}` | `{text, level}` |
| `publishReady.check` | `{path, helper?: bool = false}` | `{text, level, verdict, items: [{name, status, label, next}], helperAbsPath?}` |
| `publishReady.list` | `{}` | `{items: [{path, title, verdict, level}]}` |
| `publishReady.generateHelper` | `{path}` | `publishReady.check` と同じ。`helperAbsPath` は必須 |
| `publishReady.mark` | `{path, baseHash}` | `{text, level, newHash}` |
| `publishReady.runNext` | `{path}` | `{action: {id, params}}` |
| `publishReady.queue` | `{}` | `{text, level}` |
| `articles.updateMeta` | `{path, baseHash, title, summary, tags: string, cover}` | `{newHash}` |
| `images.check` | `{path}` | `{text, level, missing}`。`missing` は欠落件数 |
| `images.checkAll` | `{}` | `{text, level}` |
| `images.insert` | `{path, sourceAbsPath, altText, optimize?: bool}` | `{markdown, relativePath}` |
| `images.setCover` | `{path, baseHash, relativePath}` | `{newHash}` |

- `level` は `success` / `info` / `warning` / `error`。`ReviewRow` は `{path, title, status, score, ready, needsFix, items: [{category, level, message, action, penalty}]}`。
- `runNext` は最初の要確認項目から操作を決める。`id` は `articles.updateMeta` / `check.article` / `review.article` / `focusSchedule` / `focusStatus` / `publishReady.mark` / `publishReady.generateHelper` の場合に `params: {path}` を返す。未知の項目では `publishReady.check` と `params: {path, helper: true}` を返す。編集や状態更新に必要な値は画面側で揃える。`openHelper` の場合は `params: {absPath}` を返し、画面側が `openPath` を呼ぶ。ヘルパーの出力先は `.auto-note/publish-ready/`。
- `check.all` と `images.checkAll` は対象が空なら `validation/no_articles`。`review.all` は空の `items` と `記事レビュー対象がありません。` を返し、`publishReady.list` は空の `items` を返す。
- 記事を変更する操作は `baseHash` で競合を検出し、変更前に履歴を作る。P2 で追加する履歴ラベルは `before-status`。書き込み結果が 4 MiB を超える場合は `validation/too_large` を返す。

## 5. Rust 側の責務
- 起動したらすぐ `system.hello` を送る。`protocolVersion` が 1 でなければサイドカーを止め、起動エラーを UI に出す。
- 5 秒ごとに `system.ping` を送る(各 3 秒でタイムアウト)。3 回続けて失敗したら kill して再起動する。
  - 再起動は直近 60 秒に 3 回まで。超えたら諦めて、UI にイベント `sidecar://fatal` を送る。
  - 処理中だったリクエストは、すべて kind `sidecar_restarted` で失敗させる。
  - Rust は成功応答の `{"jobId": "..."}` で実行中ジョブを記録し、`job.done` で記録を外す。再起動時は旧サイドカーから届いた完了通知を処理したうえで、残った各ジョブに `job.done` (`state: "failed"`、`result: null`、`error.kind: "sidecar_restarted"`) を合成し、`rpc://notify` へ送る。
  - 起動中または再起動中に受けたリクエストは、`system.hello` が成功するまで最大 30 秒待つ。
- アプリ終了時は `system.shutdown` を送り、3 秒たっても終わらなければ kill する。Windows では Job Object(KILL_ON_JOB_CLOSE)に入れて、孫プロセスも終了する。
  - Windows では起動直後にサイドカーを Job Object に割り当てる。サイドカーの Python は起動直後に子プロセスを作らないため、割り当て前に孫プロセスは生まれない。
- フロントへの API: Tauri コマンド `rpc(method: String, params: Value) -> Result<Value, RpcErrorData>`。サイドカーからの通知はイベント `rpc://notify`(payload は `{method, params}`)として流す。`system.hello` と `system.shutdown` は Rust が管理し、フロントから呼ぶと kind `validation` を返す。
- 通常リクエストの既定タイムアウトは 30 秒。超えたら kind `internal`、message「応答がありませんでした」で失敗させる。
