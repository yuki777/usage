# usage

Claude / Codex / Gemini (agy) / Grok の利用枠を 1 コマンドでまとめて取得し、ターミナルに表示する CLI です。
消費率のバー、リセット時刻、そして「いまどのモデルを使うのがよいか」の判定（おすすめ／注意／非推奨）を出します。
`--json` で同じ内容を機械可読な形で出力できるので、エージェントがモデルを振り分ける判断材料にも使えます。

```
AI 利用枠  2026-12-13 08:36 時点
█ 消費済み  ░ 残り  ┃ 期間の経過位置（█ が ┃ を越えていたら使うペースが速い）

Claude
  週間（全モデル）  ████████████░░░░░░░░┃░░░   50.6% 使用  残り  49.4%  ↻ 12/14(月) 10:00  あと1日1時間
  週間（Fable）     ████████████████████┃██░   95.3% 使用  残り   4.7%  ↻ 12/14(月) 10:00  あと1日1時間

Codex
  週間              ██░┃░░░░░░░░░░░░░░░░░░░░    7.0% 使用  残り  93.0%  ↻ 12/19(土) 11:04  あと6日2時間

おすすめ判定（上にあるものほど優先）
  ✓ おすすめ  Codex             週間は 7% 使用で余裕あり
  ✓ おすすめ  Claude（Opus他）  週間（全モデル）は 51% 使用で余裕あり
  ✗ 非推奨    Claude（Fable）   週間（Fable）が枯渇間近・95% 使用（12/14(月) 10:00 にリセット）
```

## 必要なもの

- macOS と Python 3（標準ライブラリだけで動きます。追加のパッケージは不要です）
- 見たいサービスの CLI にログイン済みであること
  - Claude: Claude Code（キーチェーンの `Claude Code-credentials` を読みます）
  - Codex: `codex`
  - Gemini: `agy`（Antigravity CLI）v1.5.22 以降
  - Grok: `grok`

ログインしていないサービスがあっても、そのサービスだけが「取得できません」になり、ほかは表示されます。

## インストール

PATH の通ったディレクトリに `usage` を置くだけです。

```bash
cp usage ~/.local/bin/usage    # または: ln -s "$PWD/usage" ~/.local/bin/usage
usage --version
```

## 使い方

```bash
usage                 # 設定した全エージェント（設定なしならヘルプ）
usage codex grok      # 指定したサービスだけ（claude / codex / gemini / grok）
usage codex --json    # Codex の結果を JSON で出力
usage --no-cache      # キャッシュを使わず、いま取り直す
usage --cache-ttl 60  # キャッシュの有効時間を秒で指定（既定 600）
usage --timeout 30    # サービスごとの待ち時間を秒で指定（既定 20）
usage --no-color      # 色を付けない（パイプ時と NO_COLOR 指定時は自動で無色）
```

設定ファイルがない場合は、サービス名（`claude` / `codex` / `gemini` / `grok`）または `--provider` で取得先を指定します。以前のように4サービスすべてを取得するには `usage claude codex gemini grok` を実行します。

設定ファイルも取得先の指定もない場合は、キャッシュやサービスにアクセスせず、標準出力にヘルプを表示して終了します（終了コード 0）。`--json` 付きの場合は標準出力を空にし、標準エラーにヘルプを表示します（終了コード 2）。

取得時の終了コードは、1件以上取得できれば 0、すべて取得に失敗したら 1、引数や設定の誤りは 2 です。

## Claude の個人契約と会社契約を一緒に表示する

普段は `claude` で個人契約を使い、`CLAUDE_CONFIG_DIR="$HOME/.claude-team" claude` で会社契約を使う場合の例です。両方の Claude Code にログインしておきます。

```bash
usage \
  --provider claude --name "Claude Personal" \
  --provider claude --id claude-team --name "Claude Team" --config-dir "~/.claude-team"
```

`--provider` を指定すると設定ファイルを読みません。次の `--provider` までが1件です。`--json` や `--no-cache` は全件に適用されます。位置引数の ID とは併用できません。

### 毎回同じ組み合わせで使う場合

`$XDG_CONFIG_HOME/usage/config.json`（既定 `~/.config/usage/config.json`）に次のように書きます。ファイルがあるときは `agents` に記載したものだけを記載順に表示します。

```json
{
  "agents": [
    { "provider": "claude", "name": "Claude Personal" },
    {
      "provider": "claude",
      "id": "claude-team",
      "name": "Claude Team",
      "config-dir": "~/.claude-team"
    },
    { "provider": "codex" },
    { "provider": "gemini" },
    { "provider": "grok" }
  ]
}
```

```bash
usage                      # 上の5件を表示
usage claude claude-team    # Claude の2契約だけを表示
usage claude-team --json    # 会社契約だけを JSON で出力
```

