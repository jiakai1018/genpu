# 跟譜 genpu：Colab 原型

輸入一首歌的音檔，自動產生「歌詞＋和弦＋時間」的吉他譜，播放時跟著捲動。
本資料夾是課程繳交的可執行 Python 原型，只在 Google Colab 執行，不需要任何金鑰、資料庫或自己的伺服器。

## 建議的繳交方式
建議使用預設的 `MODE = "git"`：筆記本直接從公開的 GitHub 儲存庫下載最新程式，不必上傳任何檔案；也可以用網址直接開筆記本：
`https://colab.research.google.com/github/jiakai1018/genpu/blob/main/colab/genpu_colab.ipynb`
備案 `MODE = "zip"`：先執行 `python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`（只含 Python 模組與頁面資產），在筆記本上傳。`git` 模式會 clone 整個儲存庫（含測試工具、合成測試答案等），筆記本用不到這些檔案。

## 開啟方式
1. 在 GitHub 開啟 `colab/genpu_colab.ipynb`，或直接用這個連結：
   `https://colab.research.google.com/github/jiakai1018/genpu/blob/main/colab/genpu_colab.ipynb`
2. 或在 Colab 選「檔案 > 上傳筆記本」，上傳 `genpu_colab.ipynb`。

## 執行階段設定
- 執行階段 > 變更執行階段類型 > 硬體加速器：**T4 GPU**。沒有 GPU 也能跑，但分軌與歌詞對齊會慢很多。
- 需要 Google 帳號（Colab 與雲端硬碟）。結果會存在雲端硬碟的 `MyDrive/genpu_colab/`。

## 取得程式的兩種方式（筆記本步驟 1）
- `MODE = "git"`（預設）：`REPO_URL` 與 `BRANCH` 已填好，筆記本會自己下載最新版；要試別的分支就改 `BRANCH`。
- `MODE = "zip"`：先在本機執行 `python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`，從左側檔案面板上傳到 `/content/`。檔案已在 `/content/genpu_bundle.zip` 就直接使用；不在的話，執行時會跳出選檔視窗。換了新版 zip 時，請先刪掉舊的再上傳。

## 操作流程
從上到下依序執行筆記本的每一格：
1. 安裝環境與取得程式（apt 安裝 ffmpeg；pip 安裝 lv-chordia、demucs、stable-ts、openai-whisper、opencc-python-reimplemented、librosa、soundfile、numpy、requests、reportlab；apt 另裝 PDF 用字型）
2. 掛載 Google 雲端硬碟，設定資料夾
3. 開啟 Gradio 曲庫網頁（只想看歌或在網頁上傳，做到這裡即可）
4. （選用）上傳音檔，填歌名、歌手、選用歌詞
5. （選用）執行辨識流程（分軌 → 歌詞 → 和弦 → 排版），預設 Whisper `small`，可改 `medium`
6. （選用）輸出：純文字預覽、內嵌譜面頁、HTML 與 PDF 存入雲端硬碟、下載

## 處理流程
Demucs 分離人聲 → LRCLIB 找歌詞（或使用你貼上的歌詞）→ stable-ts／Whisper 對齊或聽寫 → lv-chordia 辨識和弦、調性、拍點（失敗時用模板法）→ `sheet_builder` 合併成譜面頁。流程圖見筆記本第一格。

## 輸入
音檔（mp3／wav／m4a／flac／ogg／aac，50 MB 以下）；選用歌名、歌手、歌詞。
只接受使用者上傳的音檔。本專題不做 YouTube 或任何網路音樂的下載（平台服務條款與著作權考量）。

## 輸出
- 筆記本內嵌的譜面頁（單一 HTML，音檔以 base64 內嵌；能否完全離線：未驗證）
- `MyDrive/genpu_colab/output/<編號>.html`（並自動觸發下載）：**電腦用、可播放**（內含音檔、跟著捲動、變調）
- `MyDrive/genpu_colab/output/<編號>.pdf`（並自動觸發下載）：**手機用、只能看**。歌詞、和弦（放在變換處的字上方）、小節線、段落標題、調性與 BPM；沒有音檔、不能播放或變調。由純 Python 的 `genpu/sheet/sheet_pdf.py`（reportlab）產生，不需要瀏覽器或 JavaScript
- 純文字預覽（印在筆記本）
- `MyDrive/genpu_colab/data/final/<編號>.csv`：song_id, line_no, start, end, lyric, chords, chord_starts, key

**著作權與分享：輸出的 HTML 內含你的音檔，只供你自己展示與測試，不可分享或公開發布；請只處理你有權使用的音檔。**

## 預計耗時
實測一次（僅一次，不代表一般情況）：2026/12/18，T4 GPU、Whisper `small`、上傳音檔、4 分 7 秒（246.65 秒）的〈小手拉大手〉，處理 207 秒（有 Colab 輸出截圖），環境安裝約 1 分鐘。其他長度與設定：未量測。

## 範例資料
儲存庫不附任何有著作權的音檔。請把你有權使用的短音檔（自己錄製的，或 CC0／公共領域的音檔）放進 `colab/sample_data/`，再在筆記本步驟 4 上傳。詳見 `sample_data/README.md`。

