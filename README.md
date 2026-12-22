# Video Library 影片架構庫

這是一個公開的影片骨架圖書館。只收「怎麼講」：開頭、中段骨架、結尾、風格。不放題材點子，也不決定最後要輸出成什麼格式。

## 資料夾

- hooks/ 開頭
- structures/ 中段骨架
- endings/ 結尾與金句
- styles/ 風格
- combos/ 原片組合：同一支影片裡一起出現過的卡
- templates/ 卡片和組合的範本

## 標籤

類型（最多 2 個，或「通用」）：教人做、解釋為什麼、說故事、分享想法、整理別人的內容

長短：短（90 秒內）、中（1–5 分鐘）、長（5 分鐘以上）

形式：解說（口播或圖解）、劇情（有角色演出的故事）、音樂影片

手法：這張卡靠什麼留住觀眾，例如好奇缺口、預埋兌現。清單在 tools/build_index.py 的 VALID_MECHANISMS

證據：有數據、多支共通、單支未驗證

每張卡另外寫明什麼時候用、什麼時候不要用、需要的素材，以及和其他卡的關係（similar 手法相同、pairs_with 互補、conflicts 不能同時用）。

## 給人看的網頁

挑骨架網頁在 docs/，用 GitHub Pages 發布（來源：main 的 /docs）。

本機預覽：在 docs/ 開 `python3 -m http.server 8765`，瀏覽器打開 http://127.0.0.1:8765/

## 給 AI 的用法

請先讀網站上的 [AGENT.md](https://neilskilltree.github.io/video-structure-library/AGENT.md)、[cards.json](https://neilskilltree.github.io/video-structure-library/cards.json) 和 [combos.json](https://neilskilltree.github.io/video-structure-library/combos.json)。入口索引是 [llms.txt](https://neilskilltree.github.io/video-structure-library/llms.txt)。

加卡的流程寫在 CLAUDE.md，範本在 templates/。加卡後在倉庫根目錄執行：`python3 tools/build_index.py --strict`，會更新 INDEX.md、docs/cards.json、docs/combos.json、docs/llms.txt、docs/AGENT.md。不要手改這些自動產生的檔。

sample/ 裡的檔只供本機預覽，不是正式館藏，也不會發布到網站。
