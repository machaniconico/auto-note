# parity.csv の検査(scripts/check_parity.py)
gui.py の handler 候補を上位集合で集め、parity.csv の handler 列と両方向で一致させる。パターンの追い足しでは取りこぼしが出たため(2026-12-05)。
- 候補 = 次の (a)〜(c) の和集合。
  - (a) gui.py 全体で、呼び出されずに参照される `self.X` の X(`self.X` が Call.func でない。`app.X` や `cls.X` は対象外)。
  - (b) コールバックの式の中の、モジュール関数とローカル関数の参照(呼び出しでも `command=save` のような直接登録でもよい。ローカル関数は外側の関数名を候補にする)と `self.X(...)`。コールバックの式 = command= / callback= / func= の値、bind・bind_all・bind_class・tag_bind・after・after_idle・trace_add・protocol の callback 引数、すべての lambda の本体。式の中の対象はすべて集める。
  - (c) 従来の抽出(command=、bind 系、タプル・辞書、getattr、partial、同じ関数内の別名を変化がなくなるまで(循環しても止まる)、クロージャ → 外側のメソッド)。
- 絞り込み: X は gui.py に `def X` を持つメソッドかモジュール関数に限る(if / try / except 等のブロックの深さは問わない。関数の中で定義した関数は含めない)。例外として def が無い名前(継承メソッド `destroy` など)は、(a) に当たり、かつ gui.py のどこでも `self.X = ...` の左辺(Store。`del` は数えない)にならない時だけ候補に入れる(`self.root` などのデータ属性はここで落ちる)。
- 候補が CSV に無い → 一覧(`gui.py:行`付き)を出して exit 1。CSV にあるのに候補に無い handler → 不要な行として exit 1。
- ユーザー操作でない候補は `status=dropped`・`kind=event`・`note=` に理由を書いた行で CSV に載せる(例: スレッドの本体、ラムダ内の補助関数)。dropped 行の note と kind は `--phase` の有無によらず常に検査する。
- tab / phase: 画面の操作はそのタブ、内部処理は `global`。phase は起動側の操作の行に合わせる。
- そのほかの検査: ヘッダーの重複・列名、BOM 付き UTF-8(CSV・gui とも)、id の重複、status / phase / tab / kind / api_method(fullmatch)の値、`--phase P1`(todo が残っていないこと)。`--gui` / `--csv` で入力を替えられる。
- 実行: `python3 scripts/check_parity.py`。終了コード 0 = 一致 / 1 = 漏れ・不要な行・不正値 / 2 = 入力を読めない(パスが無い・gui の構文エラー・CSV を読めない。traceback は出さず 1 行で報告)。テストは `tests/api/test_parity.py`。

## 検出できない書き方(既知の限界)
- 2 段以上入れ子になった関数で登録したもの(外側のメソッドへのまとめは 1 段目のローカル関数まで)。
- モジュール関数の別名(`cb = save` のあと `command=cb`)。
- lambda の中で、別名を getattr 経由で呼ぶもの。
- 別の関数の中の代入と名前が同じもの(別名の解決は同じ関数の中だけを見る)。
- `*args` で展開して渡したコールバック。
- 引数とモジュール関数の名前が同じもの(引数をモジュール関数と見なす誤検出側)。

理由: 対象は gui.py の 1 ファイルだけで、P7 で削除する移行用のツールである。いまの gui.py にはどの書き方も現れない。静的解析で完全を期すことはしない。
