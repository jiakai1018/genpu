# 家裡 Windows 主機：幫手程式（worker）

幫手程式（`python -m worker.main`）主動連到 Supabase，領取轉譜工作、用現有流程處理，再把結果寫回。主機不開任何對外入口，不用隧道或開埠。

## 環境

### Task 1 驗證結果（WSL2）

| 項目 | 結果 |
| --- | --- |
| 環境 | WSL2 Ubuntu，venv 在 `~/genpu/.venv`，Python 3.14（你的 venv；需求為 3.10 以上），資料夾 `~/genpu-data`（`SONG_DATA_DIR`） |
| `python app.py --song S001` | 完整跑完：Demucs 分離成功；Whisper `medium` 模型（1.42G）下載並聽寫 55 句，寫入 `lyrics/S001.srt` |
| lv-chordia 和弦辨識 | 在 WSL2 可用：調性 C 大調（信心 100%）、117 段和弦、129 BPM、小節長 1.86 秒，寫入 `chords/S001.csv` |
| 譜面輸出 | `~/genpu-data/sheets/S001_web.html`，顯示「完成」 |
| `torch.cuda.is_available()` 輸出 | WSL venv 內為 `True`；裝置 NVIDIA GeForce GTX 1660 Ti（Driver 596.49，`nvidia-smi` 顯示 CUDA 13.2） |
| 實際使用 GPU 而非 CPU | 待確認：回報的 `nvidia-smi` 截圖是閒置時拍的，只看到 Xwayland 佔 969MiB；需在跑流程時再看一次 |
| 原生 Windows 是否試過 | 尚未試過（視為未驗證） |

結論：使用 WSL2 模式（`install_worker_task.ps1 -Mode Wsl`）。原生 Windows 模式的排程腳本已備好，但沒有驗證過。

已知訊息：
- Whisper／Triton 會印出 UserWarning「Failed to launch Triton kernels, likely due to missing CUDA toolkit; falling back to a slower median kernel / DTW implementation」。無害，只是比較慢；想加速可在 WSL 內安裝 CUDA toolkit，非必要。
- 「沒有安裝 OpenCC，略過簡轉繁」：代表 venv 缺 `opencc-python-reimplemented`，照下面的安裝指令補上。
- 「沒有歌名，無法搜尋，改用 AI 聽寫」：測試歌曲在 `songs.csv` 沒有歌名時的正常行為，不是錯誤。

## 安裝步驟

兩種模式共通：Python 3.10 以上、NVIDIA 驅動（Windows 端安裝，WSL2 會共用）、ffmpeg（流程會直接呼叫 `ffmpeg` 指令）、對應 CUDA 版本的 PyTorch。

### WSL2 模式（建議，已驗證）

```bash
# 在 WSL2 Ubuntu 內
sudo apt update && sudo apt install -y ffmpeg python3-venv git
git clone <你的 repo> ~/genpu && cd ~/genpu
python3 -m venv .venv && source .venv/bin/activate
# 依 https://pytorch.org 的指令安裝對應 CUDA 的 PyTorch，之後確認：
python -c "import torch; print(torch.cuda.is_available())"
pip install lv-chordia demucs stable-ts opencc-python-reimplemented librosa soundfile requests numpy yt-dlp supabase
mkdir -p ~/genpu-data && export SONG_DATA_DIR=~/genpu-data
```

### 原生 Windows 模式（未驗證）

1. 安裝 Python 3.10 以上，並把 ffmpeg 放進 PATH。
2. 在 repo 資料夾安裝 CUDA 版 PyTorch，再執行：
   ```powershell
   pip install lv-chordia demucs stable-ts opencc-python-reimplemented librosa soundfile requests numpy yt-dlp supabase
   ```

套件清單依 `worker/*.py`、`pipeline.py` 及其匯入的模組整理：`yt-dlp`（`worker/youtube.py`）、`supabase`（`worker/store.py`、`worker/main.py`；Realtime 已包含在內，不用另外裝）、其餘為辨識流程使用。README 的 `pip install` 行裡的 `gradio`、`pypinyin`、`cryptography` 幫手程式用不到。

### 環境變數檔 `genpu-worker.env`

排程腳本從 `%USERPROFILE%\genpu-worker.env` 讀取，每行 `KEY=VALUE`：

```
SUPABASE_URL=https://<你的專案代號>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service role key>
```

`SUPABASE_SERVICE_ROLE_KEY` 擁有繞過所有 RLS 的最高權限：只能放在這個檔案（以及 Colab 密鑰），絕對不能提交進 repo、貼給別人，也不能放進 Vercel 或前端。資料資料夾可另設 `SONG_DATA_DIR`（預設 `data/`）。

