# 跟譜 genpu

**華語流行歌的吉他和弦譜網站：上傳一首歌，自動產生「歌詞＋和弦＋時間」的譜，播放時和弦和歌詞跟著音樂一起走。**

課程期末專題（Python 程式設計），以 Python 完成，在 Google Colab 執行。

---

## 手機版與幫手主機

多人版：受邀的朋友在手機（可加入主畫面的 PWA）登入、查譜，並貼 YouTube 連結新增歌曲，由家裡的 Windows 主機自動轉譜。下方的 Gradio 網站與加密靜態網站屬於舊版（legacy），新舊網站並行。

**架構**
- `supabase/`：帳號、曲庫、工作佇列、私人音檔；規則（RLS、額度、邀請名單）都在 Postgres（migrations 0001～0011，RPC：`submit_song`、`claim_job`、`request_job`）。
- `worker/`：家裡主機的幫手程式，主動訂閱 Realtime 並每 60 秒補掃，執行 `pipeline.py` 的現有流程；主機不開任何對外入口。
- `web/`：Vite + React PWA，部署到 Vercel；譜面用 `web/public/sheet.html`（由 `sheet_builder.py --runtime` 產生）以 iframe 嵌入。
- `migrate_to_supabase.py`：把既有曲目搬進 Supabase。
- 已拿掉注音／拼音與使用者自訂的歌詞時間調整。

**本機開發**
```bash
supabase start                      # 本機 Supabase（需要 Docker）
cd web && cp .env.example .env.local   # 填入 VITE_SUPABASE_URL、VITE_SUPABASE_ANON_KEY（只用 anon key）
npm install && npm run dev
```
幫手程式需要環境變數 `SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`（service role key 不可提交或放進前端），以 `python -m worker.main` 執行。

**測試**
```bash
supabase test db                    # pgTAP
python3 -m pytest                   # Python
cd web && npx vitest run            # 前端
```

**部署**：Supabase 設定、Vercel、Windows 排程、Colab 搬移與真機驗證清單見 [docs/windows-worker.md](docs/windows-worker.md)。

---

以下為舊版（Gradio ／加密靜態網站）說明。

## 為什麼做這個

吉他社的同學想彈新歌、冷門歌或翻唱版本時，常常遇到：

- 找不到譜，自己扒和弦一首要 30 分鐘到 3 小時；
- 網路上的譜和弦有錯，或和原曲版本不同；
- 轉調、Capo、級數等功能要付費。

「跟譜」讓使用者上傳音檔，自動辨識和弦、調性與歌詞時間，排成類似 91 譜、Kanpu 的吉他譜，並且可以邊播邊彈。

## 功能

**看譜與練習**
- 和弦標在歌詞的字上方，附和弦按法圖（點一下可切換開放／封閉按法）
- 播放時正在唱的那句亮起、自動捲動；點任一句從那裡開始播
- 轉調（音檔也跟著變調）、Capo（含「建議 Capo」）、調速 0.5×～1×、簡易和弦
- 級數顯示與**和聲上色**：順階、副屬、借用、小調屬和弦、調外和弦分色，並說明原因
- 自動小節線與段落標記（前奏、主歌、導歌、副歌、橋段、間奏）
- 手機版：類似 Spotify／Apple Music 的底部播放列，與全螢幕播放畫面（顯示接下來 4 個小節的和弦、拍子倒數、接下來幾句歌詞、段落循環）
- 深色模式、注音／拼音、使用說明、可「加入主畫面」當 App 使用

**自動辨識**
- 人聲／伴奏分離：Demucs
- 和弦與調性：lv-chordia 預訓練深度學習模型（備案：自己寫的 Chroma 模板比對法）
- 歌詞：自動從 LRCLIB 開放歌詞資料庫取得正確歌詞，再用 stable-ts 對齊到音檔；有同步歌詞（LRC）時當錨點修正對錯的句子；找不到才用 Whisper 聽寫
- 簡轉繁（OpenCC＋台灣用語修正）

## 系統架構

```
上傳音檔 ─► library.py            歌曲庫（songs.csv）
         ─► lyrics_processor.py    Demucs 分軌 → 歌詞取得／辨識 → 逐字時間
              └ lyrics_fetcher.py  LRCLIB 歌詞與同步時間
              └ lrc_anchor.py      同步歌詞錨點校正
         ─► chord_recognition.py   和弦與調性
              └ chord_postprocess.py  拍點、小節偵測
         ─► sheet_builder.py       歌詞與和弦對齊、段落、注音 → 和弦譜網頁（sheet_template.html）
         ─► app.py                 Gradio 網站（Colab 執行）
         ─► export_static.py       匯出私人靜態網站 site/ → GitHub → Vercel
```

| 檔案 | 用途 |
| --- | --- |
| `app.py` | （舊版）網站主程式（Gradio）：歌曲庫、看譜、新增歌曲、重新辨識、歌詞修正 |
| `library.py` | 歌曲清單與檔案管理 |
| `lyrics_processor.py` | 分軌、歌詞辨識與對齊、簡轉繁 |
| `lyrics_fetcher.py` | 從 LRCLIB 取得歌詞（網路爬蟲，使用公開 API） |
| `lrc_anchor.py` | 用同步歌詞時間修正對錯的句子 |
| `chord_recognition.py` | 和弦與調性辨識（`deep` 深度學習／`template` 模板法） |
| `chord_tools.py` | 和弦名稱解析、用和弦判斷調性、升降記號 |
| `chord_postprocess.py` | 拍點與小節偵測、重複段落投票（實驗功能） |
| `sheet_builder.py` | 產生和弦譜網頁的資料 |
| `sheet_template.html` | 和弦譜網頁版型（播放同步、轉調、和聲上色、手機播放畫面） |
| `ruby.py` | 注音與拼音（舊版，已不使用） |
| `export_static.py` | 匯出加密的靜態網站並推到 GitHub |
| `vendor/soundtouch.js` | SoundTouchJS，瀏覽器端變調不變速 |
| `site/` | 匯出的靜態網站（每一頁都已加密） |

