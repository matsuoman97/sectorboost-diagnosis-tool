# HANDOFF（次のセッションはここから）

最終更新: 2026-12-03 JST

## 現在地
- Phase 1（環境調査・データ取得検証）: 完了
- Phase 2（基本分析）: データ取得・指標計算・構造判定・米金利・指標カレンダーまで実装済み。ニュース取得とシナリオ自動生成は未着手
- Phase 3（継続管理）: CLAUDE.md・ハッシュチェーン付き予測ログ・状態ファイルの土台のみ。まだ実予測は0件
- Phase 4〜6: 未着手

## 場所と環境の注意
- 一時的に `matsuoman97/sectorboost-diagnosis-tool` のブランチ `claude/fx-market-analysis-system-xgnxsy` の `market-analysis/` に置いている。main（Sector Boostの本番）には入れていない
- 専用リポジトリ作成はGitHub連携の権限不足（403）で失敗。ユーザーがGitHubで非公開リポジトリ `market-analysis` を作れば、このフォルダごと移す
- クラウド環境 `market-analysis`（個人用）で動く。許可ホスト: query1/query2.finance.yahoo.com, data-api.binance.vision, api.exchange.coinbase.com, api-fxpractice.oanda.com, fred.stlouisfed.org, nfs.faireconomy.media, stooq.com。Default環境では全部ブロックされる
- FREDはブラウザ風User-Agentを拒否する（素のUAで取得）

## 実測した遅延（2026-12-03 16:25 JST）
- USDJPY (Yahoo JPY=X), BTC (Binance/Coinbase), PAXG: ほぼリアルタイム
- NIY=F, NKD=F, GC=F, NQ=F, ES=F, CL=F (Yahoo): 約10分遅れ
- ^N225: 大阪取引所の立会時間のみ。^TNX/^VIX/^SOX: 米国時間のみ
- 価格差の例: GC=F 3693 vs PAXG 3659（約34ドル差。先物の金利分とPAXG自体の乖離。どちらもVantageのXAUUSDとは別物）

## 次にやること（優先順）
1. ユーザーに一度だけ、MT5で NIKKEI225 / XAUUSD / USDJPY / BTCUSD の Bid/Ask と時刻を同時に見てもらい、snapshotと並べて差を記録（`config/instruments.json` に反映）。Vantageの日経CFDの正式シンボル名・契約単位・取引時間も確認
2. OANDAの無料デモでAPIトークンが取れるか確認（日本居住者で可能か要確認）。取れればXAU_USDとJP225_USDのリアルタイムBid/Askが手に入る。トークンはチャットに書かせず、環境のネットワークシークレットとして登録してもらう
3. 最初の基本シナリオ作成（1h軸・翌日まで）→ `records.add_prediction` で記録 → 期限後に `evaluate`
4. 雇用統計（2026-12-04 22:30 JST）の事前シナリオ表（結果別×銘柄別の反応想定）を作って記録し、発表後5/15/30/60分の反応を採点
5. ニュース取得（RSS等）の調査。結果値（actual）を取れる指標ソースの調査
6. 監視: クラウドセッションは常駐できない。最短1時間ごとの「予定タスク」でsnapshot→条件判定→通知、が現実的。秒〜分単位の監視は自宅PCかVPSが必要

## 自動売買について（ユーザーの希望）
ユーザーは最終的にClaude Codeに自分で取引して稼いでほしいと希望。Claude Codeからは、検証済みの優位性がないこと・口座接続がないこと・常駐できないことから当面見送りを提案した（ユーザーは分析基盤の構築を先に進めることに同意）。予測ログが十分たまり、コスト込みでプラスが数字で確認できたら再検討する。