### 手動執行

```bash
cd ~/genpu && source .venv/bin/activate
export SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=...
python -m worker.main      # 看到「[worker] 開始等工作」即成功
```

### 安裝開機排程

以系統管理員身分在 PowerShell 執行（參數見 `scripts/windows/install_worker_task.ps1`）：

```powershell
.\scripts\windows\install_worker_task.ps1 -Mode Wsl        # WSL2
.\scripts\windows\install_worker_task.ps1                  # 原生 Windows（預設 Native）
```

| 參數 | 預設 | 說明 |
| --- | --- | --- |
| `-Mode` | `Native` | `Native` 或 `Wsl` |
| `-RepoDir` | 腳本所在 repo 根目錄 | 原生模式用的 repo 路徑 |
| `-TaskName` | `genpu-worker` | 排程名稱 |

排程行為：開機觸發、失敗每 1 分鐘重試（最多 999 次）、不限執行時間、電池也執行。立刻啟動：`Start-ScheduledTask -TaskName genpu-worker`。

Wsl 模式的前提：repo 在 WSL 家目錄 `~/genpu`、venv 在 `~/genpu/.venv`，`genpu-worker.env` 仍放在 Windows 的 `%USERPROFILE%`（腳本用 `wslpath` 轉換並在 bash 內載入）。

### WSL2 閒置關閉

幫手程式是長時間執行的程序，執行中 WSL2 不會被自動關閉，所以不用另外保活。注意 `wsl --shutdown` 會停掉幫手程式；排程以 `-LogonType S4U` 註冊（不需登入就能開機執行）。若重開機後沒有自動執行，先確認排程是否存在、`genpu-worker.env` 是否在 `%USERPROFILE%`，再手動 `wsl -e bash -lc "cd ~/genpu && source .venv/bin/activate && python -m worker.main"` 看錯誤訊息。

## 疑難排解

- YouTube 要求登入驗證（工作訊息「YouTube 要求登入驗證，請稍後再試」）：稍後重試；持續發生時，需要讓 yt-dlp 帶上瀏覽器 cookies（目前程式沒有內建這個選項，要自行在 `worker/youtube.py` 的 yt-dlp 設定加入 cookies 檔，並注意 cookies 屬於個人憑證，不能進 repo）。
- CUDA 記憶體不足：Whisper `medium` 顯示卡記憶體不足時會自動清空 CUDA 快取並退回 `small`（`whisper_opts.py`）。
- 一律使用 fp32（Whisper 與 stable-ts）。
- 工作卡在 `processing` 超過 60 分鐘（幫手程式當掉或重開機）：下次 `claim_job()` 會自動放回佇列重跑。
- Realtime 斷線：幫手程式會指數退避重連，並每 60 秒補掃一次佇列，不會漏工作。
- 影片超過 600 秒會被拒絕；直播、待播或查不到長度的影片也會被拒絕；每人每日 5 首、同時排隊 3 首。
- 幫手程式的輸出寫在 `%USERPROFILE%\genpu-worker.log`（排程腳本設定，附加寫入）。
- 逐工作逾時：每個工作有 wall-clock 上限（環境變數 `GENPU_JOB_TIMEOUT_S`，單位秒，預設 1800 即 30 分鐘；無法解析或 <= 0 時用預設）。只計算工作執行時間，閒置等工作不算。超時時幫手程式會把工作標為失敗（訊息「處理超過 30 分鐘，已中止」；已有譜的歌曲維持 `done`，新歌曲變 `failed`）、盡力清掉暫存音訊，然後結束整個程序（結束碼 1），由 Windows 排程重新啟動（自動重啟依賴排程工作的重新啟動設定，每 1 分鐘、最多 999 次；尚未在真實 Windows 主機上驗證），因為卡死的 Demucs／Whisper／yt-dlp 無法從 Python 內部中斷。若逾時當下主執行緒正在寫入結果（finish/fail 卡住），看門狗不重複寫入，只結束程序，留給 `claim_job` 的卡住工作清掃放回佇列。需要調整時把 `GENPU_JOB_TIMEOUT_S=<秒>` 寫進 `genpu-worker.env`。
- 全站每日 30 首是在幫手程式領工作（`claim_job`）時才檢查，不是送出時：以台灣時間（Asia/Taipei）計算當天 processing 與 done 的 `new` 工作，超過的 `new` 工作會留在佇列，等到隔天再處理；管理者的重新辨識、重新對齊、重新轉譜不計入。

## 部署（正式環境）檢查清單

### 1. Supabase

