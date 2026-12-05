# P1 の Windows 実機での手動確認(P2 に入る前に 1 回だけ行う)

P1 の自動テストは、Chromium・中継サーバー・本物のサイドカーの組み合わせで動いています。そのため、Tauri の画面(WebView2)から Rust を通ってサイドカーに届く経路は、まだ 1 度も通していません。ここに挙げる確認を 1 回通せば P1 は完了で、P2 に進めます。

所要時間は 20〜30 分ほどです。確認には**実際の記事フォルダを使わず**、下の手順で作る捨ててよいフォルダを使ってください。

## 0. 準備(PowerShell)

```powershell
# 作業場所。どこでもよいが NTFS 上に置く
cd D:\workspace\_scratch
git clone -b feature/tauri-migration https://github.com/machaniconico/auto-note.git auto-note-tauri
cd auto-note-tauri
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -e .
cd app\web; npm ci; cd ..\..

# 確認用のプロジェクト(捨ててよい)
$P = "D:\tmp\an-check"
New-Item -ItemType Directory -Force "$P\articles" | Out-Null
# CRLF の記事
[IO.File]::WriteAllText("$P\articles\crlf記事.md", "---`r`ntitle: CRLF の記事`r`nstatus: draft`r`n---`r`n`r`n本文 1 行目`r`n")
# 日本語ファイル名の LF の記事
[IO.File]::WriteAllText("$P\articles\日本語の記事.md", "---`ntitle: 日本語の記事`nstatus: draft`n---`n`n本文`n")

# 起動(app フォルダで実行)
$env:AUTO_NOTE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:AUTO_NOTE_PROJECT_DIR = $P
cd app
npx --yes @tauri-apps/cli@2 dev
```

アプリのウィンドウが開き、記事画面に 2 件の記事が並べば準備は完了です。

## 1. 確認項目

各項目に ✅ か ❌ を付けてください。❌ の場合は、画面のメッセージと、PowerShell に出た最後の 20 行を控えておいてください。

| # | 手順 | 期待する結果 | 結果 |
|---|---|---|---|
| 1 | 「CRLF の記事」を選び、本文に 1 行足して「保存」を押す。別の記事を選んでから戻る | 足した行が残っている。メモ帳などで開いても改行コードが CRLF のまま(VS Code なら右下に CRLF と出る) | |
| 2 | 本文を変えて **Ctrl+S** を押す。次に日本語入力をオンにし、変換中(下線が出ている状態)で Ctrl+S を押してから確定する | どちらの場合も未保存の印が消え、保存の通知が出る | |
| 3 | 本文を変えて 3 秒以上待つ。タスクマネージャーでアプリ(`auto-note.exe`)を強制終了し、もう一度 `npx … dev` で起動して同じ記事を選ぶ | 「自動退避から復元しますか」が出て、「はい」で編集内容が戻る。保存するまで記事ファイルは変わらない | |
| 4 | 本文を変えたまま、(a) 別の記事を選ぶ (b) ウィンドウの × を押す | どちらでも「保存 / 破棄 / キャンセル」の確認が出る。キャンセルで元の画面に戻り、編集内容が残る。(b) で破棄を選ぶとウィンドウが閉じる | |
| 5 | 記事を開いたまま、メモ帳で同じファイルを書き換えて保存する。アプリで編集して保存する | 競合の案内が出る。「上書き」を選ぶと保存され、`.auto-note\history` に外部の内容が 1 件残る | |
| 6 | 「ファイルを開く」「履歴フォルダ」「ダッシュボード」を順に押す | 既定のエディタ、エクスプローラー、ブラウザがそれぞれ開く | |
| 7 | 「CSV出力」を押す | 「記事CSVを出力しました: article-inventory-….csv」と出て、`$P\.auto-note\reports` にファイルができる | |
| 8 | アプリを閉じる。`$P\articles` を別名に変え、`cmd /c mklink /J "$P\articles" "D:\tmp\外部"` でジャンクションにしてから起動する(`D:\tmp\外部` は空のフォルダを作っておく) | 記事一覧に「リンク」であることを示すエラーが出て、外部フォルダの中身は表示されない。確認が済んだらジャンクションを消し、元のフォルダ名に戻す | |

## 2. 結果の伝え方

表を ✅ / ❌ で埋めて会話に貼ってください。❌ があればそのメッセージとログも一緒に貼ってください。すべて ✅ なら、`docs/migration/p1-spec.md` §9 の持ち越し「実アプリでの手動確認」を完了と記録して、P2 に進みます。
