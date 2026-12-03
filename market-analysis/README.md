# market-analysis

相場分析・予測記録・精度検証のための仕組み（注文は出さない）。

## 使い方（Claude Codeのクラウド環境「market-analysis」で）

```bash
cd market-analysis
python3 -m ma.snapshot            # 主要4銘柄×8時間足＋関連市場＋米金利＋重要指標を取得して要約
python3 -m ma.snapshot --save     # data/snapshots/ にJSON保存（gitには入れない）
python3 -m pytest -q              # テスト
```

予測の記録（変更不可の履歴）:

```python
from ma import records
records.add_prediction({...})          # 必須項目は records.PREDICTION_REQUIRED
records.add_update(pred_id, "keep", reason, new_info, invalidation_hit=False)
records.verify_chain("predictions")    # 過去行が書き換えられていないか検査
records.evaluate(pred, bars)           # 方向・MFE/MAE・利確/撤回ライン到達を採点
```

## 構成

- `ma/sources.py` データ取得（Yahoo, Binance, Coinbase, ForexFactory週次カレンダー, FRED）
- `ma/quality.py` 遅延・欠損・異常値チェック
- `ma/indicators.py` EMA/SMA/BB/RSI/MACD/ATR/ADX/VWAP/ピボット/スイング構造
- `ma/records.py` ハッシュチェーン付き追記専用ログと採点
- `ma/snapshot.py` 一括取得と日本語要約
- `config/` 銘柄定義・データ源の検証結果
- `state/` 有効シナリオ・保有ポジション（ユーザー申告）
- `logs/` predictions / prediction_updates / trade_reviews / errors（jsonl）
- `CLAUDE.md` 継続ルール、`HANDOFF.md` 引き継ぎ、`docs/` 相棒への戻しメモ
