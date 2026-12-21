# LINE Desktop Toolkit

[English](README.en.md) ｜ 繁體中文

在自己的 Windows 電腦上，直接讀**電腦版 LINE 存在本機的資料**：查對話原文、取出圖片／語音／影片、語音轉逐字稿，也可以每天自動把新圖、語音、檔案存下來。

全部只用 Python 標準函式庫和 Windows 內建功能，不需要登入任何服務，資料不離開你的電腦。

> [!WARNING]
> **非官方工具，與 LINE／LY Corporation 無關。**
> - 這種讀法（解開本機加密資料庫、在背景操作 LINE 畫面）**可能違反 LINE 的使用條款**，最壞的情況是帳號被停用。請自行評估，風險自負。
> - **只能用在你自己的帳號、你自己的電腦上。** 讀別人的對話可能觸法。
> - LINE 改版後可能失效。

## 功能

| 功能 | 會不會動 LINE 畫面 |
|---|---|
| 用名字或一句話找聊天室、列出一段對話 | 不會 |
| 取出圖片（原圖或縮圖）、語音、影片 | 不會 |
| 語音轉逐字稿（選用，faster-whisper） | 不會 |
| 每天自動存新圖、語音、還沒過期的檔案（PDF、Excel 等） | 會，在背景操作，等你閒置才動 |

## 運作原理（簡述）

1. 電腦版 LINE 把聊天紀錄存在本機一個**加密的 SQLite 資料庫**。
2. `setup.cmd` 會讀一次 LINE 程式的記憶體，找出解開資料庫的通行碼，用 Windows DPAPI 加密後存在 `%LOCALAPPDATA%\pa-line-watcher\passphrase.bin`（只有你的 Windows 帳號解得開）。
3. 之後讀資料庫都是**唯讀、按需解密**，不會修改 LINE 的任何檔案。
4. 圖片和語音：LINE 在本機的快取是加密的，工具用資料庫裡的金鑰解開。沒在電腦版打開過的原圖不在電腦上，只能拿到縮圖。
5. 「每天自動存」：用 Windows 無障礙介面（UI Automation）在背景找到訊息、按「儲存」，存到你指定的資料夾。

## 需要什麼

| 項目 | 說明 |
|---|---|
| Windows 10／11 | 裝好電腦版 LINE 並登入 |
| Python 3.11 以上 | 到 python.org 下載；安裝時勾「Add python.exe to PATH」 |
| （選用）語音轉文字 | `pip install faster-whisper opencc-python-reimplemented`；有 NVIDIA 顯示卡會快很多 |

## 第一次設定（只要做一次）

1. 下載這個專案（右上角 Code → Download ZIP），解壓縮，例如放到 `文件\line-desktop-toolkit`。
2. 打開電腦版 LINE 並登入。
3. 雙擊 **`setup.cmd`**，看到 `status=ok` 就成功。
   - 換了 LINE 帳號，或 LINE 大改版後打不開時，再雙擊一次。

## 怎麼用

在資料夾空白處按右鍵，選「在終端機中開啟」，再打下面的指令。`<…>` 換成你自己的內容。

### 1. 找聊天室

| 要做的事 | 指令 |
|---|---|
| 用名字找 | `python -I line_reader.py chats <名字的一部分>` |
| 用一句講過的話找（最準，約 30～60 秒） | `python -I line_reader.py find "<那句話的一部分>"` |

會印出**聊天室代碼**（一長串英數字）和訊息編號（rowid），下面會用到。

### 2. 看一段對話

```
python -I line_reader.py rows <聊天室代碼> <起始rowid> <結束rowid>
```

### 3. 取出圖片

| 要做的事 | 指令 |
|---|---|
| 指定幾則 | `python -I line_reader.py image <存放資料夾> <rowid> [更多rowid]` |
| 一段日期 | `python -I line_reader.py images <存放資料夾> <聊天室代碼> 2026-12-01 2026-12-15` |

- 沒在電腦版點開過的圖，只拿得到小縮圖。工具最後會列出「要在電腦版點開的」，在 LINE 點開那幾張大圖，再跑一次就會變原圖。
- 圖片過期（伺服器上沒了）就拿不到原圖，只能請對方重傳。