- `provider` は必須です。`claude`、`codex`、`gemini`、`grok` から選びます。
- `id` は省略すると `provider` と同じです。英数字で始まる英数字・ハイフン・アンダースコアの組み合わせで、一意にしてください。
- `name` は表示名です。省略すると標準名になります。
- `config-dir` は Claude 専用です。普段 `CLAUDE_CONFIG_DIR` に指定する絶対パスまたは `~/` で始まるパスを書きます。省略時は既定のキーチェーン項目を使います。会社契約が既定なら、会社側で省略して個人側に指定します。
- 同じ取得先を別の ID で重複登録するとエラーになります。別の設定ディレクトリで同じアカウントにログインしている場合は検出できません。
- Claude Code のキーチェーン項目名はバージョンによって変わる可能性があります。指定先の認証情報が読めない場合は、その ID だけ取得失敗になります。既定の契約には切り替えません。

## 表示の読み方

- バーは 4 サービスとも「消費率」です（Gemini は元データが「残り」なので反転しています）。
- 色は消費率 75% 以上で黄、90% 以上で赤です。
- `┃` は期間がどこまで経過したかの位置です。バーがこれを越えていれば、使うペースが速いと読めます。
- リセット時刻はそのマシンのローカル時刻です。

## おすすめ判定

判定の単位は「利用枠を共有するモデルのまとまり」です。モデルにかかる枠のうち、いちばん厳しいものがそのモデルの判定になります。

| 判定 | 条件 |
|---|---|
| `avoid`（非推奨） | 消費率 90% 以上、上限到達、Codex の利用制限・支出制限、利用枠の取得失敗 |
| `caution`（注意） | 消費率 75% 以上、または 50% 以上使っていて期間の経過より速く減っている |
| `recommended`（おすすめ） | 上記以外 |

並び順は判定の軽い順（おすすめ → 注意 → 非推奨）で、同じ判定の中では残りが多い順です。

### 優先度を自分で決める

残りの多さに関係なく優先したい、または後回しにしたいサービスがあるときは、設定ファイル（`config.json`）の `agents` と同じ階層に `priority` を書きます。次の例では、Grok が同じ判定の中で最後に並びます。

```json
{
  "agents": [
    { "provider": "claude" },
    { "provider": "codex" },
    { "provider": "grok" }
  ],
  "priority": { "grok": -1 }
}
```

- 値は整数で、大きいほど優先します。書かなかったものは 0 です。優先度が同じもの同士は、残りが多い順に並びます。
- 効くのは同じ判定の中だけです。優先度を下げたサービスでも「おすすめ」なら、「注意」のサービスより上に並びます。
- キーは `agents` の ID です。`"claude"` と書くと、別枠のモデル（Fable）を含む契約全体に効きます。`"claude:fable"` のようにモデル別の ID を書くと、そのモデルだけ上書きできます。
- `agents` にない ID を書くとエラーになります。モデル別の ID は、該当する枠が取得結果になければ無視します。
- 0 以外の優先度は、判定の理由の後ろに「（優先度 -1）」のように表示します。
- `--provider` で直接指定したときは設定ファイルを読まないため、`priority` も効きません。

### しきい値

しきい値は `usage` 冒頭の定数（`WARN`、`CRIT`、`PACE_MIN_USED`）で変えられます。

## `--json` の構造

```json
{
  "schema": 1,
  "generated_at": "2026-12-13T08:14:44+07:00",
  "recommended": ["codex", "claude"],
  "caution": ["gemini"],
  "avoid": ["claude:fable", "grok"],
  "models": [
    {
      "id": "claude",
      "service": "claude",
      "name": "Claude（Opus他）",
      "scope": null,
      "excludes": ["Fable"],
      "status": "recommended",
      "reason": "週間（全モデル）は 50% 使用で余裕あり",
      "used_percent": 50.4,
      "remaining_percent": 49.6,
      "limiting_window": "週間（全モデル）",
      "resets_at": "2026-12-14T10:00:00+07:00",
      "resets_in_seconds": 92600,
      "fetched_at": 1797124443,
      "priority": 0
    }
  ],
  "services": []
}
```

- `id` は枠のまとまりの名前で、モデル名そのものではありません。既定の例は `claude`、`claude:fable`、`codex`、`gemini`、`grok` です。
- `claude` は、`excludes` にあるモデルを含みません。別枠が Fable だけの場合、おすすめ判定と JSON の `models[].name` では、Opus など Fable 以外のモデルを「Opus他」と表示します。
- `models` と `recommended` の並び順が優先順位です。判定の軽い順、同じ判定の中では `priority`（設定ファイルの優先度。既定 0）が大きい順、それも同じなら残りが多い順に並びます。
- 取得に失敗したサービスは、id がエージェント ID の 1 件だけになり、`avoid` で `reason` に失敗内容が入ります。
- `services` には、サービスごとの枠の生データ（`rows`）と、キャッシュを使ったかどうか（`cached`）が入ります。

