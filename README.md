# 跟譜 genpu

**華語流行歌的吉他和弦譜產生器：上傳一首歌的音檔，自動產生「歌詞＋和弦＋時間」的譜，播放時和弦和歌詞跟著音樂一起走。**

課程期末專題（Python 程式設計）。程式以 Python 撰寫，在 Google Colab 執行（筆記本 `colab/genpu_colab.ipynb`）。

---

## 為什麼做這個

吉他社的同學想彈新歌、冷門歌或翻唱版本時，常常遇到：

- 找不到譜，自己扒和弦一首要 30 分鐘到 3 小時；
- 網路上的譜和弦有錯，或和原曲版本不同；
- 轉調、Capo、級數等功能要付費。

「跟譜」讓使用者上傳音檔，自動辨識和弦、調性與歌詞時間，排成類似 91 譜、Kanpu 的吉他譜，並且可以邊播邊彈。

## 功能

**自動辨識（Python）**
- 人聲／伴奏分離：Demucs
- 和弦與調性：lv-chordia 預訓練深度學習模型（備案：自己寫的 Chroma 模板比對法）
- 歌詞：自動從 LRCLIB 開放歌詞資料庫取得歌詞（含 OpenCC 繁轉簡備援與雜訊過濾），再用 stable-ts 對齊到音檔；有同步歌詞（LRC）時以 1D RANSAC 錨點校正修復崩潰句與尾音拖長；找不到才用 Whisper 聽寫
- 簡轉繁（OpenCC＋台灣用語修正）
- 拍點、小節線與段落標記（前奏、主歌、導歌、副歌、橋段、間奏）

**輸出**
- **HTML 譜面頁（電腦用、可播放）**：單一 HTML 檔，音檔以 base64 內嵌。和弦標在歌詞的字上方、附和弦按法圖；播放時正在唱的那句亮起並自動捲動，點任一句從那裡開始播；轉調（音檔也跟著變調）、Capo（含「建議 Capo」）、調速、簡易和弦、級數與和聲上色、深色模式。
- **PDF 譜（手機用、只能看）**：`genpu/sheet/sheet_pdf.py` 以 reportlab 產生，歌詞、和弦、小節線、段落標題、調性與 BPM；不含音檔。
- **曲庫網頁（Gradio + ngrok）**：`genpu/app/colab_app.py` 提供手機友善置頂下拉選歌、全螢幕互動譜、一鍵檢視／下載手機 PDF 與新歌上傳（`queue=1` 算力保護）。

**不做的事**：不提供 YouTube 或任何網路音樂的下載／轉檔功能，也不做「輸入歌名自動下載音樂」。只處理使用者自己上傳、有權使用的音檔。

## 系統架構

```
上傳音檔 ─► genpu/core/library.py          歌曲庫（songs.csv）
         ─► genpu/core/pipeline.py         串起整個流程（process_song）
              ├ genpu/lyrics/lyrics_processor.py   Demucs 分軌 → 歌詞取得／辨識 → 逐字時間
              │   ├ lyrics_fetcher.py       LRCLIB 歌詞與同步時間
              │   ├ lrc_anchor.py           同步歌詞錨點校正
              │   └ genpu/core/whisper_opts.py  Whisper 參數（medium 記憶體不足時退回 small）
              ├ genpu/chords/chord_recognition.py  和弦與調性
              │   └ chord_postprocess.py    拍點、小節偵測
              └ genpu/sheet/sheet_builder.py       歌詞與和弦對齊、小節、段落 → HTML 譜面頁（sheet_template.html）
         ─► genpu/sheet/sheet_pdf.py       PDF 譜（reportlab）
曲庫網頁（Gradio）：genpu/app/colab_app.py
```

程式依功能分資料夾（`genpu` 套件，匯入寫法如 `from genpu.core import pipeline`）：