## 用手機看譜
- **建議先用 PDF**：開手機的 Google 雲端硬碟 App（或檔案 App），打開 `genpu_colab/output/<編號>.pdf`。頁面約 105×187 mm、歌詞 15 pt，不用縮放；不含音檔，可放心傳給自己的手機。已於實體 iPhone 開啟檢視（見期末報告圖 3）。
- **HTML 是電腦用**：需要播放、跟著捲動、變調時，在電腦瀏覽器開 `.html`。使用者回報它在手機上打不開，所以手機不建議用。HTML 內含你的音檔，請勿分享。
- **曲庫網頁**：筆記本步驟 3 用 Gradio（Python）開一個網頁，可瀏覽整個曲庫、點一首開譜面頁播放，也能在網頁上新增歌曲（同一時間只處理一首）。`LINK_MODE` 可選 `none`（只在 Colab 內，預設）、`gradio`（臨時連結，有效時間以輸出為準）、`ngrok`（固定網址：自己到 ngrok 領免費網域填 `NGROK_DOMAIN`，權杖放在 Colab 左側「密鑰」的 `NGROK_TOKEN`，不要寫進儲存格）。`APP_USER`／`APP_PASSWORD` 都填才啟用登入。**沒設密碼時，任何拿到網址的人都能瀏覽曲庫、播放音檔、上傳歌曲占用 GPU，請勿公開。** 網站只在 Colab 工作階段開著時連得上。這一格才需要 `pip install gradio`（ngrok 模式另需 `pyngrok`），核心流程不需要。曲庫網頁與 PDF 已在實體 iPhone 開啟並截圖（見期末報告圖 3）；是否經 ngrok 網址連線、其他手機機型：未驗證。

### PDF 的字型
reportlab 只能使用 TrueType 輪廓的字型，**不能用 Noto Sans CJK（`fonts-noto-cjk`，是 CFF）**。筆記本步驟 1 因此用 apt 安裝 `fonts-wqy-microhei`（文泉驛微米黑，黑體，和網頁譜面一樣是無襯線字）、`fonts-liberation`（英文字母、數字與和弦名稱用的 Liberation Sans）、`fonts-arphic-uming`（明體，只當備案）。`genpu/sheet/sheet_pdf.py` 中文先找文泉驛微米黑，再找 macOS／Windows 的黑體，明體排在後面，最後退到 reportlab 內建的 CID 字型 `MSung-Light`（不把字型嵌入 PDF，由閱讀器自備；手機閱讀器可能缺字，未驗證）；英文與和弦另找 Liberation Sans／Arial／DejaVu Sans（matplotlib 內附），中英混排時逐段換字型。找不到字型且不允許退回時會顯示繁體中文錯誤與 apt 指令。本機用 Debian 套件裡同一份 `wqy-microhei.ttc` 與 Liberation Sans 驗證過版面；2026/12/18 在 Colab T4 重跑 S017 的步驟 6，產出的 PDF（95,031 bytes）內嵌 WenQuanYiMicroHei（文泉驛微米黑）與 Liberation Sans；PDF 在手機閱讀器的缺字情形：未驗證。

## 開發語言說明
核心辨識（歌詞對齊、和弦、小節、排版）、PDF 與曲庫網頁（Gradio）都是 Python。成品譜面頁 `genpu/sheet/sheet_template.html` 內含手寫的播放介面 HTML／JavaScript（範本全檔 1,253 行）與第三方 `vendor/soundtouch.js`（LGPL，變調用）；頁面內容由 Python 產生後填進這個模板。

## 打包
`python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`，內容是整個 `genpu` 套件（`core`、`lyrics`、`chords`、`sheet`、`app` 五個子資料夾，共 18 個 Python 檔，其中 6 個是各資料夾的 `__init__.py`），加上 `genpu/sheet/sheet_template.html`（譜面頁範本）、`genpu/sheet/sheet_tokens.css`（色彩樣式）、`vendor/soundtouch.js`（瀏覽器端變調用的 JavaScript，LGPL-2.1 授權，會被內嵌進輸出的 HTML 頁面）與其授權全文 `vendor/SOUNDTOUCH_LICENSE.txt`。這四個是非 Python 資產。測試工具（`tools/` 底下的 `run_chord_tests.py` 等）不在程式包內。

## 驗證狀態
已驗證：PDF 在本機（macOS，Songti 字型）可產生並轉成圖片檢視（版面、對齊、無豆腐塊）；筆記本是合法 JSON、所有程式格可編譯、打包檔可在不含儲存庫的環境匯入 `genpu.core.pipeline`。

期末另已於 Colab 實測：
- 有截圖或輸出為證：步驟 6 內嵌譜面頁顯示（`live_shots` A1、A2）；曲庫網頁與 PDF 在實體 iPhone 開啟（B、D，組長本人截圖）；2026/12/18 重跑 S017：T4 端到端 207 秒、步驟 6 產出 `S017.html`（5,611,250 bytes）與 `S017.pdf`（95,031 bytes，內嵌文泉驛微米黑）。
- 有報告資料為證：16 首歌詞對齊皆無崩潰句（附錄 B、`data_real_songs_16.csv`）。

## 已知未驗證
- [ ] 歌詞逐句時間誤差是否在 1 秒內（TC5，尚未人工量測）
- [ ] 不同歌長、不同 Whisper 模型的耗時
- [ ] 步驟 1 在 `/content/genpu_bundle.zip` 已存在時直接使用（本機只驗證到程式格可編譯）
- [ ] Gradio 臨時連結（`LINK_MODE = "gradio"`）、iPhone 以外的手機
- [ ] 譜面頁能否完全離線使用

## 和弦辨識測試（選用）
合成測試組不需要音檔授權，可在 Colab 或本機跑（需要整個儲存庫，不在 `genpu_bundle.zip` 內）：
```bash
git clone https://github.com/jiakai1018/genpu.git genpu && cd genpu
pip install lv-chordia librosa soundfile numpy scipy
python -m tools.make_test_set
python -m tools.run_chord_tests            # deep（lv-chordia），紀錄為 98.0%
python -m tools.run_chord_tests --method template # 模板法，紀錄為 80.2%
```
在 Colab 的程式格裡，指令前面加 `!`（`cd` 改用 `%cd`）。deep 方法在 Colab 上的重跑：未驗證（本機沒有 lv-chordia）。
