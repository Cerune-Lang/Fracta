# Fracta

日本語 | [English](README.en.md)

Fracta は Cerune の安全性チェックや脆弱性を、許可された環境で再現・研究する公式プロジェクトです。

## 目的

- 最小限の `.ceru` サンプルを使い、実行時の挙動を再現する。
- 設計通りの安全な停止と、修正すべき脆弱性を区別する。
- 修正済みの事例を回帰テストに残す。
- 実行経路の差分テストは [Parallax](https://github.com/Cerune-Lang/Parallax) で管理する。

## 初期ケース

`cases/checked_overflow.ceru` は符号付き整数のオーバーフロー検出を確認するサンプルです。安全な停止は、それ自体が脆弱性という意味ではありません。

```sh
cerune check cases/checked_overflow.ceru
cerune run cases/checked_overflow.ceru
cerune run-vm cases/checked_overflow.ceru
```

## 回帰試験

リポジトリの直下で、ビルド済みの Cerune を指定します。

```sh
python3 -m unittest discover -s tests -v
python3 scripts/check_traps.py --binary ../Cerune/target/debug/cerune
```

[8つの作例](cases/expectations.json)を HIR・MIR・SSA・VM で実行します。各例で失敗する式をソースのバイト列から探し、その位置、停止理由、終了コード 1、停止前の標準出力を照合します。4経路で同じ NodeId が必要です。標準モジュールを使う例では入力ファイルの番号も確認します。

期待値の JSON では、作例名や項目名を同じオブジェクト内で一度だけ使います。診断にファイル番号がある場合は `file` に1以上の整数を指定し、匿名ソースの場合は項目を省きます。

開発版で保存後の停止も確かめるには、上のコマンドに `--verify-images` を付けます。CI はこの指定で8例を各6経路で検査します。各例の一時コピーから IR と VM を保存し、そのコピーを取り除いてから実行します。引数は同じ順で渡し、停止した式の NodeId を先の4経路と照合します。保存時の失敗は試験の失敗として報告します。

[同じ割り算が2回登場する例](cases/repeated_division.ceru)では、最初の `1 / divisor` は `false &&` の短絡評価で飛ばします。`false` と `before` をこの順で表示し、2回目の割り算で停止します。

同じ式が複数ある場合は、[期待値](cases/expectations.json)に `"occurrence": 2, "total_occurrences": 2` のように出現番号（先頭が1）と総数を整数で指定します。コメントや文字列も含め、元のソースで `expression` と一致する箇所を先頭から数えます。指定を省くと、一致が1か所の場合だけ実行します。

次の 2 例は `std:bytes::read_le` を含む Cerune 開発版で実行します。

| 作例 | 停止するまでの出力 | 停止した理由 |
| --- | --- | --- |
| [借りた 2 バイト](cases/borrowed_field.ceru) | 3 バイトの要求で `None`、2 バイトで 4660 | 3 バイトの範囲を作ろうとした式で停止。元の配列に続きがあっても、借りた範囲は 2 バイト |
| [ファイル位置を表す整数](cases/field_offset.ceru) | `i64` の最大位置で `None`、先頭で `u64` の最大値 | 読み取った数値を `i64` に変換する式で停止 |

[引数の例](cases/literal_arguments.ceru)は `--` の後にオプション名や診断に似た文字列を渡します。プログラムは受け取った順に表示してからゼロ除算で止まります。停止の判定には標準エラーの診断を使い、失敗時のログには出力のバイト数を記載します。

セキュリティの問題は公開 Issue に投稿せず、[SECURITY.md](SECURITY.md) に沿って非公開で報告してください。参加方法は [CONTRIBUTING.md](CONTRIBUTING.md) を参照。

初期開発中であり、安全性の保証はありません。ライセンスは検討中です。