`services[].key` と `models[].service` は設定した ID です。モデル別の ID は `claude-team:fable` のようになります。`recommended` は選択した全契約を含めて判定するため、自動化では用途に合う ID を位置引数で指定してください。

## 取得中の表示

端末では最大 8 件を並列に取得し、設定順のまま、取得できた行から使用率を更新します。8 件を超える場合は起動に時間がかかる Codex・Gemini・Grok を先に起動します。

```
AI 利用枠  取得済み 2/4
Claude  キャッシュ  週間（全モデル） 50.6% 使用
Codex  取得済み  週間 7.0% 使用
Gemini  取得中
Grok  更新中（前回 12/14(月) 10:00）  週間クレジット 35.0% 使用
```

有効期限が切れた成功結果は取得日時付きで更新中だけ表示します。リセット済みの値や前回のエラーはプレビューに使いません。更新に失敗した場合は失敗を表示し、前回値でおすすめを判定することはありません。`--no-cache` または `--cache-ttl 0` で前回値も非表示になります。

全件が揃ったら詳細とおすすめ判定をまとめて表示します。`--json`、パイプ、ファイルへの出力、`TERM=dumb` では途中経過を出しません。

## キャッシュ

- 取得結果を `~/.cache/usage/services.json`（権限 600）に保存し、既定で 10 分間使い回します。
- キャッシュは provider、ID、正規化した設定ディレクトリごとに分けます。認証トークンは保存しません。同じ設定先でログインを切り替えた直後は `--no-cache` で更新してください。
- 10 分以内でも、枠のリセット時刻を過ぎたら取り直します。
- 取得失敗は最長 60 秒だけ使い回します。ログインし直した直後に古い失敗が出たら `usage --no-cache` で取り直せます。

## 各サービスの取得方法

| サービス | 取得方法 |
|---|---|
| Claude | キーチェーンの OAuth トークンで `api.anthropic.com/api/oauth/usage` を呼ぶ |
| Codex | `codex app-server` に `account/rateLimits/read` を送る |
| Gemini | `agy usage --json`（自動更新を止め、一時ディレクトリで実行）。「Claude and GPT」の枠は使わないので出しません |
| Grok | 公式の `grok usage --json` を先に試し、対応していないビルドでは xAI の課金 API を呼ぶ。API のタイムアウトには `--timeout` から公式コマンドなどの経過時間を引いた残りを使う |

## 既知の注意点

- **SSH 越しで Claude / Gemini が取れない**: ログインキーチェーンが開けないためです。その SSH セッションで `security unlock-keychain ~/Library/Keychains/login.keychain-db` を実行すると取れるようになります。
- **「HTTPS の証明書を検証できません」と出る**: Python が CA 証明書（サーバー証明書を確かめるための発行元の一覧）を見つけられていません。python.org のインストーラーで入れた Python は macOS のキーチェーンを使わないため、`/Applications/Python 3.x/Install Certificates.command` を一度実行してください。別の CA を使う必要がある環境では、環境変数 `SSL_CERT_FILE` で証明書ファイルを指定できます。
- **Grok**: 統合版（2.x、Cursor アカウントでログイン）は公式コマンドで取れます。旧来の 1.x は xAI のトークンで課金 API を呼びますが、このトークンは約 6 時間で切れるので、切れたら `grok` を起動して更新してください。
- **プラン名は表示しません**: Gemini のプランを `agy` から取る手段がないため、4 サービスとも出さないことにしています。

## 秘密情報の扱い

認証トークンは HTTP ヘッダーにだけ使い、画面・ログ・コマンドライン引数・キャッシュには出しません。
HTTP エラー時も応答本文は表示せず、状態コードだけを伝えます。

## テスト

通信なしで、キャッシュの境界条件とおすすめ判定を確かめます。

```bash
python3 tests/test_usage.py
```

## リリース

通常の PR を `main` にマージすると、[tagpr](https://github.com/Songmu/tagpr) が
`usage` の `VERSION` と `CHANGELOG.md` を更新するリリース PR を作成します。未マージのリリース PR が
ある場合は、そこに次の変更もまとめます。

通常の PR をマージする前に、変更内容に応じてラベルを付けます。

| 変更 | ラベル | 2.1.1 からの更新例 |
| --- | --- | --- |
| 不具合修正 | なし | 2.1.2 |
| 後方互換性のある機能追加 | `tagpr:minor` | 2.2.0 |
| 互換性を壊す変更 | `tagpr:major` | 3.0.0 |

管理者がリリース PR の差分を確認してマージすると、tagpr が Git タグと GitHub Release を作成します。