| 路徑 | 用途 |
| --- | --- |
| `colab/genpu_colab.ipynb` | Colab 筆記本（主要執行方式），說明見 `colab/README.md` |
| `genpu/core/` | `pipeline.py` 處理流程（分離人聲 → 歌詞 → 和弦 → 排版）；`library.py` 歌曲清單與檔案管理；`whisper_opts.py` Whisper 模型與精度設定 |
| `genpu/lyrics/` | `lyrics_processor.py` 分軌、歌詞辨識與對齊、簡轉繁；`lyrics_fetcher.py` 從 LRCLIB 取得歌詞（公開 API）；`lrc_anchor.py` 用同步歌詞時間修正對錯的句子 |
| `genpu/chords/` | `chord_recognition.py` 和弦與調性辨識（`deep` 深度學習／`template` 模板法）；`chord_tools.py` 和弦名稱解析、用和弦判斷調性、升降記號；`chord_postprocess.py` 拍點與小節偵測、重複段落投票（實驗功能） |
| `genpu/sheet/` | `sheet_builder.py` 合併歌詞與和弦、小節線、段落，產生 HTML 譜面頁；`sheet_pdf.py` 產生 PDF 譜；`sheet_template.html`、`sheet_tokens.css` 是 HTML 譜面頁的版型與色彩 |
| `genpu/app/` | `colab_app.py` 曲庫網頁（Gradio）與 ngrok 固定網址 |
| `vendor/soundtouch.js` | SoundTouchJS（第三方），瀏覽器端變調不變速 |
| `tools/` | 和弦辨識的評估與測試工具：`evaluate_chords.py`、`run_chord_tests.py`、`fit_reference.py`、`make_test_set.py`（見下方「測試方法」；用 `python -m tools.<名稱>` 執行） |
| `answers/`、`results/` | 合成測試組的參考答案與上次的辨識結果 |
| `scripts/make_colab_bundle.py` | 產生 Colab 用的 `genpu_bundle.zip` |
| `tests/` | pytest 測試 |

### 關於非 Python 的檔案

系統的處理流程全部以 Python 實作。HTML 譜面頁的互動（播放同步、轉調顯示、按法圖）由 `genpu/sheet/sheet_template.html` 內的 JavaScript 負責，屬於呈現層，由 Python（`genpu/sheet/sheet_builder.py`）填入資料後產生；`vendor/soundtouch.js` 是第三方函式庫。PDF 譜則完全由 Python 產生，不需要瀏覽器。

## 怎麼執行（Google Colab）

1. 開啟筆記本：`https://colab.research.google.com/github/jiakai1018/genpu/blob/main/colab/genpu_colab.ipynb`（或自己上傳 `colab/genpu_colab.ipynb`），執行階段選 **T4 GPU**。
2. 預設 `MODE = "git"`，步驟 1 會自動從 GitHub 下載最新程式，不必上傳任何檔案。
3. （備案）改 `MODE = "zip"`：在本機執行 `python scripts/make_colab_bundle.py` 產生 `genpu_bundle.zip`，從左側檔案面板上傳到 `/content/`。
4. 從上到下依序執行：步驟 1 安裝環境 → 步驟 2 掛載雲端硬碟 → 步驟 3 開啟 Gradio 曲庫網頁（repo 預設 `LINK_MODE="none"`；提供朋友試用時於 Colab 副本改 `"ngrok"`，權杖置於 Colab 密鑰 `NGROK_TOKEN`）→ 步驟 4～6（選用）上傳音檔、辨識並輸出 HTML／PDF。

結果存在雲端硬碟 `MyDrive/genpu_colab/`。詳細說明、耗時實測與未驗證項目見 [colab/README.md](colab/README.md)。

**本機執行（選用）**
```bash
pip install lv-chordia demucs stable-ts openai-whisper opencc-python-reimplemented librosa soundfile numpy scipy requests reportlab
python -m genpu.core.pipeline --song S001 [--lyrics lyrics.txt]     # 先用 library.add_song 把音檔加入曲庫
```
另需 `ffmpeg`。沒有 GPU 也能執行，但分軌與歌詞對齊會慢很多。資料資料夾預設 `data/`，可用環境變數 `SONG_DATA_DIR` 改。

## 測試方法

