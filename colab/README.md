# 跟譜 genpu：Colab 原型

輸入一首歌的音檔，自動產生「歌詞＋和弦＋時間」的吉他譜，播放時跟著捲動。
本資料夾是課程繳交的可執行 Python 原型，只在 Google Colab 執行，不需要任何金鑰、資料庫或自己的伺服器。

## 建議的繳交方式
建議使用 `MODE = "zip"`：先執行 `python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`（只含 Python 模組與頁面資產），在筆記本上傳。
`MODE = "git"` 會 clone 整個儲存庫，其中包含 `web/`、`supabase/` 等非 Python 內容，不符合只繳 Python 的要求。

## 開啟方式
1. 在 GitHub 開啟 `colab/genpu_colab.ipynb`，或直接用這個連結：
   `https://colab.research.google.com/github/<GITHUB_URL 的帳號與儲存庫>/blob/main/colab/genpu_colab.ipynb`
   （`<GITHUB_URL>` 是待填的佔位字，請換成實際的儲存庫網址。）
2. 或在 Colab 選「檔案 > 上傳筆記本」，上傳 `genpu_colab.ipynb`。

## 執行階段設定
- 執行階段 > 變更執行階段類型 > 硬體加速器：**T4 GPU**。沒有 GPU 也能跑，但分軌與歌詞對齊會慢很多。
- 需要 Google 帳號（Colab 與雲端硬碟）。結果會存在雲端硬碟的 `MyDrive/genpu_colab/`。

## 取得程式的兩種方式（筆記本步驟 1）
- `MODE = "git"`：填 `REPO_URL` 與 `BRANCH`，筆記本會自己下載。
- `MODE = "zip"`：先在本機執行 `python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`，在筆記本執行時上傳。

## 操作流程
從上到下依序執行筆記本的每一格：
1. 安裝環境與取得程式（apt 安裝 ffmpeg；pip 安裝 lv-chordia、demucs、stable-ts、openai-whisper、opencc-python-reimplemented、librosa、soundfile、numpy、requests、yt-dlp）
2. 掛載 Google 雲端硬碟，設定資料夾
3. 輸入歌曲（上傳音檔，或填 YouTube 網址）、歌名、歌手、選用歌詞
4. 執行辨識流程（分軌 → 歌詞 → 和弦 → 排版），預設 Whisper `small`，可改 `medium`
5. 輸出：純文字預覽、內嵌譜面頁、存入雲端硬碟、下載

## 處理流程
Demucs 分離人聲 → LRCLIB 找歌詞（或使用你貼上的歌詞）→ stable-ts／Whisper 對齊或聽寫 → lv-chordia 辨識和弦、調性、拍點（失敗時用模板法）→ `sheet_builder` 合併成譜面頁。流程圖見筆記本第一格。

## 輸入
音檔（mp3／wav／m4a／flac／ogg／aac，50 MB 以下）或 YouTube 網址；選用歌名、歌手、歌詞。
YouTube 在 Colab 常被擋，**上傳音檔才是可靠的方式**。

## 輸出
- 筆記本內嵌的譜面頁（單一 HTML，音檔以 base64 內嵌；YouTube 模式的播放需要網路；其他情況能否完全離線：未驗證）
- `MyDrive/genpu_colab/output/<編號>.html`（並自動觸發下載）
- 純文字預覽（印在筆記本）
- `MyDrive/genpu_colab/data/final/<編號>.csv`：song_id, line_no, start, end, lyric, chords, chord_starts, key

**著作權與分享：輸出的 HTML 內含你的音檔，只供你自己展示與測試，不可分享或公開發布；請只處理你有權使用的音檔。**

## 預計耗時
實測一次（僅一次，不代表一般情況）：T4 GPU、Whisper `small`、上傳音檔、4 分 6 秒（246 秒）的歌，處理 185 秒，環境安裝約 1 分鐘。其他長度與設定：未量測。

## 範例資料
儲存庫不附任何有著作權的音檔。請把你有權使用的短音檔（自己錄製的，或 CC0／公共領域的音檔）放進 `colab/sample_data/`，再在筆記本步驟 3 上傳。詳見 `sample_data/README.md`。

## 用手機看譜（選用，筆記本步驟 6）
- **臨時公開連結**：筆記本最後的選用格用 Gradio（Python）`share=True` 開一個臨時 HTTPS 網址，手機瀏覽器直接開。連結約 72 小時失效；**任何拿到連結的人都能看到譜與你的音檔，請勿分享。** 這一格才需要 `pip install gradio`，核心流程不需要。
- **不開伺服器**：下載輸出的 HTML（或在手機的雲端硬碟 App 開啟），用手機瀏覽器開。HTML 內含 base64 音檔，檔案較大。
- 手機端的實際步驟（連結是否可開、音檔能否播放、變調功能是否可用）：未驗證。Gradio 對 `.html` 檔案路由的行為也未驗證。

## 打包
`python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`，內容只有辨識流程需要的 10 個 Python 模組，以及 `sheet_template.html`（譜面頁範本）、`sheet_tokens.css`（色彩樣式）、`vendor/soundtouch.js`（瀏覽器端變調用的 JavaScript，LGPL 授權，會被內嵌進輸出的 HTML 頁面）。後三者是非 Python 資產。

## 驗證狀態
已驗證：筆記本是合法 JSON、所有程式格可編譯、打包檔可在不含儲存庫的環境匯入 `pipeline`、`python app.py --song` 路徑未改動。

## 已知未驗證
- [ ] 實際在 Colab 端到端執行
- [ ] T4 速度
- [ ] 在 Colab 下載 YouTube
- [ ] 內嵌 iframe 顯示
- [ ] pip 套件組合（stable-ts 與 openai-whisper）
- [ ] 手機看譜（Gradio 臨時連結、HTML 下載後在手機開啟）
- [ ] 修正後的歌詞對齊（original_split）在 Colab 上的實際效果
