"""每天自動在背景替電腦版 LINE 的新圖、語音按「保存」，把原檔從下載資料夾搬進存放資料夾（12/15 晚改成全背景）；
還沒過期的檔案（PDF、Excel 等，LINE 只留 7 天）從聊天室「更多 → 文件」清單一個個另存下來（12/14 加）；
語音存成 .m4a 後在本機轉成繁中逐字稿（12/15 加）。

用法（一律加 -I）：
  python -I line_sweep.py --dry-run                 只列出要處理的聊天室、圖片、檔案、語音和耗時，不碰畫面、不存檔
  python -I line_sweep.py                           實際跑：背景按「保存」存原圖和語音、存檔案、存語音並轉文字
  python -I line_sweep.py --chat <聊天室代碼>         只跑這一個聊天室
選項：
  --hours 26            抓最近幾小時收到的圖（預設 26，每天跑一次會有 2 小時重疊）
  --voice-days 7        語音看最近幾天（預設 7）
  --out <資料夾>         存檔的位置（預設 我的文件/LINE存檔/auto/<今天日期>）
  --include-unread      連「有未讀訊息」的聊天室也點開（會變成已讀，預設跳過）
  --fg-idle 5           LINE 在最前面時，老闆要閒置幾分鐘以上才動圖片、語音（預設 5；LINE 不在最前面就不用等）
  --min-idle 10         檔案（清單視窗會跳到最前面）、轉文字、可能已過期的圖（沒有 OID、keyMaterial、FILE_SIZE，點了可能跳提示框），
                        電腦要閒置幾分鐘以上才做（預設 10；dry-run 不檢查）
  --save-dir <資料夾>    LINE「保存」會存去的資料夾（可給多個；預設是老闆的「下載」資料夾）
  --skip-files          不抓檔案，只抓圖（和語音）
  --max-file-mb 300     比這大的檔案不抓（預設 300 MB）
  --no-asr              語音只存 .m4a，不轉文字
  --once-per-day        排程用：當天畫面部分已做完（有 .done）就不碰畫面，只補存播放過的語音、補轉逐字稿

背景操作（12/15 晚起在老闆的電腦、真的 LINE 上實測；畫面端在 line_ui.ps1 的 msg 模式）：
  - 不動真滑鼠、真鍵盤，不叫 LINE 到最前面。開聊天室（12/16 起不碰搜尋框）：左邊聊天室清單用無障礙介面只讀找到那一項，
    PostMessage 滾輪捲到、SendMessage 點一下、看標題列確認、清單捲回原位；捲動用 PostMessage 滾輪，
    點擊用 SendMessage（先假裝 LINE 在作用中）；點圖片／語音底下的「保存」小字，LINE 直接把原檔存進下載資料夾。
  - 第一下點擊常常只會「選取」那則訊息，所以點一下 → 看有沒有新檔 → 沒有才點第二下（不盲點兩下，免得存兩份）。
  - 存完用資料庫確認哪個檔是哪一則（BG-SPEC-3，12/16 真機：存完 0.1 秒內資料庫就記下 downloadedPath）：
    點之前讀一次這個聊天室的圖片、語音各自的 downloadedPath，點之後重讀（只讀這個聊天室、從最舊目標往前 1 分鐘，
    最多等 DB_WAIT 秒）；downloadedPath 新出現或變了、指向「這次才新出現」的檔的那幾則，照各自的 rowid 存成 line_media 的命名
    （<時間>_<rowid>_原圖.<副檔名>／<時間>_<rowid>_語音.m4a）。同一組（一次傳多張）的其他張照樣存好；點到同聊天室另一則，
    從點之前到現在老闆都沒碰電腦才搬（12/16 第二輪審查：不然可能是他剛自己存、正要用的檔，留在「下載」，之後的排程複製一份）；都記成點過。
    所以沒有 FILE_SIZE 的圖（非端對端加密，最近 26 小時大多是這種）也排畫面工作，ExpectSize 給 0。
    資料庫確認不了（一直沒記下、讀不到）時：有 FILE_SIZE 的退回大小核對（大小＝FILE_SIZE 才搬，還沒看到就再等最多 LATE_WAIT 秒）；
    沒有的不猜，算沒存到（點之前就打不開資料庫的這次不點；老闆那段時間有在用電腦、下載又多了別的檔的不記成點過，下次再試；
    搬到 _待確認 的，LINE 之後記下存到哪，下一輪照 rowid 找回來）。下載資料夾裡原本就有的檔一律不碰。資料庫沒認領的新檔：大小＝這幾則的 FILE_SIZE（重複檔）、以及
    「副檔名像這種訊息、而且老闆那段時間沒碰電腦」的搬到 <out>/_待確認/；其他新檔（可能是老闆剛好用瀏覽器下載的）不動，
    只在 log 寫數量和副檔名。
  - 訊息列只有「時:分」沒有日期：用 Clock（12 小時制 H:MM）＋「從下面數第幾則」（Nth）認是哪一則，語音選到後再核對秒數。
    認不出是哪一則（找不到、秒數對不上…）沒點，今天不再試，不算聊天室失敗。
    12/16（BG-SPEC-4）另外傳本機日期（-Date）、24 小時制時間（-Time24）、同一天同一分鐘的第幾則（-NthExact，算不準 -1）和
    這個聊天室最新那則的日期（-NewestDate）：line_ui.ps1 用訊息區已載入的列＋日期分隔列一頁一頁往上找（訊息多的群組、
    幾小時前的圖也找得到），認不出日期才改走舊找法；sweep-log 最後一行寫「新找法找到 N、找不到 N、改走舊找法 N」。
    12/16 審查：新找法「這次時間不夠」、而且一開始光捲回最底就花了 10 秒以上（同聊天室上一則把畫面留在很上面）的，
    不記成點過、這一輪不寫 .done，下一輪再試一次（一則一天最多一次）。
  - 一次傳好幾張的圖（同一個 GID，12/16 真機）：畫面上整組只有一列，按那一列的「保存」整組每張都存進下載資料夾。
    所以算 Nth 時一組算一列；一組只排一個畫面工作，每個成員各看自己的 downloadedPath；資料庫確認不了的成員才照大小
    （各自的 FILE_SIZE）配。組員跨分鐘的組、組裡有 LINE 已存過的（那一列可能已變「打开文件夹」）不排（log 寫數量）。
  - LINE 會在 _contentInfo.downloadedPath 記下「保存」存到哪（12/16 真機）：檔案還在、大小對（FILE_SIZE，沒有就比
    downloadedFileSize）的圖片、語音、檔案直接複製（不是搬：可能是老闆自己存的）進聊天室資料夾，不碰畫面；
    有記錄但檔案不在的，畫面上已變「打开文件夹」，存不了，不排畫面工作（圖片、語音；檔案照舊走檔案清單），也不算失敗。

保護：
  - 圖片、語音：老闆在用別的程式時也可以跑；只有「LINE 在最前面、而且老闆閒置不到 --fg-idle 分鐘」才停。
    每處理一則前都再檢查一次，中途老闆切到 LINE 就停（不算失敗，下次再試）。
    點完 LINE 跑到前景、但那時老闆有碰電腦（jumped，分不出是誰弄的）：也當成老闆在用；一天 MAX_JUMPS 次就當成背景操作可能失效。
    LINE 有對話框開著、或 line_ui.ps1 點了第一下才發現老闆在用 LINE，也一樣整輪停下、不算失敗。
  - 處理完一則，LINE 跑到最前面或滑鼠游標動了（老闆那段時間沒碰電腦）、line_ui.ps1 回報點完 LINE 就跳到前景（unsafe）、
    點完多了看圖視窗、或連續 NOTHING_STREAK 則點兩下都沒存出任何檔＝背景操作可能失效：整輪停下、記成出錯。
    我們點出來的看圖視窗（老闆沒碰電腦、或 line_ui.ps1 說 LINE 是被我們叫到前景的）會關掉；老闆自己開的不碰。
  - 畫面操作最多做到程式開始後 SCREEN_BUDGET 秒（排程上限 1 小時），剩下的下次再做（不算出錯）；
    line_ui.ps1 超時被停掉時保守記成「點過」、再掃一次下載資料夾、重讀資料庫，並叫 blur 補送 WM_KILLFOCUS
    （12/16 第二輪審查：每輪結束不再叫 clear；整支 line_ui.ps1 不再用 UIA SetValue 碰搜尋框）。
  - 檔案：清單視窗開著時 LINE 會把它放到最前面（關掉就還原），所以照舊要閒置 --min-idle 分鐘才做；做的途中有人動滑鼠鍵盤就停。
    每個聊天室打開清單之前都再看一次閒置，line_ui.ps1 點「更多」「文件」之前也會再看（12/16 第二輪審查）。
    打開清單（「更多」「文件」12/16 起也是背景點擊）時 LINE 跳到前景（unsafe）＝整輪停下算出錯；老闆在用 LINE（busy）＝停下不算失敗。
    例外：選單一出現就自己變成前景時（LINE 剛好握有搶前景的權限），背景點擊點不到「文件」，line_ui.ps1 改用 UIA Invoke 觸發那一項。
  - LINE 自己的提示框（BG-SPEC-5，12/16 真機：對已過期的圖按「保存」會跳出「此内容已过期，无法加载。」，一出現就搶前景）：
    line_ui.ps1 一出現就關掉、回 expired；這裡把那一列的 rowid 記進 <out 的上一層>/.line-expired.json（跨天共用），
    之後計畫時清單裡的一律不排畫面工作（圖片、語音、檔案；一組多張的整組），記成點過、不算聊天室失敗。
    關掉後前景會落在 LINE 主視窗：點之前 LINE 不在前景的（jumped）照「跳前景」規則記次數，一天 2 次就當成背景操作失效。
    事前分不出會不會過期，所以「沒有 OID、沒有 keyMaterial、沒有 FILE_SIZE」的圖（會跳過期提示框的那種）只在電腦閒置
    --min-idle 分鐘以上才點（跟檔案清單同一個門檻；不夠就這次跳過、不記成點過、不寫 .done）：就算跳出提示框，老闆也不在電腦前。
  - 預設跳過有未讀訊息的聊天室，避免對方看到「已讀」。
  - 檔案：清單項目沒有文字，照「資料庫裡這個聊天室的檔案由新到舊」算第幾個；另存為的預設檔名對不上就取消，
    存完再比大小，不對就刪掉。已經存過的（auto 底下任何一天有 `_<rowid>_檔案_`）不重抓。
  - 語音轉文字排在所有畫面操作之後；電腦閒置不到 --min-idle 分鐘就延後到下一次執行（轉文字的程式用「低於標準」優先權）。
    轉文字最晚在程式開始後 50 分鐘收手（排程上限 1 小時）；同一個語音檔轉失敗，當天不再試、失敗滿 3 天就放棄。
  - .done 只在「這次沒有任何聊天室出錯、也沒被打斷（含檔案因為沒閒置而跳過）」才寫；不然留給排程下一次重試
    （當天已經點過的圖、語音不會再點）。同一個聊天室（圖片語音、檔案分開算）當天失敗 2 次就不再試、也不再擋 .done；
    找不到 LINE 主視窗（沒開或縮到系統匣）時整輪畫面操作跳過。
只讀 LINE 資料庫（存完確認也是只讀）；圖片、檔案、語音、逐字稿只存在本機。
"""
import argparse
import base64
import collections
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import line_reader as L  # noqa: E402
import line_index as X  # noqa: E402
import line_media as M  # noqa: E402
from reader import Database, PageError, Table  # noqa: E402

UI_SCRIPT = os.path.join(HERE, "line_ui.ps1")
IMAGE, VIDEO, VOICE, FILE = 1, 2, 3, 14
FILE_LOOKBACK_DAYS = 14          # 檔案只留 7 天（FILE_EXPIRE_TIMESTAMP＝傳送後 7 天）；多看一倍，先挑出可能還沒過期的聊天室
EXPIRE_MARGIN_MS = 10 * 60 * 1000
ASR_DAYS = 7                     # 只補最近幾天資料夾裡還沒轉的語音（轉壞的檔不會無限重試）
VOICE_DAYS = 7                   # 語音看最近幾天
MAX_CHAT_FAILURES = 2            # 同一個聊天室（圖片語音、檔案分開算）當天失敗幾次就不再試（不擋 .done，不會整個早上一直重開）
ASR_FAIL_DAYS = 3                # 同一個語音檔轉文字失敗幾天就放棄（一天最多試一次，不會每 30 分鐘重新載入模型）
ASR_BUDGET = 50 * 60             # 工作排程器的執行上限是 1 小時：轉文字要在程式開始後 50 分鐘內收手
ASR_MIN_SECONDS = 180            # 剩不到這麼多秒就不開始轉（光載入模型就要幾十秒）
FG_IDLE_MINUTES = 5              # --fg-idle 預設：LINE 在最前面時，老闆閒置幾分鐘以上才動圖片、語音
MIN_IDLE_MINUTES = 10            # --min-idle 預設：檔案、轉文字要電腦閒置幾分鐘以上
MSG_TIMEOUT = 180                # line_ui.ps1 msg 模式最多等幾秒：開聊天室、找那則（舊找法捲最多 40 次；新找法翻頁到剩 60 秒為止）、
                                 # 第一下等 8 秒、第二下等 20 秒，有新檔再等它寫完最多 10 秒；line_ui.ps1 自己在 -TimeLimitSec 內收手
UI_TIME_LIMIT = MSG_TIMEOUT - 30  # 傳給 line_ui.ps1 的 -TimeLimitSec：它自己在這之前收手，不會被強制停掉（finally 才做得到）
LATE_WAIT = 12                   # 資料庫確認不了、退回大小核對時，還沒看到大小對的檔：Python 再等幾秒（第一下存得慢、LINE 寫檔慢）
DB_WAIT = 15                     # 點完之後最多等幾秒，等資料庫記下 downloadedPath（12/16 真機：saved 之後 0.1 秒內就讀得到）
DB_POLL = 0.5                    # 等資料庫時每隔幾秒重讀一次（只讀一個聊天室、走索引，12/16 實測 7 天 539 則 0.07 秒）
DB_MARGIN_MS = 60 * 1000         # 重讀的時間窗：從這個聊天室最舊的目標再往前 1 分鐘（點錯多半點到旁邊那則）
ALBUM_SETTLE = 3                 # 一次傳多張的一組：新檔連續幾秒沒變才當成 LINE 寫完了（組員一個個寫，中間可能停一下）
NOTHING_STREAK = 3               # 同一輪連續幾則「點兩下都沒存出任何檔」就整輪停下（LINE 可能存去別的資料夾，或點擊失效）
SCREEN_BUDGET = 40 * 60          # 畫面操作最多做到程式開始後幾秒（排程上限 1 小時；一則最多 3 分鐘、一個檔案最多等 10 分鐘）
MOVE_TRIES = 6                   # 搬檔遇到檔案還被鎖住（LINE 還在寫）：最多試幾次，每次多等 1 秒
ATTEMPTED = ".attempted.json"    # 當天已經點過「保存」的圖、語音 rowid（重試時不再點）
FAILURES = ".failures.json"      # 當天各聊天室失敗幾次（{"圖:<代碼>": 次數, "檔:<代碼>": 次數}；「圖」含語音）
UNSAFE_KEY = "背景"               # .failures.json 裡「背景操作可能失效」的次數：有過一次，當天就不再碰畫面
JUMP_KEY = "跳前景"               # .failures.json 裡「點完 2 秒內 LINE 跑到前景、但那時老闆有碰電腦（分不出是誰弄的）」的次數
MAX_JUMPS = 2                    # 一天到這麼多次就當成背景操作可能失效（12/16 第二輪審查：不要每 30 分鐘又搶一次老闆的畫面）
ASR_FAILURES = ".asr-failures.json"  # auto/ 底下：轉文字失敗過的語音檔 → {"days": 失敗幾天, "last": 最後失敗日}
PENDING_DIR = "_待確認"           # <out>/_待確認/：點了「保存」後多出來、大小不對（或同一則存了兩份）的檔
NO_LINE = "找不到電腦版 LINE 主視窗"   # line_ui.ps1 的錯誤：LINE 沒開或縮到系統匣，整輪畫面操作跳過
MOVED_HINT = "那一項位置變了"         # line_ui.ps1 開聊天室時：點之前清單剛好重新排序（一時的），下一則再開一次就好
MISS_HINT = "找不到這則訊息"          # line_ui.ps1 msg 模式沒找到那則（舊找法、新找法都用這個開頭；新找法寫「找不到這則訊息（新找法：…」）
TIME_HINT = "這次時間不夠"            # line_ui.ps1 新找法時間用完（「找不到這則訊息（新找法：這次時間不夠；翻了 N 頁）」）
FAR_START_SEC = 10                  # 新找法一開始捲回最底花超過這麼多秒＝同聊天室上一則把畫面留在很上面（時間不夠時這則下一輪再試）
LATER_KEY = "晚點再試"               # .failures.json 裡「這則新找法起點太上面、下一輪再試過了」的 rowid（一則一天最多一次）
BUSY_HINTS = ("最前面", "對話框開著")   # line_ui.ps1 msg 模式「老闆可能在用 LINE，不動」的錯誤（也看它的 busy 欄位）
EXPIRED_FILE = ".line-expired.json"   # auto/ 底下（存檔資料夾的上一層，跨天共用）：LINE 說已過期的 {rowid: 記下的日期}（BG-SPEC-5）
POPUP_STUCK_HINT = "提示框關不掉"     # line_ui.ps1：LINE 的提示框關不掉（留在畫面上，滾輪都沒作用）→ 整輪畫面操作停下、下次再試
STRAY_HINT = "途中冒出 LINE 提示框"   # line_ui.ps1：開聊天室、檔案清單、找訊息途中冒出提示框（不是點「保存」造成的，已關掉）
VIEWER_STRAY_HINT = "打開檔案清單" + STRAY_HINT   # files 模式點了「更多」「文件」之後冒出提示框（skip，但選單、清單可能晚到：照樣叫 filesclose）
RISKY_HINT = "要閒置才點"             # line_ui.ps1 msg（-MinIdleSec）：可能已過期的圖，點之前看到老闆回來了，沒點（這則下一輪再試）
LINE_EXES = {"line.exe", "linemediaplayer.exe"}   # 最前面是這些程式＝老闆可能在用 LINE
KIND_EXTS = {"image": {"jpg", "jpeg", "png", "gif", "webp", "bmp", "heic", "heif"},   # 大小不對的新檔，只搬副檔名
             "voice": {"m4a", "aac", "amr", "mp3", "ogg", "wav", "3gp", "mp4"}}         # 跟這種訊息對得上的
PARTIAL_EXTS = {"tmp", "crdownload", "part", "partial"}                           # 瀏覽器下載到一半的檔
KIND_LABEL = {"image": M.ORIGINAL, "voice": M.VOICE_KIND}
VOICE_KEYS = ("voice_local", "voice_todo", "voice_tried", "voice_gone", "voice_saved", "voice_copy", "voice_lost",
              "voice_expired")   # load_plan 的語音分類（voice_expired：BG-SPEC-5 已過期清單裡的，不再點）
BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32")
kernel32.GetTickCount.restype = wintypes.DWORD
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.SetProcessDPIAware()


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def last_input_tick():
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return info.dwTime


def idle_seconds():
    """老闆多久沒動滑鼠鍵盤（秒）。PostMessage／SendMessage 送給 LINE 的動作不算輸入，不會把它歸零。
    兩個 tick 都是 32 位元、開機約 49.7 天會繞回 0，所以相減後取 32 位元。"""
    return ((kernel32.GetTickCount() - last_input_tick()) & 0xFFFFFFFF) / 1000