**單元測試**（不需要音檔與 GPU）
```bash
pip install pytest reportlab pypdf librosa soundfile numpy scipy requests opencc-python-reimplemented
python3 -m pytest
```
其中 `tests/test_chord_eval.py` 會用 `results/` 內附的辨識結果重算正確率，確認與 `results/*_summary.csv` 的紀錄一致；`tests/test_library.py` 直接測上傳驗證（TC1／TC2）。本機實測 **123 passed, 1 skipped**（跳過的是需要 `opencc-python-reimplemented` 的測試）；相依套件齊備時是否全過：未驗證。

**和弦辨識（合成測試組，TC6）**
```bash
python -m tools.make_test_set                  # 產生 9 首合成吉他音檔到 test_audio/（不進 repo）與答案到 answers/
python -m tools.run_chord_tests                # 深度學習模型 lv-chordia（預設）
python -m tools.run_chord_tests --method template # 模板法（對照組）
```
合成測試組以 Karplus-Strong 撥弦、照真實吉他按法刷弦，涵蓋大調、小調、七和弦、轉位、降記號調、4 接 4m、根音下行等情況，沒有著作權問題。結果存到 `results/<方法>/` 與 `results/<方法>_summary.csv`。

`results/` 內附的紀錄（組長在 Colab 實測）：

| 方法 | 三和弦正確率（依時間加權） | 調性 |
| --- | --- | --- |
| 深度學習（lv-chordia） | 98.0% | 7/8 |
| 模板法 | 80.2% | 8/8 |

在 macOS（Python 3.14、librosa 1.0.1）重跑模板法得到 83.6%（調性 8/8），與紀錄的 80.2% 不同；原紀錄環境要求 librosa 1.1 以上，推測差異來自套件版本，未確認。深度學習模型在該環境沒有安裝 lv-chordia，未重跑。

**真實歌曲（TC7）**：擴大實測 15 首範圍內華語流行歌＋1 首範圍外壓力測試〈大火〉（16 首）：深度學習 `lv-chordia` 範圍內與網路吉他譜的一致率平均 **87.5%**（中位數 89.5%、15/15 通過 60% 標準、調性 13/15），遠優於傳統模板法 **56.6%**（6/15 達標）；壓力測試〈大火〉為 42.6%；歌詞對齊 16/16 首 0 崩潰（逐句誤差秒數尚未量測；完整 16 首數據詳見期末報告）。這些歌的音檔與答案檔有著作權疑慮，**不在 repo 內**；要重跑請自行把音檔放進 `test_audio/`、答案放進 `answers/`（格式見 `tools/evaluate_chords.py` 說明），`tools/run_chord_tests.py` 找不到同名音檔的答案會自動略過。

## 版權與使用規範

- **不提供 YouTube 下載**：YouTube 服務條款禁止下載影音（學術用途也一樣）。辨識用的音檔一律由使用者上傳自己合法取得的檔案（例如自己錄製、合法購買）。
- **輸出的 HTML 內含你的音檔**：只供自己展示與測試，不可分享或公開發布。PDF 不含音檔。
- **歌詞與音樂著作權屬原作者**。歌詞來自 LRCLIB 社群資料庫。
- repo 不附任何有著作權的音檔或譜；範例資料請用 `tools/make_test_set.py` 產生的合成音檔，或自己有權使用的錄音（見 `colab/sample_data/README.md`）。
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
| [reportlab](https://www.reportlab.com/) | PDF 輸出 | BSD |
| [Gradio](https://gradio.app) | 純 Python 手機友善曲庫網頁介面 | Apache 2.0 |
| [SoundTouchJS](https://github.com/cutterbl/SoundTouchJS) | 瀏覽器端變調 | LGPL-2.1（全文見 `vendor/SOUNDTOUCH_LICENSE.txt`） |

## 已知限制

- 轉調超過 4～5 個半音時，音檔變調的音色會比較不自然。
- 速度不穩定（自由速度、現場版）的歌，小節線可能偵測錯。
- 段落標記依賴歌詞重複，歌詞有錯字時會分得比較碎。
- 有 line cliché、半減七、轉調的歌（例如報告中的〈大火〉）超出本專題「簡單流行歌」的範圍，正確率明顯較低。

## 團隊

第 M 組：陳佳楷（組長）、唐歆嵐、許裕東（Alex）。各成員模組對應與實際分工詳見期末報告。