### 4. 語音（可轉逐字稿）

```
python -I line_reader.py voices <存放資料夾> <聊天室代碼> <起日> <迄日>
```

- 電腦版要先播放過的語音才存在電腦上；工具會列出要播放的那幾則。
- 沒裝轉文字套件就加 `--no-asr`，只存音檔。

### 5. 一次全拿（圖片＋語音＋影片）

```
python -I line_reader.py media <存放資料夾> <聊天室代碼> <起日> <迄日>
```

> 存放資料夾不能放在 LINE 自己的資料夾裡（工具會拒絕）。

## 每天自動存（選用）

自動把最近的新圖、語音（含逐字稿）、還沒過期的檔案（LINE 的檔案只留 7 天）存下來。

1. 先試看看會做什麼（不碰畫面、不存檔）：`python -I line_sweep.py --dry-run`
2. 實際跑一次：`python -I line_sweep.py`
   - 存到 `文件\LINE存檔\auto\<日期>\<聊天室>\`，執行紀錄在同資料夾的 `sweep-log.txt`。
   - 預設會跳過**有未讀訊息**的聊天室（點開會變已讀）；要連它們一起跑就加 `--include-unread`。
   - 你正在用電腦時它會等你閒置才動，不會搶滑鼠鍵盤。
3. 想每天早上 6 點自動跑，在終端機貼上這行（路徑換成你放的位置）：
   ```
   schtasks /Create /TN line-daily-sweep /SC DAILY /ST 06:00 /TR "pythonw -I \"%USERPROFILE%\Documents\line-desktop-toolkit\line_sweep.py\" --once-per-day"
   ```
   不要了就：`schtasks /Delete /TN line-daily-sweep /F`

小提醒：

- 電腦版 LINE **不能縮到最小**（縮到最小就什麼都存不到），可以放在其他視窗後面。
- LINE 視窗**拉高一點或放到最大**：比較長的圖，如果比視窗還高就存不到。
- 存檔案時，檔案清單視窗會跳到最前面，所以要電腦閒置 10 分鐘以上才會做。

## 常見問題

| 畫面寫 | 怎麼辦 |
|---|---|
| 找不到電腦版 LINE 資料庫 | LINE 沒裝或沒登入過 |
| 打不開資料庫：passphrase_missing | 開著 LINE，再雙擊一次 `setup.cmd` |
| 找不到語音轉文字用的 Python | 照「需要什麼」裝轉文字套件，或加 `--no-asr` |
| 同名、分不出來 | 有兩個聊天室名字一樣，自動存會跳過，請手動下載 |
| 選單裡沒有「文件」（後面列出選單項目） | 你的 LINE 介面語言還沒支援，請開 issue 附上那段訊息 |

## 測試過的環境

- Windows 11、電腦版 LINE 26.7.0.4043。
- 介面語言：**簡體中文、繁體中文**。英文、日文等介面的「每天自動存」可能找不到按鈕（查對話、取圖片不受影響）；按鈕名稱集中在 `line_ui.ps1` 開頭的 `$MoreNames`、`$FileItemNames`，歡迎補上你的語言。

## 資料夾裡有什麼

| 檔案 | 做什麼 |
|---|---|
| `setup.cmd` | 找通行碼（只做一次） |
| `line_reader.py` | 查對話、取圖片／語音／影片 |
| `line_sweep.py` | 每天自動存 |
| `line_media.py`、`line_index.py` | 解圖片／語音快取、加速查詢 |
| `line_asr.py`、`asr_worker.py` | 語音轉文字 |
| `line_ui.ps1`、`LineBg.cs` | 在背景操作 LINE 畫面（自動存用） |
| `engine\` | 解開 LINE 資料庫的引擎（`crypto.py` 解密、`reader.py` 讀資料表、`watcher.py` 找通行碼） |

## 隱私

- 不連網（語音轉文字第一次會下載模型，那是 faster-whisper 自己做的）。
- 通行碼用 Windows DPAPI 加密存在本機。
- 程式碼裡的註解是作者自用時留下的開發紀錄（繁體中文），保留著方便理解每個設計的原因。

## 授權

[MIT](LICENSE)