def foreground_exe():
    """最前面視窗所屬程式的檔名（小寫，例如 line.exe）；查不到回傳 ""。只讀，不改前景。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def line_in_front():
    return foreground_exe() in LINE_EXES


def line_busy(fg_idle_sec):
    """LINE（或它的看圖視窗）在最前面、而且老闆閒置不到 fg_idle_sec 秒＝老闆可能正在用 LINE，不動畫面。"""
    return line_in_front() and idle_seconds() < fg_idle_sec


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def downloads_dir():
    """老闆的「下載」資料夾（Windows 已知資料夾，可能被搬到別的磁碟）；查不到用 %USERPROFILE%\\Downloads。"""
    fallback = os.path.join(os.environ.get("USERPROFILE", ""), "Downloads")
    try:
        import uuid
        guid = GUID.from_buffer_copy(uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)  # FOLDERID_Downloads
        path = ctypes.c_wchar_p()
        if ctypes.WinDLL("shell32").SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) == 0:
            try:
                return path.value or fallback
            finally:
                ctypes.WinDLL("ole32").CoTaskMemFree(path)
    except Exception:
        pass
    return fallback


def close_windows(hwnds):
    for hwnd in hwnds:
        user32.PostMessageW(hwnd, 0x10, 0, 0)  # WM_CLOSE


def close_viewers():
    """關掉所有看圖視窗（手動清理用）。每天的流程不呼叫它：新流程不開看圖視窗，畫面上的多半是老闆自己開的；
    只關「這次點完才多出來、確定是我們點出來的」（save_message）。"""
    close_windows(viewer_windows())


def viewers_now():
    """現在的看圖視窗（查不到就當沒有，不讓整則失敗）。"""
    try:
        return set(viewer_windows())
    except Exception:
        return set()


def viewer_windows():
    """看圖視窗（LineMediaPlayer.exe 的大視窗）。tasklist 只叫一次，不是每個視窗叫一次。"""
    pids = media_pids()
    if not pids:
        return []
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                rect = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                if rect.right - rect.left > 300 and rect.bottom - rect.top > 300:
                    found.append(hwnd)
        return True

    user32.EnumWindows(proto(callback), 0)
    return found


def media_pids():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq LineMediaPlayer.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, timeout=10,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return {int(line.split(",")[1].strip('"')) for line in out.splitlines() if line.count(",") >= 2}


def b64(text):
    return base64.b64encode(text.encode("utf-8")).decode()


def msg_args(kind, action, clock, secs=(), nth=0, expect_size=0, save_dirs=(), fg_idle_sec=FG_IDLE_MINUTES * 60,
             time_limit=UI_TIME_LIMIT, date="", time24="", nth_exact=-1, newest_date=""):
    """line_ui.ps1 msg 模式的參數（秒數、資料夾是空的就不帶：Windows PowerShell 用 -File 時空字串參數會被吃掉）。
    BG-SPEC-4 新找法：有 date（本機日期 yyyy-MM-dd）、time24（HH:mm）才帶 -Date -Time24 -NthExact（-1＝算不準，line_ui.ps1 用舊找法）
    和 -NewestDate；沒有就跟以前一樣（line_ui.ps1 的 -NthExact 預設 -1＝舊找法）。-Clock、-Nth 照帶（舊找法的備援）。"""
    args = ["-Kind", kind, "-Action", action, "-Clock", clock, "-Nth", str(int(nth)),
            "-ExpectSize", str(int(expect_size)), "-ForegroundIdleSec", str(int(fg_idle_sec))]
    if secs:
        args += ["-Secs", ",".join(str(int(s)) for s in secs)]
    if save_dirs:
        args += ["-SaveDirsB64", b64("|".join(save_dirs))]
    args += ["-TimeLimitSec", str(int(time_limit))]
    if date and time24:
        args += ["-Date", date, "-Time24", time24, "-NthExact", str(int(nth_exact))]
        if newest_date:
            args += ["-NewestDate", newest_date]
    return args


def run_ui(mode, name="", index=None, expect="", path="", timeout=120, min_idle=None, popup_idle=None, **msg):
    """叫 line_ui.ps1 做一件事，回傳它印的最後一行 JSON。msg 模式的參數照 msg_args 給（kind、action、clock…）。
    min_idle（files 模式）：老闆要閒置幾秒以上 line_ui.ps1 才點「更多」「文件」（它每一步之前都再看一次）。
    popup_idle（msg、files、filedl；BG-SPEC-5）：動手前已經有 LINE 提示框開著時，老闆閒置幾秒以上 line_ui.ps1 才關掉它再做
    （不到就回 busy、什麼都不點）。"""
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", UI_SCRIPT, "-Mode", mode]
    if name:
        args += ["-NameB64", b64(name)]
    if index is not None:
        args += ["-Index", str(index), "-ExpectB64", b64(expect), "-PathB64", b64(path)]
    if min_idle is not None:
        args += ["-MinIdleSec", str(int(min_idle))]
    if popup_idle is not None:
        args += ["-PopupIdleSec", str(int(popup_idle))]
    if mode == "msg":
        args += msg_args(**msg)
        timeout = max(timeout, MSG_TIMEOUT)
    try:
        out = subprocess.run(args, capture_output=True, timeout=timeout,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # 排程用 pythonw 跑時不跳黑視窗
    except subprocess.TimeoutExpired:   # timeout 是這裡自己加的欄位（line_ui.ps1 不會寫）：可能已經點下去了
        return {"ok": False, "error": f"line_ui.ps1 超過 {timeout} 秒沒回應，已停掉", "timeout": True}
    text = out.stdout.decode("utf-8", "replace").strip().splitlines()
    try:
        result = json.loads(text[-1])
    except (ValueError, IndexError):
        result = None
    if not isinstance(result, dict):
        return {"ok": False, "error": "line_ui.ps1 沒有正常回應：" + out.stderr.decode("utf-8", "replace")[-300:]}
    return result


# ── 純函式（tests/test_sweep.py、tests/test_sweep_bg.py 有測）──────────────

def parsed(message):
    try:
        info = json.loads(message.get("_contentInfo") or "{}")
        meta = json.loads(message.get("_contentMetadata") or "{}")
    except (TypeError, ValueError):
        return {}, {}
    return (info if isinstance(info, dict) else {}), (meta if isinstance(meta, dict) else {})


def to_int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def is_time(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def safe_name(text, limit=60, keep="head"):
    """檔名／資料夾名不能有的字元換成 _；結尾的空白和句點 Windows 會吃掉，也去掉。"""
    text = BAD_CHARS.sub("_", str(text or ""))
    text = text[:limit] if keep == "head" else text[-limit:]
    return text.rstrip(" .")


def chat_folder(out, entry):
    return os.path.join(out, safe_name(entry["name"] or entry["chat"]) or safe_name(entry["chat"]))


def file_name_of(message):
    info, meta = parsed(message)
    return meta.get("FILE_NAME") or info.get("fileName") or ""


def file_target_name(rowid, message):
    """檔案另存的檔名：<傳送時間>_<rowid>_檔案_<原檔名>（原檔名太長留後 120 字，保住副檔名）。"""
    return f"{M.stamp(message)}_{rowid}_檔案_{safe_name(file_name_of(message), 120, 'tail') or '未命名'}"


def file_wanted(rowid, message, now_ms, saved, max_bytes):
    """這個檔案要不要抓：還沒過期（留 10 分鐘餘裕）、還沒存過、大小在上限內。"""
    meta = parsed(message)[1]
    size = to_int(meta.get("FILE_SIZE"))
    return to_int(meta.get("FILE_EXPIRE_TIMESTAMP")) > now_ms + EXPIRE_MARGIN_MS and rowid not in saved \
        and 0 < size <= max_bytes


def expect_size(message):
    """資料庫記的原檔大小（FILE_SIZE；12/15 實測「保存」存出來的圖片、語音都剛好這麼大）。
    非端對端加密的圖沒有（0）：12/16 起照樣排畫面工作，存完靠資料庫的 downloadedPath 確認是哪一則（BG-SPEC-3）。"""
    return to_int(parsed(message)[1].get("FILE_SIZE"))


def saved_size(message):
    """LINE 已存的檔應該多大：FILE_SIZE；沒有（非端對端加密的圖）就用 LINE 記下的 downloadedFileSize。都沒有回 0。"""
    return expect_size(message) or to_int(parsed(message)[0].get("downloadedFileSize"))


def server_gone(message):
    """伺服器上已經沒有（mediaStatus=404，多半過期）：按「保存」也拿不到。"""
    info, meta = parsed(message)
    return "404" in (str(info.get("mediaStatus")), str(meta.get("mediaStatus")))


LOCAL_PATH = re.compile(r"^[A-Za-z]:[\\/]")


def downloaded_file(message):
    """LINE 記下的「保存」位置（_contentInfo.downloadedPath；12/16 真機：按「保存」後圖片、語音、檔案都會記）。
    回傳 (狀態, 路徑)：
      ("ok", 路徑)：檔案還在、大小對（＝FILE_SIZE；沒有 FILE_SIZE 就比 LINE 記的 downloadedFileSize；兩個都沒有只要不是空檔）
                    → 直接複製，不碰畫面。
      ("gone", None)：LINE 存過，但檔案不在、大小不對（或不是本機磁碟的路徑）→ 畫面上那則已變「打开文件夹」，存不了。
      (None, None)：LINE 沒存過。
    12/16（BG-SPEC-3）：沒有 FILE_SIZE 的圖也會排畫面工作，所以這種也要先看 LINE 存過沒有（以前一律當成沒存過）。"""
    info = parsed(message)[0]
    path = info.get("downloadedPath")
    if not path:
        return None, None
    size = saved_size(message)
    if isinstance(path, str) and LOCAL_PATH.match(path) and os.path.isfile(path) and \
            (size_on_disk(path) == size if size > 0 else size_on_disk(path) > 0):
        return "ok", path
    return "gone", None


def image_target(rowid, message, attempted, has_original):
    """這張圖要不要在背景按「保存」：伺服器上還有、今天還沒點過、手上還沒有原圖。
    12/15 實測「保存」對沒有 keyMaterial（非端對端加密）的圖也有效，所以不要求有金鑰；
    12/16（BG-SPEC-3）起也不要求 FILE_SIZE：存完用資料庫的 downloadedPath 確認是哪一則，不靠大小。"""
    return rowid not in attempted and not server_gone(message) and not has_original(message)


def expiry_risk(message):
    """BG-SPEC-5：沒有 OID、沒有 keyMaterial、沒有 FILE_SIZE 的圖（12/16 真機跳「此内容已过期」提示框的 692149 就是這種）。
    事前分不出會不會過期（最近 10 天這種單張 1,000 張裡 9 張存得到），所以不是不排，而是只在老闆閒置 --min-idle 分鐘以上才排：
    就算跳出提示框（會搶前景、關掉後前景落在 LINE 主視窗），老闆也不在電腦前。OID、keyMaterial 兩個欄位都看（哪一欄有都算有）。"""
    info, meta = parsed(message)
    has = lambda key: bool(info.get(key) or meta.get(key))   # noqa: E731
    return not (has("OID") or has("keyMaterial") or to_int(meta.get("FILE_SIZE")) > 0)


def clock_of(ms, tz=None):
    """LINE 訊息列顯示的時間「H:MM」：本機時間、12 小時制、時不補零，0 點和 12 點都寫 12。
    line_ui.ps1 只比對「H:MM」不比上午／下午，所以相差 12 小時的訊息 Clock 一樣。tz 給測試用（None＝本機時區）。"""
    when = datetime.fromtimestamp(ms / 1000, tz)
    return f"{when.hour % 12 or 12}:{when.minute:02d}"


def minute_of(ms, tz=None):
    """訊息的本機日期和 24 小時制時間 ("yyyy-MM-dd", "HH:mm")：line_ui.ps1 新找法（BG-SPEC-4）的 -Date、-Time24，
    也是算 NthExact 的「同一天同一分鐘」。tz 給測試用（None＝本機時區）。"""
    when = datetime.fromtimestamp(ms / 1000, tz)
    return when.strftime("%Y-%m-%d"), when.strftime("%H:%M")


def duration_ms(message):
    meta = parsed(message)[1]
    return to_int(meta.get("DURATION") or meta.get("AUDLEN"))


def secs_of(message):
    """語音列顯示的秒數可能是 DURATION 的無條件捨去／四捨五入／無條件進位（LINE 怎麼取整沒查到），去重後由小到大。
    沒有長度回傳 []（line_ui.ps1 就不比秒數）。"""
    ms = duration_ms(message)
    if ms <= 0:
        return []
    return sorted({ms // 1000, (ms + 500) // 1000, -(-ms // 1000)})


def album_of(message):
    """一次傳好幾張的圖（_contentMetadata 有 GID，GTOTAL 不是 1）回傳 GID，單張回傳 None。
    12/16 真機：一組在畫面上只有一列（UIA 名稱的種類段一樣是「图片」、時間是那組的時間），按那一列的「保存」
    整組每張都存進下載資料夾，大小各自等於自己的 FILE_SIZE（3 張一組實測，修改時間差 1 秒內）。"""
    meta = parsed(message)[1]
    gid = meta.get("GID")
    if not gid or to_int(meta.get("GTOTAL")) == 1:
        return None
    return str(gid)


def row_key(rowid, message):
    """這張圖在畫面上屬於哪一列：單張 ("one", rowid)；一次傳多張的一組 ("album", GID)。"""
    gid = album_of(message)
    return ("album", gid) if gid else ("one", rowid)


def image_rows(images, tz=None):
    """畫面上的圖片列：單張一張一列，同一個 GID 的一組合成一列。回傳 {列代碼: 列}，
    列＝{"key": 列裡最新那張的 (時間, rowid)（排「誰比較新」用）, "clocks": 成員 Clock 的集合,
    "minutes": 成員「本機日期＋分鐘」的集合（新找法用）, "members": [(rowid, 訊息)]（新 → 舊）}。時間壞掉的訊息不算。"""
    rows = {}
    for rowid, message in images:
        created = message.get("_createdTime")
        if not is_time(created):
            continue
        row = rows.setdefault(row_key(rowid, message), {"key": (created, rowid), "clocks": set(), "minutes": set(),
                                                         "members": []})
        row["key"] = max(row["key"], (created, rowid))
        row["clocks"].add(clock_of(created, tz))
        row["minutes"].add(minute_of(created, tz))
        row["members"].append((rowid, message))
    for row in rows.values():
        row["members"].sort(key=lambda item: (item[1]["_createdTime"], item[0]), reverse=True)
    return rows


def row_nth(key, rows):
    """這一列在畫面上是「從最下面往上數，同 Clock 的第幾列」（0＝最下面）：比它新、Clock 一樣的列有幾列，一組只算一列。
    算不準回傳 None：這一列自己跨分鐘，或比它新的列裡有跨分鐘、又有成員是同一個 Clock 的組（畫面上那組顯示哪個時間不知道）。"""
    me = rows[key]
    if len(me["clocks"]) != 1:
        return None
    clock = next(iter(me["clocks"]))
    count = 0
    for other_key, other in rows.items():
        if other_key == key or other["key"] <= me["key"] or clock not in other["clocks"]:
            continue
        if len(other["clocks"]) > 1:
            return None
        count += 1
    return count


def row_nth_exact(key, rows):
    """新找法（BG-SPEC-4）的 NthExact：這一列是「同一天、同一分鐘的圖片列，從最下面往上數第幾列」（0＝最下面），一組只算一列。
    跟 row_nth 一樣，只是比的是本機日期＋分鐘（不是 12 小時制的 H:MM），所以相差 12 小時、24 小時的不會算進來。
    算不準回傳 -1（line_ui.ps1 改用舊找法）：這一列自己跨分鐘，或比它新的列裡有跨分鐘、又有成員是同一天同一分鐘的組。"""
    me = rows[key]
    if len(me["minutes"]) != 1:
        return -1
    minute = next(iter(me["minutes"]))
    count = 0
    for other_key, other in rows.items():
        if other_key == key or other["key"] <= me["key"] or minute not in other["minutes"]:
            continue
        if len(other["minutes"]) > 1:
            return -1
        count += 1
    return count


def newer_same_minute(rowid, message, same_kind, tz=None):
    """同一個聊天室、同種類、同一天同一分鐘、比目標新（時間一樣看 rowid）的訊息（語音的 NthExact 用；一則算一則）。"""
    minute = minute_of(message["_createdTime"], tz)
    key = (message["_createdTime"], rowid)
    for other_id, other in same_kind:
        created = other.get("_createdTime")
        if other_id == rowid or not is_time(created) or (created, other_id) <= key:
            continue
        if minute_of(created, tz) == minute:
            yield other_id, other


def newest_date(entry, tz=None):
    """這個聊天室最新那則訊息的本機日期 "yyyy-MM-dd"（新找法的 -NewestDate：line_ui.ps1 還沒看到日期列時，最底下那段當成這天）。
    取計畫裡（圖片影片、語音、檔案）和 load_plan 從索引查到的 newest_ms（任何種類，文字、貼圖也算）裡最新的；都沒有回傳 ""。"""
    times = [m["_createdTime"] for key in ("media", "voices", "files") for _, m in entry.get(key, ())
             if is_time(m.get("_createdTime"))]
    if is_time(entry.get("newest_ms")):
        times.append(entry["newest_ms"])
    return minute_of(max(times), tz)[0] if times else ""


def newer_same_clock(rowid, message, same_kind, tz=None):
    """同一個聊天室、同種類、同 Clock、比目標新（時間一樣看 rowid）的訊息（一則算一則；圖片要一組算一列，用 row_nth）。
    same_kind：計畫裡的 (rowid, message)（收回的不在裡面，畫面上也不是這種類）。比目標新的訊息一定在計畫的時間窗裡
    （時間窗一直到現在），所以不用另外查資料庫。"""
    clock = clock_of(message["_createdTime"], tz)
    key = (message["_createdTime"], rowid)
    for other_id, other in same_kind:
        created = other.get("_createdTime")
        if other_id == rowid or not is_time(created) or (created, other_id) <= key:
            continue
        if clock_of(created, tz) == clock:
            yield other_id, other


def nth_of(rowid, message, same_kind, tz=None):
    """這則在畫面上是「從最下面往上數，同 Clock 的第幾則」（0＝最下面那則）。
    圖片：一次傳多張的一組算一列（12/16 真機），算不準回傳 None（見 row_nth）。
    語音也不分秒數，同分鐘的全部都算（12/16 改：以前只算「秒數可能撞到」的，line_ui.ps1 卻是先用秒數篩，
    LINE 顯示秒數的取整法不管是哪一種都有對不上的組合）；line_ui.ps1 選到那則之後才核對秒數，對不上就不點。"""
    if message.get("_contentType") == IMAGE:
        same = list(same_kind)
        if all(other_id != rowid for other_id, _ in same):
            same.append((rowid, message))
        return row_nth(row_key(rowid, message), image_rows(same, tz))
    return sum(1 for _ in newer_same_clock(rowid, message, same_kind, tz))


SKIP_REASONS = {"album-clock": "組員跨分鐘", "album-saved": "組裡有 LINE 已存過的（那一列可能已變「打开文件夹」）",
                "nearby-cross": "比它新、同時間有跨分鐘的組，算不準第幾列",
                "expired": "LINE 說已過期（記在已過期清單）"}   # BG-SPEC-5：一組多張的，組裡任何一張在清單裡整組都不排


def msg_jobs(entry, attempted=(), tz=None, skipped=None):
    """這個聊天室要在背景按「保存」的工作（新 → 舊）：缺原圖的圖、待保存的語音；今天點過的不再點。
    每個工作的 want＝按一次「保存」要拿到的 [(rowid, 訊息, FILE_SIZE)]（新 → 舊；沒有 FILE_SIZE 是 0）；
    attempt＝點過之後記進 .attempted.json 的 rowid；since＝存完重讀資料庫的時間窗起點（這個聊天室最舊的目標往前 1 分鐘）。
    size（傳給 line_ui.ps1 的 ExpectSize）：有 FILE_SIZE 就給，沒有給 0（line_ui.ps1 改等新檔大小穩定，BG-SPEC-3）。
    一次傳多張的圖（同一個 GID）畫面上只有一列：一組只排一個工作，want 是組裡缺原圖、今天還沒點過的成員，
    size 用最新那個有 FILE_SIZE 的缺原圖成員的 FILE_SIZE（都沒有給 0），Nth 一組算一列，attempt 是整組。
    不排的（skipped 是清單的話放進去 (列代碼, 原因, 跳過幾張)，原因見 SKIP_REASONS）：
    組員跨分鐘的組、組裡有成員 LINE 已存過的組（各成員照「LINE 已存過」處理）、Nth 算不準的列。
    BG-SPEC-4（line_ui.ps1 新找法）另外給：date、time24＝目標的本機日期、24 小時制時間；nth_exact＝同種類、同一天同一分鐘、
    比目標新的有幾列（圖片一組算一列；算不準 -1，line_ui.ps1 改用舊找法）；newest_date＝這個聊天室最新那則的本機日期。
    原本的 clock、nth 照給（舊找法當備援）。
    BG-SPEC-5：entry["expired_ids"]（已過期清單裡、這個聊天室的 rowid；build_plan／load_plan 放的）：那一列不排（一組多張的，
    組裡任何一張在清單裡整組都不排，原因 "expired"；語音也不排）。risky＝那一列有「沒有 OID、keyMaterial、FILE_SIZE」的圖
    （expiry_risk；一組多張的任何一張符合就整組算），sweep_messages 只在老闆閒置 --min-idle 分鐘以上才點。"""
    rows = image_rows([(rowid, m) for rowid, m in entry["media"] if m["_contentType"] == IMAGE], tz)
    blocked = set(entry.get("expired_ids") or ())
    todo = [(rowid, m) for rowid, m in entry["targets"] if rowid not in attempted and is_time(m.get("_createdTime"))]
    newest = newest_date(entry, tz)
    jobs, seen = [], set()
    for rowid, message in todo:
        key = row_key(rowid, message)
        if key in seen or key not in rows:
            continue
        seen.add(key)
        row = rows[key]
        want = sorted(((r, m) for r, m in todo if row_key(r, m) == key),
                      key=lambda item: (item[1]["_createdTime"], item[0]), reverse=True)
        why = None
        if any(r in blocked for r, _ in row["members"]):
            why = "expired"
        elif key[0] == "album" and len(row["clocks"]) > 1:
            why = "album-clock"
        elif key[0] == "album" and any(parsed(m)[0].get("downloadedPath") for _, m in row["members"]):
            why = "album-saved"
        nth = None if why else row_nth(key, rows)
        if why is None and nth is None:
            why = "nearby-cross"
        if why:
            if skipped is not None:
                skipped.append((key, why, len(want)))
            continue
        first_id, first = want[0]
        date, time24 = minute_of(first["_createdTime"], tz)
        job = {"rowid": first_id, "message": first, "kind": "image", "clock": clock_of(first["_createdTime"], tz),
               "secs": [], "nth": nth, "size": next((expect_size(m) for _, m in want if expect_size(m) > 0), 0),
               "want": [(r, m, expect_size(m)) for r, m in want], "attempt": [r for r, _ in want],
               "date": date, "time24": time24, "nth_exact": row_nth_exact(key, rows), "newest_date": newest,
               "risky": any(expiry_risk(m) for _, m in row["members"])}
        if key[0] == "album":
            job["album"] = {"total": len(row["members"]),
                            "sizes": sorted({expect_size(m) for _, m in row["members"]} - {0})}
            job["attempt"] = sorted({r for r, _ in row["members"]} | set(job["attempt"]))
        jobs.append(job)
    for rowid, message in entry.get("voice_todo", ()):
        if rowid in attempted or rowid in blocked:
            continue
        date, time24 = minute_of(message["_createdTime"], tz)
        jobs.append({"rowid": rowid, "message": message, "kind": "voice",
                     "clock": clock_of(message["_createdTime"], tz), "secs": secs_of(message),
                     "nth": sum(1 for _ in newer_same_clock(rowid, message, entry["voices"], tz)),
                     "size": expect_size(message), "want": [(rowid, message, expect_size(message))],
                     "attempt": [rowid], "date": date, "time24": time24,
                     "nth_exact": sum(1 for _ in newer_same_minute(rowid, message, entry["voices"], tz)),
                     "newest_date": newest, "risky": False})
    jobs.sort(key=lambda job: (job["message"]["_createdTime"], job["rowid"]), reverse=True)
    if jobs:
        since = min(m["_createdTime"] for job in jobs for _, m, _ in job["want"]) - DB_MARGIN_MS
        for job in jobs:
            job["since"] = since
    return jobs


def job_wants(job):
    """這個工作按一次「保存」要拿到的 [(rowid, 訊息, FILE_SIZE)]（沒有 want 欄位的舊格式＝只有它自己）。"""
    return job.get("want") or [(job["rowid"], job["message"], job["size"])]


def album_summary(jobs, skipped):
    """一次傳多張的組：要存幾組、組內幾張；跳過幾組（原因）。只有數量（給 dry-run 和 sweep-log）。沒有就回傳 ""。"""
    parts = []
    albums = [job for job in jobs if job.get("album")]
    if albums:
        parts.append(f"一次傳多張的 {len(albums)} 組要存 {sum(len(job['want']) for job in albums)} 張"
                     f"（整組共 {sum(job['album']['total'] for job in albums)} 張，一組按一次「保存」）")
    groups = collections.Counter(why for (kind, _), why, _ in skipped if kind == "album")
    if groups:
        reasons = "、".join(f"{SKIP_REASONS[why]} {n} 組" for why, n in sorted(groups.items()))
        images = sum(count for (kind, _), _, count in skipped if kind == "album")
        parts.append(f"跳過一次傳多張的 {sum(groups.values())} 組、缺原圖 {images} 張（{reasons}）")
    lone = collections.Counter()
    for (kind, _), why, count in skipped:
        if kind == "one":
            lone[why] += count
    for why, count in sorted(lone.items()):
        parts.append(f"跳過單張 {count} 張（{SKIP_REASONS[why]}）")
    return "；".join(parts)


def name_key(name):
    # line_ui.ps1 比對聊天室清單、標題列的名稱時大小寫要一樣（12/16 第二輪審查改的）；這裡保守一點，
    # 只差大小寫也當成同名（不碰畫面）
    return name.casefold()


def mark_duplicate_names(plan, names):
    """兩個聊天室同名時，畫面上分不出是哪一個（12/14 發現有兩個只差大小寫的同名聯絡人；line_ui.ps1 的聊天室清單遇到同名也不點）：
    名稱清空＝不碰畫面。12/16 第二輪審查：聊天室清單的項目名稱是「名稱, 其他資訊」，所以「X」也會比對到群組「X, Y」的項目，
    標題「X, Y, 3人」以前也會被當成「X」：有別的聊天室名稱以「X, 」開頭的「X」也當成撞名（真資料 1,469 個裡有 9 個）。"""
    keys = {name_key(n) for n in names.values() if n}
    counts = collections.Counter(name_key(n) for n in names.values() if n)
    for entry in plan:
        if not entry["name"]:
            continue
        key = name_key(entry["name"])
        if counts.get(key, 0) > 1 or any(other != key and other.startswith(key + ",") for other in keys):
            entry["dup_name"], entry["name"] = entry["name"], ""


def should_mark_done(once_per_day, interrupted, failures):
    """.done 只在排程模式、沒被打斷、而且沒有任何聊天室因錯誤失敗時才寫。"""
    return bool(once_per_day) and not interrupted and not failures


def archived_paths(root, label):
    """auto 底下各天已經存過的檔：rowid → [路徑]（檔名 <時間>_<rowid>_<label>…，label＝檔案／語音／原圖／縮圖）。"""
    pattern = re.compile(rf"\d{{8}}-\d{{6}}_(\d+)_{re.escape(label)}[._]")
    found = collections.defaultdict(list)
    if root and os.path.isdir(root):
        for folder, _, names in os.walk(root):
            for name in names:
                hit = pattern.match(name)
                if hit:
                    found[int(hit.group(1))].append(os.path.join(folder, name))
    return found


def archived(root, label):
    """auto 底下各天已經存過的 rowid（檔名 <時間>_<rowid>_<label>…，label＝檔案／語音／原圖）。"""
    return set(archived_paths(root, label))


def archived_files(root):
    return archived(root, "檔案")


VOICE_FILE = re.compile(r"\d{8}-\d{6}_\d+_語音\.([A-Za-z0-9]+)$")


def pending_transcripts(root, today, days=ASR_DAYS, extra=()):
    """auto/<日期>/ 底下最近 days 天、有語音檔但旁邊還沒有 .txt 的（上次轉失敗或被延後）。
    extra：另外整個看的資料夾（--out 指到名稱不是日期的資料夾時，這次存的語音在那裡）；重複的只算一次。"""
    tops = []
    if root and os.path.isdir(root):
        for day in sorted(os.listdir(root)):
            try:
                age = (today - datetime.strptime(day, "%Y-%m-%d").date()).days
            except ValueError:
                continue
            if 0 <= age < days:
                tops.append(os.path.join(root, day))
    tops += [folder for folder in extra if folder and os.path.isdir(folder)]
    found, seen = [], set()
    for top in tops:
        for folder, _, names in os.walk(top):
            for name in sorted(names):
                hit = VOICE_FILE.match(name)
                if hit and hit.group(1).lower() not in ("txt", "json", "tmp"):
                    path = os.path.join(folder, name)
                    key = path_key(path)
                    if key not in seen and not os.path.exists(os.path.splitext(path)[0] + ".txt"):
                        seen.add(key)
                        found.append(path)
    return found


def path_key(path):
    return os.path.normcase(os.path.abspath(path))


def load_json(path, default):
    """讀小 JSON 紀錄檔；沒有或壞掉就回傳 default（型別不對也算壞掉）。"""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(tmp, path)


def asr_allowed(record, path, today):
    """這個語音檔現在可以轉嗎：今天還沒轉失敗過、累計失敗不到 ASR_FAIL_DAYS 天。"""
    entry = record.get(path_key(path))
    if not isinstance(entry, dict):
        return True
    return entry.get("last") != today.isoformat() and to_int(entry.get("days")) < ASR_FAIL_DAYS


def note_asr_results(record, results, today):
    """轉好的從失敗紀錄拿掉；失敗的記一筆（同一天只算一次）。超過時限被停掉的不算這個檔的錯，不記。"""
    for result in results:
        key = path_key(result["path"])
        error = str(result.get("error") or "")
        if not error:
            record.pop(key, None)
        elif not error.startswith("超過這次可用的時間"):
            entry = record.get(key) if isinstance(record.get(key), dict) else {}
            if entry.get("last") != today.isoformat():
                record[key] = {"days": to_int(entry.get("days")) + 1, "last": today.isoformat()}


def transcribable(archive, out, today):
    """現在該轉的語音（最近幾天的日期資料夾和這次 --out 裡還沒有 .txt 的，扣掉被失敗紀錄擋下的）→ (清單, 被擋幾則)。"""
    paths = pending_transcripts(archive, today, extra=(out,))
    record = load_json(os.path.join(archive, ASR_FAILURES), {}) if archive else {}
    allowed = [path for path in paths if asr_allowed(record, path, today)]
    return allowed, len(paths) - len(allowed)


def load_attempted(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return {int(r) for r in json.load(handle)}
    except (OSError, ValueError, TypeError):
        return set()


def save_attempted(path, rowids):
    """先寫暫存檔再換名（跟 save_json 一樣）：寫到一半被排程上限砍掉，也不會讓整份紀錄變空、當天點過的全部再點一次。"""
    save_json(path, sorted(rowids))


def expired_path(out):
    """長期的「LINE 說已過期」清單（BG-SPEC-5）：<存檔資料夾的上一層>/.line-expired.json。預設存檔資料夾是
    我的文件/LINE存檔/auto/<今天>，所以清單在 auto/ 底下、跨天共用（跟 .asr-failures.json 同一層）。要重來就刪掉這個檔。"""
    return os.path.join(os.path.dirname(os.path.abspath(out)), EXPIRED_FILE)


def load_expired(path):
    """讀已過期清單 → {rowid: 記下的日期}。沒有或壞掉回 {}（壞掉的那幾筆略過，不讓整輪失敗）。"""
    found = {}
    for key, day in load_json(path, {}).items():
        try:
            found[int(key)] = str(day)
        except (TypeError, ValueError):
            continue
    return found


def note_expired(path, rowids, today=None):
    """把 rowid 記進已過期清單（已經在的保留原本的日期）；重讀再寫（先寫暫存檔再換名），回傳整份清單。"""
    data = load_expired(path)
    day = (today or datetime.now().date()).isoformat()
    for rowid in rowids:
        data.setdefault(int(rowid), day)
    save_json(path, {str(rowid): data[rowid] for rowid in sorted(data)})
    return data


def voice_window_ms(hours, voice_days):
    """語音看多久以前（毫秒）：至少跟圖一樣 hours 小時，預設 voice_days 天。"""
    return max(hours * 3600 * 1000, voice_days * 86400 * 1000)


def build_plan(media_rows, file_rows, names, unread, *, since_ms, now_ms, saved=(), max_bytes=300 * 1024 * 1024,
               has_original=lambda message: False, attempted=(), voice_since_ms=None, archived_originals=(), expired=()):
    """把資料庫撈到的訊息整理成每個聊天室要做的事（不碰資料庫、不碰畫面；只看 downloadedPath 的檔在不在、多大）。

    media_rows：時間窗內的圖片／影片／語音 (rowid, message)；file_rows：檔案 (rowid, message)，
    同一個聊天室要給齊（用來算它在「文件」清單第幾個）。has_original(message)：手上已經有原圖。
    attempted：當天已經點過「保存」的 rowid（不再當畫面目標）；archived_originals：auto 底下已存過原圖的 rowid（什麼都不做）。
    since_ms：圖片／影片從這時間起算；voice_since_ms：語音從這時間起算（None＝同 since_ms）。
    media、voices 是時間窗內「全部」的圖片影片、語音（不只目標），算 Nth 要用。
    LINE 已存過（downloadedPath）的圖：檔案還在、大小對 → image_copy [(rowid, 訊息, 路徑)]（直接複製，今天點過的也是）；
    檔案已不在 → image_lost（不排畫面工作；手上已經有原圖的不算）。檔案也一樣：還沒過期、還沒存過、大小在上限內，
    LINE 已存過、檔案還在 → file_copy，不進 file_targets（不開檔案清單）；檔案不在的照舊走檔案清單。
    expired（BG-SPEC-5）：已過期清單裡的 rowid，一律不排畫面工作：本來會是畫面目標的圖 → image_expired、檔案 → file_expired；
    這個聊天室在清單裡的 rowid 放進 expired_ids（msg_jobs 靠它把一組多張的整組排除；語音由 load_plan 放進 voice_expired）。
    LINE 已存過、檔案還在的照樣複製（不碰畫面）。"""
    media, voices, files = {}, {}, {}
    expired = set(expired)
    voice_since_ms = since_ms if voice_since_ms is None else voice_since_ms
    for rowid, message in media_rows:
        created = message.get("_createdTime")
        floor = voice_since_ms if message["_contentType"] == VOICE else since_ms
        if not is_time(created) or created < floor or parsed(message)[1].get("UNSENT"):
            continue
        chat = message["_chatId"]
        if message["_contentType"] in (IMAGE, VIDEO):
            media.setdefault(chat, []).append((rowid, message))
        elif message["_contentType"] == VOICE:
            voices.setdefault(chat, []).append((rowid, message))
    for rowid, message in file_rows:
        if message["_contentType"] == FILE and is_time(message.get("_createdTime")) and not parsed(message)[1].get("UNSENT"):
            files.setdefault(message["_chatId"], []).append((rowid, message))

    plan = {}

    def entry(chat):
        return plan.setdefault(chat, {"chat": chat, "name": names.get(chat, ""), "unread": unread.get(chat, 0) or 0,
                                      "media": [], "targets": [], "files": [], "file_targets": [], "voices": [],
                                      "image_copy": [], "image_lost": [], "file_copy": [],
                                      "image_expired": [], "file_expired": [], "expired_ids": set()})

    archived_originals = set(archived_originals)
    for chat, items in media.items():
        if any(m["_contentType"] == IMAGE for _, m in items):
            items.sort(key=lambda item: (item[1]["_createdTime"], item[0]))
            e = entry(chat)
            e["media"] = items
            e["expired_ids"] |= {rowid for rowid, _ in items if rowid in expired}
            for rowid, m in items:
                if m["_contentType"] != IMAGE or rowid in archived_originals:
                    continue
                state, path = downloaded_file(m)
                if state == "ok":
                    e["image_copy"].append((rowid, m, path))
                elif state == "gone":
                    if not has_original(m):
                        e["image_lost"].append((rowid, m))
                elif rowid in expired:   # BG-SPEC-5：LINE 說已過期，不再點
                    if not has_original(m):
                        e["image_expired"].append((rowid, m))
                elif image_target(rowid, m, attempted, has_original):
                    e["targets"].append((rowid, m))
    for chat, items in voices.items():
        entry(chat)["voices"] = sorted(items, key=lambda item: (item[1]["_createdTime"], item[0]))
    for chat, items in files.items():
        items.sort(key=lambda item: (item[1]["_createdTime"], item[0]), reverse=True)  # 新 → 舊，跟「文件」清單同順序
        wanted, copies, gone = [], [], []
        for index, (rowid, m) in enumerate(items):
            if not file_wanted(rowid, m, now_ms, saved, max_bytes):
                continue
            state, path = downloaded_file(m)
            if state == "ok":
                copies.append((rowid, m, path))
            elif rowid in expired:   # BG-SPEC-5：點了之後 LINE 說已過期，不再點
                gone.append((rowid, m))
            else:
                wanted.append((index, rowid, m))
        if wanted or copies or gone:
            e = entry(chat)
            e["files"], e["file_targets"], e["file_copy"], e["file_expired"] = items, wanted, copies, gone
            e["expired_ids"] |= {rowid for rowid, _ in gone}
    plan = list(plan.values())
    mark_duplicate_names(plan, names)
    plan.sort(key=lambda p: max([m["_createdTime"] for _, m in p["media"] + p["voices"]] +
                                [m["_createdTime"] for _, m in p["files"][:1]]), reverse=True)
    return plan


# ── 讀資料庫：找要處理的圖、檔案、語音 ─────────────────────────────────

def chat_names(db):
    """聊天室代碼 → 電腦版顯示的名字。聯絡人照 line-watcher 的 contact_name：老闆取的暱稱（_friendDetail）優先。"""
    names = {}
    for c in L.watcher.named_rows(db, "_contact", ("_mid",)):
        name = L.watcher.contact_name(c) if hasattr(L.watcher, "contact_name") else None
        if not name:
            name = c.get("_displayNameOverridden") or c.get("_displayName") or ""
            try:
                name = name or json.loads(c.get("_targetProfileDetail") or "{}").get("profileName") or ""
            except (TypeError, ValueError, AttributeError):
                pass
        names[c["_mid"]] = name if isinstance(name, str) else ""
    for g in L.watcher.named_rows(db, "_groupChat", ("_chatMid", "_chatName")):
        names[g["_chatMid"]] = g.get("_chatName") or ""
    return names


def newest_times(source, rows):
    """有圖片、語音的聊天室，最新那則訊息（任何種類：文字、貼圖也算）的時間 {聊天室代碼: 毫秒}，給新找法的 -NewestDate（BG-SPEC-4）。
    為什麼不只用計畫裡的：計畫只有圖片影片、語音、檔案，之後一直只傳文字的話，計畫裡最新那則會比畫面最底下舊；line_ui.ps1 還沒
    看到日期列時把最底下那段當成那天，就會把今天的列當成昨天（例如目標是昨天的圖，會被說成「那天那分鐘的只有 0 則」）。
    只走索引、不讀訊息內容，而且只查計畫裡最新那則之後的（大多聊天室一筆都不用讀）。查不到（沒有索引、讀到寫一半的頁）回空的，
    就用計畫裡最新那則。"""
    newest = {}
    for _, message in rows:
        created = message.get("_createdTime")
        if message.get("_contentType") in (IMAGE, VOICE) and is_time(created):
            chat = message["_chatId"]
            newest[chat] = max(newest.get(chat, created), created)
    try:
        root = X.find_index_root(source)
        if root is None:
            return {}
        for chat, since in list(newest.items()):
            for _, created, _ in X.iter_chat_rowids(source, root, chat, since_ms=since + 1):
                if is_time(created) and created > newest[chat]:
                    newest[chat] = created
    except Exception:   # 只是讓日期更準的補充：讀不到就用計畫裡的，不影響這一輪
        return {}
    return newest


def read_rows(hours, only_chat, archive, max_file_mb, now_ms, *, voice_days=VOICE_DAYS, media=True, files=True):
    """一次開資料庫，走索引撈：最近 hours 小時的圖片／影片、最近 voice_days 天的語音、
    可能還沒過期的檔案（那些聊天室的全部檔案）、名稱、未讀數。media=False 不撈圖片影片；files=False 不撈檔案。"""
    columns = ["_contentInfo", "_contentMetadata"]
    chats = [only_chat] if only_chat else None
    info, routes, media_rows, file_rows = {}, [], [], []
    with L.open_db() as source:
        if media:
            found = X.messages(source, columns, chats=chats, since_ms=now_ms - hours * 3600 * 1000,
                               types=(IMAGE, VIDEO), attempts=1)
            routes.append("圖片影片 " + found.describe())
            media_rows += list(found)
        found = X.messages(source, columns, chats=chats, since_ms=now_ms - voice_window_ms(hours, voice_days),
                           types=(VOICE,), attempts=1)
        routes.append("語音 " + found.describe())
        media_rows += list(found)
        info["route"] = "；".join(routes)
        info["newest"] = newest_times(source, media_rows)
        if files and archive is not None:
            saved = archived_files(archive)
            recent = X.messages(source, columns, chats=chats, since_ms=now_ms - FILE_LOOKBACK_DAYS * 86400 * 1000,
                                types=(FILE,), attempts=1)
            wanted = sorted({m["_chatId"] for rowid, m in recent
                             if file_wanted(rowid, m, now_ms, saved, max_file_mb * 1024 * 1024)})
            if wanted:  # 只對有檔案要抓的聊天室撈它全部的檔案（算清單順序要全部）
                file_rows = list(X.messages(source, columns, chats=wanted, types=(FILE,), attempts=1))
        db = Database(source)
        for _, row in Table(source, 1).rows():  # reader 預設只載入 4 張表，自己補 _chat
            if row[0] == "table" and row[1] == "_chat":
                db.master["_chat"] = (row[3], row[4])
        names = chat_names(db)
        unread = {r["_id"]: r.get("_unreadCount") or 0 for r in L.watcher.named_rows(db, "_chat", ("_id", "_unreadCount"))}
    return media_rows, file_rows, names, unread, info


def load_plan(hours, only_chat=None, archive=None, max_file_mb=300, index=None, attempted=(), *,
              skip_files=False, voice_days=VOICE_DAYS, voices_only=False, expired=()):
    """回傳 (plan, info)。LINE 正在寫資料庫時偶爾讀到寫一半的頁（PageError），整個重讀，最多 4 次。
    archive：auto/ 資料夾（認「之前存過的」檔案、語音、原圖；--skip-files 時照樣要給，語音才不會重存）。
    attempted：當天已經點過「保存」的 rowid（圖不再當目標；語音放進 voice_tried，今天不再點）。
    skip_files：不撈檔案；voices_only：只撈語音（有 .done 之後的排程用，不碰畫面）。

    每個聊天室的語音分成：voice_local（快取裡已有）、voice_todo（要在背景按「保存」）、voice_tried（今天點過、
    還沒拿到，今天不再點）、voice_gone（收回、伺服器上已沒有、沒有大小核對不了）、voice_saved（auto 底下已存過）、
    voice_copy（LINE 已存過、檔案還在、大小對：[(rowid, 訊息, 路徑)]，直接複製）、voice_lost（LINE 存過但檔案已不在，
    畫面上已變「打开文件夹」存不了，不排畫面工作、不算失敗）、voice_expired（BG-SPEC-5：在已過期清單 expired 裡，不再點）。
    expired：已過期清單的 rowid（圖片、檔案見 build_plan）。"""
    index = index or M.CacheIndex()
    expired = set(expired)
    for attempt in range(4):
        try:
            started, now_ms = time.perf_counter(), time.time() * 1000
            media_rows, file_rows, names, unread, info = read_rows(
                hours, only_chat, archive, max_file_mb, now_ms, voice_days=voice_days,
                media=not voices_only, files=not (skip_files or voices_only))
            info["db_seconds"] = time.perf_counter() - started
            break
        except PageError:
            if attempt == 3:
                raise
            time.sleep(10)
    started = time.perf_counter()
    saved = archived_files(archive) if archive and file_rows else set()
    # 背景「保存」拿到的原圖不在快取裡：auto 底下任何一天存過 _<rowid>_原圖 的也不再當目標（也不再複製）
    plan = build_plan(media_rows, file_rows, names, unread, since_ms=now_ms - hours * 3600 * 1000, now_ms=now_ms,
                      saved=saved, max_bytes=max_file_mb * 1024 * 1024, attempted=set(attempted),
                      archived_originals=archived(archive, M.ORIGINAL) if archive and not voices_only else (),
                      has_original=lambda message: M.locate(message, index).kind == M.ORIGINAL,
                      voice_since_ms=now_ms - voice_window_ms(hours, voice_days), expired=expired)
    info["now_ms"] = now_ms
    voice_archive = archived(archive, M.VOICE_KIND) if archive else set()
    newest = info.get("newest") or {}
    for entry in plan:
        if is_time(newest.get(entry["chat"])):
            entry["newest_ms"] = newest[entry["chat"]]   # 這個聊天室最新那則（任何種類），給 msg_jobs 的 newest_date
        for key in VOICE_KEYS:
            entry[key] = []
        for rowid, message in entry["voices"]:
            if rowid in voice_archive:
                entry["voice_saved"].append((rowid, message))
                continue
            state, path = downloaded_file(message)
            if state == "ok":   # LINE 已存過、檔案還在：直接複製（不用找快取、不碰畫面）
                entry["voice_copy"].append((rowid, message, path))
                continue
            kind = M.locate(message, index).kind
            if kind == M.VOICE_KIND:
                entry["voice_local"].append((rowid, message))
            elif state == "gone":
                entry["voice_lost"].append((rowid, message))
            elif L.follow_up(message, kind) and expect_size(message) > 0:
                if rowid in expired:   # BG-SPEC-5：點了之後 LINE 說已過期，不再點
                    entry["voice_expired"].append((rowid, message))
                    entry.setdefault("expired_ids", set()).add(rowid)
                else:
                    entry["voice_tried" if rowid in attempted else "voice_todo"].append((rowid, message))
            else:
                entry["voice_gone"].append((rowid, message))
    info["cache_seconds"] = time.perf_counter() - started
    info["cache_files"] = index.file_count
    return plan, info


# ── 背景「保存」之後搬檔 ───────────────────────────────────────────────

def snapshot(dirs):
    """點「保存」之前這些資料夾第一層已經有的檔（跟 line_ui.ps1 找新檔的範圍一樣）。這些檔一律不碰。"""
    seen = set()
    for folder in dirs:
        try:
            with os.scandir(folder) as entries:
                for item in entries:
                    seen.add(path_key(item.path))
        except OSError:
            pass
    return seen


def decode_files(value):
    """line_ui.ps1 的 saved／newFiles（{pathB64,size} 或它的清單）→ [(路徑, 大小)]；格式不對的略過。"""
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    found = []
    for item in value:
        if not isinstance(item, dict):
            continue
        try:
            path = base64.b64decode(item.get("pathB64") or "").decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if path:
            found.append((path, to_int(item.get("size"))))
    return found


def size_on_disk(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def fresh(path, dirs, before):
    """line_ui.ps1 說是新出現的檔，這裡自己再核對：直接在存檔資料夾第一層、點之前不存在、現在是檔案、不是下載到一半的。"""
    key = path_key(path)
    if key in before or not os.path.isfile(path):
        return False
    if os.path.splitext(path)[1].lower().lstrip(".") in PARTIAL_EXTS:
        return False
    return any(path_key(os.path.dirname(key)) == path_key(folder) for folder in dirs)


def move_file(src, dst, tries=MOVE_TRIES, wait=1.0):
    """搬檔（可以跨磁碟：下載資料夾在 C:、存放資料夾在 H:）。檔案還被鎖住（LINE 還在寫）就等一下重試。成功回傳 True。
    跨磁碟時先複製成暫存名（不是 <時間>_<rowid>_… 的樣子，留下來也不會被當成存過），複製完才換名、刪掉來源。"""
    folder = os.path.dirname(dst)
    tmp = os.path.join(folder, f".moving-{os.getpid()}.tmp")
    for attempt in range(tries):
        try:
            os.makedirs(folder, exist_ok=True)
            try:
                os.replace(src, dst)
            except OSError as error:
                if getattr(error, "winerror", None) != 17 and error.errno != 18:   # 不同磁碟（ERROR_NOT_SAME_DEVICE／EXDEV）
                    raise
                shutil.copyfile(src, tmp)
                os.replace(tmp, dst)
                os.remove(src)
            return True
        except OSError:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            if attempt + 1 < tries:
                time.sleep(wait * (attempt + 1))
    return False


def copy_file(src, dst, size):
    """複製（不是搬：LINE 已存的檔可能是老闆自己存、自己在用的，原檔一律不動）。先複製成暫存名（不是 <時間>_<rowid>_… 的樣子），
    大小＝size 才換成正式檔名；不對就刪掉暫存檔。成功回傳 True。"""
    folder = os.path.dirname(dst)
    tmp = os.path.join(folder, f".copying-{os.getpid()}.tmp")
    try:
        os.makedirs(folder, exist_ok=True)
        shutil.copyfile(src, tmp)
        if size_on_disk(tmp) == size:
            os.replace(tmp, dst)
            return True
    except OSError:
        pass
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def copy_saved(plan, out, log, kinds=("image", "voice", "file")):
    """LINE 已存過、檔案還在、大小對的（build_plan／load_plan 的 image_copy、voice_copy、file_copy；大小見 downloaded_file）：
    複製進聊天室資料夾，檔名跟背景保存、檔案清單存的一樣（圖片拿到原圖就刪同 rowid 的縮圖；語音之後照常轉文字）。
    不碰畫面、不管有沒有未讀、同不同名。複製失敗（檔案剛好被搬走、被鎖住）只寫數量，下次再試，不算聊天室失敗。
    回傳 Counter（各種類複製了幾個）。"""
    done, failed = collections.Counter(), collections.Counter()
    for p in plan:
        folder = chat_folder(out, p)
        for kind in kinds:
            for rowid, message, path in p.get(f"{kind}_copy", ()):
                if kind == "file":
                    target = os.path.join(folder, file_target_name(rowid, message))
                else:
                    target = os.path.join(folder, f"{M.stamp(message)}_{rowid}_{KIND_LABEL[kind]}.{media_ext(path, kind)}")
                size = saved_size(message) or size_on_disk(path)
                if size > 0 and (size_on_disk(target) == size or copy_file(path, target, size)):
                    done[kind] += 1
                    if kind == "image":
                        drop_thumbs(folder, rowid)
                else:
                    failed[kind] += 1
    if done or failed:
        log(f"從 LINE 已存的檔複製 {sum(done.values())} 則（{kind_counts(done)}，不碰畫面）"
            + (f"；複製失敗 {sum(failed.values())} 則（{kind_counts(failed)}），下次再試" if failed else ""))
    return done


KIND_NAMES = {"image": "圖", "voice": "語音", "file": "檔案"}


def pending_folders(out, archive, today, days=ASR_DAYS):
    """可能放著 _待確認 的資料夾：這次 --out 底下的，和 auto/ 最近 days 天各日期資料夾底下的（重複的只算一次）。"""
    roots = [out]
    if archive and os.path.isdir(archive):
        for day in sorted(os.listdir(archive)):
            try:
                age = (today - datetime.strptime(day, "%Y-%m-%d").date()).days
            except ValueError:
                continue
            if 0 <= age < days:
                roots.append(os.path.join(archive, day))
    found, seen = [], set()
    for root in roots:
        folder = os.path.join(root, PENDING_DIR)
        if root and os.path.isdir(folder) and path_key(folder) not in seen:
            seen.add(path_key(folder))
            found.append(folder)
    return found


def recover_pending(plan, out, folders, log, dry_run=False):
    """12/16 第二輪審查：沒有 FILE_SIZE 的圖，存完資料庫超過 DB_WAIT 秒才記下（或那時讀不到資料庫），照規格「不猜」，
    新檔被搬到 _待確認/<rowid>_<原檔名>。可是 LINE 之後還是會記下 downloadedPath（指向下載資料夾裡、已經被搬走的檔），
    下一輪就被算成「LINE 存過但檔案已不在」，從此不會自動進聊天室資料夾。這裡把它找回來：
    image_lost／voice_lost 的每一則，到 folders（各個 _待確認 資料夾）找檔名是「<任一 rowid>_<downloadedPath 的檔名>」
    （同名時加上的「 (2)」也認）、大小＝LINE 記的 downloadedFileSize（沒記就用 FILE_SIZE）的檔：剛好一個才算（不猜），
    照這則的 rowid 命名搬進聊天室資料夾（_待確認 是我們自己的資料夾，所以用搬的；圖片刪縮圖、語音之後照常轉文字），
    並從 *_lost 拿掉。dry_run：只算數量、不搬。回傳 Counter（各種類找回幾則）。log 只寫數量。"""
    files = []
    for folder in folders:
        try:
            files += [(name, os.path.join(folder, name)) for name in os.listdir(folder)
                      if os.path.isfile(os.path.join(folder, name))]
        except OSError:
            pass
    found, used = collections.Counter(), set()
    if not files:
        return found
    for entry in plan:
        for kind in ("image", "voice"):
            keep = []
            for rowid, message in entry.get(f"{kind}_lost") or ():
                info = parsed(message)[0]
                path = info.get("downloadedPath")
                size = to_int(info.get("downloadedFileSize")) or expect_size(message)
                hits = []
                if isinstance(path, str) and size > 0:
                    base = safe_name(os.path.basename(path), 120, "tail")
                    stem, ext = os.path.splitext(base)
                    pattern = re.compile(r"\d+_" + re.escape(stem) + r"(?: \(\d+\))?" + re.escape(ext))
                    hits = [src for name, src in files
                            if pattern.fullmatch(name) and path_key(src) not in used and size_on_disk(src) == size]
                if len(hits) != 1:
                    keep.append((rowid, message))
                    continue
                src = hits[0]
                if not dry_run:
                    folder = chat_folder(out, entry)
                    target = os.path.join(folder, f"{M.stamp(message)}_{rowid}_{KIND_LABEL[kind]}.{media_ext(src, kind)}")
                    if not (move_file(src, target) and size_on_disk(target) == size):
                        keep.append((rowid, message))
                        continue
                    if kind == "image":
                        drop_thumbs(folder, rowid)
                used.add(path_key(src))
                found[kind] += 1
            if f"{kind}_lost" in entry:
                entry[f"{kind}_lost"] = keep
    if found:
        log(f"從 {PENDING_DIR}/ 找回 {sum(found.values())} 則（{kind_counts(found)}）：之前存完確認不了而搬過去、"
            f"後來 LINE 記下存到哪的檔" + ("（只列清單：實際跑時會照 rowid 搬回聊天室資料夾）" if dry_run else "，照 rowid 搬回聊天室資料夾"))
    return found




def kind_counts(counter):
    return "、".join(f"{KIND_NAMES[kind]} {counter[kind]}" for kind in KIND_NAMES if counter[kind])


def unique_path(path):
    stem, ext = os.path.splitext(path)
    count = 2
    while os.path.exists(path):
        path = f"{stem} ({count}){ext}"
        count += 1
    return path


def media_ext(path, kind):
    """搬進來的檔用什麼副檔名：照檔頭認（跟 line_media 存檔同規則），認不出來用原本的副檔名。"""
    try:
        with open(path, "rb") as handle:
            head = handle.read(16)
    except OSError:
        head = b""
    ext = M.sniff(head)
    if kind == "voice":
        return "m4a" if ext in ("m4a", "mp4", "bin") else ext
    if ext == "bin":
        ext = safe_name(os.path.splitext(path)[1].lstrip(".").lower(), 10) or "jpg"
    return ext


def drop_thumbs(folder, rowid):
    """拿到原圖後，把同資料夾裡同 rowid 的舊縮圖刪掉（前一次只存到縮圖的）。前幾天資料夾裡的由 save_images 一起刪。"""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name.endswith(f"_{rowid}_{M.THUMB}." + name.rsplit(".", 1)[-1]):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def appeared(dirs, before):
    """存檔資料夾第一層、點之前沒有的檔（跟 fresh 同規則），照路徑排序。"""
    found = []
    for folder in dirs:
        try:
            with os.scandir(folder) as entries:
                found += [item.path for item in entries if fresh(item.path, dirs, before)]
        except OSError:
            pass
    return sorted(found)


def covered(paths, sizes):
    """這些新檔的大小有沒有涵蓋 sizes 的每一個（同大小的要有那麼多個；一次傳多張的一組有兩張一樣大的）。"""
    have = collections.Counter(size_on_disk(path) for path in paths)
    return all(have[size] >= count for size, count in collections.Counter(sizes).items())


def wait_late(dirs, before, sizes, seconds=LATE_WAIT, settle=1, skip=()):
    """點過、但還沒看到大小對的檔：每秒再掃一次，最多 seconds 秒（第一下存得慢、LINE 寫檔超過 line_ui.ps1 的 10 秒收尾）。
    sizes：要等的大小（一個數字，或一次傳多張的一組裡每張缺原圖的 FILE_SIZE）。全部看到、或新檔連續 settle 秒都沒變
    （寫完了、就是缺或大小不對；一組的組員一個個寫，中間可能停一下，所以一組用 ALBUM_SETTLE）就提早結束。回傳新出現的檔。
    skip：資料庫已經認領的檔（path_key），不拿來算「大小都看到了沒」。"""
    sizes = [sizes] if isinstance(sizes, int) else list(sizes)
    last, same = None, 0
    for attempt in range(seconds + 1):
        found = appeared(dirs, before)
        now = {path: size_on_disk(path) for path in found}
        same = same + 1 if found and now == last else 0
        if covered([p for p in found if path_key(p) not in skip], sizes) or same >= settle or attempt == seconds:
            return found
        last = now
        time.sleep(1)
    return found


def ext_of(path):
    return os.path.splitext(path)[1].lower().lstrip(".")


def sort_out(job, found, reported, pending, before, save_dirs, boss_idle, log, head, wants=None, skip=(), same_as=()):
    """點完之後新出現的檔怎麼處理（資料庫已經認領的檔 skip 不在這裡處理）。found：Python 自己掃到的新檔；
    reported：line_ui.ps1 回報的（saved 在前）。wants：要照大小配的 [(rowid, 訊息, FILE_SIZE)]（預設 job_wants；
    12/16 起只放資料庫確認不了、又有 FILE_SIZE 的，BG-SPEC-3）。same_as：資料庫認領的檔的大小（同大小的新檔＝LINE 存的重複檔）。
    回傳 [(rowid, 訊息, FILE_SIZE, 路徑)]：配到的檔（大小＝那則的 FILE_SIZE，要搬進聊天室資料夾；沒有回 []）。
    照 wants 的順序（新 → 舊）配：每個檔只配一個、每則只配一個檔；一次傳多張的一組有兩張一樣大的，照新到舊依序配。其他的：
    - 大小也對的（＝這則或同組某張的 FILE_SIZE、或資料庫認領的檔的大小，但沒有可配的：第一下存得慢、第二下又存一份，
      或組裡已經有原圖的那張）：確定是 LINE 存的 → 搬到 _待確認。
    - 大小不對、副檔名跟這種訊息對得上、而且老闆從點之前到現在都沒碰電腦 → 多半是點錯則存出來的 → 搬到 _待確認。
    - 其他（副檔名不對、老闆那段時間有在用電腦：可能是他自己用瀏覽器下載的、點之前就在的）→ 不動，log 只寫數量和副檔名。"""
    keys, paths = set(skip), []
    for path in [p for p, _ in reported] + found:
        if path_key(path) not in keys:
            keys.add(path_key(path))
            paths.append(path)
    sizes = {p: size_on_disk(p) for p in paths if fresh(p, save_dirs, before)}   # 這次才新出現的檔 → 大小
    matches, used = [], set()
    for rowid, message, size in (job_wants(job) if wants is None else wants):
        for path in sizes:
            if size > 0 and path not in used and sizes[path] == size:
                used.add(path)
                matches.append((rowid, message, size, path))
                break
    exact = ({size for _, _, size in job_wants(job)} | set(job.get("album", {}).get("sizes", ())) | set(same_as)) - {0}
    moved, left = collections.Counter(), collections.Counter()
    for path in paths:
        if path in used:
            continue
        ext = ext_of(path) or "沒有副檔名"
        ours = path in sizes and (sizes[path] in exact or (boss_idle and ext in KIND_EXTS[job["kind"]]))
        if ours:
            target = unique_path(os.path.join(pending, f"{job['rowid']}_{safe_name(os.path.basename(path), 120, 'tail') or 'file'}"))
            if move_file(path, target):
                moved[ext] += 1
                continue
        left[ext] += 1
    if moved:
        kinds = "、".join(f"{ext} {count} 個" for ext, count in sorted(moved.items()))
        log(f"{head}：多存出 {sum(moved.values())} 個大小不對或重複的檔（{kinds}），搬到 {PENDING_DIR}/ 等確認")
    if left:
        kinds = "、".join(f"{ext} {count} 個" for ext, count in sorted(left.items()))
        log(f"{head}：下載資料夾另外多了 {sum(left.values())} 個檔（{kinds}），看起來不是這次存的"
            f"（或老闆那段時間有在用電腦、或搬不走），沒動")
    return matches


def side_effect(result, seconds):
    """line_ui.ps1 回報做完之後 LINE 跑到最前面、或滑鼠游標位置變了，而且這段時間老闆沒碰電腦（變的不是他弄的）
    → 回傳原因（背景操作可能失效，要停下來）；沒問題回傳 None。前景換成別的程式（通知之類）不算。
    老闆在用別的程式時 LINE 被叫到前面，由 line_ui.ps1 點完當下就檢查（unsafe）。
    BG-SPEC-5：這次 line_ui.ps1 關過 LINE 的提示框（popup_explains）：關掉後前景本來就會落在 LINE 主視窗（原因已知），
    前景變了不算；游標動了照算。"""
    fg_changed = result.get("foregroundUnchanged") is False and not popup_explains(result)
    if not fg_changed and result.get("cursorUnchanged") is not False:
        return None
    if idle_seconds() < seconds + 1:
        return None
    if fg_changed and line_in_front():
        return "處理完 LINE 跑到最前面（老闆那段時間沒碰電腦）"
    if result.get("cursorUnchanged") is False:
        return "處理完滑鼠游標位置變了（老闆那段時間沒碰電腦）"
    return None


def popup_explains(result):
    """BG-SPEC-5：這次 line_ui.ps1 關過 LINE 的提示框（點了「保存」之後的 expired、動手前的 popupClosed、途中冒出來的）：
    關掉後前景會落在 LINE 主視窗（12/16 真機），所以「處理完 LINE 跑到前景」是已知原因，不是背景操作失效。"""
    return bool(result.get("expired") or result.get("popupClosed") or STRAY_HINT in str(result.get("error") or ""))


def os_error_text(error):
    """例外說明（OSError 只寫種類和代碼：訊息裡會有檔名，檔名是私人資料，不進 log）。"""
    if isinstance(error, OSError):
        return f"{type(error).__name__}（{getattr(error, 'winerror', None) or error.errno}）"
    return f"{type(error).__name__}: {error}"[:200]


# ── 存完用資料庫確認是哪一則（BG-SPEC-3，12/16）────────────────────────────
# 12/16 真機：按「保存」後 LINE 馬上在那則訊息的 _contentInfo 記下 downloadedPath（存出的那個檔）、downloadedFileSize、
# downloadedFileModifiedTime；line_ui.ps1 回報 saved 之後 0.1 秒內就讀得到。所以點完重讀這個聊天室，
# 看哪幾則的 downloadedPath 是新出現或變了，就知道新檔是哪一則存的（不用 FILE_SIZE，點到別則也認得出來）。

class NoDatabase(Exception):
    """打不開 LINE 資料庫（找不到、沒有通行碼、沒有索引）：重試也沒用，直接當成「資料庫確認不了」。"""


def read_chat_state(chat, since_ms):
    """只讀一個聊天室 since_ms 之後的圖片、語音（走索引；不退回全表掃，那要 1～3 分鐘），回傳 {rowid: 訊息}。
    讀到 LINE 寫一半的頁（PageError）等錯誤照樣丟出（呼叫端重試）；打不開資料庫、沒有索引丟 NoDatabase。只讀。"""
    try:
        source = L.open_db()
    except SystemExit as error:   # line_reader.open_db 找不到資料庫、沒有通行碼時用 sys.exit
        raise NoDatabase(str(error)) from None
    with source:
        try:
            found = X.messages(source, ["_contentInfo", "_contentMetadata"], chats=[chat], since_ms=since_ms,
                               types=(IMAGE, VOICE), route="index", attempts=1)
        except LookupError as error:
            raise NoDatabase(str(error)) from None
    return {rowid: message for rowid, message in found}


CHAT_READER = read_chat_state   # save_message 讀資料庫用這個（測試換成假的資料庫，不讀真的 LINE）


def saved_mark(message):
    """這則的「保存」紀錄：(downloadedPath, downloadedFileModifiedTime)；沒存過是 (None, None)。"""
    info = parsed(message)[0]
    return info.get("downloadedPath") or None, info.get("downloadedFileModifiedTime")


def db_claims(rows, before, save_dirs, before_files, seen=None):
    """重讀到的訊息裡，哪幾則的「保存」是這次點出來的 → {rowid: (訊息, 路徑)}：
    downloadedPath 跟點之前（before：rowid → saved_mark）比是新出現或變了、是本機路徑、指向點之後才新出現在存檔資料夾的檔
    （before_files：點之前的檔案快照；點之前就在的檔一律不認），而且寫完了：大小＝downloadedFileSize（沒記大小的，
    要跟上一次讀到的一樣大、不是空檔；seen 記上一次的大小）。同一個檔只給一則。"""
    claims, used = {}, set()
    for rowid in sorted(rows):
        message = rows[rowid]
        info = parsed(message)[0]
        path = info.get("downloadedPath")
        if message.get("_contentType") not in (IMAGE, VOICE) or not isinstance(path, str) or not LOCAL_PATH.match(path):
            continue
        if before.get(rowid) == saved_mark(message):
            continue
        key = path_key(path)
        if key in used or not fresh(path, save_dirs, before_files):
            continue
        size, recorded = size_on_disk(path), to_int(info.get("downloadedFileSize"))
        done = size == recorded if recorded > 0 else size > 0 and seen is not None and seen.get(key) == size
        if seen is not None:
            seen[key] = size
        if done:
            used.add(key)
            claims[rowid] = (message, path)
    return claims


def confirm_saved(chat, since_ms, before, save_dirs, before_files, want_ids, also_ids=(), settle=ALBUM_SETTLE):
    """點完之後重讀資料庫（只讀這個聊天室、since_ms 之後），最多等 DB_WAIT 秒，每 DB_POLL 秒一次：
    want_ids（這次要拿的 rowid）全部認到就提早結束。讀失敗（LINE 正在寫、檔案被鎖）就下一次再讀；
    打不開資料庫（NoDatabase）不再試。回傳 (db_claims 的結果, 有沒有讀成功過)。
    also_ids：一次傳多張的那一列裡其他張（手上已經有原圖、不在 want_ids）：按一次「保存」整組都會存出來，這幾張可能晚一點才記下。
    12/16 第二輪審查：以前要拿的認到就停，晚半秒才記下的同組那張沒人認領（留在下載資料夾或進 _待確認）；
    現在要拿的認到之後，再等到 also_ids 也都認到、最多再等 settle 秒。"""
    claims, readable, seen, extra = {}, False, {}, None
    end = time.monotonic() + DB_WAIT
    for attempt in range(int(DB_WAIT / DB_POLL) + 1):
        if attempt:
            if time.monotonic() >= end:
                break
            time.sleep(DB_POLL)
        try:
            rows = CHAT_READER(chat, since_ms)
        except NoDatabase:
            break
        except Exception:   # 讀到寫一半的頁、被鎖：下一次再讀
            continue
        readable = True
        claims = db_claims(rows, before, save_dirs, before_files, seen)
        if set(want_ids) <= set(claims):
            if set(also_ids) <= set(claims):
                break
            extra = int(settle / DB_POLL) if extra is None else extra - 1
            if extra <= 0:
                break
    return claims, readable


def kind_of(message):
    return "voice" if message.get("_contentType") == VOICE else "image"


def search_outcome(result):
    """line_ui.ps1 這次找那則訊息的結果（BG-SPEC-4 統計用）：
    "found"＝新找法找到那一列（之後找不到「保存」、秒數對不上也算找到）、"miss"＝新找法找不到（錯誤以 MISS_HINT 開頭）、
    "fallback"＝新找法認不出日期、改走舊找法；沒用新找法、或還沒找完就停（老闆在用、出錯）回傳 None。"""
    if result.get("fallback"):
        return "fallback"
    if result.get("search") != "date" or result.get("busy"):
        return None
    if str(result.get("error") or "").startswith(MISS_HINT):
        return "miss"
    return "found" if result.get("at") or result.get("steps") or result.get("skip") or result.get("ok") else None


def search_note(result):
    """line_ui.ps1 這次用哪種找法、翻了幾頁（給 sweep-log；只有數字）。沒有回傳 ""。
    12/16 審查：新找法找不到時錯誤本身已經寫「新找法：…；翻了 N 頁」、改走舊找法時前一行已經寫原因，不再重複：
    前者回傳 ""、後者只寫「舊找法」。"""
    if result.get("search") == "date":
        if str(result.get("error") or "").startswith(MISS_HINT + "（新找法："):
            return ""
        pages = to_int(result.get("pages"))
        return f"新找法，翻了 {pages} 頁"
    if result.get("search") == "clock":
        return "舊找法"
    return ""


def far_start_timeout(result):
    """新找法「這次時間不夠」、而且一開始光捲回聊天室最底就花了 FAR_START_SEC 秒以上（同聊天室上一則把畫面留在很上面）：
    時間是被起點吃掉的，不是這則找不到：可以不記成點過、下一輪再試（line_ui.ps1 找不到時會用剩下的時間捲回最底，
    下一輪多半從最底開始）。一則一天最多再試一次（sweep_screen 的 retry_later 記），第二次就跟其他 skip 一樣今天不再試。"""
    return (result.get("search") == "date" and bool(result.get("skip"))
            and str(result.get("error") or "").startswith(MISS_HINT + "（新找法：" + TIME_HINT)
            and to_int(result.get("bottomSec")) >= FAR_START_SEC)


def save_message(entry, job, folder, pending, save_dirs, fg_idle_sec, log, tally=None, retry_later=None, popup_idle_sec=None,
                 min_idle_sec=None):
    """背景按一則圖片／語音底下的「保存」（line_ui.ps1 msg 模式），把存出來的原檔從下載資料夾搬進聊天室資料夾。
    回傳 (存好沒有, 有沒有點下去, 背景操作可能失效的原因或 None, 老闆可能在用 LINE 的原因或 None, 備註)。
    備註："skip"＝認不出是哪一則、沒點（今天不再試、不算失敗）；"nothing"＝點了兩下什麼檔都沒出現；
    "chat-skip"／"chat-fail"＝失敗在「開聊天室」那步（line_ui.ps1 的 stage＝open），這個聊天室其他則也不用再開一次
    （skip 的今天不再試、不算失敗；fail 算這個聊天室失敗一次）；"again"＝點之前聊天室清單剛好重新排序（一時的，沒點）：
    不記成點過，下一則照樣再開（這個聊天室算這次沒做完，下一輪再試）；"nodb"＝點之前就打不開資料庫、要拿的又都沒有 FILE_SIZE
    （存完一定確認不了），這次不點、不記成點過，下次再試；"retry"＝點了但確認不了、而且這段時間老闆有在用電腦、下載資料夾
    又多了沒人認領的檔（可能是他自己下載的檔讓 line_ui.ps1 以為有結果、沒點第二下）：確認不了的那幾則不記成點過，下次再試；
    其他 None。line_ui.ps1 可能點了第一下之後才發現老闆在用（就不點第二下）、或超時被停掉：這時照樣再掃一次下載資料夾、
    把晚到的檔搬好、記成點過，再由呼叫端停下。job["jumped"]：line_ui.ps1 說點完 LINE 跑到前景、但分不出是誰弄的（呼叫端記次數）。

    哪個檔是哪一則（12/16 BG-SPEC-3）：
    - 點之前讀一次這個聊天室（job["since"] 之後的圖片、語音）各則的 downloadedPath；讀不到（重試 2 次）就用計畫裡的訊息。
    - 點之後重讀（confirm_saved，最多 DB_WAIT 秒）：downloadedPath 新出現或變了、指向這次才新出現的檔的那幾則，
      照各自 rowid 的命名搬進聊天室資料夾（圖片「原圖」並刪縮圖、語音「語音」之後照常轉文字）。
    - 不是這次要拿的：同一列（一次傳多張的同一組）的其他張是我們按出來的，照樣存好（老闆正在用 LINE＝busy 時不動）；
      同聊天室的別則（點到別則）只有「從點之前到現在老闆都沒碰電腦」才搬（12/16 第二輪審查：老闆在用別的程式時，
      可能是他剛在 LINE 自己存、正要用的檔），不然留在下載資料夾、log 寫一句（LINE 已記下位置，之後的排程會複製一份，
      複製不是搬）。兩種都記成點過（job["also"]：畫面上已變「打开文件夹」）。
    - 資料庫確認不了的（一直沒出現、讀不到）：有 FILE_SIZE 的退回大小核對（sort_out）；沒有的不猜，算沒存到。
    - 一次傳多張的一組（job 有 album）：每個成員各看自己的 downloadedPath，要拿的都認到之後再等同組其他張最多 ALBUM_SETTLE 秒；
      大小配對只對資料庫確認不了、有 FILE_SIZE 的成員。
    - 資料庫沒認領、也沒配到的新檔照 _待確認 規則（sort_out）。
    tally（Counter）：db＝靠資料庫認到、size＝退回大小核對、other＝點到別則照樣存好、mate＝同一組其他張照樣存好、
    unconfirmed＝確認不了又沒有 FILE_SIZE。
    retry_later(rowid)：新找法「這次時間不夠」、而且是起點太上面（far_start_timeout）時問它這則可不可以下一輪再試
    （回 True＝不記成點過，備註 "later"；一則一天最多一次，由呼叫端記）。
    BG-SPEC-5（LINE 的提示框）：popup_idle_sec 傳給 line_ui.ps1（-PopupIdleSec：動手前已經有提示框開著時，老闆閒置這麼久才關掉它）。
    line_ui.ps1 回 expired（點了「保存」之後 LINE 說已過期、提示框已關掉）：備註 "expired"（呼叫端記進已過期清單、記成點過、
    不算聊天室失敗；jumped 照規則記次數），不等資料庫（沒有新檔時），也不因為前景落在 LINE 主視窗就判成背景操作失效。
    回 popupClosed（動手前先關掉了一個留在畫面上的提示框）：log 寫一行。提示框關不掉（POPUP_STUCK_HINT）：當成老闆在用，
    整輪停下（不算失敗，下次再試）。
    BG-SPEC-5 審查後：job["risky"]（沒有 OID、keyMaterial、FILE_SIZE 的圖）另把 min_idle_sec 傳給 line_ui.ps1（-MinIdleSec）：
    它在開始時、第一下、第二下之前都再看一次老闆閒置夠不夠久（以前只有呼叫之前看一次，開聊天室、找訊息那幾十秒裡老闆回來了照樣點）。
    回 RISKY_HINT（不夠，沒點）：備註 "wait"（沒點過的不記成點過，下一輪再試；點過第一下的照樣記成點過）。"""
    rowid, message, kind = job["rowid"], job["message"], job["kind"]
    wants, album = job_wants(job), job.get("album")
    tally = collections.Counter() if tally is None else tally
    head = f"  {L.when(message['_createdTime'])} {rowid} {'圖' if kind == 'image' else '語音'}"
    if album:
        head += f"（一次傳 {album['total']} 張的一組，缺原圖 {len(wants)} 張）"
    want_ids = [r for r, _, _ in wants]
    row_ids = set(job.get("attempt") or want_ids) | set(want_ids)   # 畫面上這一列（一次傳多張的一組＝整組）
    chat = entry.get("chat")
    since = job.get("since") or min(m["_createdTime"] for _, m, _ in wants) - DB_MARGIN_MS
    db_alive, before_rows = bool(chat), None
    for attempt in range(3 if db_alive else 0):
        try:
            before_rows = CHAT_READER(chat, since)
            break
        except NoDatabase:
            db_alive = False
            break
        except Exception:   # 讀不到（LINE 正在寫）：再試；還是不行就用計畫裡的訊息當「點之前」（新檔還要是點之後才出現的，不會認錯）
            if attempt < 2:
                time.sleep(DB_POLL)
    if not db_alive and chat and all(size <= 0 for _, _, size in wants):
        # 12/16 第二輪審查：打不開資料庫、要拿的又都沒有 FILE_SIZE＝存完一定確認不了（存出來的檔只會進 _待確認、之後還會被當成
        # 「LINE 存過但檔案已不在」）：這次不點、不記成點過，下次再試
        tally["nodb"] += 1   # 不逐則寫 log（資料庫一直打不開時每 30 分鐘會有上百則）：最後 db_summary 寫一行數量
        return False, False, None, None, "nodb"
    if before_rows is None:
        before_rows = dict(list(entry.get("media", ())) + list(entry.get("voices", ())) + [(r, m) for r, m, _ in wants])
    marks = {r: saved_mark(m) for r, m in before_rows.items()}
    before = snapshot(save_dirs)
    viewers = viewers_now()
    started = time.monotonic()
    result = run_ui("msg", entry["name"], popup_idle=popup_idle_sec, min_idle=min_idle_sec if job.get("risky") else None,
                    kind=kind, action="save", clock=job["clock"],
                    secs=job["secs"], nth=job["nth"], expect_size=job["size"], save_dirs=list(save_dirs),
                    fg_idle_sec=fg_idle_sec, date=job.get("date", ""), time24=job.get("time24", ""),
                    nth_exact=job.get("nth_exact", -1), newest_date=job.get("newest_date", ""))
    seconds = time.monotonic() - started
    check_line(result)
    if result.get("popupClosed"):   # BG-SPEC-5：動手前有提示框開著、老闆閒置夠久，line_ui.ps1 先關掉了
        log(f"{head}：先關掉了一個留在畫面上的 LINE 提示框")
    outcome = search_outcome(result)
    if outcome:
        tally[f"search_{outcome}"] += 1   # 最後一行統計：新找法找到／找不到／改走舊找法（BG-SPEC-4 D3）
    if result.get("fallback"):
        log(f"{head}：新找法認不出日期（{result['fallback']}），改走舊找法")
    error = str(result.get("error") or "")
    timed_out = bool(result.get("timeout"))
    expired = bool(result.get("expired"))   # BG-SPEC-5：點了「保存」之後 LINE 說已過期（提示框已關掉）
    job["jumped"] = bool(result.get("jumped"))
    unsafe = (error or "點了之後 LINE 跳到前景") if result.get("unsafe") else None
    busy = error or "LINE 在最前面、老闆最近有在用" if not result.get("ok") and not unsafe and (
        result.get("busy") or any(hint in error for hint in BUSY_HINTS)) else None
    if not busy and not unsafe and POPUP_STUCK_HINT in error:
        busy = error   # 提示框關不掉（留在畫面上、滾輪都沒作用）：整輪停下，下次再試（不算失敗）
    reported = decode_files(result.get("saved")) + decode_files(result.get("newFiles"))
    steps = [str(step) for step in result.get("steps") or []]
    clicked = bool(steps or result.get("at") or reported or timed_out)   # 超時：不知道點了沒，保守當成點過
    job["clicked"] = clicked   # 後面搬檔時出例外，呼叫端照樣知道點過了（今天不再點，免得存兩份）
    if not clicked:
        # 12/16 第二輪審查：開聊天室那步就回 unsafe（點聊天室清單之後 LINE 跳到前景；這時還沒點任何訊息、沒有 at）
        # 也要整輪停下；處理完 LINE 跑到前景、游標動了（老闆那段時間沒碰電腦）也一樣
        if not unsafe and not busy:
            unsafe = side_effect(result, seconds)
        if unsafe:
            return False, False, unsafe, None, None
        if RISKY_HINT in error:   # 可能已過期的圖：line_ui.ps1 點之前看到老闆回來了（沒點）：不記成點過，下一輪再試
            return False, False, None, None, "wait"
        opening = result.get("stage") == "open"
        if result.get("skip") and opening and MOVED_HINT in error:
            log(f"{head}：{error}（一時的，這則下次再試）")
            return False, False, None, None, "again"
        if not opening and far_start_timeout(result) and retry_later and retry_later(rowid):
            # 12/16 審查：同聊天室上一則把畫面留在很上面，這則光捲回最底就用掉大半時間：不算這則找不到，下一輪再試一次
            log(f"{head}：{error}（一開始捲回最底就花了 {to_int(result.get('bottomSec'))} 秒，這則下一輪再試一次）")
            return False, False, None, None, "later"
        if result.get("skip"):
            how = search_note(result) if not opening else ""   # BG-SPEC-4 D3：找不到時寫用哪種找法、翻了幾頁
            log(f"{head}：{error}（{how + '；' if how else ''}今天不再試）")
            return False, False, None, None, "chat-skip" if opening else "skip"
        if not busy:
            log(f"{head}：{error or '沒存到'}")
        return False, False, None, busy, "chat-fail" if opening and not busy else None
    found = appeared(save_dirs, before)
    nothing = "click2=none" in steps and not found and not reported
    dialog = any("dialog" in step for step in steps)
    mates_wanted = sorted(row_ids - set(want_ids))   # 同一組裡不在 want 的（手上已經有原圖）：也會存出來，晚一點才記下
    claims, readable, waited = {}, False, 0.0
    if db_alive and (found or reported or not (nothing or dialog or expired)):   # 過期（沒有新檔）：不用等資料庫
        waited = time.monotonic()
        claims, readable = confirm_saved(chat, since, marks, save_dirs, before, want_ids, also_ids=mates_wanted)
        waited = time.monotonic() - waited
    others = {r: claim for r, claim in claims.items() if r not in want_ids}
    job["also"] = sorted(others)   # 點到同聊天室別則、同一組其他張：那幾則也記成點過（今天不再點，畫面上已變「打开文件夹」）
    claimed = {path_key(path) for _, path in claims.values()}
    fallback = [(r, m, size) for r, m, size in wants if r not in claims and size > 0]   # 資料庫確認不了、有 FILE_SIZE
    found = appeared(save_dirs, before)
    if fallback and not nothing and not dialog and not expired and waited < LATE_WAIT and \
            not covered([p for p in found if path_key(p) not in claimed], [size for _, _, size in fallback]):
        # 一組的組員一個個寫：line_ui.ps1 看到 ExpectSize 那張就回報了，其他張可能還在寫 → 等到全部大小都出現
        found = wait_late(save_dirs, before, [size for _, _, size in fallback],
                          settle=ALBUM_SETTLE if album else 1, skip=claimed)
    boss_idle = idle_seconds() >= time.monotonic() - started + 1    # 從點之前到現在老闆都沒碰電腦
    matches = sort_out(job, found, reported, pending, before, save_dirs, boss_idle, log, head, wants=fallback,
                       skip=claimed, same_as={size_on_disk(path) for _, path in claims.values()})
    expected = "組裡缺原圖那幾張的大小" if album else f"{job['size']:,}"
    picks = [(r, claims[r][0], claims[r][1], "db") for r in want_ids if r in claims]
    picks += [(r, m, path, "size") for r, m, _, path in matches]
    mates = {r: claim for r, claim in others.items() if r in row_ids}
    strangers = {r: claim for r, claim in others.items() if r not in row_ids}
    if not busy:
        picks += [(r, claim[0], claim[1], "mate") for r, claim in sorted(mates.items())]
    if strangers and not busy and boss_idle:
        picks += [(r, claim[0], claim[1], "other") for r, claim in sorted(strangers.items())]
    elif strangers:
        why = "老闆正在用 LINE" if busy else "這段時間老闆有在用電腦"
        log(f"{head}：資料庫說同聊天室另 {len(strangers)} 則（{'、'.join(str(r) for r in sorted(strangers))}）也存出來了，"
            f"但{why}（可能是他自己存的），沒動；之後的排程會從 LINE 已存的檔複製一份")
    if mates and busy:
        log(f"{head}：同一組另 {len(mates)} 張也存出來了，但老闆正在用 LINE，沒動；之後的排程會從 LINE 已存的檔複製一份")
    new_viewers = viewers_now() - viewers
    if new_viewers:   # 點完多了看圖視窗（點到圖片本身）：確定是我們點出來的才關，老闆自己開的不碰
        if boss_idle or unsafe:
            close_windows(new_viewers)
            unsafe = unsafe or "點了之後開了看圖視窗（可能點到圖片本身），已關掉"
        else:
            log(f"{head}：處理時多了 {len(new_viewers)} 個看圖視窗（老闆那段時間有在用電腦，可能是他開的），沒關")
    if timed_out and not line_busy(fg_idle_sec):
        run_ui("blur")   # 被停掉的那次 finally 沒跑：補送 WM_KILLFOCUS（LINE 不是前景才送）
    stored, stuck, unmoved, got = collections.Counter(), 0, 0, {}
    for member_id, member, path, how in picks:
        member_kind = kind_of(member)
        size = size_on_disk(path)
        target = os.path.join(folder, f"{M.stamp(member)}_{member_id}_{KIND_LABEL[member_kind]}.{media_ext(path, member_kind)}")
        moved = move_file(path, target)
        if size > 0 and size_on_disk(target) == size:
            stored[how] += 1
            got[member_id] = size
            stuck += not moved
            if member_kind == "image":
                drop_thumbs(folder, member_id)
            if how == "other":
                log(f"{head}：點到的是同聊天室另一則（{member_id}），照樣存好")
            elif how == "mate":
                log(f"{head}：同一組的另一張（{member_id}）也存出來了，照樣存好")
        else:
            unmoved += 1
    job["got"] = sorted(got)
    missing = [(r, size) for r, _, size in wants if r not in got]
    guessless = sum(1 for _, size in missing if size <= 0)   # 確認不了又沒有 FILE_SIZE：不猜
    tally.update(stored)
    if not expired:   # BG-SPEC-5 審查後：LINE 說已過期的另外算（「這一輪 LINE 說已過期 N 則」），不是「確認不了」
        tally["unconfirmed"] += guessless
    mine = stored["db"] + stored["size"]
    unclaimed = [p for p in set(found) | {p for p, _ in reported} if fresh(p, save_dirs, before)
                 and path_key(p) not in claimed and os.path.exists(p)]
    retry = bool(missing and not boss_idle and not busy and not unsafe and not dialog and not expired and unclaimed)
    if mine and not result.get("ok"):
        log(f"{head}：line_ui.ps1 回報「{error or '沒存到'}」，但之後下載資料夾出現這則的檔（晚到）")
    if not album and rowid in got:
        how = "資料庫確認" if stored["db"] else "資料庫確認不了，照 FILE_SIZE 核對" if db_alive else ""
        log(f"{head}：已存（{got[rowid]:,} bytes，同時間的第 {job['nth'] + 1} 則" + (f"；{how}" if how else "") + "）"
            + ("；下載資料夾那份刪不掉（還被鎖住），留在原處" if stuck else ""))
    elif album and mine:
        log(f"{head}：已存 {mine} 張（同時間的第 {job['nth'] + 1} 列）"
            + ((f"；資料庫確認 {stored['db']} 張" + (f"、照 FILE_SIZE 配 {stored['size']} 張" if stored["size"] else ""))
               if stored["db"] else "")
            + ((f"；{len(missing)} 張沒配到大小對的檔" if not readable else
                f"；{len(missing)} 張資料庫沒記下存到哪（有 FILE_SIZE 的也沒配到大小對的檔）") if missing else "")
            + (f"；{unmoved} 張存到下載資料夾了但搬不走（可能還被鎖住），先留在原處" if unmoved else "")
            + (f"；{stuck} 張下載資料夾那份刪不掉（還被鎖住），留在原處" if stuck else ""))
    elif unmoved and any(how not in ("other", "mate") for *_, how in picks):
        log(f"{head}：存到下載資料夾了，但搬不走（可能還被鎖住），先留在原處")
    elif expired:   # BG-SPEC-5：呼叫端記進已過期清單
        log(f"{head}：{error or 'LINE 說這則已過期'}（記進已過期清單 {EXPIRED_FILE}，以後不再點；不算失敗）")
    elif busy:
        pass   # 呼叫端寫「老闆在用 LINE，停下」
    elif guessless and (claims or found or reported):
        why = "讀不到資料庫" if not readable else f"等了 {DB_WAIT} 秒資料庫都沒記下這則存到哪"
        log(f"{head}：沒有 FILE_SIZE、{why}：不猜，算沒存到（新出現的檔照 {PENDING_DIR} 規則處理）")
    elif result.get("ok"):
        log(f"{head}：line_ui.ps1 說存好了，但核對不過（資料庫沒記下這則存到這次新出現的檔，大小也不是 {expected}），沒搬")
    else:
        log(f"{head}：{error or '沒存到'}")
    if retry:
        log(f"{head}：這段時間老闆有在用電腦、下載資料夾另外多了檔（可能是他的，讓 line_ui.ps1 沒點第二下）："
            f"沒確認到的 {len(missing)} 則今天不記成點過，下次再試")
    if not unsafe and not busy:
        unsafe = side_effect(result, seconds)
    note = "expired" if expired and not got else "nothing" if nothing and not got else "retry" if retry else \
        "wait" if RISKY_HINT in error and not got else None   # 第一下之後老闆回來、沒點第二下（點過了：照樣記成點過）
    return not missing, clicked, unsafe, None if unsafe else busy, note


# ── 畫面操作 ──────────────────────────────────────────────────────────

class UserActive(Exception):
    """抓檔案途中有人動滑鼠鍵盤：整輪停下（檔案清單視窗會跳到最前面，不跟老闆搶）。"""


class LineMissing(Exception):
    """找不到 LINE 主視窗（沒開或縮到系統匣）：這輪畫面操作跳過、下次再試，不算哪個聊天室失敗。"""


class LineBusy(Exception):
    """LINE 在最前面、老闆最近有在用（或 LINE 有對話框開著）：畫面操作停下（不算失敗，下次再試）。
    jumped：line_ui.ps1 說點完 LINE 跑到前景、但那時老闆有碰電腦，分不出是誰弄的（sweep_screen 記次數，MAX_JUMPS 次就停）。"""

    def __init__(self, *args, jumped=False):
        super().__init__(*args)
        self.jumped = jumped


class ScreenUnsafe(Exception):
    """背景操作可能失效（LINE 被我們叫到前景、游標動了、點出看圖視窗、連續好幾則點兩下都沒存出檔）：整輪停下、算出錯。"""


class OutOfTime(Exception):
    """畫面操作的時間用完（SCREEN_BUDGET，排程上限 1 小時）：停下，不算出錯，剩下的下次再做。"""


def check_line(result):
    if not result.get("ok") and NO_LINE in str(result.get("error")):
        raise LineMissing(str(result.get("error")))


def wait_or_abort(seconds, our_tick, until=None):
    """等 seconds 秒；期間有人動滑鼠鍵盤就丟 UserActive；until() 成立就提早結束。"""
    end = time.time() + seconds
    while time.time() < end:
        if last_input_tick() != our_tick:
            raise UserActive()
        if until and until():
            return True
        time.sleep(0.5)
    return False


def sweep_messages(entry, jobs, out, attempted, attempted_path, save_dirs, fg_idle_sec, log, streak=None, deadline=None,
                   tally=None, retry_later=None, min_idle_sec=MIN_IDLE_MINUTES * 60, on_expired=None, on_jump=None):
    """一個聊天室：照順序（新 → 舊）在背景按「保存」。每則之前都確認老闆不是正在用 LINE、時間還夠。
    點下去過的 rowid 記進 attempted（.attempted.json），今天不再點（過期的不會每 30 分鐘被點一次、不會存兩份；
    一次傳多張的一組整組都記；點到同聊天室別則、資料庫說那則也存出來的，那則也記）；認不出是哪一則（skip，沒點）的也記進去，
    今天不再捲一遍找（不算這個聊天室失敗）。前面點別則時已經存到的工作（要拿的都已記進 attempted）不再點。
    12/16 第二輪審查：失敗在「開聊天室」那步（chat-skip／chat-fail）＝這個聊天室其他則一樣開不了：不再每則重點一次清單，
    skip 的整個聊天室今天不再試（不算失敗），fail 的這次停下、算失敗；"nodb"（打不開資料庫、沒有 FILE_SIZE）不點也不記；
    "retry"（老闆在用電腦、確認不了）只記確認到的，其他下次再試；"later"（新找法起點太上面、時間不夠，retry_later 同意）
    不記成點過、不算聊天室失敗，下一輪再試。
    BG-SPEC-5：
    - risky 的工作（沒有 OID、keyMaterial、FILE_SIZE 的圖，可能已過期、會跳提示框）：每則之前看老闆閒置了 min_idle_sec 秒以上
      才點；不夠就這次跳過（不記成點過），數量記進 tally["risky_wait"]、log 寫一行（呼叫端這一輪不寫 .done）。
      min_idle_sec 也當成 line_ui.ps1 的 -PopupIdleSec（動手前已經有提示框開著時，老闆閒置這麼久才關掉它）。
    - "expired"（點了「保存」之後 LINE 說已過期、提示框已關掉）：那一列（一次傳多張的整組 attempt）交給 on_expired(rowids)
      記進已過期清單，記成點過、不算聊天室失敗；jumped（點之前 LINE 不在前景、關掉後在）時呼叫 on_jump()，
      回 True（一天到 MAX_JUMPS 次）就當成背景操作可能失效（ScreenUnsafe）。
      BG-SPEC-5 審查後：老闆從點之前 min_idle_sec 秒到現在都沒碰電腦（不在電腦前，前景落在 LINE 主視窗也不會打錯字）的 jumped
      不算次數、只寫 log（README、規格 E4「只會在老闆閒置時發生，或一天最多 2 次」）；以前閒置時點的那種圖每天第二段閒置就讓
      整天的畫面操作停下。老闆這段時間碰過電腦的照舊記次數。
    - risky 的工作另把 min_idle_sec 傳給 save_message（line_ui.ps1 -MinIdleSec，每一下點之前再看）；回 "wait"（老闆回來了、沒點）
      跟上面一樣這次跳過、不記成點過、算進數量；已經點過第一下的照樣記成點過、不算聊天室失敗。
    streak：[連續幾則點兩下都沒存出任何檔]（整輪共用），到 NOTHING_STREAK 就整輪停下。tally：見 save_message。
    全部存好（或跳過）回傳 True。"""
    folder, pending = chat_folder(out, entry), os.path.join(out, PENDING_DIR)
    streak = [0] if streak is None else streak
    ok, waiting = True, 0
    try:
        for position, job in enumerate(jobs):
            wanted = [r for r, _, _ in job_wants(job)]
            if wanted and all(r in attempted for r in wanted):
                log(f"  {job['rowid']}：前面點別則時已經存到（資料庫確認），不再點")
                continue
            if deadline is not None and time.monotonic() > deadline:
                raise OutOfTime()
            if line_busy(fg_idle_sec):
                raise LineBusy()
            if job.get("risky") and idle_seconds() < min_idle_sec:
                waiting += len(wanted) or 1   # 可能已過期、會跳提示框：老闆不在電腦前才點（這次跳過、不記成點過）
                continue
            done, clicked, unsafe, busy, note = False, False, None, None, None
            started = time.monotonic()
            try:
                done, clicked, unsafe, busy, note = save_message(entry, job, folder, pending, save_dirs, fg_idle_sec, log,
                                                                 tally=tally, retry_later=retry_later,
                                                                 popup_idle_sec=min_idle_sec, min_idle_sec=min_idle_sec)
            except LineMissing:
                raise
            except Exception as error:   # 一則出錯不影響同聊天室的其他則，但這個聊天室這次不算完成
                log(f"  {job['rowid']} 出錯：{os_error_text(error)}")
            finally:
                if note == "retry":
                    attempted.update(job.get("got") or ())                   # 確認到的才記；其他下次再試
                    attempted.update(job.get("also") or ())
                    save_attempted(attempted_path, attempted)
                elif note == "chat-skip":
                    for rest in jobs[position:]:                             # 這個聊天室開不了（找不到、同名…）：今天整個不再試
                        attempted.update(rest.get("attempt") or [rest["rowid"]])
                    save_attempted(attempted_path, attempted)
                elif clicked or job.get("clicked") or note == "skip":
                    attempted.update(job.get("attempt") or [job["rowid"]])   # 一次傳多張的一組：整組都記，今天不再點這組
                    attempted.update(job.get("also") or ())                  # 點到同聊天室別則：那幾則也記
                    save_attempted(attempted_path, attempted)
                if note == "expired" and on_expired:
                    on_expired(job.get("attempt") or [job["rowid"]])         # BG-SPEC-5：以後不再點（一組多張的整組）
            if busy:
                raise LineBusy(busy, jumped=bool(job.get("jumped")))
            if unsafe:
                raise ScreenUnsafe(unsafe)
            if note == "expired":
                streak[0] = 0   # LINE 有反應（跳出過期提示框）：點擊是有效的；不算聊天室失敗
                if job.get("jumped"):
                    if idle_seconds() >= time.monotonic() - started + min_idle_sec:
                        # 老闆從點之前 min_idle_sec 秒到現在都沒碰電腦：不在電腦前，不算「跳前景」次數（BG-SPEC-5 審查後）
                        log(f"  {job['rowid']}：關掉過期的提示框後前景落在 LINE 主視窗（老闆 {min_idle_sec / 60:g} 分鐘以上沒碰電腦，"
                            f"不算「跳前景」次數）")
                    elif on_jump and on_jump("點了「保存」之後 LINE 跳出已過期的提示框，關掉後前景落在 LINE 主視窗"):
                        raise ScreenUnsafe(f"今天已經 {MAX_JUMPS} 次點完 LINE 就跑到前景（這次是關掉過期的提示框之後）")
                continue
            if note == "wait":   # 可能已過期的圖：line_ui.ps1 點之前看到老闆回來了
                if not clicked:
                    waiting += len(wanted) or 1   # 沒點：不記成點過、下一輪再試（數量跟上面「要等閒置」的一起寫）
                continue
            if note == "chat-skip":
                if position + 1 < len(jobs):
                    log(f"  這個聊天室開不了（{len(jobs) - position - 1} 則沒試），今天不再試")
                return ok
            if note == "chat-fail":
                if position + 1 < len(jobs):
                    log(f"  這個聊天室開不了，剩下 {len(jobs) - position - 1} 則這次先停（不再每則重開一次）")
                return False
            if note == "again":   # 這則這次沒做到（不記成點過）：聊天室算沒做完，下一輪再試
                ok = False
                continue
            if note in ("skip", "nodb", "later"):
                continue
            streak[0] = streak[0] + 1 if note == "nothing" else 0
            if streak[0] >= NOTHING_STREAK:
                raise ScreenUnsafe(f"連續 {streak[0]} 則點兩下都沒存出任何檔（LINE 可能存到別的資料夾，或點擊沒作用）")
            ok = ok and done
        return ok
    finally:
        if waiting:
            if tally is not None:
                tally["risky_wait"] += waiting
            log(f"  沒有 OID、keyMaterial、FILE_SIZE 的圖 {waiting} 張（可能已過期、點了會跳提示框）要電腦閒置 "
                f"{min_idle_sec / 60:g} 分鐘以上才點：這次跳過，下次再試")


def sweep_files(entry, folder, log, min_idle_sec=MIN_IDLE_MINUTES * 60, on_expired=None):
    """打開「更多 → 文件」清單，照順序點還沒過期、還沒存過的檔案，另存到 folder。
    回傳 (存成功幾個, 這個聊天室有沒有整個做完)；清單打不開、順序對不上算沒做完。
    最後都叫 filesclose（打開清單失敗時，清單或「更多」選單可能已經開著、或晚一點才出現）；
    只有 busy（老闆在用，什麼都沒點、或 line_ui.ps1 已經把自己打開的選單關了）、skip（沒點）不叫：開著的清單、選單是老闆自己的。
    line_ui.ps1 回 unsafe（12/16 起 files 模式也改背景點擊；點完 LINE 跳到前景）→ ScreenUnsafe，整輪停下、算出錯；
    回 busy → LineBusy，停下、不算失敗（BG-SPEC-3 D4）。
    12/16 第二輪審查：
    - min_idle_sec 傳給 line_ui.ps1（-MinIdleSec）：開聊天室、點「更多」「文件」之前它都再看一次老闆閒置夠不夠久。
    - 「最後一次輸入時間」在叫 files 之前就記（以前在清單打開之後才記，等於把老闆打開清單那段時間的操作當成沒發生）：
      清單打開的途中有人動滑鼠鍵盤 → UserActive，整輪停下、關清單。
    - 回 skip（聊天室清單裡找不到、同名、捲不到：沒點）→ 這次跳過、不算失敗（跟圖片語音一樣）。
    - line_ui.ps1 超時被停掉（finally 沒跑）：關清單之後補送 WM_KILLFOCUS（blur）。
    BG-SPEC-5（LINE 的提示框）：min_idle_sec 也當成 -PopupIdleSec 傳給 files、filedl（動手前已經有提示框開著時，老闆閒置這麼久
    才關掉它；不到回 busy）。popupClosed＝先關掉了一個留在畫面上的提示框（log 寫一行）；開聊天室、檔案清單途中冒出提示框＝skip；
    提示框關不掉＝當成老闆在用，整輪停下（不算失敗）。filedl 回 expired（點了檔案之後 LINE 說已過期）：交給 on_expired(rowids)
    記進已過期清單，跳過這個檔、繼續下一個（download_files）。
    BG-SPEC-5 審查後：skip 裡「打開檔案清單途中冒出 LINE 提示框」（VIEWER_STRAY_HINT）那種已經點過「更多」：選單、清單可能晚到，
    照樣叫 filesclose（它會等一下再關一次），不留在畫面上；log 不寫「沒點」。"""
    close, result = True, {}
    try:
        our_tick = last_input_tick()
        result = run_ui("files", entry["name"], min_idle=min_idle_sec, popup_idle=min_idle_sec)
        check_line(result)
        if result.get("popupClosed"):
            log("  先關掉了一個留在畫面上的 LINE 提示框")
        if not result.get("ok"):
            error = str(result.get("error") or "")
            if result.get("unsafe"):
                raise ScreenUnsafe(error or "打開檔案清單時 LINE 跳到前景（背景點擊可能失效）")
            if result.get("busy"):
                close = False
                raise LineBusy(error or "LINE 在最前面、老闆最近有在用", jumped=bool(result.get("jumped")))
            if POPUP_STUCK_HINT in error:
                raise LineBusy(error)   # 提示框關不掉（留在畫面上）：整輪停下、下次再試（清單、選單照樣叫 filesclose 關）
            if result.get("skip") and VIEWER_STRAY_HINT in error:
                # BG-SPEC-5 審查後：點了「更多」（或「文件」）之後冒出提示框：已經點過，選單、清單可能晚一點才出現 → 照樣叫 filesclose
                log(f"  {error}：這次跳過（點過「更多」，選單、清單照樣關；不算失敗）")
                return 0, True
            if result.get("skip"):
                close = False
                log(f"  {error}：這次跳過（沒點，不算失敗）")
                return 0, True
            log(f"  打不開檔案清單：{error}")
            return 0, False
        if last_input_tick() != our_tick:
            raise UserActive()
        if result.get("via") == "invoke":   # 12/16：選單自己變成前景時背景點擊點不到「文件」，line_ui.ps1 改用 UIA Invoke
            log("  （「更多」選單一出現就跑到最前面，這次用 UIA Invoke 打開「文件」）")
        return download_files(entry, folder, log, result, our_tick, popup_idle=min_idle_sec, on_expired=on_expired)
    finally:
        if close:
            run_ui("filesclose")
            if result.get("timeout"):
                run_ui("blur")


def download_files(entry, folder, log, result, our_tick=None, popup_idle=None, on_expired=None):
    """sweep_files 的後半：清單已經打開，照順序另存。our_tick：叫 files 之前記的最後一次輸入時間（變了＝有人在用電腦）。
    BG-SPEC-5：filedl 回 expired（點了檔案之後 LINE 跳出「已過期」提示框，已關掉）→ on_expired([rowid]) 記進已過期清單、
    跳過這個檔、繼續下一個；回 busy（動手前有提示框開著、老闆閒置不夠久）或提示框關不掉 → LineBusy（整輪停下、不算失敗）。
    BG-SPEC-5 審查後：expired 那條沒有檔名核對（不會跳另存為）。清單和資料庫的檔案數對不上時，第 index 個不一定是這個 rowid：
    這時不寫進已過期清單（只寫 log，下一輪再試；後面的檔照常，另存為的檔名核對會擋下錯位），免得把沒過期的檔永久記成過期。"""
    aligned = result.get("count") == len(entry["files"])
    if not aligned:
        log(f"  注意：清單有 {result.get('count')} 個檔案、資料庫有 {len(entry['files'])} 個（照順序對，靠檔名和大小把關）")
    os.makedirs(folder, exist_ok=True)
    got, complete = 0, True
    our_tick = last_input_tick() if our_tick is None else our_tick
    for index, rowid, message in entry["file_targets"]:
        if last_input_tick() != our_tick:
            raise UserActive()
        name = file_name_of(message)
        size = to_int(parsed(message)[1].get("FILE_SIZE"))
        path = os.path.abspath(os.path.join(folder, file_target_name(rowid, message)))
        result = run_ui("filedl", index=index, expect=name, path=path, popup_idle=popup_idle)
        # 12/16 第二輪審查：不再在這裡重記 our_tick（以前用真滑鼠點時要重記；現在 SendMessage 不算輸入）：
        # filedl 那幾秒老闆動了滑鼠鍵盤，下面等檔案時就會發現、停下
        if result.get("popupClosed"):
            log("  先關掉了一個留在畫面上的 LINE 提示框")
        if result.get("expired"):
            if not aligned:   # 第幾個對不上資料庫：點到的不一定是這個檔，不永久記
                log(f"  {L.when(message['_createdTime'])} {rowid} {name}：{result.get('error')}"
                    f"（清單和資料庫的檔案數對不上，點到的不一定是這個檔：不記進已過期清單，下一輪再試；換下一個）")
            else:
                if on_expired:
                    on_expired([rowid])
                log(f"  {L.when(message['_createdTime'])} {rowid} {name}：{result.get('error')}"
                    f"（記進已過期清單 {EXPIRED_FILE}，以後不再點；換下一個）")
            if POPUP_STUCK_HINT in str(result.get("error")):
                raise LineBusy(str(result.get("error")))
            continue
        if not result.get("ok") and (result.get("busy") or POPUP_STUCK_HINT in str(result.get("error"))):
            raise LineBusy(str(result.get("error") or "LINE 有提示框開著，不動"))
        if not result.get("ok"):
            log(f"  {L.when(message['_createdTime'])} {rowid} {name}：{result.get('error')}")
            if "不是這個檔案" in str(result.get("error")):
                log("  順序對不上，這個聊天室的檔案先停")
                complete = False
                break
            continue
        limit = 30 + size / (1024 * 1024) * 3   # 大檔案多等一點
        done = wait_or_abort(min(limit, 600), our_tick,
                             until=lambda: os.path.isfile(path) and os.path.getsize(path) == size)
        if done:
            got += 1
            log(f"  {L.when(message['_createdTime'])} {rowid} {name}：已存（{size:,} bytes）")
        else:
            real = os.path.getsize(path) if os.path.isfile(path) else None
            log(f"  {L.when(message['_createdTime'])} {rowid} {name}：等不到正確大小（預期 {size:,}、實際 {real}），刪掉")
            if real is not None:
                try:
                    os.remove(path)
                except OSError:
                    pass
    return got, complete


# ── 存檔、轉文字 ──────────────────────────────────────────────────────

def save_images(plan, out, index, log, archive=None):
    """快取裡找得到的圖存成原圖／縮圖。已經有原圖的（這次背景「保存」搬進來的，或 archive 底下前幾天存過的）
    不重存、不再寫縮圖；拿到原圖的，同 rowid 的縮圖（含前幾天資料夾裡的）都刪掉（12/16 審查：以前只刪同一個資料夾的）。"""
    roots = [out] + ([archive] if archive else [])
    have, thumbs = set(), {}
    for root in roots:
        have |= archived(root, M.ORIGINAL)
        for rowid, paths in archived_paths(root, M.THUMB).items():
            for path in paths:
                thumbs.setdefault(rowid, {})[path_key(path)] = path

    def drop_all(folder, rowid):
        drop_thumbs(folder, rowid)
        for path in thumbs.get(rowid, {}).values():
            try:
                os.remove(path)
            except OSError:
                pass

    tally, moved = collections.Counter(), 0
    for p in plan:
        folder = chat_folder(out, p)
        for rowid, message in p["media"]:
            if message["_contentType"] != IMAGE:
                continue
            if rowid in have:
                tally[M.ORIGINAL] += 1
                moved += 1
                drop_all(folder, rowid)
                continue
            kind, _ = M.save(folder, rowid, message, index)
            tally[kind] += 1
            if kind == M.ORIGINAL:  # 前一天只存到縮圖的，這次拿到原圖就把舊縮圖刪掉
                drop_all(folder, rowid)
    note = f"（其中 {moved} 張是已經存好的原圖，含背景保存的）" if moved else ""
    log(f"存圖結果：原圖 {tally[M.ORIGINAL]}{note}、縮圖 {tally[M.THUMB]}、失敗 {tally[M.FAIL]}（存在 {out}）")


def chat_label(p):
    return p["name"] or p.get("dup_name") or p["chat"]


def save_voices(plan, out, index, log, recent_ms=None, voice_days=VOICE_DAYS):
    """快取裡有的語音存成 <時間>_<rowid>_語音.m4a；背景「保存」已經搬進來的、從 LINE 已存的檔複製來的（copy_saved）不重存；
    還沒拿到的記成「待保存」。recent_ms：比這新的待保存逐則列出；比較舊的（前幾天的紀錄已經列過）只寫數量。"""
    have = archived(out, M.VOICE_KIND)
    saved, moved, todo = 0, 0, []
    copied = sum(1 for p in plan for rowid, *_ in p.get("voice_copy", ()) if rowid in have)
    for p in plan:
        folder = chat_folder(out, p)
        for rowid, message in p["voice_local"] + p.get("voice_todo", []) + p.get("voice_tried", []):
            if rowid in have:
                moved += 1
                continue
            kind, _ = M.save(folder, rowid, message, index)   # 老闆可能剛在電腦版播放過，再找一次快取
            if kind == M.VOICE_KIND:
                saved += 1
            else:
                todo.append((p, rowid, message))
    if saved or moved or copied or todo:
        parts = ([f"背景保存 {moved} 則"] if moved else []) + ([f"從 LINE 已存的檔複製 {copied} 則"] if copied else [])
        log(f"存語音結果：存了 {saved + moved + copied} 則" + (f"（其中{'、'.join(parts)}）" if parts else "")
            + f"、待保存 {len(todo)} 則")
    recent = [item for item in todo if recent_ms is None or item[2]["_createdTime"] >= recent_ms]
    for p, rowid, message in recent:
        log(f"  待保存 {chat_label(p)}：{rowid}（{L.when(message['_createdTime'])}）")
    if len(todo) > len(recent):
        log(f"  另外 {len(todo) - len(recent)} 則是比較舊的待保存（前幾天已列過）；"
            f"收到後 {voice_days:g} 天內，之後的排程會在背景再試")
    return saved + moved + copied


def transcribe_pending(archive, today, log, out=None, time_limit=None):
    """把 auto/ 最近幾天（和這次 --out）還沒轉的語音轉成逐字稿（.txt 放在語音檔旁邊；逐字稿是私人資料，只存本機）。
    轉失敗的記在 auto/.asr-failures.json：同一個檔一天最多試一次、失敗 ASR_FAIL_DAYS 天就放棄（不會每 30 分鐘重載模型）。
    time_limit：最多花幾秒（排程有 1 小時上限）；剩不到 ASR_MIN_SECONDS 就這次不轉。"""
    paths, blocked = transcribable(archive, out, today)
    if blocked:
        log(f"另有 {blocked} 則語音之前轉文字失敗（今天已試過，或已失敗 {ASR_FAIL_DAYS} 天），這次不轉")
    if not paths:
        return 0
    if time_limit is not None and time_limit < ASR_MIN_SECONDS:
        log(f"這次剩的時間不到 {ASR_MIN_SECONDS} 秒，{len(paths)} 則語音的逐字稿留給下一次")
        return 0
    import line_asr
    started = time.perf_counter()

    def progress(line):   # 進度一段一行太多；只把載入模型、失敗、停止記進 sweep-log（都不含逐字稿）
        if any(word in line for word in ("載入於", "失敗", "停止", "不夠")):
            log("  " + line.strip())

    results = line_asr.transcribe(paths, log=progress, time_limit=time_limit)
    ok = 0
    for result in results:
        if result.get("error"):
            log(f"  轉文字失敗 {os.path.basename(result['path'])}：{str(result['error'])[:200]}")
        else:
            ok += 1
    if archive:
        record_path = os.path.join(archive, ASR_FAILURES)
        record = load_json(record_path, {})
        note_asr_results(record, results, today)
        save_json(record_path, record)
    log(f"逐字稿：{len(paths)} 則，轉好 {ok}、失敗 {len(paths) - ok}，{time.perf_counter() - started:.0f} 秒")
    return ok


def followup_voices(args, archive, today, log, started):
    """有 .done 之後的排程：不碰畫面。補存之後才在電腦版播放、或老闆自己在 LINE 按了「保存」的語音（看最近 --voice-days 天），
    電腦閒著就補轉逐字稿。沒事做就什麼都不寫（不會每 30 分鐘在 sweep-log 留一行）。回傳存了幾則。"""
    wrote = []

    def note(text):
        if not wrote:
            log(f"== {datetime.now():%Y-%m-%d %H:%M:%S} 當天畫面部分已做完：只補存語音、補轉逐字稿（不碰畫面）==")
        wrote.append(text)
        log(text)

    index = M.CacheIndex()
    plan, _ = load_plan(args.hours, args.chat, archive, args.max_file_mb, index=index,
                        voice_days=args.voice_days, voices_only=True)
    saved = 0
    for p in plan:
        for rowid, message in p["voice_local"]:
            kind, _ = M.save(chat_folder(args.out, p), rowid, message, index)
            saved += kind == M.VOICE_KIND
    if saved:
        note(f"補存語音：{saved} 則（電腦版播放過、之前還沒存的）")
    saved += sum(recover_pending(plan, args.out, pending_folders(args.out, archive, today), note).values())
    saved += sum(copy_saved(plan, args.out, note, kinds=("voice",)).values())
    if not args.no_asr and transcribable(archive, args.out, today)[0] and idle_seconds() >= args.min_idle * 60:
        transcribe_pending(archive, today, note, out=args.out, time_limit=ASR_BUDGET - (time.monotonic() - started))
    return saved


# ── 主流程 ────────────────────────────────────────────────────────────

def print_plan(plan, args, info, log):
    """印計畫（dry-run 和實際跑都印），回傳 (要背景保存圖片語音的聊天室, 要抓檔案的聊天室)。"""
    def allowed(p):
        return args.include_unread or not p["unread"]

    missing = [p for p in plan if p["targets"]]
    todo_images = [p for p in missing if allowed(p) and p["name"]]
    unread_skip = [p for p in missing if not allowed(p)]
    image_jobs = {}
    for p in todo_images:
        skipped = []
        image_jobs[p["chat"]] = ([job for job in msg_jobs(p, skipped=skipped) if job["kind"] == "image"], skipped)
    log(f"有新圖的聊天室 {len([p for p in plan if p['media']])} 個，缺原圖的 {len(missing)} 個：要處理 {len(todo_images)} 個，"
        f"因為有未讀而跳過 {len(unread_skip)} 個，同名或查不到名稱跳過 {len(missing) - len(todo_images) - len(unread_skip)} 個")
    every_job = [job for jobs, _ in image_jobs.values() for job in jobs]
    every_skip = [item for _, skipped in image_jobs.values() for item in skipped]
    no_size = sum(1 for job in every_job for _, _, size in job["want"] if size <= 0)
    inexact = sum(1 for job in every_job if job.get("nth_exact", -1) < 0)   # BG-SPEC-4：算不準同一分鐘第幾列，line_ui.ps1 用舊找法
    risky = sum(1 for job in every_job if job.get("risky"))   # BG-SPEC-5：可能已過期、會跳提示框的，要電腦閒置才點
    if every_job or every_skip:
        log(f"背景保存圖片：按「保存」{len(every_job)} 次（單張 {sum(1 for job in every_job if not job.get('album'))} 張"
            + "".join(f"；{text}" for text in [album_summary(every_job, every_skip)] if text)
            + (f"；其中 {no_size} 張沒有 FILE_SIZE，存完只靠資料庫確認是哪一則" if no_size else "")
            + (f"；{inexact} 次算不準同一天同一分鐘的第幾列，畫面上改用舊找法" if inexact else "")
            + (f"；{risky} 次是沒有 OID、keyMaterial、FILE_SIZE 的圖（可能已過期、點了會跳提示框），"
               f"電腦閒置 {args.min_idle:g} 分鐘以上才點" if risky else "") + "）")
    for p in todo_images:
        jobs, skipped = image_jobs[p["chat"]]
        note = album_summary(jobs, skipped)
        log(f"  處理 {chat_label(p)}：缺原圖 {len(p['targets'])} 張（背景按「保存」{len(jobs)} 次{'；' + note if note else ''}）")
    for p in missing:
        if p in unread_skip:
            log(f"  跳過 {chat_label(p)}：未讀 {p['unread']} 則，缺原圖 {len(p['targets'])} 張")
        elif p not in todo_images:
            why = "同名，分不出來" if p.get("dup_name") else "查不到聊天室名稱"
            log(f"  跳過 {chat_label(p)}：{why}，缺原圖 {len(p['targets'])} 張")
    file_all = [p for p in plan if p.get("file_targets")]
    file_todo = [p for p in file_all if p["name"] and allowed(p)]
    log(f"有還沒存的檔案（沒過期）的聊天室 {len(file_all)} 個，共 {sum(len(p['file_targets']) for p in file_all)} 個檔案："
        f"要處理 {len(file_todo)} 個聊天室，跳過 {len(file_all) - len(file_todo)} 個（有未讀或同名）")
    for p in file_all:
        names = "、".join(file_name_of(m) for _, _, m in p["file_targets"][:3])
        more = f"……等 {len(p['file_targets'])} 個" if len(p["file_targets"]) > 3 else ""
        action = "跳過（同名，分不出來）" if p.get("dup_name") else ("處理" if p in file_todo else "跳過（有未讀）")
        log(f"  {action} {chat_label(p)}：{names}{more}")
    voiced = [p for p in plan if p["voices"]]
    count = collections.Counter()
    for p in voiced:
        for key in VOICE_KEYS:
            count[key] += len(p.get(key, ()))
    tried = f"（另有 {count['voice_tried']} 則今天已點過還沒拿到，今天不再點）" if count["voice_tried"] else ""
    line_saved = "".join(text for n, text in ((count["voice_copy"], f"、從 LINE 已存的檔複製 {count['voice_copy']} 則"),
                                              (count["voice_lost"], f"、LINE 存過但檔案已不在 {count['voice_lost']} 則"),
                                              (count["voice_expired"], f"、LINE 說已過期 {count['voice_expired']} 則"))
                         if n)
    log(f"最近 {args.voice_days:g} 天有語音的聊天室 {len(voiced)} 個，共 {sum(count.values())} 則：本機已有 {count['voice_local']} 則"
        f"（會存 .m4a{'' if args.no_asr else ' 並轉文字'}）、待保存 {count['voice_todo']} 則{tried}{line_saved}、"
        f"拿不到 {count['voice_gone']} 則、之前已存過 {count['voice_saved']} 則")
    for p in voiced:
        if p["voice_local"] or p["voice_todo"]:
            note = "（有未讀，待保存的跳過）" if p["voice_todo"] and not allowed(p) else \
                ("（同名或查不到名稱，待保存的跳過）" if p["voice_todo"] and not p["name"] else "")
            log(f"  {chat_label(p)}：本機已有 {len(p['voice_local'])} 則、待保存 {len(p['voice_todo'])} 則{note}")
    copies = collections.Counter({kind: sum(len(p.get(f"{kind}_copy", ())) for p in plan) for kind in KIND_NAMES})
    lost = collections.Counter({kind: sum(len(p.get(f"{kind}_lost", ())) for p in plan) for kind in ("image", "voice")})
    if +copies:
        log(f"LINE 已存過、檔案還在：要從 LINE 已存的檔複製 {sum(copies.values())} 則（{kind_counts(copies)}；"
            f"直接複製、不碰畫面，有未讀或同名也照做）")
    if +lost:
        log(f"LINE 存過但檔案已不在 {sum(lost.values())} 則（{kind_counts(lost)}；無法重存：畫面上已變「打开文件夹」，"
            f"不排畫面工作，也不算失敗）")
    # BG-SPEC-5：已過期清單（auto/.line-expired.json）裡的，一律不排畫面工作（一組多張的整組，見「背景保存圖片」那行）
    gone = collections.Counter({kind: sum(len(p.get(f"{kind}_expired", ())) for p in plan) for kind in KIND_NAMES})
    log(f"LINE 說已過期 {sum(gone.values())} 則（不再點）" + (f"：{kind_counts(gone)}（清單在 {EXPIRED_FILE}，刪掉它就會重新排）"
                                                       if +gone else ""))
    log(f"畫面操作：圖片、語音在背景按「保存」（不動滑鼠鍵盤；只有 LINE 在最前面、而且 {args.fg_idle:g} 分鐘內有人用時才停）；"
        f"檔案要電腦閒置 {args.min_idle:g} 分鐘以上才做（檔案清單視窗會跳到最前面）")
    log(f"耗時：讀資料庫 {info['db_seconds']:.1f} 秒（{info['route']}）、比對快取 {info['cache_seconds']:.1f} 秒"
        f"（{info['cache_files']} 個快取檔）")
    todo = [p for p in plan if (p["targets"] or p.get("voice_todo")) and allowed(p)]
    return todo, file_todo


def db_summary(tally):
    """這輪背景保存「哪個檔是哪一則」怎麼認的（只有數量，給 sweep-log）；line_ui.ps1 新找法找到、找不到、改走舊找法各幾則。
    12/16 審查：各段只在有數字時才寫（以前只有新找法的統計時，前面也印一整串「資料庫確認 0 則…」）。都沒有回傳 ""。"""
    parts = []
    if any(tally[key] for key in ("db", "size", "other", "unconfirmed", "mate")):
        parts.append(f"存完怎麼認是哪一則：資料庫確認 {tally['db']} 則、資料庫確認不了改照 FILE_SIZE 核對 {tally['size']} 則、"
                     f"點到同聊天室別則照樣存好 {tally['other']} 則、確認不了又沒有 FILE_SIZE（不猜，算沒存到）{tally['unconfirmed']} 則"
                     + (f"、同一組其他張（手上已有原圖）照樣存好 {tally['mate']} 張" if tally["mate"] else ""))
    if tally["nodb"]:
        parts.append(f"打不開 LINE 資料庫、又沒有 FILE_SIZE（存完確認不了）這次先不點 {tally['nodb']} 則，下次再試")
    # BG-SPEC-4 D3：line_ui.ps1 找那則訊息的新找法（已載入的列＋日期分隔列）
    if tally["search_found"] or tally["search_miss"] or tally["search_fallback"]:
        parts.append(f"新找法找到 {tally['search_found']}、找不到 {tally['search_miss']}、改走舊找法 {tally['search_fallback']}"
                     + (f"（找不到的裡面 {tally['search_later']} 則是起點太上面、時間不夠，下一輪再試）"
                        if tally["search_later"] else ""))
    return "；".join(parts)


def sweep_screen(todo, file_todo, out, attempted, attempted_path, failures_path, log, *,
                 save_dirs=(), fg_idle_sec=FG_IDLE_MINUTES * 60, min_idle_sec=MIN_IDLE_MINUTES * 60, deadline=None,
                 expired_file=None):
    """畫面操作：先在背景存圖片、語音，再抓檔案。回傳 (這次出錯的清單, 有沒有被打斷, 存了幾個檔案)。

    - 圖片、語音：不用真滑鼠鍵盤，老闆在用別的程式也照做；LINE 在最前面、老闆閒置不到 fg_idle_sec 秒就停（打斷，不算出錯）。
    - 檔案：清單視窗會跳到最前面，電腦閒置不到 min_idle_sec 秒就這次跳過（算打斷，不寫 .done，下次再試）。
    - 點過的圖、語音記進 attempted（.attempted.json），當天重試不再點；認不出是哪一則的也是（不算失敗）。
    - 每個聊天室失敗一次就在 .failures.json 記一次（圖片語音、檔案分開算）；當天失敗 MAX_CHAT_FAILURES 次就不再試，
      也不算這次出錯（不擋 .done），免得同一個聊天室整個早上每 30 分鐘被重開、重新變成已讀。
    - 找不到 LINE 主視窗：整輪停下（一個聊天室都沒打開），算出錯、下次再試，不記在任何聊天室頭上。
    - 背景操作可能失效（ScreenUnsafe）：整輪停下、算出錯，記在 .failures.json；當天之後的排程不再碰畫面（不擋 .done）。
    - deadline（time.monotonic() 的時間）到了：停下（打斷，不算出錯），免得被排程的 1 小時上限砍在半路。
    - 不再在開始、結束時關看圖視窗（新流程不開看圖視窗，畫面上的多半是老闆自己開的）；我們點出來的由 save_message 關。
    - 檔案清單（files 模式）回 unsafe／busy：跟圖片語音一樣，unsafe 整輪停下算出錯、busy 停下不算失敗（BG-SPEC-3 D4）。
    - 12/16 第二輪審查：
      - 檔案：每個聊天室打開清單之前都再看一次閒置（以前只在檔案階段開始前看一次，換下一個聊天室時老闆回來了也照開）；
        line_ui.ps1 自己在點「更多」「文件」之前也會再看（-MinIdleSec）。
      - line_ui.ps1 說點完 LINE 跑到前景、但那時老闆有碰電腦（jumped，分不出是誰弄的）：當成 busy 停下，另在 .failures.json
        記次數，一天 MAX_JUMPS 次就當成背景操作可能失效（今天不再碰畫面），不會每 30 分鐘又搶一次老闆的畫面。
      - 結束時不再叫 clear（以前會用 UIA SetValue 清搜尋框，會讓 LINE 跳到最前面、清掉老闆打的字）；
        WM_KILLFOCUS 由 line_ui.ps1 自己送，只有它超時被停掉那次才另外叫 blur 補送。
    - 最後在 sweep-log 寫一行「存完怎麼認是哪一則」的數量（db_summary）。
    - BG-SPEC-5（LINE 的提示框）：
      - msg、filedl 回 expired：那一列（一組多張的整組）／那個檔的 rowid 記進已過期清單 expired_file（.line-expired.json，跨天共用），
        記成點過、不算聊天室失敗；msg 的 jumped（關掉提示框後前景落在 LINE 主視窗）照「跳前景」規則記次數（count_jump）。
      - 沒有 OID、keyMaterial、FILE_SIZE 的圖要電腦閒置 min_idle_sec 秒以上才點（sweep_messages）；有跳過的這一輪算打斷（不寫 .done），
        最後寫一行數量。"""
    fails = load_json(failures_path, {})
    failures, interrupted, file_got = [], False, 0
    streak, tally = [0], collections.Counter()

    def note_expired_rows(rowids):
        """BG-SPEC-5：LINE 說已過期的 rowid 記進長期清單（之後計畫時一律不排畫面工作）。
        審查後：寫不進去（例如換名那一下檔案剛好被防毒、同時跑的 dry-run 開著）只寫一行 log、不丟例外：呼叫端在 finally 裡叫它，
        例外會蓋掉後面「提示框關不掉要整輪停下」的 LineBusy。寫成功才算進「這一輪 LINE 說已過期 N 則」。"""
        if expired_file:
            try:
                note_expired(expired_file, rowids)
            except OSError as error:
                log(f"  注意：已過期清單 {EXPIRED_FILE} 寫不進去（{os_error_text(error)}），"
                    f"這 {len(rowids)} 則下次還會再點一次")
                return
        tally["expired_new"] += len(rowids)

    def count_jump(why):
        """點完 LINE 跑到前景（jumped）：記在 .failures.json 的「跳前景」，回傳今天是不是已經到 MAX_JUMPS 次。"""
        fails[JUMP_KEY] = to_int(fails.get(JUMP_KEY)) + 1
        save_json(failures_path, fails)
        log(f"注意：{why}（今天第 {fails[JUMP_KEY]} 次）")
        return fails[JUMP_KEY] >= MAX_JUMPS

    def check_time():
        if deadline is not None and time.monotonic() > deadline:
            raise OutOfTime()

    def gave_up(key, label):
        count = to_int(fails.get(key))
        if count >= MAX_CHAT_FAILURES:
            log(f"{label}：今天已經失敗 {count} 次，今天不再試")
            return True
        return False

    def failed(key, chat):
        failures.append(chat)
        fails[key] = to_int(fails.get(key)) + 1
        save_json(failures_path, fails)

    def retry_later(rowid):
        """新找法起點太上面、時間不夠（far_start_timeout）：這則下一輪再試，每則一天最多一次（記在 .failures.json，
        第二次就跟其他 skip 一樣今天不再試）。這一輪不寫 .done（算打斷、不算聊天室失敗），下一輪才會再跑。"""
        key = f"{LATER_KEY}:{rowid}"
        if to_int(fails.get(key)):
            return False
        fails[key] = 1
        save_json(failures_path, fails)
        tally["search_later"] += 1
        return True

    def no_name(p, what):
        why = "有別的聊天室同名、分不出來" if p.get("dup_name") else "查不到聊天室名稱"
        log(f"{p.get('dup_name') or p['chat']}：{why}，{what}跳過")

    if to_int(fails.get(UNSAFE_KEY)):
        # 今天已經出過「背景操作可能失效」（例如 LINE 被我們叫到前景）：今天不再碰畫面，免得每 30 分鐘又搶一次老闆的畫面。
        # 不算這次出錯（跟聊天室失敗滿 2 次一樣，不擋 .done）；明天照常跑。
        if todo or file_todo:
            log(f"今天已經出過 {fails[UNSAFE_KEY]} 次「背景操作可能失效」：今天不再碰畫面（明天照常），請檢查 line_ui.ps1")
        return failures, interrupted, file_got

    try:
        for p in todo:
            skipped = []
            jobs = msg_jobs(p, attempted, skipped=skipped)
            note = album_summary(jobs, skipped)
            if not jobs:
                if skipped and p["name"]:
                    log(f"{p['name']}：{note}，沒有要在畫面上存的")
                continue
            if not p["name"]:
                no_name(p, "圖片語音")
                continue
            key = f"圖:{p['chat']}"
            if gave_up(key, p["name"]):
                continue
            check_time()
            log(f"{p['name']}：" + (f"（{note}）" if note else ""))
            try:
                ok = sweep_messages(p, jobs, out, attempted, attempted_path, save_dirs, fg_idle_sec, log,
                                    streak=streak, deadline=deadline, tally=tally, retry_later=retry_later,
                                    min_idle_sec=min_idle_sec, on_expired=note_expired_rows, on_jump=count_jump)
            except (LineBusy, LineMissing, ScreenUnsafe, OutOfTime):
                raise
            except Exception as error:  # 一個聊天室出錯不影響其他聊天室，但這次不算完成
                log(f"  出錯：{os_error_text(error)}")
                ok = False
            if not ok:
                failed(key, p["chat"])
        if file_todo:
            idle = idle_seconds()
            if idle < min_idle_sec:
                interrupted = True
                log(f"電腦閒置不到 {min_idle_sec / 60:g} 分鐘（{idle / 60:.0f} 分鐘前有人用）：檔案這次跳過"
                    f"（檔案清單視窗會跳到最前面），下次再試")
            else:
                for p in file_todo:
                    if not p["name"]:
                        no_name(p, "檔案")
                        continue
                    key = f"檔:{p['chat']}"
                    if gave_up(key, f"{p['name']}（檔案）"):
                        continue
                    check_time()
                    idle = idle_seconds()
                    if idle < min_idle_sec:   # 換下一個聊天室之前再看一次：老闆回來用電腦了就停（清單視窗會蓋到他正在用的程式）
                        interrupted = True
                        log(f"抓檔案途中電腦閒置不到 {min_idle_sec / 60:g} 分鐘（{idle / 60:.0f} 分鐘前有人用）："
                            f"剩下的聊天室這次不開檔案清單，下次再試")
                        break
                    log(f"{p['name']}（檔案）：")
                    try:
                        got, ok = sweep_files(p, chat_folder(out, p), log, min_idle_sec=min_idle_sec,
                                              on_expired=note_expired_rows)
                    except (UserActive, LineMissing, LineBusy, ScreenUnsafe):
                        raise
                    except Exception as error:
                        log(f"  出錯：{os_error_text(error)}")
                        got, ok = 0, False
                    file_got += got
                    if not ok:
                        failed(key, p["chat"])
    except LineBusy as error:
        interrupted = True
        why = str(error) or f"LINE 在最前面、{fg_idle_sec / 60:g} 分鐘內有人在用"
        log(f"{why}：畫面操作停下（不算出錯，下次再試；已存的照樣搬好）")
        if error.jumped and count_jump("點完 LINE 跑到前景，那時老闆剛好有碰電腦，分不出是誰弄的"):
            failures.append("背景")
            fails[UNSAFE_KEY] = to_int(fails.get(UNSAFE_KEY)) + 1
            log(f"注意：今天已經 {fails[JUMP_KEY]} 次點完 LINE 就跑到前景：當成背景操作可能失效，今天不再碰畫面"
                f"（算出錯），請檢查 line_ui.ps1")
            save_json(failures_path, fails)
    except UserActive:
        interrupted = True
        run_ui("filesclose")
        log("抓檔案途中偵測到有人在用電腦，停下（已處理的照樣存）")
    except LineMissing as error:
        failures.append("LINE")
        log(f"{error}：這次整輪畫面操作跳過（沒打開任何聊天室），下次再試")
    except ScreenUnsafe as error:
        failures.append("背景")
        fails[UNSAFE_KEY] = to_int(fails.get(UNSAFE_KEY)) + 1
        save_json(failures_path, fails)
        log(f"注意：{error}：背景操作可能失效，這輪畫面操作停下（算出錯），請檢查 line_ui.ps1")
    except OutOfTime:
        interrupted = True
        log("畫面操作的時間用完（排程上限 1 小時），剩下的下次再做（不算出錯）")
    finally:
        if tally["search_later"]:
            interrupted = True   # 有則下一輪再試：不寫 .done
            log(f"{tally['search_later']} 則新找法的時間被起點吃掉（上一則把聊天室留在很上面），這次沒做完，下一輪再試")
        if tally["risky_wait"]:
            interrupted = True   # BG-SPEC-5：可能過期的圖等老闆閒置才點：這一輪不寫 .done，下一輪再試
            log(f"沒有 OID、keyMaterial、FILE_SIZE 的圖共 {tally['risky_wait']} 張要電腦閒置 {min_idle_sec / 60:g} 分鐘以上才點"
                f"（可能已過期、點了會跳提示框）：這次跳過，下一輪再試")
        if tally["expired_new"]:
            log(f"這一輪 LINE 說已過期 {tally['expired_new']} 則（提示框已關掉），記進已過期清單 {EXPIRED_FILE}，以後不再點")
        summary = db_summary(tally) if +tally else ""
        if summary:
            log(summary)
    return failures, interrupted, file_got


def main():
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--hours", type=float, default=26)
    parser.add_argument("--voice-days", type=float, default=VOICE_DAYS, help="語音看最近幾天")
    parser.add_argument("--out", default=os.path.join(os.path.join(os.path.expanduser("~"), "Documents", "LINE存檔", "auto"), f"{datetime.now():%Y-%m-%d}"))
    parser.add_argument("--include-unread", action="store_true")
    parser.add_argument("--fg-idle", type=float, default=FG_IDLE_MINUTES,
                        help="LINE 在最前面時，老闆要閒置幾分鐘以上才動圖片、語音（預設 5）")
    parser.add_argument("--min-idle", type=float, default=MIN_IDLE_MINUTES,
                        help="檔案、轉文字、可能已過期的圖要電腦閒置幾分鐘以上才做（預設 10）")
    parser.add_argument("--save-dir", action="append",
                        help="LINE「保存」會存去的資料夾（可給多個；預設是「下載」資料夾）")
    parser.add_argument("--chat")
    parser.add_argument("--skip-files", action="store_true")
    parser.add_argument("--max-file-mb", type=float, default=300)
    parser.add_argument("--no-asr", action="store_true", help="語音只存 .m4a，不轉文字")
    parser.add_argument("--once-per-day", action="store_true",
                        help="排程用：當天畫面部分已做完就不碰畫面，只補存播放過的語音、補轉逐字稿")
    args = parser.parse_args()
    started = time.monotonic()
    if sys.stdout:  # pythonw 沒有 stdout
        sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(args.out, exist_ok=True)
    done_marker = os.path.join(args.out, ".done")
    attempted_path = os.path.join(args.out, ATTEMPTED)
    failures_path = os.path.join(args.out, FAILURES)
    archive = os.path.dirname(os.path.abspath(args.out))
    log_path = os.path.join(args.out, "sweep-log.txt")

    def log(text):
        print(text)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")

    today = datetime.now().date()
    if args.once_per_day and not args.dry_run and os.path.exists(done_marker):
        followup_voices(args, archive, today, log, started)   # 畫面部分當天已做完：不碰畫面
        return

    log(f"== {datetime.now():%Y-%m-%d %H:%M:%S} {'只列清單' if args.dry_run else '實際執行'}，最近 {args.hours:g} 小時"
        f"（語音 {args.voice_days:g} 天）==")
    index = M.CacheIndex()
    attempted = load_attempted(attempted_path)
    expired_file = expired_path(args.out)   # BG-SPEC-5：LINE 說已過期的 rowid（auto/ 底下、跨天共用），一律不排畫面工作
    plan, info = load_plan(args.hours, args.chat, archive, args.max_file_mb, index=index, attempted=attempted,
                           skip_files=args.skip_files, voice_days=args.voice_days, expired=load_expired(expired_file))
    recover_pending(plan, args.out, pending_folders(args.out, archive, today), log, dry_run=args.dry_run)
    todo, file_todo = print_plan(plan, args, info, log)
    if args.dry_run:
        pending, blocked = transcribable(archive, args.out, today)
        if (pending or blocked) and not args.no_asr:
            log(f"之前存了、還沒轉文字的語音 {len(pending)} 則（實際跑時會補轉）"
                + (f"；另有 {blocked} 則之前轉失敗，今天先不轉" if blocked else ""))
        return
    copy_saved(plan, args.out, log)   # LINE 已存過、檔案還在的：先複製（不碰畫面，畫面操作中途停下也不影響）
    save_dirs = [folder for folder in (args.save_dir or [downloads_dir()]) if folder]
    failures, interrupted, file_got = sweep_screen(todo, file_todo, args.out, attempted, attempted_path,
                                                   failures_path, log, save_dirs=save_dirs,
                                                   fg_idle_sec=args.fg_idle * 60, min_idle_sec=args.min_idle * 60,
                                                   deadline=started + SCREEN_BUDGET, expired_file=expired_file)
    index.refresh()   # 老闆可能剛在電腦版點開、播放過，快取有新檔
    save_images(plan, args.out, index, log, archive=archive)
    if file_todo:
        log(f"存檔結果：這次存了 {file_got} 個檔案（共要 {sum(len(p['file_targets']) for p in file_todo)} 個）")
    save_voices(plan, args.out, index, log, recent_ms=info["now_ms"] - args.hours * 3600 * 1000,
                voice_days=args.voice_days)
    # 逐字稿排在所有畫面操作之後；電腦閒置不到 --min-idle 分鐘就延後（存好的語音沒有 .txt，下一次執行會補）
    if not args.no_asr and transcribable(archive, args.out, today)[0]:
        if idle_seconds() < args.min_idle * 60:
            log("有人在用電腦，逐字稿延後到下一次執行")
        else:
            transcribe_pending(archive, today, log, out=args.out, time_limit=ASR_BUDGET - (time.monotonic() - started))
    if should_mark_done(args.once_per_day, interrupted, failures):
        open(done_marker, "w").close()
    elif failures:
        log(f"這次有 {len(failures)} 項出錯（聊天室失敗、找不到 LINE 或背景操作可能失效），不寫 .done，留給下一次重試"
            f"（同一個聊天室當天失敗 {MAX_CHAT_FAILURES} 次就不再試）")
    elif interrupted and args.once_per_day:
        log("這次沒做完（LINE 在前面有人在用，或檔案、可能已過期的圖要等電腦閒置），不寫 .done，下一次再試")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # 排程用 pythonw 跑時錯誤看不到，寫進檔案
        import traceback
        os.makedirs(os.path.join(os.path.expanduser("~"), "Documents", "LINE存檔", "auto"), exist_ok=True)
        with open(os.path.join(os.path.join(os.path.expanduser("~"), "Documents", "LINE存檔", "auto"), "sweep-error.txt"), "a", encoding="utf-8") as handle:
            handle.write(f"== {datetime.now():%Y-%m-%d %H:%M:%S} ==\n{traceback.format_exc()}\n")
        raise