- [ ] 建立正式 Supabase 專案。
- [ ] `supabase link --project-ref <專案代號>`，再 `supabase db push`（套用 migrations 0001 到 0011）。
- [ ] Authentication → Hooks：啟用 Before User Created，指向 `public.hook_before_user_created`。
- [ ] Authentication → Providers：只開 Email（magic link）與 Google，其他全部關閉。
- [ ] Authentication → Email provider：保持「Confirm email」開啟，避免有人用公開的 anon key 以密碼註冊、搶佔受邀信箱。
- [ ] Authentication → URL Configuration：Site URL 填 Vercel 網址（例如 `https://<網域>`）；Redirect URLs 白名單同時加入 `https://<網域>` 與 `https://<網域>/login`。
- [ ] Realtime：migration 0006 已把 `public.jobs` 加入 `supabase_realtime`，到後台 Database → Replication 確認。
- [ ] 設定自己為管理者，順序不能顛倒（Before User Created hook 會拒絕不在 `invites` 的 Email，所以一定要先加邀請）：
  1. 在 Supabase SQL Editor 加入自己的邀請：
     ```sql
     insert into public.invites (email) values ('<你的信箱>');
     ```
  2. 到網站用該 Email（或 Google）登入一次，觸發器才會建立你的 `profiles` 列。
  3. 回 SQL Editor 設為管理者：
     ```sql
     update public.profiles set is_admin = true
     where user_id = (select id from auth.users where email = '<你的信箱>');
     ```
     應顯示 `UPDATE 1`；再用 `select user_id, is_admin from public.profiles;` 確認你的那列 `is_admin` 為 true。

### 2. Vercel（另開新專案，舊的 `site/` 專案不動）

- [ ] Root Directory 設為 `web`。
- [ ] 開啟「Include source files outside of the Root Directory in the Build Step」（建置需要上層的 `sheet_tokens.css`）。
- [ ] 環境變數：`VITE_SUPABASE_URL`、`VITE_SUPABASE_ANON_KEY`。只放 anon key，絕對不要放 service role key。

### 3. Windows 主機

- [ ] 建立 `genpu-worker.env`，執行 `install_worker_task.ps1 -Mode Wsl`，重開機後確認 `python -m worker.main` 在執行。

### 4. Colab 搬移既有曲目

- [ ] 依 `migrate_to_supabase.py` 檔頭說明：掛載 Drive、設定 `SONG_DATA_DIR`，並從 Colab 密鑰設定 `SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`。
- [ ] 先 `!python migrate_to_supabase.py --dry-run`（只列清單，不寫入不上傳），確認後再 `!python migrate_to_supabase.py`。
- 重跑不會重複新增；加 `--force` 才會覆寫既有列的內容，但永遠不動 `submitted_by`。

### 5. 重新產生 `web/public/sheet.html`

```bash
python sheet_builder.py --runtime web/public/sheet.html
```

只要改了 `sheet_template.html` 或 `sheet_tokens.css` 就要重跑；`tests/test_runtime_page.py` 會檢查兩者同步，沒重跑測試會失敗。

## 真機驗證清單

交付前檢查（spec 6.1），每一頁都要過：

- [ ] 375px 寬、橫向、平板寬度都正常。
- [ ] 淺色與深色模式的對比足夠。
- [ ] 可點區域至少 44px。
- [ ] safe-area（瀏海、底部橫條）沒有遮住內容。
- [ ] 系統字體放大後版面不破。
- [ ] 開啟「減少動態效果」時動畫停止。
- [ ] 獨立（standalone）模式在 iOS 與 Android 都正常。

端對端驗證：

- [ ] iOS 與 Android 各加入主畫面一次，從主畫面開啟不需重新登入。
- [ ] Android 從 YouTube App 分享一首新歌，數分鐘內完成並可看譜。
- [ ] 名單外的 Email 登入，顯示「這個網站只開放受邀的朋友」。
- [ ] 名單外的 Google 帳號登入，同樣顯示邀請限制訊息。
- [ ] 同一天送出第 6 首，顯示額度訊息。
- [ ] 音檔模式的變調可以播放。
- [ ] 音檔臨時網址（1 小時）過期後，會自動重新取得並恢復播放。
- [ ] 離線版 HTML 在沒有網路時能從檔案開啟，且不含音檔。

## 已知限制與待決定

- 重新辨識和弦、重新對齊歌詞需要幫手主機上的本機中間檔，所以從 Colab 搬來的歌只能用「重新轉譜」（reprocess）。
- 管理頁的歌曲搜尋只列出 `status=done` 的歌曲。
- `removeInvite` 不會撤銷已經建立的帳號。
