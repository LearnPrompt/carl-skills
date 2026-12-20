[中文](./README.md) · [English](./README.en.md) · [日本語](./README.ja.md)

# video-script-aroll-broll

コードアニメーション解説、AI ツールチュートリアル、製品デモ動画の企画・撮影・編集引き継ぎを 1 つの実行可能な台本に統一するスキルです。5 セクション構成、A-roll / B-roll の 3 色フレーム指定、カット別の参考画像・BGM/効果音キュー、末尾の 100% 同期テレプロンプター原稿を標準化し、依存ゼロの Python 3 自動チェッカーで検証します。

## クイックインストール

```bash
npx skills add LearnPrompt/carl-skills --skill video-script-aroll-broll -g
```

## ワンステップ利用方法

インストール後、テーマ・手元の収録素材・公開先プラットフォームをまとめて 1 回でエージェントに渡してください：

> `video-script-aroll-broll` を使って「AI テンプレート感を消す 4 つの視覚キーワード」の動画台本を小紅書・抖音・WeChat チャンネル・Bilibili 向けに作成し、自動チェッカーで 0 FAIL になるまで検証してください。

既存の Markdown 台本を直接チェックする場合：

```bash
python3 scripts/check_standard_script.py /絶対パス/script.md
```

内蔵セルフテストの実行：

```bash
python3 scripts/check_standard_script.py --self-test
```

## 自動チェック対象の 6 項目

| 番号 | チェック項目 | 自動判定ルール |
|---|---|---|
| 1 | 5 セクション順序 | `封面 → 文案 → 标题 → tag → 脚本` の厳密な順序（欠落・順序違いは `FAIL`） |
| 2 | プラットフォーム別文字数 | 小紅書メインタイトル **20 文字以内**、WeChat チャンネル短タイトル **6〜16 文字** |
| 3 | 本文のクリーン度 | `文案` セクション内への `#tag` 混入を禁止 |
| 4 | 標準 3 列テーブル | `字幕 ｜ 画面 ｜ 备注` の厳密な 3 列構成（タイムコードは備考列に統一） |
| 5 | A/B-roll 3 色と音キュー | 全画面本人（黄）、30% 小円窓（青）、純 B-roll（無色）および BGM・効果音指定を検査 |
| 6 | 同期テレプロンプター原稿 | 末尾に制作タグを除いた口播原稿があり、表の字幕列と同期しているかを検証 |

## ディレクトリ構成

```text
video-script-aroll-broll/
├── SKILL.md                         # エージェント用スキル定義
├── references/
│   └── template.md                  # 5 セクション規約・3 色ガイド・BGM/SE 一覧・完全サンプル
├── scripts/
│   └── check_standard_script.py     # 依存ゼロの Python 3 自動チェッカー（--self-test 付き）
├── README.md
├── README.en.md
└── README.ja.md
```

## ライセンス

MIT License