## 怎麼執行

**Google Colab（建議）**
1. 打開專案的一鍵執行筆記本（`跟譜_一鍵執行_v*.ipynb`）。
2. 看譜選 CPU 即可；要新增歌曲時選 T4 GPU。
3. 「執行階段 → 全部執行」，最後一格會出現網站網址。

選用的 Colab 密鑰：
| 名稱 | 用途 |
| --- | --- |
| `NGROK_TOKEN` | 讓網站有固定網址（否則是一次性的 gradio.live 網址） |
| `GITHUB_TOKEN`、`GITHUB_REPO`、`SITE_PASSWORD` | 發布私人靜態網站 |

**自己的電腦**
```bash
pip install lv-chordia demucs stable-ts opencc-python-reimplemented gradio librosa soundfile requests pypinyin cryptography
python app.py
```
沒有 GPU 也能執行，但歌詞辨識會比較慢。

## 辨識結果

以 Kanpu 吉他譜為參考答案，逐小節比對三和弦（TC6）。測試範圍是以順階三和弦為主、不轉調的華語流行歌：

| 歌曲 | 深度學習 | 模板法 | 調性 |
| --- | --- | --- | --- |
| 小手拉大手 | 89.4% | 57.2% | ✓ |
| 寶貝 | 98.0% | 52.0% | ✓ |
| 假性愛 | 99.4% | 66.7% | ✓ |
| 曹操 | 90.6% | 63.2% | ✓ |
| 甲乙丙丁 | 90.6% | 52.7% | ✓ |
| 小手拉大手（翻唱） | 84.0% | 53.6% | ✓ |
| **平均** | **92.0%** | **57.6%** | 6/6 |
| 大火（範圍外壓力測試） | 42.6% | 17.3% | ✗ |

〈大火〉有 line cliché、半減七、轉調與自由速度，超出本專題「簡單流行歌」的範圍，作為限制說明。

## 版權與使用規範

- **音檔**：家裡主機為了分析，可能暫時抓取 YouTube 音訊；分析完只保留一份壓縮的 m4a，存在 Supabase 私人儲存空間，僅供受邀且已登入的使用者在站內播放（變調功能用），不公開、無下載按鈕，也不會進入離線版或 service worker 快取。
- 舊版（Gradio／靜態網站）不含音檔，只用 YouTube 官方內嵌播放器。
- **歌詞與音樂著作權屬原作者**。歌詞來自 LRCLIB 社群資料庫。
- **私人使用**：新站只限邀請；舊靜態網站每一頁以密碼加密（AES-256-GCM，金鑰由密碼經 PBKDF2 推導）；`robots.txt` 不讓搜尋引擎收錄，只供自己與朋友練習交流。
- 和弦、歌詞、段落皆為程式自動辨識，可能有錯。

## 使用的開源軟體

| 套件 | 用途 | 授權 |
| --- | --- | --- |
| [lv-chordia](https://pypi.org/project/lv-chordia/) | 和弦辨識模型（Jiang et al., ISMIR 2019） | MIT |
| [Demucs](https://github.com/facebookresearch/demucs) | 人聲／伴奏分離 | MIT |
| [Whisper](https://github.com/openai/whisper)、[stable-ts](https://github.com/jianfch/stable-ts) | 歌詞辨識與時間對齊 | MIT |
| [LRCLIB](https://lrclib.net) | 開放歌詞資料庫 | 社群貢獻 |
| [OpenCC](https://github.com/yichen0831/opencc-python) | 簡轉繁 | Apache 2.0 |
| [librosa](https://librosa.org) | 音訊分析 | ISC |
| [Gradio](https://gradio.app) | 網站介面 | Apache 2.0 |
| [pypinyin](https://github.com/mozillazg/python-pinyin) | 注音與拼音 | MIT |
| [pyngrok](https://github.com/alexdlaird/pyngrok) | Colab 固定網址 | MIT |
| [SoundTouchJS](https://github.com/cutterbl/SoundTouchJS) | 瀏覽器端變調 | LGPL-2.1（全文見 `vendor/SOUNDTOUCH_LICENSE.txt`） |

## 已知限制

- 轉調超過 4～5 個半音時，音檔變調的音色會比較不自然。
- 速度不穩定（自由速度、現場版）的歌，小節線可能偵測錯。
- 段落標記依賴歌詞重複，歌詞有錯字時會分得比較碎。
- 注音的多音字偶爾會判斷錯（例如「唱著」的「著」）。
- 靜態網站只能用 YouTube 播放；部分官方 MV 禁止嵌入，需改用 Topic 頻道或歌詞版影片。

## 團隊

陳佳楷（組長）、唐歆嵐、Alex。各成員分工與實際成果詳見期末報告。
