# LINE 電腦版的背景操作小工具，給 line_sweep.py 呼叫；每次輸出一行 JSON。
# 12/15 起「全背景」：不動真滑鼠、不動真鍵盤、不叫任何視窗到最前面（實測結果寫在 LineBg.cs 開頭）。
#   - 開聊天室：12/16 起不用搜尋框（UIA SetValue／Invoke 會讓 LINE 在老闆沒碰電腦時跳到最前面，真機實測）。
#     改成左邊聊天室清單找那一項（UIA 只讀）→ 背景滾輪捲到 → FakeFocus＋SendMessage 點一下 → 標題列確認 → 清單捲回。
#   - 捲動：PostMessage 滾輪。點擊：先送 WM_SETFOCUS（FakeFocus）讓 LINE 以為自己在作用中，再用 SendMessage 點，
#     做完一定送 WM_KILLFOCUS（FakeBlur）。位置從 PrintWindow 截圖找（播放鍵、圖片／泡泡、下面那排「保存」小字）。
# 模式：
#   msg：處理一則語音或圖片訊息。
#        save＝按訊息下面的「保存」：LINE 直接把原檔存進下載資料夾（不開視窗、不跳對話框），大小和資料庫 FILE_SIZE 一樣；
#        play＝按語音播放鍵（只留給手動用）。
#        12/15 實測第一下點擊只會「選取」那則訊息、第二下才會按下去，所以「點一下 → 檢查有沒有結果 → 沒有才點第二下」；
#        不能盲點兩下（那則本來就被選取時第一下就會生效，會存兩份）。點了之後只要出現任何新檔案就不再點第二下；
#        冒出任何對話框（例如點成「修改名称后保存」）就立刻按取消、回報錯誤。
#        12/16 審查後補的保護：
#        - 點完 LINE 跑到前景（老闆那段時間沒碰電腦，或點完當下就跳）＝背景點擊失效：unsafe＝true，不再點。
#        - 第二下之前重讀那則的位置，動了（例如新訊息進來）就不點；老闆點完後碰過電腦又在用 LINE 時，新冒出的對話框不碰。
#        - 自己的時限 -TimeLimitSec（比 line_sweep.py 等的 180 秒短），不會被強制停掉；WM_KILLFOCUS 只在 LINE 不是前景時送。
#        - 搜尋框：12/16 起完全不碰（整支程式沒有 UIA SetValue；以前清搜尋框的 clear 模式、還原搜尋框的函式都拿掉了）。
#        - 認不出是哪一則（找不到、秒數對不上、位置讀不到、找不到「保存」）＝skip＝true：沒點，line_sweep.py 今天不再試。
#        12/16 第二輪審查後再補的保護（只加檢查，主持人真機驗證過的點法不變）：
#        - 名稱比對大小寫要一樣；標題列只認「名稱」或「名稱, N人」；清單裡有 2 個以上符合的就不點（已經開著也一樣）。
#        - 捲動（清單、訊息區）每一步都看老闆有沒有切到 LINE，有就停；清單捲回原位時也不跟他搶。
#        - 開聊天室、捲動途中 LINE 跑到前景：這段時間沒人碰電腦＝我們造成的（unsafe）；點完 2 秒內跳到前景、
#          但老闆剛好有碰電腦＝分不出是誰（busy＋jumped＝true，line_sweep.py 記次數，一天 2 次就當成背景操作失效）。
#        - 失敗在「開聊天室」那步：stage＝"open"（line_sweep.py 就不再對這個聊天室的其他則重開一次）。
#        12/16（BG-SPEC-4）找那則訊息的新找法：有 -Date、-Time24、-NthExact（0 以上）時，用「已載入的列＋日期分隔列」一頁一頁往上找
#        （Find-ByDate；只讀 UIA、只送滾輪）；認不出日期（fallback 寫原因）就改走舊找法（往上 3 格、最多 -MaxScroll 次，行為不變）。
#        12/16（BG-SPEC-5）LINE 自己的提示框（真機：按「保存」後「此内容已过期，无法加载。」，類別 *QWindowToolSaveBits、在主視窗正中間、
#        一出現就搶到前景；UIA 看不到、也不是 #32770）：
#        - 動手前（msg、files、filedl 一開始）已經開著：老闆閒置 -PopupIdleSec 秒以上就送 WM_CLOSE 關掉再做（popupClosed），不然不動（busy）。
#        - 點了「保存」之後冒出來：馬上關掉、不點第二下、回 expired＝true（不判 unsafe：原因已知）；jumped 照實標。filedl 點檔案之後一樣。
#        - 開聊天室、檔案清單、找訊息途中冒出來（不是點「保存」造成的）：關掉、回 skip。關不掉一律回「LINE 提示框關不掉」。
#          BG-SPEC-5 審查後：途中每一道「老闆是不是在用 LINE」之前都先看提示框（它一出現就搶前景，會被誤認成老闆在用 LINE、
#          回 busy 卻不關，跟 12/16 那次一樣留在畫面上）；找訊息途中找不到、老闆在用而停下時，結束前也先看一次。
#        - 有 -MinIdleSec（line_sweep.py 只對「沒有 OID、keyMaterial、FILE_SIZE」的圖帶）：開始時、第一下、第二下之前都再看
#          老闆閒置夠不夠久，不夠就不點（$RISKY_ACTIVE；不是 busy、不是 skip，line_sweep.py 這則下一輪再試）。
#   files：打開聊天室的「更多 → 文件」清單（12/14 實測：檔案不會進快取，只有按下載才存，存成明文）。
#          清單視窗打開時 LINE 自己會把它放到最前面、關掉就還原，所以 line_sweep.py 只在老闆閒置時用。
#          12/16 起「更多」「文件」改成背景點擊（Open-FileViewer：第一下只選取、第二下才動作；選單裡有「举报」「屏蔽」，
#          點之前用每一項的範圍確認只會點到名稱完全等於「文件」的那一格）；清單用 WM_CLOSE 關。
#          12/16 第二輪審查：開始前、點「更多」前、點「文件」前都再看一次老闆閒置了 -MinIdleSec 秒、沒在用 LINE（不然回 busy）；
#          點「更多」之後 LINE 主視窗跳到前景回 unsafe（或 busy＋jumped）；清單裡找不到／同名／捲不到回 skip。
#          例外（12/16 實際跑一輪）：選單一出現就自己變成前景時，背景點擊點不到「文件」，改用 UIA Invoke 觸發那一項（只一次）；
#          結果的 via＝"invoke"／"click" 記這次用哪種。點「更多」前已經有選單開著就先關掉（關不掉不動）。
#   filedl：點清單裡第 n 個檔案、在跳出的「另存為」填好路徑按儲存。清單項目沒有文字、Invoke 也不會下載，所以照順序對資料庫。
#   filesclose：關掉檔案清單和「更多」選單（晚一點才出現的，等一下再關一次）。
#   blur：LINE 不是前景時補送 WM_KILLFOCUS（line_ui.ps1 被強制停掉、finally 沒跑到的那次）。probe：只確認 LINE 主視窗在。
# 不打字、不按 Enter、不送出任何東西（「保存」「另存為」都只是存到本機）。
param(
    [Parameter(Mandatory = $true)][ValidateSet("msg", "blur", "probe", "files", "filedl", "filesclose")][string]$Mode,
    [string]$NameB64 = "",          # 聊天室名稱，UTF-8 base64（避免命令列吃掉中文和表情符號）
    [int]$Index = -1,               # filedl：檔案清單裡第幾個檔案（0＝最新，不算月份標題）
    [string]$ExpectB64 = "",        # filedl：預期的檔名（另存為預設檔名對不上就取消）
    [string]$PathB64 = "",          # filedl：要存到的完整路徑
    [string]$Kind = "",             # msg：voice 或 image
    [string]$Action = "",           # msg：save 或 play（play 只能用在語音）
    [string]$Clock = "",            # msg：訊息時間「H:MM」（本機時間、12 小時制、時不補零，例如 "2:04"、"12:30"）
    [string]$Secs = "",             # msg 語音：可接受的秒數，例如 "4,5"
    [int]$Nth = 0,                  # msg：同種類、同分鐘有好幾則時，從下面數第幾則（0＝最下面；語音不分秒數，選到後才核對秒數）
    [long]$ExpectSize = 0,          # msg save：存出來的檔案應有的大小（bytes）；0＝不檢查
    [string]$SaveDirsB64 = "",      # msg save：LINE 可能存去的資料夾（UTF-8 base64，以 | 分隔）；空＝下載、文件、圖片、桌面
    [int]$ForegroundIdleSec = 300,  # msg：LINE 在最前面時，老闆要閒置這麼久（秒）才動
    [int]$MaxScroll = 40,           # msg 舊找法：最多捲幾次找那則訊息（新找法不受它限制）
    [string]$Date = "",             # msg 新找法（BG-SPEC-4）：目標的本機日期「yyyy-MM-dd」
    [string]$Time24 = "",           # msg 新找法：目標的本機時間、24 小時制「HH:mm」
    [int]$NthExact = -1,            # msg 新找法：同種類、同一天同一分鐘、比目標新的有幾列（一次傳多張的一組算一列）；-1＝用舊找法
    [string]$NewestDate = "",       # msg 新找法：這個聊天室最新那則訊息的本機日期「yyyy-MM-dd」（最底下還沒看到日期列的那段當成這天）
    [int]$MaxPages = 60,            # msg 新找法：最多往上翻幾頁
    [int]$TimeLimitSec = 150,       # msg：這次最多花幾秒；剩的時間不夠點完、等完就不點（line_sweep.py 180 秒會強制停掉）
    [int]$MinIdleSec = 0,           # files：老闆要閒置這麼久（秒）才點「更多」「文件」（清單視窗會跳到最前面）；0＝不檢查
                                    # msg（BG-SPEC-5 審查後）：可能已過期的圖（line_sweep.py 才帶），開始時、每一下點之前都再看一次
    [int]$PopupIdleSec = 600        # msg、files、filedl（BG-SPEC-5）：動手前已經有 LINE 提示框開著時，老闆閒置這麼久（秒）以上才關掉它再做
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
trap { [Console]::Out.WriteLine((@{ ok = $false; error = "line_ui.ps1 出錯：$($_.Exception.Message)" } | ConvertTo-Json -Compress)); exit 1 }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -Path (Join-Path $PSScriptRoot "LineBg.cs")
[LineBg]::SetProcessDPIAware() | Out-Null
$UIA = [System.Windows.Automation.AutomationElement]
$Scope = [System.Windows.Automation.TreeScope]
$BUSY = "LINE 正在最前面、老闆最近有在用電腦，不動"
$UNSAFE = "點了之後 LINE 跳到前景（背景點擊可能失效），沒再點"
$ACTIVE = "老闆最近有在用電腦（檔案清單視窗會跳到最前面），不動"
# 認不出要開哪個聊天室（沒點任何東西）：msg、files 都回 skip＝true，line_sweep.py 今天不再試、不算失敗
# BG-SPEC-5：開聊天室、打開檔案清單途中冒出 LINE 提示框（不是我們點「保存」造成的，已關掉）也是 skip
# 介面上的文字（依 LINE 介面語言）：聊天室右上角的選單按鈕、選單裡打開檔案清單的那一項
$MoreNames = @("更多", "其他功能")
$FileItemNames = @("文件", "檔案")   # 簡中「文件」；繁中「檔案」（12/22 實測；同選單還有「群組檔案」，只認完全相同的名稱）
$SKIP_RE = '^(聊天室清單(裡沒有|裡有 \d+ 個同名|捲不到|那一項讀不到|那一項位置變了)|(開聊天室|打開檔案清單)途中冒出 LINE 提示框)'
# BG-SPEC-5：LINE 提示框（「此内容已过期，无法加载。」那種）的錯誤。「提示框關不掉」line_sweep.py 靠它整輪停下
$POPUP_BUSY = "LINE 有提示框開著（可能有人在看），不動"
$POPUP_STUCK = "LINE 提示框關不掉，不動"
$EXPIRED = "點了「保存」之後 LINE 說這則已過期，提示框已關掉"
$EXPIRED_STUCK = "點了「保存」之後 LINE 說這則已過期，提示框關不掉（留在畫面上）"
# BG-SPEC-5 審查後：可能已過期的圖（-MinIdleSec）點之前老闆閒置不夠久（他回來了）：不點。line_sweep.py 靠「要閒置才點」認（這則下一輪再試）
$RISKY_ACTIVE = "老闆回來用電腦了（這則可能已過期、點了會跳提示框，要閒置才點），沒點"
$script:Jumped = $false   # 點完 LINE 跑到前景、但那段時間老闆有碰電腦（分不出是誰弄的）
$script:PopupClosed = 0   # 動手前關掉了幾個留在畫面上的 LINE 提示框（結果的 popupClosed）

# ── 小工具（純函式，tests/test_ui_ps.py 會單獨抽出來測）────────────────

function ConvertTo-ResultJson($obj) { return ($obj | ConvertTo-Json -Compress -Depth 6) }
function Out-Result($obj) { [Console]::Out.WriteLine((ConvertTo-ResultJson $obj)); exit 0 }
function ConvertFrom-B64([string]$s) { if (-not $s) { return "" }; return [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($s)) }
function ConvertTo-B64([string]$s) { return [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($s)) }

function Test-MsgArgs([string]$NameB64, [string]$Kind, [string]$Action, [string]$Clock, [string]$Secs, [int]$Nth, [long]$ExpectSize,
                      [string]$Date = "", [string]$Time24 = "", [int]$NthExact = -1, [string]$NewestDate = "", [int]$MaxPages = 60) {
    # msg 模式的參數檢查（碰 LINE 之前）；回傳錯誤訊息，沒問題回 $null
    try { $n = ConvertFrom-B64 $NameB64 } catch { return "NameB64 不是正確的 base64" }
    if (-not $n) { return "缺少 -NameB64" }
    if ($Kind -cnotin "voice", "image") { return "-Kind 要是 voice 或 image" }
    if ($Action -cnotin "save", "play") { return "-Action 要是 save 或 play" }
    if ($Action -eq "play" -and $Kind -ne "voice") { return "play 只能用在語音" }
    if ($Clock -notmatch '^(1[0-2]|[1-9]):[0-5][0-9]$') { return "-Clock 要是 12 小時制「H:MM」（例如 2:04、12:30）" }
    foreach ($s in ($Secs -split ',')) { if ($s.Trim() -and $s.Trim() -notmatch '^[0-9]{1,4}$') { return "-Secs 要是以逗號分隔的秒數" } }
    if ($Nth -lt 0) { return "-Nth 不能是負數" }
    if ($ExpectSize -lt 0) { return "-ExpectSize 不能是負數" }
    # 新找法（BG-SPEC-4）的參數：NthExact -1＝用舊找法（Date、Time24 不看）；沒帶 Date 或 Time24 也是舊找法
    if ($NthExact -lt -1) { return "-NthExact 要是 -1（用舊找法）或 0 以上" }
    if ($MaxPages -lt 1) { return "-MaxPages 要是 1 以上" }
    if ($NthExact -ge 0) {
        $ok = [datetime]::MinValue; $inv = [Globalization.CultureInfo]::InvariantCulture; $plain = [Globalization.DateTimeStyles]::None
        if ($Date -and ($Date -notmatch '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' -or -not [datetime]::TryParseExact($Date, "yyyy-MM-dd", $inv, $plain, [ref]$ok))) {
            return "-Date 要是「yyyy-MM-dd」（目標的本機日期）"
        }
        if ($Time24 -and $Time24 -notmatch '^([01][0-9]|2[0-3]):[0-5][0-9]$') { return "-Time24 要是 24 小時制「HH:mm」（例如 09:05、21:30）" }
        if ($NewestDate -and ($NewestDate -notmatch '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' -or
                              -not [datetime]::TryParseExact($NewestDate, "yyyy-MM-dd", $inv, $plain, [ref]$ok))) {
            return "-NewestDate 要是「yyyy-MM-dd」"
        }
    }
    return $null
}

function Test-ClockText([string]$Text, [string]$Clock) {
    # 時間段「上午/下午 H:MM」：只比 12 小時制的時和分、不比上午下午（line_sweep.py 也不比）。
    # 也認「上午 0:MM」和 24 小時制「14:04」（半夜 0 點、別的介面設定怎麼顯示還沒在真機看過）。
    $m = [regex]::Match($Text.Trim(), '^(?:(?:上午|下午)\s*)?(\d{1,2}):(\d{2})$')
    $c = [regex]::Match($Clock, '^(\d{1,2}):(\d{2})$')
    if (-not $m.Success -or -not $c.Success -or [int]$m.Groups[1].Value -gt 23) { return $false }
    $h = [int]$m.Groups[1].Value % 12; if ($h -eq 0) { $h = 12 }
    return ($h -eq [int]$c.Groups[1].Value -and $m.Groups[2].Value -eq $c.Groups[2].Value)
}

function Test-MsgRow([string]$Name, [string]$Kind, [string]$Clock) {
    # UIA 訊息列的名稱用「, 」分段：種類段（图片／圖片、语音消息／語音訊息）、時間段「上午/下午 H:MM」（12 小時制、時不補零），
    # 語音另有「语音消息长度，N秒」。種類段不一定是第 2 段（寄件人名稱裡可能有「, 」、自己傳的可能沒有寄件人那段），
    # 所以哪一段都認；時間段要在種類段後面（後面可能還有「已读」之類）。秒數另外用 Test-RowSecs 核對。
    $parts = @($Name -split ', ')
    $kindRe = if ($Kind -eq "voice") { '^(语音消息|語音訊息|语音|語音)$' } else { '^(图片|圖片|照片)$' }
    for ($i = 0; $i -lt $parts.Count - 1; $i++) {
        if ($parts[$i] -notmatch $kindRe) { continue }
        for ($j = $i + 1; $j -lt $parts.Count; $j++) { if (Test-ClockText $parts[$j] $Clock) { return $true } }
    }
    return $false
}

function Get-RowSecs([string]$Name) {
    # 語音列名稱裡的長度（秒）：「语音消息长度，4秒」；也認「1分5秒」「4 秒」（還沒在真機看過的寫法）。找不到回 $null
    $m = [regex]::Match($Name, '(?:长度|長度)\s*[，,：:]?\s*(?:(\d+)\s*分\s*)?(?:(\d+)\s*秒)?')
    if (-not $m.Success -or (-not $m.Groups[1].Success -and -not $m.Groups[2].Success)) {
        $m = [regex]::Match($Name, '(?:^|[，,]\s*)(?:(\d+)\s*分\s*)?(\d+)\s*秒')
        if (-not $m.Success) { return $null }
    }
    $min = if ($m.Groups[1].Success) { [int]$m.Groups[1].Value } else { 0 }
    $sec = if ($m.Groups[2].Success) { [int]$m.Groups[2].Value } else { 0 }
    return $min * 60 + $sec
}

function Test-RowSecs([string]$Name, [string[]]$SecList) {
    # 選到的那則語音，秒數在不在可接受的清單裡（沒給清單＝不比）；名稱裡找不到秒數也算對不上
    $want = @($SecList | Where-Object { "$_".Trim() } | ForEach-Object { [int]"$_".Trim() })
    if (-not $want.Count) { return $true }
    $sec = Get-RowSecs $Name
    return ($null -ne $sec -and $want -contains $sec)
}

function Get-SaveDirs([string]$B64) {
    # LINE「保存」可能存去的資料夾；只回傳真的存在的
    $dirs = @()
    if ($B64) { $dirs = @((ConvertFrom-B64 $B64) -split '\|') }
    else {
        try { $dirs += (New-Object -ComObject Shell.Application).NameSpace("shell:Downloads").Self.Path } catch {}
        $dirs += @("$env:USERPROFILE\Downloads", "$env:USERPROFILE\Documents", "$env:USERPROFILE\Pictures", "$env:USERPROFILE\Desktop")
    }
    $out = @()
    foreach ($d in $dirs) { if ($d -and (Test-Path -LiteralPath $d -PathType Container) -and ($out -notcontains $d)) { $out += $d } }
    return , $out
}

function Get-DirFiles($dirs) {
    # 資料夾第一層的檔案；略過瀏覽器下載到一半的暫存檔（那不是 LINE 存的，也還沒寫完）
    $skip = @(".crdownload", ".part", ".partial", ".tmp", ".download")
    foreach ($d in $dirs) {
        Get-ChildItem -LiteralPath $d -File -ErrorAction SilentlyContinue |
            Where-Object { $skip -notcontains $_.Extension.ToLower() -and $_.Name -ne "desktop.ini" }
    }
}

function Get-FileSig($f) { return "$($f.Length)|$($f.LastWriteTimeUtc.Ticks)" }

# 點之前的快照記檔名＋大小＋修改時間：LINE 存檔如果是覆蓋同名檔，也看得出「有結果了」，不會再點第二下
# （覆蓋到的是原本就有的檔名，line_sweep.py 一律不搬）
function Get-FileSnapshot($dirs) { $snap = @{}; foreach ($f in @(Get-DirFiles $dirs)) { $snap[$f.FullName] = (Get-FileSig $f) }; return $snap }

function Get-NewFiles($dirs, $snap) {
    return , @(Get-DirFiles $dirs | Where-Object { -not $snap.ContainsKey($_.FullName) -or $snap[$_.FullName] -ne (Get-FileSig $_) })
}

function ConvertTo-FileList($files) {
    $list = New-Object System.Collections.ArrayList
    foreach ($f in $files) { [void]$list.Add([ordered]@{ pathB64 = (ConvertTo-B64 $f.FullName); size = [long]$f.Length }) }
    return , $list.ToArray()
}

# ── LINE 視窗 ─────────────────────────────────────────────────────

function Get-LinePids {
    # LINE 和它的看圖視窗（LineMediaPlayer）的行程：最前面是這些程式的視窗＝LINE 在前景。每次重查（看圖視窗可能剛開）。
    return [int[]]@(Get-Process LINE, LineMediaPlayer -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
}

function Get-Main {
    # 主視窗要看得到：縮到最小、藏到系統匣、在別的虛擬桌面時 PrintWindow 拍不到、點擊也沒用。
    # 錯誤訊息開頭固定（line_sweep.py 靠它整輪停下，不記在哪個聊天室頭上）。
    $ids = @(Get-Process LINE -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    if (-not $ids) { return @{ error = "找不到電腦版 LINE 主視窗（LINE 沒開）" } }
    $mini = $false; $cloak = $false
    $econd = New-Object System.Windows.Automation.PropertyCondition($UIA::ControlTypeProperty, [System.Windows.Automation.ControlType]::Edit)
    foreach ($w in $UIA::RootElement.FindAll($Scope::Children, [System.Windows.Automation.Condition]::TrueCondition)) {
        if ($ids -notcontains $w.Current.ProcessId -or $w.Current.ClassName -ne "AllInOneWindow") { continue }
        $h = [IntPtr]$w.Current.NativeWindowHandle
        if (-not [LineBg]::Usable($h)) { $mini = $true; continue }
        if ([LineBg]::Cloaked($h)) { $cloak = $true; continue }
        foreach ($e in $w.FindAll($Scope::Descendants, $econd)) {
            if ($e.Current.Name -like "*搜*") { return @{ hwnd = $h; root = $w; search = $e; pids = (Get-LinePids) } }
        }
    }
    if ($cloak) { return @{ error = "找不到電腦版 LINE 主視窗（視窗在別的虛擬桌面，背景操作看不到畫面）" } }
    if ($mini) { return @{ error = "找不到電腦版 LINE 主視窗（視窗縮到最小，背景操作看不到畫面）" } }
    return @{ error = "找不到電腦版 LINE 主視窗（沒開或縮到系統匣）" }
}

function Get-SearchText($main) {
    try { return [string]$main.search.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value } catch { return "" }
}

function Get-LineTop($class) {
    # LINE 的子視窗（檔案清單、選單）在 UIA 是桌面底下的最上層視窗
    $ids = @(Get-Process LINE -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    foreach ($w in $UIA::RootElement.FindAll($Scope::Children, [System.Windows.Automation.Condition]::TrueCondition)) {
        if ($ids -contains $w.Current.ProcessId -and $w.Current.ClassName -eq $class) { return $w }
    }
    return $null
}

function Invoke-ByName($root, $name, $class = $null) {
    $cond = New-Object System.Windows.Automation.PropertyCondition($UIA::NameProperty, $name)
    foreach ($e in $root.FindAll($Scope::Descendants, $cond)) {
        if ($e.Current.Name -ceq $name -and (-not $class -or $e.Current.ClassName -eq $class)) {
            $e.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); return $true
        }
    }
    return $false
}

function Test-NameMatch([string]$Text, [string]$Name) {
    # 聊天室清單項目的名稱：「聊天室名稱」或「聊天室名稱, 其他資訊」。大小寫要一樣（12/16 第二輪審查：以前不分大小寫）。
    # 群組「A, B」的項目也會被「A」比對到：Open-Chat 數到 2 個就不點（line_sweep.py 也把這種名稱當成撞名，不排畫面工作）。
    return ([bool]$Name -and [bool]$Text -and ($Text -ceq $Name -or $Text.StartsWith("$Name,", [StringComparison]::Ordinal)))
}

function Test-TitleMatch([string]$Text, [string]$Name) {
    # 標題列按鈕的名稱只接受「聊天室名稱」或「聊天室名稱, N人」，大小寫要一樣。
    # 12/16 第二輪審查：以前接受任何「名稱,」開頭，開著群組「A, B」（標題「A, B, 3人」）時會被當成「A」已經開著。
    if (-not $Name -or -not $Text) { return $false }
    # 12/22 真機：標題列按鈕把「&」寫成「&amp;」（「FNX…能源&amp;地產來賓群, 65人」；清單那一項是「&」），先還原再比
    $Text = [System.Net.WebUtility]::HtmlDecode($Text)
    return ($Text -cmatch ('^' + [regex]::Escape($Name) + '(, \d+ ?人)?$'))
}

function Get-ChatList($main) {
    # 左邊的聊天室清單（父節點是 MainChatPanel 的 LcListView；右邊訊息區也是 LcListView，要分開）
    $lcond = New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "LcListView")
    foreach ($l in $main.root.FindAll($Scope::Descendants, $lcond)) {
        $p = [System.Windows.Automation.TreeWalker]::RawViewWalker.GetParent($l)
        if ($p -and $p.Current.ClassName -eq "MainChatPanel") { return $l }
    }
    return $null
}

function Test-ChatOpen($main, [string]$Name) {
    # 這個聊天室是不是已經開著：訊息區上方標題列最左邊的 LcButton（主持人真機驗證過的找法），名稱要是「聊天室名稱」或
    # 「聊天室名稱, N人」（Test-TitleMatch，大小寫要一樣）。
    # 12/16 第二輪審查補的：只看「視窗上緣到訊息區上緣之間」（以前只看訊息區上方 80 像素，縮放不同可能找不到）、看得到的、
    # 不是橫跨整個訊息區的那種列（公告列、非好友提示列之類，寬度超過訊息區 8 成的不算）。
    # 不改成「任何一個按鈕對得上就算」：標題列還有「搜索」「更多」這些按鈕，聊天室剛好叫這種名字時會誤認成已經開著。
    $view = $main.root.FindFirst($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "ChatMessageView")))
    if (-not $view) { return $false }
    $vr = $view.Current.BoundingRectangle
    if (Test-BadRect $vr) { return $false }
    $wr = $main.root.Current.BoundingRectangle
    $top = if (Test-BadRect $wr) { [double]::NegativeInfinity } else { $wr.Y }
    $best = $null; $bx = [double]::MaxValue
    foreach ($b in $main.root.FindAll($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "LcButton")))) {
        $c = $b.Current; $r = $c.BoundingRectangle
        if ((Test-BadRect $r) -or $c.IsOffscreen) { continue }
        if ($r.Y -ge $vr.Y -or $r.Y -lt $top -or $r.X -lt $vr.X -or $r.X -ge ($vr.X + $vr.Width)) { continue }
        if ($r.Width -gt $vr.Width * 0.8) { continue }
        # 12/22 真機：官方帳號、認證帳號的標題左邊多一顆沒有名字的小圖示，當成標題就永遠對不上
        if (-not $c.Name) { continue }
        if ($r.X -lt $bx) { $best = $c; $bx = $r.X }
    }
    return ($null -ne $best -and (Test-TitleMatch $best.Name $Name))
}

function Restore-ListScroll([IntPtr]$h, $first, [double]$y0, [int]$mx, [int]$my, [bool]$atTop = $false, $main = $null) {
    # 背景滾輪把清單捲回原位（每次最多 15 格；兩次都沒動就停，例如已經到頂）。
    # 12/16 第二輪審查補的保護：
    #   - 原本在最上面（atTop）：捲到頂為止，不對準「原本的第一項」（處理途中有新訊息、清單重新排序，最新的不會被藏到上面）。
    #   - 每格幾像素用實際捲動的距離算（滾輪設定、螢幕縮放不同時不會來回震盪）；差距不到半格就停。
    #   - 老闆正在用 LINE（前景＋最近有操作）就停，不跟他搶；讀不到位置（空的矩形）就停，不丟例外。
    $still = 0; $ppn = 50.0
    for ($i = 0; $i -lt 80 -and $still -lt 2; $i++) {
        if ($main -and (Test-UserOnLine $main)) { return }
        $r = $first.Current.BoundingRectangle
        if (Test-BadRect $r) { return }
        $y = $r.Y
        if ($atTop) { $n = 15 }
        else {
            $dist = [Math]::Abs($y - $y0)
            if ($dist -lt [Math]::Max(30, $ppn / 2 + 1)) { return }
            $n = [Math]::Max(1, [Math]::Min(15, [int][Math]::Floor($dist / $ppn)))
            if ($y -ge $y0) { $n = -$n }
        }
        [LineBg]::WheelScreen($h, $mx, $my, $n); Start-Sleep -Milliseconds 250
        $r2 = $first.Current.BoundingRectangle
        if (Test-BadRect $r2) { return }
        $moved = [Math]::Abs($r2.Y - $y)
        if ($moved -lt 1) { $still++ } else { $still = 0; if ($moved -gt 5) { $ppn = $moved / [Math]::Abs($n) } }
    }
}

function Open-Chat($main, [string]$Name) {
    # 12/16 改（真機實測）：不再用搜尋框。UIA 的 SetValue／Invoke 會把「可以搶前景」的權限交給 LINE，
    # 老闆沒碰電腦時，填搜尋框、點搜尋結果、清空搜尋框這三步，每一步都讓 LINE 跳到最前面。
    # 改成：左邊聊天室清單找到那一項（UIA 只讀名稱和位置）→ PostMessage 滾輪捲到看得到 → FakeFocus＋SendMessage 點一下
    # → 標題列確認開對了 → 清單捲回原位。實測 Chrome 一直在前景、滑鼠沒動、點一下就開。
    # 回傳錯誤訊息，成功回 $null；點完 LINE 跳到前景回 $UNSAFE。
    # 12/16 第二輪審查補的保護（點法不變，只多看幾件事）：
    #   - 名稱：清單項目大小寫要一樣；標題只認「名稱」或「名稱, N人」（Test-ChatOpen）；清單裡有 2 個以上符合的一律不點，
    #     「已經開著」的時候也先數（另一個同名的剛好開著時，以前會直接當成開對了）。已經開著也要確認老闆沒在用 LINE。
    #   - 捲清單的每一步都看老闆有沒有切到 LINE；點之前（FakeFocus 之後）重讀那一項的位置，動了（清單剛重新排序）就不點。
    #   - 點完 1.7 秒內都看前景：LINE 跳到前景、這段時間沒人碰電腦＝我們造成的（unsafe）；有人碰過＝分不出來
    #     （busy；點完 1.7 秒內的另記 $script:Jumped，line_sweep.py 記次數）。
    # BG-SPEC-5：捲清單途中、點之前、點完看前景之前都先看 LINE 提示框（一出現就搶前景、滾輪也沒作用）：冒出來就關掉、回 skip
    # （Test-StrayPopup；不是我們點「保存」造成的，不判 unsafe）。
    # BG-SPEC-5 審查後：每一道「老闆是不是在用 LINE」（Test-UserOnLine）之前也都先看提示框（規格 E2.4「一律關掉」）。
    # 以前先看老闆：提示框一搶到前景，只要老闆 5 分鐘內碰過電腦就被當成「在用 LINE」→ 回 busy、不關，提示框留在畫面正中間。
    # 動手前就開著的（可能有人正在看）由 Clear-OldPopups 照 -PopupIdleSec 處理，不在這裡。
    $refs = [IntPtr[]]@($main.hwnd)
    $cl = Get-ChatList $main
    if (-not $cl) { return "找不到電腦版 LINE 主視窗的聊天室清單（LINE 不在聊天分頁），不動" }   # 開頭同 NO_LINE：line_sweep.py 整輪跳過
    $kids = @($cl.FindAll($Scope::Children, [System.Windows.Automation.Condition]::TrueCondition))
    $hits = @($kids | Where-Object { Test-NameMatch $_.Current.Name $Name })
    if ($hits.Count -gt 1) { return "聊天室清單裡有 $($hits.Count) 個同名的項目，分不出來，不點" }
    if (Test-ChatOpen $main $Name) {   # 已經開著
        $pe = Test-StrayPopup $refs "開聊天室"; if ($pe) { return $pe }
        if (Test-UserOnLine $main) { return $BUSY }
        return $null
    }
    if ($hits.Count -eq 0) { return "聊天室清單裡沒有這個聊天室" }
    $it = $hits[0]; $h = $main.hwnd; $lr = $cl.Current.BoundingRectangle
    $mx = [int]($lr.X + $lr.Width / 2); $my = [int]($lr.Y + $lr.Height / 2); $notches = 0
    $first = $kids[0]
    $y0 = $first.Current.BoundingRectangle.Y   # 捲回原位的目標：清單第一項原本的位置
    $atTop = (-not [double]::IsInfinity($y0) -and -not [double]::IsNaN($y0) -and $y0 -ge $lr.Y - 2)   # 清單原本在最上面
    try {
        for ($i = 0; $i -lt 60; $i++) {
            $r = $it.Current.BoundingRectangle
            if (Test-BadRect $r) { return "聊天室清單那一項讀不到位置" }
            if ($r.Y -ge $lr.Y -and ($r.Y + $r.Height) -le ($lr.Y + $lr.Height)) { break }
            $pe = Test-StrayPopup $refs "開聊天室"; if ($pe) { return $pe }   # 提示框開著時滾輪沒作用（先看它：它會搶前景）
            if (Test-UserOnLine $main) { return $BUSY }   # 捲的途中老闆切到 LINE：停，不在他眼前捲
            $dist = ($r.Y + $r.Height / 2) - ($lr.Y + $lr.Height / 2)
            $n = [Math]::Max(1, [Math]::Min(15, [int]([Math]::Abs($dist) / 200)))
            $step = if ($dist -gt 0) { -$n } else { $n }
            [LineBg]::WheelScreen($h, $mx, $my, $step); $notches += $step; Start-Sleep -Milliseconds 350
        }
        $r = $it.Current.BoundingRectangle
        if (Test-BadRect $r) { return "聊天室清單那一項讀不到位置" }
        if ($r.Y -lt $lr.Y -or ($r.Y + $r.Height) -gt ($lr.Y + $lr.Height)) { return "聊天室清單捲不到這一項" }
        $pe = Test-StrayPopup $refs "開聊天室"; if ($pe) { return $pe }
        if (Test-UserOnLine $main) { return $BUSY }
        $o = [LineBg]::Origin($h)
        $front0 = Test-OwnedByLine ([LineBg]::GetForegroundWindow())
        $tick0 = [LineBg]::LastInputTick()
        [LineBg]::FakeFocus($h); Start-Sleep -Milliseconds 150
        try {
            $r2 = $it.Current.BoundingRectangle   # 點之前重讀：FakeFocus 那一下清單剛好重新排序，就會點到旁邊的聊天室
            if ((Test-BadRect $r2) -or [Math]::Abs($r2.Y - $r.Y) -gt 2 -or [Math]::Abs($r2.X - $r.X) -gt 2) {
                return "聊天室清單那一項位置變了（清單可能剛重新排序），不點"
            }
            [LineBg]::ClickClient($h, [int]($r.X + $r.Width / 2 - $o.X), [int]($r.Y + $r.Height / 2 - $o.Y))
            Start-Sleep -Milliseconds 200
            $pe = Test-StrayPopup $refs "開聊天室"; if ($pe) { return $pe }   # 先看提示框（它會搶前景），再看前景
            if (-not $front0 -and (Test-OwnedByLine ([LineBg]::GetForegroundWindow()))) { return $UNSAFE }
            $open = $false
            for ($j = 0; $j -lt 10; $j++) {
                Start-Sleep -Milliseconds 300
                $pe = Test-StrayPopup $refs "開聊天室"; if ($pe) { return $pe }
                if (-not $front0 -and (Test-OwnedByLine ([LineBg]::GetForegroundWindow()))) {
                    if ([LineBg]::LastInputTick() -eq $tick0) { return $UNSAFE }   # 點完沒人碰電腦，LINE 卻跑到前景
                    if ($j -lt 5) { $script:Jumped = $true }                        # 點完 1.7 秒內：可能是我們點出來的
                    return $BUSY
                }
                if (-not $open) { $open = Test-ChatOpen $main $Name }
                if ($open -and $j -ge 4) { return $null }   # 標題對了，而且點完已經看了 1.7 秒前景（LINE 晚一點才跳也抓得到）
            }
            if ($open) { return $null }
        } finally {
            if ([LineBg]::GetForegroundWindow() -ne $h) { [LineBg]::FakeBlur($h) }
        }
        return "點了聊天室清單那一項，但標題不是這個聊天室"
    } finally {
        # 聊天室清單捲回原位（聊天室已經開著，捲清單不影響）。12/16 實測：一次送很多格 LINE 只吃一點點，
        # 要分段送（每次最多 15 格，約 50 像素一格），看清單第一項回到原本的位置為止。
        # 捲回出錯（例如讀不到位置）也不能讓已經開好的聊天室變成失敗、Leave 沒送到。
        if ($notches -ne 0) { try { Restore-ListScroll $h $first $y0 $mx $my $atTop $main } catch {} }
        [LineBg]::Leave($h)
    }
}

function Test-OwnedByLine([IntPtr]$hwnd) {
    # 這個視窗是不是 LINE（含看圖視窗、LINE 的對話框）的
    if ($hwnd -eq [IntPtr]::Zero) { return $false }
    return ((Get-LinePids) -contains [LineBg]::ProcessOf($hwnd))
}

function Test-UserOnLine($main) {
    # 老闆正在用 LINE：最前面是 LINE 的視窗（含看圖視窗），而且他最近有碰滑鼠鍵盤
    $fg = [LineBg]::GetForegroundWindow()
    if ($fg -ne $main.hwnd -and -not (Test-OwnedByLine $fg)) { return $false }
    return ([LineBg]::IdleSeconds() -lt $ForegroundIdleSec)
}

function Close-NewDialogs($pids, $before) {
    # 點完冒出來的對話框（不是點之前就在的）一律按取消；還關不掉就送 WM_CLOSE。回傳關了幾個。
    $n = 0
    foreach ($d in @([LineBg]::Dialogs($pids))) {
        if ($before -contains $d) { continue }
        [LineBg]::PressButton($d, 2); Start-Sleep -Milliseconds 600
        if (@([LineBg]::Dialogs($pids)) -contains $d) { [LineBg]::Close($d); Start-Sleep -Milliseconds 400 }
        $n++
    }
    return $n
}

# ── LINE 自己的提示框（BG-SPEC-5）────────────────────────────────────
# 12/16 07:00 真機：對已過期的圖按「保存」，LINE 跳出「此内容已过期，无法加载。」＋「确定」的小提示框（Qt663QWindowToolSaveBits、
# 280×128、在主視窗正中間），一出現就變成前景。以前沒認出來：判成 unsafe、整天停下，但提示框沒關，在畫面正中間、前景停了約 3 小時，
# 送給主視窗的滾輪也都沒作用。送 WM_CLOSE 關得掉，關掉後前景落在 LINE 主視窗（不會回到原本的程式；也不准用任何方法把前景還回去）。
# 事前分不出哪張會過期，所以只能「一出現就關」；line_sweep.py 另外把這種圖排在老闆閒置時才點、記下過期的不再點。

function Get-LinePopups([IntPtr[]]$Refs) {
    # 現在開著的 LINE 提示框（視窗代碼，一個一個輸出；呼叫端用 @() 收）。判定在 LineBg.cs 的 LinePopup.IsPopup：
    # 類別以 QWindowToolSaveBits 結尾（工具提示不算）、寬 120～600 高 60～400、擁有者是 Refs 裡的視窗或在它正中間 ±60 像素
    # （角落的新訊息通知不算）。Refs：LINE 主視窗；filedl 另加檔案清單視窗。只讀。
    $wins = @([LineBg]::ToolWindows((Get-LinePids)))
    if (-not $wins.Count) { return }
    $rects = @{}
    foreach ($r in $Refs) { $rects[[int64]$r] = [LineBg]::WindowRect($r) }
    foreach ($w in $wins) {
        foreach ($r in $Refs) {
            $m = $rects[[int64]$r]
            if ([LinePopup]::IsPopup($w, $r, $m[0], $m[1], $m[2], $m[3])) { $w.Hwnd; break }
        }
    }
}

function Close-Popups($Hwnds, [IntPtr[]]$Refs, [int]$Tries) {
    # 送 WM_CLOSE（PostMessage）給這些提示框，等 500 毫秒再看；還在的再送（最多 Tries 次）。回傳還關不掉的有幾個。
    $left = @($Hwnds)
    for ($t = 0; $t -lt $Tries -and $left.Count; $t++) {
        foreach ($p in $left) { [LineBg]::Close([IntPtr]$p) }
        Start-Sleep -Milliseconds 500
        $now = @(Get-LinePopups $Refs)
        $left = @($left | Where-Object { $now -contains $_ })
    }
    return $left.Count
}

function Clear-OldPopups([IntPtr[]]$Refs) {
    # 動手前（msg、files、filedl 一開始，開聊天室、點任何東西之前）已經有 LINE 提示框開著（例如上一輪點出來、沒關掉的）：
    #   老闆閒置 -PopupIdleSec 秒以上：送 WM_CLOSE、等 500 毫秒再看，關掉了就繼續（$script:PopupClosed 加上關掉的個數）；
    #   關不掉回 $POPUP_STUCK（不動）。不到這個秒數：不關、不動，回 $POPUP_BUSY（busy；可能有人正在看它）。
    # 沒有提示框回 $null。
    $pops = @(Get-LinePopups $Refs)
    if (-not $pops.Count) { return $null }
    if ([LineBg]::IdleSeconds() -lt $PopupIdleSec) { return $POPUP_BUSY }
    if (Close-Popups $pops $Refs 1) { return $POPUP_STUCK }
    $script:PopupClosed += $pops.Count
    return $null
}

function Close-NewPopups([IntPtr[]]$Refs, $Before) {
    # 點了之後才冒出來的 LINE 提示框（不在 Before 裡）：馬上送 WM_CLOSE（關不掉再送一次）。
    # 沒有回 $null；有回 @{ found＝幾個; left＝還關不掉幾個 }。
    $new = @(Get-LinePopups $Refs | Where-Object { @($Before) -notcontains $_ })
    if (-not $new.Count) { return $null }
    return @{ found = $new.Count; left = (Close-Popups $new $Refs 2) }
}

function Test-StrayPopup([IntPtr[]]$Refs, [string]$Where) {
    # 開聊天室、打開檔案清單、找訊息途中冒出 LINE 提示框（不是我們點「保存」造成的；動手前就開著的已由 Clear-OldPopups 處理）：
    # 一律當成「不是我們的狀況」：馬上關掉、回 skip 的錯誤（$SKIP_RE 認得「開聊天室／打開檔案清單途中冒出 LINE 提示框」）。
    # 關不掉回 $POPUP_STUCK。沒有提示框回 $null。
    $pops = @(Get-LinePopups $Refs)
    if (-not $pops.Count) { return $null }
    if (Close-Popups $pops $Refs 2) { return $POPUP_STUCK }
    return "$($Where)途中冒出 LINE 提示框（不是點「保存」造成的），已關掉，不點"
}

function Get-PopupRefs($main) {
    # 拿來比「擁有者／在正中間」的視窗：LINE 主視窗，檔案清單開著時再加清單視窗（點檔案跳出來的提示框可能是清單擁有的）
    $refs = @([IntPtr]$main.hwnd)
    $v = Get-LineTop "ContentViewerWindow"
    if ($v) { $refs += [IntPtr]$v.Current.NativeWindowHandle }
    return , [IntPtr[]]$refs
}

function Get-FileItems($viewer) {
    # 檔案清單：寬的是月份標題、窄的是檔案；照畫面順序＝新到舊
    $list = $viewer.FindFirst($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "LcListView")))
    if (-not $list) { return $null }
    $items = @($list.FindAll($Scope::Children, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.BoundingRectangle.Width -lt 400 })
    return @{ list = $list; items = $items }
}

function Close-FileViewer {
    # 12/16 改：WM_CLOSE 關（不用 UIA Invoke「关闭」；實測 WM_CLOSE 關得掉，前景回到原本的程式）
    $v = Get-LineTop "ContentViewerWindow"
    if ($v) { [LineBg]::Close([IntPtr]$v.Current.NativeWindowHandle); Start-Sleep -Milliseconds 800 }
}

function Open-FileViewer($main) {
    # 12/16 改（真機實測）：「更多 → 文件」改成背景點擊，不用 UIA Invoke（Invoke 會把搶前景的權限交給 LINE）。
    #   - 「更多」和選單裡的「文件」都是第一下只選取、第二下才動作：點一下 → 看結果 → 沒有才點第二下。
    #   - 選單裡有「举报」「屏蔽」：點之前用選單每一項的 UIA 範圍確認，點的位置只落在「文件」那格裡、離邊 8 像素以上。
    #     （UIA FromPoint 對這個彈出選單不準，拿到的是後面視窗的元件，不能拿來確認。）
    #   - 檔案清單視窗打開時 LINE 還是會把它放到最前面（LINE 開新視窗的行為），關掉後前景回到原本的程式。
    # 12/16 第二輪審查補的保護（點法不變）：點「更多」之前、點「文件」之前都再看一次 Test-FilesBusy（老闆閒置夠久、沒在用 LINE），
    # 不夠就不點（已經打開的選單關掉）回 busy；點「更多」之後 LINE 主視窗跳到前景（不是本來就在前面）：
    # 這段時間沒人碰電腦＝unsafe，有人碰過＝busy＋$script:Jumped。選單晚一點才出現也關掉，不留在畫面上。
    # 12/16 實際跑一輪：選單自己變成最前面（作用中）的視窗時，背景點擊點不到「文件」，只有那種情況改用 UIA Invoke（見下面）。
    # 回傳清單視窗（UIA 元素），失敗回字串（錯誤訊息）。
    $h = $main.hwnd; $o = [LineBg]::Origin($h)
    $more = $null
    # 12/22 修：介面語言不同，按鈕名稱不同（簡中「更多」、繁中「其他功能」12/22 實測）；12/19 起老闆的 LINE 是繁中介面，只認「更多」就全部失敗
    foreach ($mn in $MoreNames) {
        foreach ($b in $main.root.FindAll($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::NameProperty, $mn)))) {
            if ($b.Current.Name -ceq $mn -and $b.Current.ClassName -eq "LcButton") { $more = $b; break }
        }
        if ($more) { break }
    }
    if (-not $more) { return "聊天室右上角找不到「更多／其他功能」" }
    $holdOff = Test-FilesBusy $main
    if ($holdOff) { return $holdOff }
    # 12/16 第三輪審查：點「更多」之前已經有 LINE 選單開著（例如老闆自己開了、沒關就離開）：先關掉，關不掉就不動。
    # 不然會把那個不是這次打開的選單拿來用（選單是前景時還會 Invoke 裡面叫「文件」的那一項）。
    if (Get-LineTop "LcContextMenu") {
        Close-Menus
        if (Get-LineTop "LcContextMenu") { return "已經有一個 LINE 選單開著、關不掉（不是這次打開的），不動" }
    }
    $script:FileVia = $null
    $menu = $null; $jump = $false; $stray = $null
    # BG-SPEC-5：點「更多」「文件」之後冒出 LINE 提示框（不是點「保存」造成的）：先看它（它會搶前景）再看前景，冒出來就關掉、回 skip
    # （錯誤開頭「打開檔案清單途中冒出」）。這時已經點過「更多」，選單、清單可能晚一點才出現：line_sweep.py 看到這種 skip 照樣叫
    # filesclose（等一下再關一次），不留在畫面上（BG-SPEC-5 審查後）。
    $refs = [IntPtr[]]@($h)
    $front0 = ([LineBg]::GetForegroundWindow() -eq $h); $tick0 = [LineBg]::LastInputTick()
    [LineBg]::FakeFocus($h); Start-Sleep -Milliseconds 150
    try {
        foreach ($k in 1, 2) {
            $mr = $more.Current.BoundingRectangle
            if (Test-BadRect $mr) { break }
            [LineBg]::ClickClient($h, [int]($mr.X + $mr.Width / 2 - $o.X), [int]($mr.Y + $mr.Height / 2 - $o.Y))
            for ($i = 0; $i -lt 8 -and -not $menu; $i++) {
                Start-Sleep -Milliseconds 250; $menu = Get-LineTop "LcContextMenu"
                if (@(Get-LinePopups $refs).Count) { break }
            }
            $stray = Test-StrayPopup $refs "打開檔案清單"
            if ($stray) { break }
            $jump = (-not $front0 -and [LineBg]::GetForegroundWindow() -eq $h)
            if ($jump) { break }
            if ($menu) { break }
        }
    } finally {
        # 12/22 真機（逐步記錄查到）：選單開著時送失去焦點（FakeBlur），LINE 會把選單收掉 → 抓到的選單元件變空的，
        # 回「選單裡沒有『文件』」（12/19 起每天的檔案全部存不到）。選單有出現就先不送，留到 Close-Menus（點完或關掉選單）再送。
        if ($menu) { $script:PendingBlur = $h }
        elseif ([LineBg]::GetForegroundWindow() -ne $h) { [LineBg]::FakeBlur($h) }
    }
    if ($stray) { Close-Menus; return $stray }
    if ($jump) {
        Close-Menus
        if ([LineBg]::LastInputTick() -eq $tick0) { return $UNSAFE }
        $script:Jumped = $true; return $BUSY
    }
    if (-not $menu) { Start-Sleep -Milliseconds 1500; Close-Menus; return "「更多」選單沒有出現" }   # 晚一點才出現的也關掉
    $mh = [IntPtr]$menu.Current.NativeWindowHandle
    $items = @($menu.FindAll($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "LcContextMenuItem"))))
    $item = @($items | Where-Object { $FileItemNames -ccontains $_.Current.Name })
    if ($item.Count -ne 1) {
        # 12/22 加：找不到時把選單裡每一項的名稱、類別記下來（LINE 改了選單結構時才查得到原因）
        $seen = @($menu.FindAll($Scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) |
            ForEach-Object { $(if ($_.Current.Name) { $_.Current.Name } else { "（無名）" }) + "/" + $_.Current.ClassName }) -join "、"
        $seen = "選單還在=" + [LineBg]::IsWindowVisible($mh) + "，共" + @($items).Count + "項：" + $seen
        Close-Menus; return "選單裡沒有「文件」（選單項目：$seen）"
    }
    $holdOff = Test-FilesBusy $main   # 點「文件」之前再看一次（清單視窗一打開就會蓋到最前面）
    if ($holdOff) { Close-Menus; return $holdOff }
    $viewer = $null; $invoked = $false; $invokeErr = $null
    foreach ($k in 1, 2) {
        if ($invoked) {
            # Invoke 只做一次（12/16 第三輪審查）：第二輪只多等一下（LINE 慢），不再觸發
        } else {
            if ($k -eq 2) {   # 第二輪動手之前再看一次老闆（第一輪等了將近 5 秒，他可能回來了）
                $holdOff = Test-FilesBusy $main
                if ($holdOff) { Close-Menus; return $holdOff }
            }
            if ([LineBg]::GetForegroundWindow() -eq $mh) {
                # 12/16 真機（實際跑一輪時查到）：LINE 握有搶前景的權限時（例如老闆最後一次操作是在 LINE 上），選單一出現就變成
                # 作用中的視窗。這時背景送的滑鼠訊息（移動、點擊；SendMessage、PostMessage 都試過）選單完全不理，「文件」點不開。
                # 選單已經自己跑到最前面＝LINE 本來就能搶前景，UIA Invoke 不會讓它多出權限（檔案清單視窗本來也會跳到最前面），
                # 所以只有這種情況改用 UIA Invoke 觸發「文件」這一項：直接指定那個元件，不會點到「举报」「屏蔽」「退出群」。
                $invoked = $true; $script:FileVia = "invoke"
                try { $item[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() } catch { $invokeErr = $_.Exception.Message }
            } else {
                $ir = $item[0].Current.BoundingRectangle
                $ix = [int]($ir.X + $ir.Width / 2); $iy = [int]($ir.Y + $ir.Height / 2)
                if (-not (Test-OnlyInside $ix $iy $ir $items $item[0].Current.Name)) { Close-Menus; return "選單「文件」的位置不安全（可能點到別的項目），不點" }
                [LineBg]::ClickScreen($mh, $ix, $iy); $script:FileVia = "click"
            }
        }
        for ($i = 0; $i -lt 12 -and -not $viewer; $i++) {
            Start-Sleep -Milliseconds 400; $viewer = Get-LineTop "ContentViewerWindow"
            if (@(Get-LinePopups $refs).Count) { break }
        }
        $stray = Test-StrayPopup $refs "打開檔案清單"
        if ($stray) { Close-Menus; Close-FileViewer; return $stray }   # 清單已經開了也關掉；晚到的由 line_sweep.py 叫 filesclose 再關
        if ($viewer -or -not (Get-LineTop "LcContextMenu")) { break }   # 選單自己關了（點到了別的東西）就不再點
    }
    Close-Menus
    if (-not $viewer) {
        if ($invokeErr) { return "檔案清單視窗沒有出現（UIA Invoke「文件」失敗：$invokeErr）" }
        return "檔案清單視窗沒有出現"
    }
    return $viewer
}

function Test-FilesBusy($main) {
    # files：檔案清單視窗一打開就會蓋到最前面，所以老闆要閒置 -MinIdleSec 秒以上、也沒在用 LINE 才點。回傳錯誤訊息，可以點回 $null。
    # 12/16 第二輪審查：以前只有 line_sweep.py 在檔案階段開始前看一次閒置，換下一個聊天室、點「更多」「文件」之前都沒再看。
    if ($MinIdleSec -gt 0 -and [LineBg]::IdleSeconds() -lt $MinIdleSec) { return $ACTIVE }
    if (Test-UserOnLine $main) { return $BUSY }
    return $null
}

function Get-FilesError([string]$err) {
    # files 模式失敗的結果：busy＝老闆在用（停下、不算失敗）、unsafe＝LINE 被我們叫到前景（整輪停下、算出錯）、
    # skip＝清單裡找不到／同名／捲不到（沒點，line_sweep.py 這次跳過、不算失敗）、jumped＝分不出是誰把 LINE 叫到前景
    # BG-SPEC-5：動手前有 LINE 提示框開著、老闆閒置不夠久＝busy；途中冒出提示框（已關掉）＝skip；popupClosed＝動手前關掉了幾個
    return [ordered]@{ ok = $false; error = $err; busy = ($err -eq $BUSY -or $err -eq $ACTIVE -or $err -eq $POPUP_BUSY); unsafe = ($err -eq $UNSAFE);
                       skip = ($err -match $SKIP_RE); jumped = [bool]$script:Jumped; popupClosed = [int]$script:PopupClosed }
}

function Test-OnlyInside([int]$X, [int]$Y, $Rect, $Items, [string]$Want) {
    # 點的位置在 Rect 裡、離四邊 8 像素以上，而且不落在任何其他選單項目裡
    if (Test-BadRect $Rect) { return $false }
    if (-not ($X -gt $Rect.X + 8 -and $X -lt $Rect.X + $Rect.Width - 8 -and $Y -gt $Rect.Y + 8 -and $Y -lt $Rect.Y + $Rect.Height - 8)) { return $false }
    foreach ($e in $Items) {
        if ($e.Current.Name -ceq $Want) { continue }
        $r = $e.Current.BoundingRectangle
        if ($X -ge $r.X -and $X -le $r.X + $r.Width -and $Y -ge $r.Y -and $Y -le $r.Y + $r.Height) { return $false }
    }
    return $true
}

function Close-Menus {
    # 「更多」選單還開著（打開了但找不到「文件」、或之後的步驟失敗）：送 WM_CLOSE 關掉，選單裡有「退出群」「举报」，不留在畫面上
    $m = Get-LineTop "LcContextMenu"
    if ($m) { [LineBg]::Close([IntPtr]$m.Current.NativeWindowHandle); Start-Sleep -Milliseconds 300 }
    if ($script:PendingBlur) {   # 打開選單時延後的失去焦點（見 Open-FileViewer）
        if ([LineBg]::GetForegroundWindow() -ne $script:PendingBlur) { [LineBg]::FakeBlur($script:PendingBlur) }
        $script:PendingBlur = $null
    }
}

function Get-SaveDialog {
    foreach ($class in "ContentViewerWindow", "AllInOneWindow") {
        $w = Get-LineTop $class
        if ($w) {
            $d = $w.FindFirst($Scope::Children, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "#32770")))
            if ($d) { return [IntPtr]$d.Current.NativeWindowHandle }
        }
    }
    return [IntPtr]::Zero
}

# ── msg：處理一則語音或圖片訊息 ─────────────────────────────────────

function Test-BadRect($r) {
    # UIA 給的位置不能用（空的、無限大、高度 0）：這種列排不出上下順序
    return ($r.IsEmpty -or [double]::IsInfinity($r.Y) -or [double]::IsNaN($r.Y) -or $r.Height -le 0)
}

function Find-MsgRow($list) {
    # 這個聊天室目前載入的訊息列裡，符合種類、時間的，從下面數第 Nth 則。
    # 語音不先用秒數篩（line_sweep.py 的 Nth 也是同分鐘的語音全部都算），選到之後才用 Test-RowSecs 核對。
    # 符合的列裡有任何一列讀不到位置就不猜（bad）：排不出順序，數第幾則可能數錯。
    $tcond = New-Object System.Windows.Automation.PropertyCondition($UIA::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)
    $rows = @()
    foreach ($t in $list.FindAll($Scope::Children, $tcond)) { if (Test-MsgRow $t.Current.Name $Kind $Clock) { $rows += $t } }
    foreach ($t in $rows) { if (Test-BadRect $t.Current.BoundingRectangle) { return @{ row = $null; bad = $true; count = $rows.Count } } }
    $rows = @($rows | Sort-Object { $_.Current.BoundingRectangle.Y })
    if ($rows.Count -le $Nth) { return @{ row = $null; bad = $false; count = $rows.Count } }
    return @{ row = $rows[$rows.Count - 1 - $Nth]; bad = $false; count = $rows.Count }
}

function Get-TimeLeft { return ($script:Deadline - (Get-Date)).TotalSeconds }

function Test-RowSame($row, $r0, $o0, [IntPtr]$h) {
    # 第二下之前重讀那則的位置（UIA）：跟第一下時比，上下左右動了超過 2 像素（例如新訊息進來、自動捲動）就不點
    try { $r = $row.Current.BoundingRectangle } catch { return $false }
    if (Test-BadRect $r) { return $false }
    $o = [LineBg]::Origin($h)
    return ([Math]::Abs($r.X - $r0.X) -le 2 -and [Math]::Abs($r.Y - $r0.Y) -le 2 -and $o.X -eq $o0.X -and $o.Y -eq $o0.Y)
}

function Wait-SaveResult($dirs, $snap, $dlg0, [int]$waitSec, [uint32]$tick, [bool]$front0, $main, $pop0 = @(), [IntPtr[]]$refs = $null) {
    # 點了「保存」之後等結果。state：
    #   saved（大小對的檔案出現）、other（有新檔案但大小不對）、dialog（冒出我們點出來的對話框，已取消）、none（什麼都沒有）、
    #   busy（老闆點完之後碰過電腦、正在用 LINE：新冒出的對話框可能是他開的，不碰）、
    #   unsafe（這半秒內老闆沒碰電腦，LINE 卻跳到前景＝背景點擊失效）、
    #   expired（BG-SPEC-5：冒出點之前沒有的 LINE 提示框，已經關掉；pop＝Close-NewPopups 的結果）。
    # tick：點之前最後一次真實輸入的時間戳記；front0：點之前 LINE 是不是本來就在前景（是的話不看前景變化）。
    # pop0：點之前就開著的提示框；refs：認提示框用的視窗（LINE 主視窗）。沒給 refs 不看提示框。
    # 12/16 第二輪審查：LINE 跳到前景、但那半秒內有人碰電腦（例如老闆正在別的程式連續打字）分不出是誰弄的：
    # 點完 2 秒內發生的另外標 jumped＝true（line_sweep.py 記次數，一天 2 次就當成背景操作失效），不再每 30 分鐘重來。
    $deadline = (Get-Date).AddSeconds($waitSec); $settle = $null; $last = $null; $prev = $tick; $clickAt = Get-Date
    while ($true) {
        Start-Sleep -Milliseconds 500
        # BG-SPEC-5：每一輪「先」看提示框（12/16 真機「此内容已过期」一出現就搶前景）：馬上關掉（關不掉再送一次），不再看前景、
        # 不判 unsafe（原因已知，不是背景點擊失效）
        if ($refs) {
            $pop = Close-NewPopups $refs $pop0
            if ($pop) { return @{ state = "expired"; files = (Get-NewFiles $dirs $snap); pop = $pop } }
        }
        $now = [LineBg]::LastInputTick()
        $new = Get-NewFiles $dirs $snap
        if ($new.Count) {
            if ($ExpectSize -gt 0) {
                $hit = @($new | Where-Object { $_.Length -eq $ExpectSize })
                if ($hit.Count) { return @{ state = "saved"; files = $new; saved = $hit[0] } }
            } else {
                # 不檢查大小：等檔案大小連續兩次一樣（寫完了）
                $sizes = ($new | ForEach-Object { "$($_.FullName)=$($_.Length)" }) -join "|"
                if ($sizes -eq $last -and @($new | Where-Object { $_.Length -gt 0 }).Count) { return @{ state = "saved"; files = $new; saved = @($new | Where-Object { $_.Length -gt 0 })[0] } }
                $last = $sizes
            }
        }
        $pids = Get-LinePids
        if (@([LineBg]::Dialogs($pids) | Where-Object { $dlg0 -notcontains $_ }).Count) {
            if ($now -ne $tick -and (Test-UserOnLine $main)) { return @{ state = "busy"; files = $new } }
            Close-NewDialogs $pids $dlg0 | Out-Null
            return @{ state = "dialog"; files = (Get-NewFiles $dirs $snap) }
        }
        if (-not $front0 -and (Test-OwnedByLine ([LineBg]::GetForegroundWindow()))) {
            if ($now -eq $prev) { return @{ state = "unsafe"; files = $new } }
            # 這半秒內有人碰電腦：多半是老闆自己切到 LINE；點完 2 秒內的分不出來，標 jumped
            return @{ state = "busy"; files = $new; jumped = (((Get-Date) - $clickAt).TotalSeconds -lt 1.8) }
        }
        $prev = $now
        if ($new.Count) {
            if (-not $settle) { $settle = (Get-Date).AddSeconds(10) }   # 有新檔案了：等它寫完（最多 10 秒），不會再點第二下
            if ((Get-Date) -gt $settle) { return @{ state = "other"; files = $new } }
        } elseif ((Get-Date) -gt $deadline) {
            return @{ state = "none"; files = @() }
        }
    }
}

# ── msg 新找法（BG-SPEC-4）：已載入的列＋日期分隔列，一頁一頁往上找 ─────────────────
# 為什麼（12/16 06:00 那輪）：訊息多的群組、目標是 8～22 小時前的圖，舊找法（每次往上 3 格、最多 40 次＝120 格≈6,000 像素）
# 30 個都「找不到這則訊息」，每個花 40～60 秒，那一輪碰到 1 小時上限、檔案那段沒輪到。
# 主持人 12/16 06:52 唯讀量到（不要再碰 LINE 去量）：
#   - 訊息區 LcListView 的子元素不只畫面上那幾列：可見範圍上方約 6,000 像素、下方幾百像素已載入的列都讀得到
#     （IsOffscreen 對畫面外的列也是 False，不能用）；子元素全部是 Text（訊息列、日期分隔列都是）。
#   - 日期分隔列：名稱就是日期（例如「2026年12月15日」，昨天也是完整日期），高 45 像素，在那天第一則訊息上面。
#   - 滾輪一次送很多格 LINE 只吃一點點：每次最多 15 格、間隔約 250 毫秒；每格約 50.7 像素，會隨滾輪設定、縮放改變。
# 做法：
#   1. 先確認停在聊天室最底（往下捲，最下面那列不動了；沒動先等 1.2 秒再送一小段確認）。
#   2. 一頁一頁往上：每頁一次 FindAll 讀全部已載入的列，跟讀過的接起來（Find-Overlap：要接得上、中間沒有缺口；接不上就往回捲一半重來），
#      所以「從聊天室最底到目前最上面」每一列都記得，日期列捲出已載入的範圍也記得（目標常在它那天的日期列下面好幾萬像素，
#      只看同一次讀到的列，日期列和目標不會同時讀得到）。
#   3. 日期列切出每一天的範圍（Get-DateVerdict）：在目標那天的範圍裡找同種類、同一分鐘（24 小時制）的訊息列，從下面數第 NthExact 則。
#      還沒看到任何日期列時，最底下那段當成 -NewestDate 那天（只在 -NewestDate＝今天時）。日期列順序不對、沒有日期列隔開時間卻倒退、
#      翻了 3 頁超過 2 萬像素還一條認得的日期列都沒有、捲到頂還沒看過認得的日期列、目標那天一路到最底卻比 -NewestDate 舊：
#      認不出日期，確認捲回最底後改走舊找法（捲不回最底就不猜、回 skip）。
#   4. 找到後捲到那一列完整看得到（Show-Row），重讀時還接得上（同一列）才交給後面點「保存」的流程（不變）。
#      找不到（skip）時用剩下的時間捲回最底（同聊天室下一則不用從很上面捲回來）。
# 只讀 UIA、只送滾輪（PostMessage），不點任何東西、不用 SetValue／Invoke／SetFocus。每一段捲動之前都看老闆有沒有切到 LINE、剩的時間。

function New-DateOrNull([int]$Y, [int]$M, [int]$D) {
    if ($Y -lt 2000 -or $Y -gt 2100 -or $M -lt 1 -or $M -gt 12 -or $D -lt 1 -or $D -gt [datetime]::DaysInMonth($Y, $M)) { return $null }
    return (New-Object DateTime -ArgumentList $Y, $M, $D)
}

function ConvertFrom-DateRow([string]$Name, [datetime]$Today) {
    # 日期分隔列的名稱 → 那一天（只有日期）；不是日期列回 $null。整個名稱都要是日期（訊息列有寄件人、時間那些段，不會被當成日期列）。
    # 真機看過「2026年12月15日」（昨天也是完整日期）。還沒看過、先認起來的寫法：「M月D日」（年份用今年，算出來在未來就用去年）、
    # 「今天」「昨天」、「星期X／週X／周X」（最近 7 天內那天；跟今天同一個星期幾＝今天）、「YYYY/M/D」「YYYY-M-D」「YYYY.M.D」；
    # 後面可以接星期（「 星期二」「(二)」）或空白。
    $s = "$Name".Trim()
    if (-not $s) { return $null }
    $Today = $Today.Date
    $wd = '(?:\s*(?:[(（]\s*(?:星期|週|周|禮拜|礼拜)?[一二三四五六日天]\s*[)）]|(?:星期|週|周|禮拜|礼拜)[一二三四五六日天]))?\s*$'
    $m = [regex]::Match($s, '^([0-9]{4})\s*年\s*([0-9]{1,2})\s*月\s*([0-9]{1,2})\s*日' + $wd)
    if ($m.Success) { return (New-DateOrNull $m.Groups[1].Value $m.Groups[2].Value $m.Groups[3].Value) }
    $m = [regex]::Match($s, '^([0-9]{4})([/.-])([0-9]{1,2})\2([0-9]{1,2})' + $wd)
    if ($m.Success) { return (New-DateOrNull $m.Groups[1].Value $m.Groups[3].Value $m.Groups[4].Value) }
    $m = [regex]::Match($s, '^([0-9]{1,2})\s*月\s*([0-9]{1,2})\s*日' + $wd)
    if ($m.Success) {
        $d = New-DateOrNull $Today.Year $m.Groups[1].Value $m.Groups[2].Value
        if ($null -eq $d -or $d -gt $Today) { $d = New-DateOrNull ($Today.Year - 1) $m.Groups[1].Value $m.Groups[2].Value }
        return $d
    }
    if ($s -match ('^今天' + $wd)) { return $Today }
    if ($s -match ('^昨天' + $wd)) { return $Today.AddDays(-1) }
    $m = [regex]::Match($s, '^(?:星期|週|周|禮拜|礼拜)([一二三四五六日天])\s*$')
    if ($m.Success) {
        $want = "日一二三四五六".IndexOf($m.Groups[1].Value)
        if ($want -lt 0) { $want = 0 }   # 「天」＝星期日
        return $Today.AddDays(-((([int]$Today.DayOfWeek) - $want + 7) % 7))
    }
    return $null
}

function Get-Minute24([string]$Text) {
    # 時間段 → 一天裡的第幾分鐘（0～1439）；不是時間回 -1。「上午/下午 H:MM」是 12 小時制（上午 12 點＝0 點、下午 12 點＝中午）；
    # 也認 24 小時制「14:04」和「上午 0:05」（同 Test-ClockText）。
    $m = [regex]::Match("$Text".Trim(), '^(上午|下午)?\s*([0-9]{1,2}):([0-9]{2})$')
    if (-not $m.Success) { return -1 }
    $h = [int]$m.Groups[2].Value; $mm = [int]$m.Groups[3].Value
    if ($h -gt 23 -or $mm -gt 59) { return -1 }
    if ($m.Groups[1].Value -eq "上午" -and $h -eq 12) { $h = 0 }
    elseif ($m.Groups[1].Value -eq "下午" -and $h -lt 12) { $h += 12 }
    return $h * 60 + $mm
}

function Get-RowKey([string]$Name) {
    # 比對「是不是同一列」用的名稱：拿掉「已读／已讀」那段（自己傳的訊息在找的途中可能被讀，名稱會多這段）
    return ((@("$Name" -split ', ') | Where-Object { $_ -notmatch '^(已读|已讀)' }) -join ', ')
}

function Get-RowInfo([string]$Name, [string]$Kind, [datetime]$Today) {
    # 一列的分類：日期列 type＝"date"（date＝那天）、訊息列 type＝"msg"（min＝24 小時制第幾分鐘；kind＝是不是要找的種類）、其他 "other"。
    # 訊息列：從後面往前第一個是時間的段（後面可能還有「已读」），種類段要在它前面（同 Test-MsgRow，種類段不一定是第 2 段）。
    $key = Get-RowKey $Name
    $d = ConvertFrom-DateRow $Name $Today
    if ($null -ne $d) { return @{ type = "date"; date = $d; min = -1; kind = $false; key = $key } }
    $parts = @("$Name" -split ', ')
    $kindRe = if ($Kind -eq "voice") { '^(语音消息|語音訊息|语音|語音)$' } else { '^(图片|圖片|照片)$' }   # 同 Test-MsgRow
    # 12/22：繁中介面的圖片訊息叫「照片」（簡中「图片」）；只認「图片／圖片」時繁中介面一則都找不到（「那天那分鐘的只有 0 則」）
    for ($j = $parts.Count - 1; $j -ge 1; $j--) {
        $min = Get-Minute24 $parts[$j]
        if ($min -lt 0) { continue }
        $isKind = $false
        for ($i = 0; $i -lt $j; $i++) { if ($parts[$i] -match $kindRe) { $isKind = $true; break } }
        return @{ type = "msg"; date = $null; min = $min; kind = $isKind; key = $key }
    }
    return @{ type = "other"; date = $null; min = -1; kind = $false; key = $key }
}

function Read-ListRows($List, [string]$Kind, [datetime]$Today) {
    # 一次 FindAll 讀訊息區全部已載入的列，分類、照 Y 由上到下排。回傳 @{ rows; bad; error }。
    # UIA 一時讀不到（FindAll 或讀 Current 丟例外；12/16 真機看過「无法识别的错误」）：等 300 毫秒重讀，最多再讀 2 次，還是不行回 error。
    # Windows PowerShell 5.1 讀屬性時丟的例外會被吞掉、變成 $null（列剛好被 LINE 卸載）：也當成一時讀不到重讀，不能默默少一列
    # （少一列，數第幾則就會數錯）。日期列、訊息列讀不到位置（空的矩形）回 bad（排不出上下順序，不猜）；「其他」列讀不到位置就略過。
    $err = $null
    for ($try = 0; $try -lt 3; $try++) {
        if ($try) { Start-Sleep -Milliseconds 300 }
        try {
            $rows = New-Object System.Collections.ArrayList; $bad = $false
            foreach ($e in @($List.FindAll($Scope::Children, [System.Windows.Automation.Condition]::TrueCondition))) {
                $c = $e.Current
                if ($null -eq $c) { throw (New-Object System.InvalidOperationException -ArgumentList "UIA 讀不到這一列") }
                $name = $c.Name; $r = $c.BoundingRectangle
                if ($null -eq $name -or $null -eq $r) { throw (New-Object System.InvalidOperationException -ArgumentList "UIA 讀不到這一列") }
                $info = Get-RowInfo ([string]$name) $Kind $Today
                if (Test-BadRect $r) { if ($info.type -ne "other") { $bad = $true }; continue }
                $info.el = $e; $info.y = [double]$r.Y; $info.h = [double]$r.Height
                [void]$rows.Add($info)
            }
            return @{ rows = @($rows | Sort-Object { $_.y }); bad = $bad; error = $null }
        } catch { $err = $_.Exception.GetType().Name }
    }
    return @{ rows = @(); bad = $false; error = $err }
}

function Get-RangeVerdict($Rows, [int]$Start, [int]$End, [bool]$BelowDone, [bool]$TopDone, [int]$Minute, [int]$NthExact) {
    # 目標那天的範圍 $Rows[$Start..$End-1]：同種類、同一分鐘的訊息列，從下面數第 NthExact 則。
    # BelowDone：範圍下面讀到底了（下一條日期列、或聊天室最底）；不然要有一則晚超過 2 分鐘的訊息列，才算比目標新的都讀到了。
    # TopDone：範圍上面也讀到了（那天的日期列）；不然要最上面那則訊息早超過 2 分鐘，才算那一分鐘的都讀到了。
    $hits = @(); $later = $false; $topMin = -1
    for ($i = $Start; $i -lt $End; $i++) {
        $r = $Rows[$i]
        if ($r.type -ne "msg") { continue }
        if ($topMin -lt 0) { $topMin = $r.min }
        if ($r.min -eq $Minute -and $r.kind) { $hits += $i }
        elseif ($r.min -gt $Minute + 2) { $later = $true }
    }
    if (-not ($BelowDone -or $later)) { return @{ act = "down" } }
    if ($hits.Count -gt $NthExact) { return @{ act = "found"; idx = $hits[$hits.Count - 1 - $NthExact]; count = $hits.Count } }
    if ($TopDone -or ($topMin -ge 0 -and $topMin -lt $Minute - 2)) { return @{ act = "skip"; why = "那天那分鐘的只有 $($hits.Count) 則" } }
    return @{ act = "up" }
}

function Get-DateVerdict($Rows, [datetime]$Day, [int]$Minute, [int]$NthExact, $Newest, [bool]$AtBottom, [int]$Pages, $Today = $null) {
    # 看讀過的列（$Rows：上 → 下、中間沒有缺口；AtBottom＝最下面那列就是聊天室最底）決定下一步：
    #   found（idx＝目標在 $Rows 第幾列）、up（往上翻一頁）、down（比目標新的列可能還沒讀到）、skip（why：不猜）、
    #   fallback（why：認不出日期，改走舊找法）。Today：line_ui.ps1 自己的今天（-NewestDate 那條捷徑只在它等於今天時用）。
    $n = $Rows.Count; $seps = New-Object System.Collections.ArrayList; $height = 0.0; $peak = -1
    for ($i = 0; $i -lt $n; $i++) {
        $r = $Rows[$i]; $height += $r.h
        if ($r.type -eq "date") {
            if ($seps.Count -and $r.date -le $Rows[$seps[$seps.Count - 1]].date) { return @{ act = "fallback"; why = "日期列的順序不對（可能認錯日期）" } }
            [void]$seps.Add($i); $peak = -1
        } elseif ($r.type -eq "msg") {
            # 同一天裡時間只會往後：沒有日期列隔開、時間卻倒退超過 2 分鐘＝中間有認不出的日期列
            if ($peak -ge 0 -and $r.min -lt $peak - 2) { return @{ act = "fallback"; why = "沒有日期列隔開、時間卻倒退（可能有認不出的日期列）" } }
            if ($r.min -gt $peak) { $peak = $r.min }
        }
    }
    $day0 = $Day.Date; $tSep = -1; $older = $false
    foreach ($i in $seps) { if ($Rows[$i].date -eq $day0) { $tSep = $i } elseif ($Rows[$i].date -lt $day0) { $older = $true } }
    if ($tSep -ge 0) {
        # 目標那天：從那條日期列到下一條（較新的）日期列之間；下一條還沒讀到就到讀過的最底
        $end = $n; $next = $false
        foreach ($i in $seps) { if ($i -gt $tSep) { $end = $i; $next = $true; break } }
        # 12/16 審查：目標那天一路到聊天室最底、-NewestDate 卻比那天新＝下面一定有較新那天的日期列、只是寫法認不出
        # （跨日時間又沒倒退超過 2 分鐘就抓不到）；照算會把隔天同一分鐘的列也數進來 → 認不出日期，改走舊找法
        if (-not $next -and $AtBottom -and $null -ne $Newest -and $Newest.Date -gt $day0) {
            return @{ act = "fallback"; why = "目標那天一路到最底，最底下卻應該是更新的那天（較新那天的日期列可能是認不出的寫法）" }
        }
        return (Get-RangeVerdict $Rows ($tSep + 1) $end ($next -or $AtBottom) $true $Minute $NthExact)
    }
    if ($older) { return @{ act = "skip"; why = "沒看到那天的日期列（有更舊的日期列，卻沒有那天的）" } }
    if ($seps.Count) { return @{ act = "up" } }   # 讀到的日期列都比目標新：在更上面
    # 還沒看到任何日期列：從聊天室最底一路讀上來的這段都是 -NewestDate 那天（整段都是今天就是這種）。
    # 12/16 審查：只在 -NewestDate 等於今天時才這樣當（今天之後不會再有更新的訊息）。-NewestDate 比今天舊（算計畫時這個聊天室
    # 今天還沒人講話）時，計畫之後才進來的今天的訊息可能多到把今天的日期列擠出已載入的範圍，最底下那段其實是今天：
    # 照 -NewestDate 那天去數，會選到差 24 小時的同一分鐘 → 一定要往上翻到看見認得的日期列。
    if ($null -ne $Newest -and $AtBottom -and $Newest.Date -ge $day0) {
        if ($Newest.Date -gt $day0) { return @{ act = "up" } }
        if ($null -eq $Today -or $Newest.Date -ne ([datetime]$Today).Date) { return @{ act = "up" } }
        return (Get-RangeVerdict $Rows 0 $n $true $false $Minute $NthExact)
    }
    if ($Pages -ge 3 -and $height -gt 20000) { return @{ act = "fallback"; why = "翻了 $Pages 頁、$([int]$height) 像素還沒看到認得的日期列" } }
    return @{ act = "up" }
}

function Test-Overlap($Known, $Rows, [int]$Off) {
    # 新讀到的列（$Rows[$i] 對到讀過的 $Known[$i + $Off]）重疊的部分名稱都一樣：回傳重疊幾列；有對不上的回 -1
    $same = 0
    for ($i = 0; $i -lt $Rows.Count; $i++) {
        $k = $i + $Off
        if ($k -lt 0 -or $k -ge $Known.Count) { continue }
        if ($Rows[$i].key -cne $Known[$k].key) { return -1 }
        $same++
    }
    return $same
}

function Find-Overlap($Known, $Rows, [int]$Anchor, $AnchorEl) {
    # 捲動之後新讀到的列接在讀過的哪裡：回傳 Off（$Rows[$i] ＝ $Known[$i + Off]），接不上回 $null。
    # 先用錨點（捲之前讀到的那一列的元件）現在的位置對：元件還讀得到、名稱沒變，新讀到的列裡同一個位置有同名的列，而且重疊的部分全部同名。
    # 錨點那列被 LINE 卸載過（讀不到、或元件換了別的內容）：改用名稱對，只有「剛好一種接法、重疊 2 列以上、重疊的部分全部同名」才算。
    if ($AnchorEl -and $Anchor -ge 0 -and $Anchor -lt $Known.Count) {
        $ay = $null
        try {
            $c = $AnchorEl.Current; $r = $c.BoundingRectangle
            if (-not (Test-BadRect $r) -and (Get-RowKey $c.Name) -ceq $Known[$Anchor].key) { $ay = $r.Y }
        } catch {}
        if ($null -ne $ay) {
            for ($j = 0; $j -lt $Rows.Count; $j++) {
                if ([Math]::Abs($Rows[$j].y - $ay) -le 2 -and $Rows[$j].key -ceq $Known[$Anchor].key) {
                    $off = $Anchor - $j
                    if ((Test-Overlap $Known $Rows $off) -ge 1) { return $off }
                }
            }
        }
    }
    $hits = @{}
    foreach ($p in @(@(0, ($Rows.Count - 1)) | Select-Object -Unique)) {
        for ($k = 0; $k -lt $Known.Count; $k++) {
            if ($Known[$k].key -cne $Rows[$p].key) { continue }
            $off = $k - $p
            if (-not $hits.ContainsKey($off) -and (Test-Overlap $Known $Rows $off) -ge 2) { $hits[$off] = $true }
        }
    }
    if ($hits.Count -eq 1) { return [int]@($hits.Keys)[0] }
    return $null
}

function Join-Rows($St, $Rows, [int]$Off) {
    # 新讀到的列接進讀過的清單（上面多出來的插在最前面、下面多出來的接在最後）；回傳上面多了幾列
    $known = $St.known
    $above = [Math]::Max(0, -$Off)
    if ($above) { $known.InsertRange(0, [object[]]@($Rows[0..($above - 1)])); $Off += $above }
    for ($i = 0; $i -lt $Rows.Count; $i++) { if ($i + $Off -ge $known.Count) { [void]$known.Add($Rows[$i]) } }
    $St.cur = $Rows; $St.off = $Off
    return $above
}

function Send-Wheel($St, [int]$Notches) {
    # 背景滾輪分段送：每次最多 15 格、間隔 250 毫秒（LINE 一次吃不了很多格）。正數＝往上（看較舊的訊息）。
    # 每一段之前都看老闆有沒有切到 LINE（回 "busy"）、剩的時間（回 "time"；平常剩不到 60 秒就停，
    # 找不到之後捲回最底那段用 $St.floor 秒，見 Find-ByDate）；送完回 $null。
    $left = $Notches
    $floor = if ($St.floor) { [double]$St.floor } else { 60.0 }
    while ($left -ne 0) {
        if (Test-UserOnLine $St.main) { return "busy" }
        if ((Get-TimeLeft) -lt $floor) { return "time" }
        $n = [Math]::Sign($left) * [Math]::Min(15, [Math]::Abs($left))
        [LineBg]::WheelScreen($St.h, $St.mx, $St.my, $n); $St.scrolled += $n; $left -= $n
        Start-Sleep -Milliseconds 250
    }
    return $null
}

function Sync-List($St, [int]$Anchor, $AnchorEl, [int]$Net, [bool]$Learn = $true) {
    # 捲完重讀、接上讀過的列。回傳 @{ err＝$null 或 "uia"／"bad"／"lost"（接不上）; moved＝內容實際往下移了幾像素（量不到是 $null）;
    # added＝上面多讀到幾列 }。Net：這次一共送了幾格；Learn：拿這次移動校正每格幾像素。
    # 捲到底／到頂時只移了一部分，算出來每格的像素會太小（下一頁就送太多格、捲過頭）：捲到底那段不校正，
    # 比原本估的少四成以上的也不採用（滾輪加速、設定改大照樣採用）。
    $read = Read-ListRows $St.list $St.kind $St.today
    if ($read.error) { return @{ err = "uia" } }
    if ($read.bad) { return @{ err = "bad" } }
    $rows = $read.rows
    if (-not $rows.Count) { return @{ err = "lost" } }
    $off = Find-Overlap $St.known $rows $Anchor $AnchorEl
    if ($null -eq $off) { return @{ err = "lost" } }
    $moved = $null
    for ($i = 0; $i -lt $rows.Count -and $null -eq $moved; $i++) {
        $k = $i + $off; $p = $k - $St.off
        if ($k -ge 0 -and $k -lt $St.known.Count -and $p -ge 0 -and $p -lt $St.cur.Count) { $moved = $rows[$i].y - $St.cur[$p].y }
    }
    if ($Learn -and $null -ne $moved -and [Math]::Abs($moved) -gt 5 -and $Net -ne 0) { Update-Ppn $St ([Math]::Abs($moved / $Net)) }
    $added = Join-Rows $St $rows $off
    return @{ err = $null; moved = $moved; added = $added }
}

function Update-Ppn($St, [double]$Est) {
    # 拿實際移動距離校正每格幾像素。12/16 審查：移得比目前的估計少很多＝多半是卡在等 LINE 載入（捲到已載入的頂端／底端），
    # 不是每格變小：還沒校正過的少一半以上、校正過的少四成以上都不採用（以前第一頁卡住時會估成每格 1 像素，下一頁送 4,000 多格、
    # 連續捲一分半鐘）。採用的也限制在每格 20～250 像素（真機約 50.7），一頁送的格數就不會離譜。
    $min = if ($St.calibrated) { 0.6 } else { 0.5 }
    if ($Est -lt $St.ppn * $min) { return }
    $St.ppn = [Math]::Max(20.0, [Math]::Min(250.0, $Est)); $St.calibrated = $true
}

function Move-List($St, [double]$Pixels, [int]$Wait = 600, [bool]$Learn = $true) {
    # 讓訊息區的內容移動約 $Pixels 像素（正數＝往下移＝看到更舊的訊息），移完等 $Wait 毫秒讓 LINE 載入，再重讀、接上讀過的列。
    # 錨點：往下移用目前最上面那列、往上移用最下面那列（移完還會在已載入的範圍裡）。
    # 還不知道每格幾像素時（第一次往上翻），先送 15 格、量錨點移了多少再送剩下的，免得一次捲過頭、中間的列沒讀到。
    $cur = $St.cur
    $ai = if ($Pixels -gt 0) { 0 } else { $cur.Count - 1 }
    $a = $cur[$ai]; $anchor = $ai + $St.off
    $n = [int][Math]::Round($Pixels / $St.ppn)
    if ($n -eq 0) { $n = [int][Math]::Sign($Pixels) }
    $sent = 0
    if ($Learn -and -not $St.calibrated -and $n -gt 15) {
        $sent = 15 * [Math]::Sign($n)
        $e = Send-Wheel $St $sent
        if ($e) { return @{ err = $e; notches = $sent } }
        Start-Sleep -Milliseconds 300
        $mv = $null
        try { $r = $a.el.Current.BoundingRectangle; if (-not (Test-BadRect $r)) { $mv = $r.Y - $a.y } } catch {}
        if ($null -ne $mv -and [Math]::Abs($mv) -gt 5) {
            Update-Ppn $St ([Math]::Abs($mv) / 15)   # 移太少（卡在等載入）不採用：照原本的估計送剩下的
            $n = $sent + [int][Math]::Round(($Pixels - $mv) / $St.ppn)
        }
    }
    if ($n -ne $sent) {
        $e = Send-Wheel $St ($n - $sent)
        if ($e) { return @{ err = $e; notches = $n } }
    }
    Start-Sleep -Milliseconds $Wait
    $s = Sync-List $St $anchor $a.el $n $Learn
    $s.notches = $n
    return $s
}

function Repair-List($St, [int]$Notches, [bool]$Learn = $true) {
    # 捲過頭、接不上讀過的列（中間的列可能沒讀到）：往回捲一半再讀，最多 3 次（BG-SPEC-4「把距離減半重來」）。
    # 錨點那列已經被卸載過，只能用名稱對（Find-Overlap 第二種）。
    $net = $Notches
    for ($t = 0; $t -lt 3; $t++) {
        $back = [int][Math]::Truncate($net / 2)
        if ($back -eq 0) { break }
        $e = Send-Wheel $St (-$back)
        if ($e) { return @{ err = $e } }
        $net -= $back
        Start-Sleep -Milliseconds 600
        $s = Sync-List $St -1 $null $net $Learn
        if ($s.err -ne "lost") { $s.notches = $net; return $s }
    }
    return @{ err = "lost" }
}

function Move-ListBottom($St) {
    # 確認停在聊天室最底：往下捲（第一次 15 格，還在動就每次 45 格），最下面那列不動了＝到底。回傳 $null 或錯誤代碼。
    # 開聊天室後現有那段（每次 -60 格）LINE 一次只吃一點點，可能還沒到底；新找法往上翻過頭、要改走舊找法時也用這個捲回最底。
    # 12/16 審查：只等 300 毫秒沒動就當成到底，停在半路（例如打開時停在未讀那裡、LINE 還在載入較新的列）會被當成最底，
    # 比目標新、同一分鐘的列沒讀到，數第幾則就數錯。改成跟「到頂」一樣：沒動先等 1.2 秒、再送一小段，
    # 還是沒動、下面也沒多讀到任何列，才算到底。
    $n = 15; $check = $false
    for ($i = 0; $i -lt 300; $i++) {
        $count = $St.known.Count
        $mv = Move-List $St (-$n * $St.ppn) 300 $false   # 捲到底那下只移一部分：不拿來校正每格幾像素
        if ($mv.err -eq "lost") { $mv = Repair-List $St $mv.notches $false }
        if ($mv.err) { return $mv.err }
        $below = $St.known.Count - $count - [int]$mv.added   # 下面多讀到幾列
        if ($null -ne $mv.moved -and [Math]::Abs($mv.moved) -lt 1 -and $below -le 0) {
            if ($check) { $St.atBottom = $true; return $null }
            Start-Sleep -Milliseconds 1200   # 沒動：LINE 可能還在載入較新的列，等一下再送一小段確認
            $check = $true; $n = 15
            continue
        }
        $check = $false; $n = 45
    }
    return "捲不到聊天室最底"
}

function Step-PageUp($St) {
    # 往上翻一頁：讓目前最上面那列移到可見範圍下緣附近（留 200 像素＋一成的餘裕：每格幾像素估不準時不會捲過頭），最多 8,000 像素。
    # 回傳 $null（翻好了）或錯誤代碼。翻完畫面沒動、等 1.2 秒也沒讀到更舊的列＝到頂（"top"）。
    $span = $St.bottom - $St.cur[0].y
    $dist = [Math]::Min(8000, $span - 200 - $span * 0.1)
    if ($dist -lt $St.ppn) { $dist = $St.ppn }
    $mv = Move-List $St $dist 600
    if ($mv.err -eq "lost") { $mv = Repair-List $St $mv.notches }
    if ($mv.err) { return $mv.err }
    $St.pages++
    if ($mv.added -gt 0) { return $null }
    Start-Sleep -Milliseconds 1200   # 沒讀到更舊的列：LINE 可能還在載入，等一下再讀一次
    $s = Sync-List $St $St.off $St.cur[0].el 0
    if ($s.err) { return $s.err }
    if ($s.added -eq 0 -and $null -ne $mv.moved -and [Math]::Abs($mv.moved) -lt 1) { return "top" }
    return $null
}

function Show-Row($St, [int]$Target) {
    # 找到的那一列（讀過的清單第 $Target 列）捲到完整看得到：照距離捲（同樣分段、每次 ≤15 格，一次最多 5,000 像素），
    # 每次捲完重讀、接得上（同一列）才算。回傳 @{ state = "found"; row＝UIA 元件 } 或 Get-SearchMiss 的結果。
    # 12/16 審查：以前固定最多 12 次（最後一次捲完也沒檢查），目標在它那天的日期列下面超過約 5.5 萬像素就放棄，時間還夠也一樣。
    # 改成照第一次算出的距離定次數（每 5,000 像素一次，再多 12 次對準），時間由 Send-Wheel 管（剩不到 60 秒就停）；
    # 每次捲完都會再檢查；連續 2 次捲了畫面都沒動就放棄。
    $max = 12; $stuck = 0
    for ($i = 0; ; $i++) {
        $cur = $St.cur; $j = $Target - $St.off; $mid = ($St.top + $St.bottom) / 2
        if ($j -ge 0 -and $j -lt $cur.Count) {
            $r = $cur[$j]
            # 比可見範圍還高的、已經完整看得到的：交給後面（太高的那邊會回「比可見範圍還高」）
            if ($r.h -gt ($St.bottom - $St.top) -or ($r.y -ge $St.top -and ($r.y + $r.h) -le $St.bottom)) { return @{ state = "found"; row = $r.el } }
            $d = ($r.y + $r.h / 2) - $mid
        } elseif ($j -ge $cur.Count) {
            $last = $cur[$cur.Count - 1]; $d = $last.y + $last.h - $mid + $St.known[$Target].h / 2
            for ($k = $cur.Count + $St.off; $k -lt $Target; $k++) { $d += $St.known[$k].h }
        } else {
            $d = $cur[0].y - $mid - $St.known[$Target].h / 2
            for ($k = $Target + 1; $k -lt $St.off; $k++) { $d -= $St.known[$k].h }
        }
        if ($i -eq 0) { $max = 12 + [int][Math]::Ceiling([Math]::Abs($d) / 5000) }
        if ($i -ge $max -or $stuck -ge 2) { break }
        $d = [Math]::Max(-5000, [Math]::Min(5000, $d))
        $mv = Move-List $St (-$d) $(if ([Math]::Abs($d) -gt 1500) { 600 } else { 300 })
        if ($mv.err -eq "lost") { $mv = Repair-List $St $mv.notches }
        if ($mv.err) { return (Get-SearchMiss $St $mv.err) }
        $Target += [int]$mv.added   # 上面多讀到的列插在清單最前面：目標在清單裡的位置跟著往後移
        if ($null -ne $mv.moved -and [Math]::Abs($mv.moved) -lt 1) { $stuck++ } else { $stuck = 0 }
    }
    return (Get-SearchMiss $St "這則一直沒有完整出現在畫面上")
}

function Get-MissText([string]$Why) {
    # 新找法停下的原因代碼 → 給人看的字（只有固定字和數字）
    switch ($Why) {
        "time" { return "這次時間不夠" }
        "uia" { return "無障礙介面（UIA）一時讀不到訊息清單，重讀 2 次還是不行" }
        "bad" { return "訊息列讀不到位置（無障礙介面給空的矩形），不猜是哪一則" }
        "lost" { return "捲動後接不上讀過的列（LINE 可能卸載了中間的列），不猜" }
        "empty" { return "訊息區一列都讀不到" }
        "top" { return "捲到最上面還是沒有那天的訊息" }
    }
    return $Why
}

function Get-SearchMiss($St, [string]$Why) {
    # 新找法停下：busy＝老闆切到 LINE；其他都是 skip（沒點，line_sweep.py 今天不再試），錯誤一律以「找不到這則訊息（新找法：」開頭
    if ($Why -eq "busy") { return @{ state = "busy" } }
    return @{ state = "skip"; why = "找不到這則訊息（新找法：$(Get-MissText $Why)；翻了 $($St.pages) 頁）" }
}

function Search-ByDate($St, [datetime]$Day, [int]$Minute, [int]$NthExact, $Newest, [int]$MaxPages) {
    $read = Read-ListRows $St.list $St.kind $St.today
    if ($read.error) { return (Get-SearchMiss $St "uia") }
    if ($read.bad) { return (Get-SearchMiss $St "bad") }
    if (-not $read.rows.Count) { return (Get-SearchMiss $St "empty") }
    [void]$St.known.AddRange([object[]]$read.rows); $St.cur = $read.rows; $St.off = 0
    $t0 = Get-TimeLeft
    $e = Move-ListBottom $St
    $St.bottomSec = [Math]::Max(0, [int][Math]::Round($t0 - (Get-TimeLeft)))   # 一開始捲回最底花了幾秒（line_sweep.py 看）
    if ($e) { return (Get-SearchMiss $St $e) }
    while ($true) {
        if (Test-UserOnLine $St.main) { return @{ state = "busy" } }
        if ((Get-TimeLeft) -lt 60) { return (Get-SearchMiss $St "time") }
        $v = Get-DateVerdict $St.known $Day $Minute $NthExact $Newest $St.atBottom $St.pages $St.today
        if ($v.act -eq "found") { return (Show-Row $St $v.idx) }
        if ($v.act -eq "fallback") { return @{ state = "fallback"; why = $v.why } }
        if ($v.act -eq "skip") { return (Get-SearchMiss $St $v.why) }
        # down：比目標新的同一分鐘列可能還沒讀到。從最底一路接上來（Move-ListBottom 確認過最底）就不會發生，保險起見不猜
        if ($v.act -eq "down") { return (Get-SearchMiss $St "比目標新、同一分鐘的訊息沒讀齊") }
        if ($St.pages -ge $MaxPages) { return (Get-SearchMiss $St "翻了 $MaxPages 頁還沒找到那天") }
        $e = Step-PageUp $St
        if ($e -eq "top" -and -not @($St.known | Where-Object { $_.type -eq "date" }).Count) {
            # 12/16 審查：聊天室最上面一定有日期列；捲到頂還一條認得的都沒看過＝日期列是認不出的寫法（跨日時間又剛好沒倒退）
            return @{ state = "fallback"; why = "捲到最上面還沒看到任何認得的日期列（可能是認不出的寫法）" }
        }
        if ($e) { return (Get-SearchMiss $St $e) }
    }
}

function Find-ByDate($List, $Main, $Lr, [string]$Kind, [datetime]$Day, [int]$Minute, [int]$NthExact, $Newest, [datetime]$Today, [int]$MaxPages) {
    # 新找法的入口。回傳 @{ state＝"found"（row＝那一列的 UIA 元件，已完整在可見範圍）／"skip"（why）／"busy"／
    #   "fallback"（why：認不出日期，已經確認捲回最底，改走舊找法）; pages＝往上翻了幾頁; scrolled＝送了幾格滾輪（往上為正）;
    #   bottomSec＝一開始捲回最底花了幾秒 }
    $St = @{ list = $List; main = $Main; h = $Main.hwnd; kind = $Kind; today = $Today.Date
             mx = [int]($Lr.X + $Lr.Width / 2); my = [int]($Lr.Y + $Lr.Height / 2)
             top = [double]$Lr.Y; bottom = [double]($Lr.Y + $Lr.Height)
             known = (New-Object System.Collections.ArrayList); cur = @(); off = 0; ppn = 50.0; calibrated = $false
             pages = 0; scrolled = 0; atBottom = $false; floor = 60; bottomSec = 0 }
    try { $r = Search-ByDate $St $Day $Minute $NthExact $Newest $MaxPages }
    catch {
        # 新找法自己出錯（不是 UIA 一時讀不到，那個已經當成 skip）：改走舊找法，fallback 只寫例外種類和行號（不寫內容）
        $r = @{ state = "fallback"; why = "新找法出錯（$($_.Exception.GetType().Name)，第 $($_.InvocationInfo.ScriptLineNumber) 行）" }
    }
    if ($r.state -eq "fallback" -and $St.cur.Count) {
        # 舊找法從最底開始找（新找法可能已經往上翻了好幾頁；現有那段每次 -60 格，LINE 只吃一點點，捲不回來）。
        # 12/16 審查：舊找法是「從已載入的列最下面往上數第 Nth 則」，不在最底就會少算比目標新的列、選到更舊的那則去按「保存」：
        # 一定要確認回到最底（Move-ListBottom 回 $null）才走舊找法；老闆切到 LINE 回 busy；其他錯誤、丟例外一律 skip（不猜）。
        $e = $null
        try { $e = Move-ListBottom $St } catch { $e = "出錯（$($_.Exception.GetType().Name)）" }
        if ($e -eq "busy") { $r = @{ state = "busy" } }
        elseif ($e) { $r = Get-SearchMiss $St "認不出日期、要改走舊找法，卻捲不回聊天室最底（$(Get-MissText $e)），不猜" }
    } elseif ($r.state -eq "skip" -and $St.cur.Count) {
        # 12/16 審查：找不到（skip）時聊天室常停在很上面，同聊天室下一則一開始光捲回最底就把時間用光（還被記成今天不再試）：
        # 用剩下的時間捲回最底（點「保存」要留的時間這時用不到，捲到剩 15 秒為止）；捲不回去也照樣回原本的 skip
        $St.floor = 15
        try { [void](Move-ListBottom $St) } catch {}
    }
    $r.pages = $St.pages; $r.scrolled = $St.scrolled; $r.bottomSec = $St.bottomSec
    return $r
}

function Skip-Msg([string]$why) { $res.skip = $true; $res.error = $why }   # 認不出是哪一則：沒點，line_sweep.py 今天不再試

function Resolve-SearchPopup([IntPtr[]]$Refs) {
    # BG-SPEC-5：找訊息途中冒出 LINE 提示框（不是點「保存」造成的）：關掉、回 skip（錯誤「找訊息途中冒出 LINE 提示框…」）；
    # 關不掉回 $POPUP_STUCK（不是 skip；line_sweep.py 整輪停下）。有提示框回 $true（$res 已經設好），沒有回 $false。
    # BG-SPEC-5 審查後：提示框開著時滾輪沒作用（會變成「找不到這則訊息」、今天不再試），它一出現又搶前景（老闆 5 分鐘內碰過電腦
    # 就會被當成「在用 LINE」→ busy、不關）。所以找訊息途中「老闆在用 LINE」之前、找不到要結束之前都先看它，原因寫對、也一定關掉。
    $pe = Test-StrayPopup $Refs "找訊息"
    if (-not $pe) { return $false }
    $res.error = $pe; $res.busy = $false; $res.skip = ($pe -ne $POPUP_STUCK)
    return $true
}

function Set-MsgExpired($Pop, [bool]$Front0) {
    # BG-SPEC-5：點了「保存」之後 LINE 跳出提示框（12/16 真機：「此内容已过期，无法加载。」），已經馬上關掉（Close-NewPopups，
    # 關不掉再送一次），呼叫端不點第二下。原因已知（不是背景點擊失效）：不判 unsafe。
    # 關掉後前景多半落在 LINE 主視窗（它的擁有者）：點之前 LINE 不在前景、現在在＝jumped（line_sweep.py 照現有規則記次數）。
    $res.expired = $true
    $res.jumped = (-not $Front0 -and (Test-OwnedByLine ([LineBg]::GetForegroundWindow())))
    $res.error = if ($Pop.left) { $EXPIRED_STUCK } else { $EXPIRED }
}

function Invoke-Msg {
    $main = Get-Main
    if ($main.error) { $res.error = $main.error; return }
    $h = $main.hwnd; $refs = [IntPtr[]]@($h)
    # BG-SPEC-5：動手前（開聊天室、點任何東西之前）已經有 LINE 提示框開著：老闆閒置 -PopupIdleSec 秒以上就關掉再繼續
    # （popupClosed），不到就不動（busy）；關不掉回錯誤
    $pe = Clear-OldPopups $refs
    if ($pe) { $res.error = $pe; $res.busy = ($pe -eq $POPUP_BUSY); return }
    if (Test-UserOnLine $main) { $res.error = $BUSY; $res.busy = $true; return }
    # BG-SPEC-5 審查後：可能已過期的圖（line_sweep.py 帶 -MinIdleSec）：老闆閒置不夠久就不動（點了會跳提示框、搶前景）
    if ($MinIdleSec -gt 0 -and [LineBg]::IdleSeconds() -lt $MinIdleSec) { $res.error = $RISKY_ACTIVE; return }
    if (@([LineBg]::Dialogs($main.pids)).Count) { $res.error = "LINE 有對話框開著（可能有人在用），不動"; return }
    if ([LineBg]::Blank([LineBg]::Capture($h))) { $res.error = "找不到電腦版 LINE 主視窗（截圖拍不到畫面，可能在別的虛擬桌面），不動"; return }
    # 開始時 LINE 是不是本來就在前景、最後一次真實輸入的時間（12/16 第二輪審查：開聊天室、捲動途中 LINE 跑到前景要抓得到）
    $lineFront0 = Test-OwnedByLine ([LineBg]::GetForegroundWindow()); $tick0 = [LineBg]::LastInputTick()
    # 12/16 起開聊天室不碰搜尋框（整支程式沒有 UIA SetValue）
    $err = Open-Chat $main $Name
    if ($err) {
        $res.error = $err; $res.stage = "open"; $res.jumped = [bool]$script:Jumped
        if ($err -eq $BUSY) { $res.busy = $true }
        elseif ($err -eq $UNSAFE) { $res.unsafe = $true }
        elseif ($err -match $SKIP_RE) { $res.skip = $true }   # 沒點：今天不再試、不算失敗
        return
    }
    $view = $main.root.FindFirst($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "ChatMessageView")))
    if (-not $view) { $res.error = "聊天室訊息區沒有出現"; $res.stage = "open"; return }
    $list = $view.FindFirst($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "LcListView")))
    if (-not $list) { $res.error = "聊天室訊息清單找不到"; $res.stage = "open"; return }
    $lr = $list.Current.BoundingRectangle; $o = [LineBg]::Origin($h)
    $mx = [int]($lr.X + $lr.Width / 2); $my = [int]($lr.Y + $lr.Height / 2); $lx = [int]($lr.X - $o.X); $ly = [int]($lr.Y - $o.Y)
    $secList = @($Secs -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })

    # 先捲到最底（最新），再往上找那則訊息；滾輪用 PostMessage（不動真滑鼠）。DiffCount 回 -1（視窗大小變了）算「有變」。
    # 12/16 第二輪審查：每捲一次前都看老闆有沒有切到 LINE，有就停（不在他眼前捲、不跟他自己捲的方向搶）。
    # BG-SPEC-5 審查後：「老闆在用 LINE」之前先看提示框（Resolve-SearchPopup；它會搶前景）
    for ($j = 0; $j -lt 8; $j++) {
        if (Resolve-SearchPopup $refs) { [LineBg]::Leave($h); return }
        if (Test-UserOnLine $main) { [LineBg]::Leave($h); $res.error = $BUSY; $res.busy = $true; return }
        $before = [LineBg]::Capture($h); [LineBg]::WheelScreen($h, $mx, $my, -60); Start-Sleep -Milliseconds 500
        $d = [LineBg]::DiffCount($before, [LineBg]::Capture($h), $lx, $ly, [int]$lr.Width, [int]$lr.Height)
        if ($d -ge 0 -and $d -lt 50) { break }
    }
    $scrolled = 0; $scrolled0 = 0; $row = $null; $found = $null; $atTop = $false   # scrolled0：新找法送的格數（改走舊找法時另外算）
    # BG-SPEC-4：有 -Date、-Time24、-NthExact（0 以上）走新找法（Find-ByDate：已載入的列＋日期分隔列，一頁一頁往上找）。
    # 認不出日期（fallback 寫原因）就捲回最底、改走下面的舊找法；-NthExact -1（line_sweep.py 算不準）直接走舊找法，行為跟以前一樣。
    $byDate = ($NthExact -ge 0 -and [bool]$Date -and [bool]$Time24)
    if ($byDate) {
        $res.search = "date"
        $inv = [Globalization.CultureInfo]::InvariantCulture
        $day = [datetime]::ParseExact($Date, "yyyy-MM-dd", $inv)
        $newest = if ($NewestDate) { [datetime]::ParseExact($NewestDate, "yyyy-MM-dd", $inv) } else { $null }
        if ($null -ne $newest -and $newest -lt $day) { $newest = $null }   # 比目標還舊：不可信，當成沒給
        $sr = Find-ByDate $list $main $lr $Kind $day (Get-Minute24 $Time24) $NthExact $newest (Get-Date).Date $MaxPages
        $res.pages = $sr.pages; $res.bottomSec = [int]$sr.bottomSec; $scrolled = $sr.scrolled
        if ($sr.state -eq "found") { $row = $sr.row }
        elseif ($sr.state -eq "fallback") {
            # 舊找法錯誤裡的「捲了 N 格」只算舊找法自己捲的（12/16 審查：以前加上新找法上下捲的，會出現負數）；結果的 scrolled 兩段加總
            $res.fallback = $sr.why; $byDate = $false; $scrolled0 = $scrolled; $scrolled = 0
        } else {
            [LineBg]::Leave($h); $res.scrolled = $scrolled
            if (Resolve-SearchPopup $refs) { return }   # 新找法找不到／老闆在用：可能是途中冒出的提示框造成的（滾輪沒作用、搶前景）
            if ($sr.state -eq "busy") { $res.error = $BUSY; $res.busy = $true } else { Skip-Msg $sr.why }
            return
        }
    }
    if (-not $byDate) {
        $res.search = "clock"
        for ($k = 0; $k -le $MaxScroll; $k++) {
            $found = Find-MsgRow $list
            if ($found.bad) { break }
            $row = $found.row
            if ($row) {
                $r = $row.Current.BoundingRectangle
                if ($r.Height -gt $lr.Height) { break }                    # 比可見範圍還高：怎麼捲都不會完整出現
                if ($r.Y -ge $lr.Y -and ($r.Y + $r.Height) -le ($lr.Y + $lr.Height)) { break }
            }
            if ($atTop -or $k -eq $MaxScroll -or (Get-TimeLeft) -lt 60) { break }
            if (Resolve-SearchPopup $refs) { [LineBg]::Leave($h); $res.scrolled = $scrolled0 + $scrolled; return }   # 先看提示框（會搶前景）
            if (Test-UserOnLine $main) { [LineBg]::Leave($h); $res.error = $BUSY; $res.busy = $true; return }   # 中途老闆切到 LINE：停
            $n = 3
            if ($row) {
                $far = [Math]::Max(1, [int]([Math]::Abs(($r.Y + $r.Height / 2) - ($lr.Y + $lr.Height / 2)) / 120))
                $n = if ($r.Y -lt $lr.Y) { [Math]::Min(5, $far) } else { -[Math]::Min(5, $far) }
            }
            $before = [LineBg]::Capture($h)
            [LineBg]::WheelScreen($h, $mx, $my, $n); $scrolled += $n; Start-Sleep -Milliseconds 450
            if (-not $row) {
                $d = [LineBg]::DiffCount($before, [LineBg]::Capture($h), $lx, $ly, [int]$lr.Width, [int]$lr.Height)
                if ($d -ge 0 -and $d -lt 50) {
                    # 畫面沒動：可能到最上面了，也可能 LINE 還在載入舊訊息 → 再等一下確認，再找最後一次
                    Start-Sleep -Milliseconds 1200
                    $d = [LineBg]::DiffCount($before, [LineBg]::Capture($h), $lx, $ly, [int]$lr.Width, [int]$lr.Height)
                    if ($d -ge 0 -and $d -lt 50) { $atTop = $true }
                }
            }
        }
    }
    [LineBg]::Leave($h); $res.scrolled = $scrolled0 + $scrolled
    # BG-SPEC-5 審查後：下面幾種「找不到／沒完整出現」可能是途中冒出的提示框擋住滾輪造成的：先看它（關掉、原因寫對）
    if (Resolve-SearchPopup $refs) { return }
    if ($found.bad) { Skip-Msg "訊息列讀不到位置（無障礙介面給空的矩形），不猜是哪一則"; return }
    if (-not $row) { Skip-Msg "找不到這則訊息（捲了 $scrolled 格，同時間的有 $($found.count) 則）"; return }
    $r = $row.Current.BoundingRectangle
    if ($r.Height -gt $lr.Height) { Skip-Msg "這則訊息比聊天室可見範圍還高（LINE 視窗太小）"; return }
    if ($r.Y -lt $lr.Y -or ($r.Y + $r.Height) -gt ($lr.Y + $lr.Height)) { Skip-Msg "這則訊息一直沒有完整出現在畫面上"; return }
    if ($Kind -eq "voice" -and -not (Test-RowSecs $row.Current.Name $secList)) { Skip-Msg "選到的語音秒數對不上（可能數錯第幾則），不點"; return }
    $cx = [int]($r.X - $o.X); $cy = [int]($r.Y - $o.Y); $cw = [int]$r.Width; $ch = [int]$r.Height
    Start-Sleep -Milliseconds 300

    # 從截圖找要點的位置（客戶區座標）
    $pre = [LineBg]::Capture($h)
    if ($Action -eq "play") {
        $pt = [LineBg]::FindPlay($pre, $cx, $cy, $cw, $ch)
        if (-not $pt) { Skip-Msg "找不到播放鍵（可能正在播或已過期）"; return }
    } else {
        # 先找圖片／泡泡再往下找「保存」；找不到（白底截圖類的圖、自己傳的靠右）改從列的最下面一排找（FindSaveLinkBottom）。
        # 兩種都只認長得像「保存｜…」的那排：存過的訊息是「打开文件夹｜…」，兩種都不會點。
        $pt = $null
        $bub = [LineBg]::FindImage($pre, $cx, $cy, $cw, $ch)
        if ($bub) { $pt = [LineBg]::FindSaveLink($pre, $cx, $cw, $bub[1], $bub[3], $bub[2], $cy + $ch) }
        if (-not $pt) { $pt = [LineBg]::FindSaveLinkBottom($pre, $cx, $cy, $cw, $ch) }
        if (-not $pt) {
            Skip-Msg $(if ($bub) { "找不到「保存」（可能已經存過：畫面上變成「打开文件夹」）" } else { "截圖裡找不到這則訊息的圖片／泡泡，最下面一排也不是「保存」" })
            return
        }
    }
    if ($Action -eq "save") {
        $dirs = Get-SaveDirs $SaveDirsB64
        if (-not $dirs.Count) { $res.error = "找不到要檢查的下載資料夾"; return }
        $snap = Get-FileSnapshot $dirs
    }

    # 點之前再確認一次：開聊天室、捲動的途中 LINE 沒有跑到前景、老闆沒有剛切到 LINE、沒有對話框開著、剩的時間夠點完等完
    # BG-SPEC-5：找訊息途中冒出 LINE 提示框（不是點「保存」造成的）：關掉、不點（skip）。要在看前景之前（它會搶前景）
    if (Resolve-SearchPopup $refs) { return }
    if (-not $lineFront0 -and (Test-OwnedByLine ([LineBg]::GetForegroundWindow()))) {
        # 12/16 第二輪審查：開始時 LINE 不在前面、現在在。從開始到現在都沒人碰電腦＝是我們點出來的（unsafe）；
        # 有人碰過＝多半是老闆自己切過去（busy；點聊天室清單之後 1.7 秒內的已由 Open-Chat 標 jumped）
        if ([LineBg]::LastInputTick() -eq $tick0) { $res.unsafe = $true; $res.error = $UNSAFE; return }
        $res.error = $BUSY; $res.busy = $true; return
    }
    if (Test-UserOnLine $main) { $res.error = $BUSY; $res.busy = $true; return }
    if ($MinIdleSec -gt 0 -and [LineBg]::IdleSeconds() -lt $MinIdleSec) { $res.error = $RISKY_ACTIVE; return }   # 可能已過期的圖：點之前再看一次
    $dlg0 = @([LineBg]::Dialogs((Get-LinePids)))
    if ($dlg0.Count) { $res.error = "LINE 有對話框開著（可能有人在用），不動"; return }
    if ((Get-TimeLeft) -lt 55) { Skip-Msg "這次時間不夠（捲太久），這則先不點"; return }
    $front0 = Test-OwnedByLine ([LineBg]::GetForegroundWindow())   # LINE 本來就在前景（老闆離開夠久）：不看前景變化
    $pop0 = @(Get-LinePopups $refs)   # 點之前就開著的提示框（上面剛關過，正常是沒有）
    $res.at = "$($pt[0]),$($pt[1])"   # 有 at＝接下來真的會點
    [LineBg]::FakeFocus($h); Start-Sleep -Milliseconds 150
    try {
        foreach ($step in 1, 2) {
            if ($step -eq 2) {
                # BG-SPEC-5：第一下等完才晚到的提示框：先關掉、不點第二下（要在看老闆之前：它會搶前景）
                $pop = Close-NewPopups $refs $pop0
                if ($pop) { $res.steps += "late=expired"; Set-MsgExpired $pop $front0; break }
                if ((Get-TimeLeft) -lt 32) { $res.error = "時間不夠，沒點第二下"; break }
                if (Test-UserOnLine $main) { $res.error = $BUSY; $res.busy = $true; break }
                # 可能已過期的圖：第一下等的 8 秒裡老闆回來了，第二下（真的會按下去、可能跳提示框）就不點
                if ($MinIdleSec -gt 0 -and [LineBg]::IdleSeconds() -lt $MinIdleSec) { $res.error = $RISKY_ACTIVE; break }
                if (-not (Test-RowSame $row $r $o $h)) { $res.error = "那則訊息的位置變了（可能有新訊息進來），沒點第二下"; break }
            }
            # 第一下存出的檔案晚到（等完 8 秒才出現）：不點第二下，直接看結果
            $late = ($Action -eq "save" -and $step -eq 2 -and (Get-NewFiles $dirs $snap).Count -gt 0)
            $tick = [LineBg]::LastInputTick()
            if (-not $late) { [LineBg]::ClickClient($h, $pt[0], $pt[1]) }
            Start-Sleep -Milliseconds 200
            $pop = Close-NewPopups $refs $pop0   # BG-SPEC-5：先看提示框（會搶前景）
            if ($pop) { $res.steps += "click$step=expired"; Set-MsgExpired $pop $front0; break }
            if (-not $front0 -and (Test-OwnedByLine ([LineBg]::GetForegroundWindow()))) {
                # 點完當下 LINE 就跳到前景（FakeFocus 沒生效）：不管老闆有沒有在用別的程式，都是我們造成的
                $res.unsafe = $true; $res.steps += "click$step=front"; $res.error = $UNSAFE; break
            }
            if ($Action -eq "play") {
                Start-Sleep -Milliseconds 1000
                if (Close-NewDialogs (Get-LinePids) $dlg0) { $res.steps += "click$step=dialog"; $res.error = "點了之後跳出對話框，已按取消"; break }
                $still = [bool]([LineBg]::FindPlay([LineBg]::Capture($h), $cx, $cy, $cw, $ch))
                $res.steps += "click$step=$(if ($still) { 'no' } else { 'played' })"
                if (-not $still) { $res.ok = $true; break }
            } else {
                $wait = if ($step -eq 1) { 8 } else { 20 }
                $got = Wait-SaveResult $dirs $snap $dlg0 $wait $tick $front0 $main $pop0 $refs
                $res.steps += "$(if ($late) { 'late' } else { "click$step" })=$($got.state)"
                $res.newFiles = ConvertTo-FileList $got.files
                if ($got.state -eq "saved") {
                    $res.ok = $true
                    $res.saved = [ordered]@{ pathB64 = (ConvertTo-B64 $got.saved.FullName); size = [long]$got.saved.Length }
                    break
                }
                if ($got.state -eq "expired") { Set-MsgExpired $got.pop $front0; break }   # 已關掉、不點第二下、不是 unsafe
                if ($got.state -eq "dialog") { $res.error = "點了之後跳出對話框（可能點成「修改名称后保存」），已按取消"; break }
                if ($got.state -eq "other") { $res.error = "有新檔案出現，但大小不是 $ExpectSize bytes（沒有再點第二下）"; break }
                if ($got.state -eq "busy") { $res.error = $BUSY; $res.busy = $true; $res.jumped = [bool]$got.jumped; break }
                if ($got.state -eq "unsafe") { $res.unsafe = $true; $res.error = $UNSAFE; break }
            }
        }
    } finally {
        # LINE 真的在前景（老闆在用、或本來就在前面）時不送：送了 LINE 會以為自己失去焦點，老闆打字可能沒反應
        if ([LineBg]::GetForegroundWindow() -ne $h) { [LineBg]::FakeBlur($h) }
    }
    if (-not $res.ok -and -not $res.error) {
        $res.error = if ($Action -eq "play") { "點了兩下還是沒播放" } else { "點了兩下還是沒存出檔案（可能已過期）" }
    }
}

if ($Mode -eq "msg") {
    $fg0 = [LineBg]::GetForegroundWindow(); $cur0 = [LineBg]::Cursor()
    $script:Deadline = (Get-Date).AddSeconds($TimeLimitSec)
    $res = [ordered]@{ ok = $false; error = $null; busy = $false; skip = $false; unsafe = $false; jumped = $false; stage = $null; at = $null; scrolled = 0; pages = 0; search = $null; fallback = $null; bottomSec = 0; expired = $false; popupClosed = 0; steps = @(); saved = $null; newFiles = @(); cursorUnchanged = $true; foregroundUnchanged = $true }
    $bad = Test-MsgArgs $NameB64 $Kind $Action $Clock $Secs $Nth $ExpectSize $Date $Time24 $NthExact $NewestDate $MaxPages
    if ($bad) { $res.error = $bad }
    else {
        $Name = ConvertFrom-B64 $NameB64
        try { Invoke-Msg } catch { if (-not $res.error) { $res.error = "line_ui.ps1 出錯：$($_.Exception.Message)" } }
    }
    $res.popupClosed = [int]$script:PopupClosed   # BG-SPEC-5：動手前關掉了幾個留在畫面上的 LINE 提示框（關掉後前景會落在 LINE 主視窗）
    $res.cursorUnchanged = ([LineBg]::Cursor() -eq $cur0)
    $res.foregroundUnchanged = ([LineBg]::GetForegroundWindow() -eq $fg0)
    Out-Result $res
}

# ── 其他模式 ───────────────────────────────────────────────────────

$main = Get-Main
if ($main.error) { Out-Result @{ ok = $false; error = $main.error } }

if ($Mode -eq "probe") { Out-Result @{ ok = $true; hwnd = [int64]$main.hwnd } }

if ($Mode -eq "filesclose") {
    # 檔案清單可能晚一點才出現（files 模式等 8 秒沒等到就回報失敗）：最多再等 3 秒；「更多」選單開著也關掉
    for ($i = 0; $i -lt 6 -and -not (Get-LineTop "ContentViewerWindow"); $i++) { Start-Sleep -Milliseconds 500 }
    Close-FileViewer; Close-Menus
    # 12/16 第二輪審查：LINE 很慢時選單、清單會在關完之後才出現（留在畫面上，選單裡有「举报」「屏蔽」）：等一下再看一次
    Start-Sleep -Milliseconds 1500
    if ((Get-LineTop "ContentViewerWindow") -or (Get-LineTop "LcContextMenu")) { Close-FileViewer; Close-Menus }
    Out-Result @{ ok = $true }
}

if ($Mode -eq "blur") {
    # LINE 不是真正的前景：送 WM_KILLFOCUS（line_ui.ps1 被強制停掉時 msg／files 模式最後那步沒做到，這裡補）。
    # 12/16 第二輪審查：原本的 clear 模式（清搜尋框）拿掉了——12/16 起開聊天室不填搜尋框，會被清掉的只會是老闆自己打的字，
    # 而且 UIA SetValue 在老闆沒碰電腦時會讓 LINE 跳到最前面（主持人真機實測）。整支程式不再有 SetValue。
    $blurred = ([LineBg]::GetForegroundWindow() -ne $main.hwnd)
    if ($blurred) { [LineBg]::FakeBlur($main.hwnd) }
    Out-Result @{ ok = $true; blurred = $blurred }
}

function Invoke-FileDl($main) {
    # filedl：點清單裡第 -Index 個檔案、在跳出的「另存為」填好路徑按儲存。回傳結果（不直接輸出：tests/test_ui_popup.py 會單獨跑它）。
    # BG-SPEC-5：動手前已經有 LINE 提示框開著：老闆閒置 -PopupIdleSec 秒以上就關掉再做，不然不動（busy）；
    # 點了檔案之後，等「另存為」的每一輪先看提示框（過期的檔），冒出來就馬上關掉、回 expired＝true（line_sweep.py 記進已過期清單、換下一個）。
    $viewer = Get-LineTop "ContentViewerWindow"
    if (-not $viewer) { return @{ ok = $false; error = "檔案清單視窗不見了" } }
    $vh = [IntPtr]$viewer.Current.NativeWindowHandle
    $refs = [IntPtr[]]@($main.hwnd, $vh)   # 點檔案跳出來的提示框可能是清單視窗擁有的、在清單正中間
    $pe = Clear-OldPopups $refs
    if ($pe) { return @{ ok = $false; error = $pe; busy = ($pe -eq $POPUP_BUSY); popupClosed = [int]$script:PopupClosed } }
    $Expect = ConvertFrom-B64 $ExpectB64
    $Path = ConvertFrom-B64 $PathB64
    $fi = Get-FileItems $viewer
    if (-not $fi -or $Index -lt 0 -or $Index -ge $fi.items.Count) { return @{ ok = $false; error = "清單裡沒有第 $Index 個檔案（共 $(@($fi.items).Count) 個）" } }
    $lr = $fi.list.Current.BoundingRectangle
    $wx = [int]($lr.X + $lr.Width / 2); $wy = [int]($lr.Y + $lr.Height / 2)
    # 檔案在清單可見範圍外就捲（PostMessage 滾輪，每次 1 格、最多 60 次）
    for ($k = 0; $k -lt 60; $k++) {
        $r = $fi.items[$Index].Current.BoundingRectangle
        if ($r.Y -ge $lr.Y -and ($r.Y + $r.Height) -le ($lr.Y + $lr.Height)) { break }
        $notch = if ($r.Y -lt $lr.Y) { 1 } else { -1 }
        [LineBg]::WheelScreen($vh, $wx, $wy, $notch)
        Start-Sleep -Milliseconds 300
        $fi = Get-FileItems $viewer
    }
    $r = $fi.items[$Index].Current.BoundingRectangle
    if ($r.Y -lt $lr.Y -or ($r.Y + $r.Height) -gt ($lr.Y + $lr.Height)) { return @{ ok = $false; error = "捲不到第 $Index 個檔案" } }
    $out = $null; $dlg = [IntPtr]::Zero; $pop = $null
    $pop0 = @(Get-LinePopups $refs)
    [LineBg]::FakeFocus($vh); Start-Sleep -Milliseconds 150
    try {
        [LineBg]::ClickScreen($vh, [int]($r.X + 50), [int]($r.Y + $r.Height / 2))
        for ($i = 0; $i -lt 20 -and $dlg -eq [IntPtr]::Zero; $i++) {
            Start-Sleep -Milliseconds 400
            $pop = Close-NewPopups $refs $pop0   # 先看提示框（它會搶前景），再找另存為
            if ($pop) { break }
            $dlg = Get-SaveDialog
        }
        if ($pop) {
            # BG-SPEC-5 審查後：提示框跳出來的同一輪、或之後 1.2 秒內也有「另存為」（正常的檔才會跳）：分不出是不是過期，
            # 不回 expired（line_sweep.py 就不會永久記進已過期清單），另存為記進 $dlg、由 finally 按取消（以前 $dlg 還是 0，另存為留在畫面上）。
            $dlg = Get-SaveDialog
            for ($j = 0; $j -lt 3 -and $dlg -eq [IntPtr]::Zero; $j++) { Start-Sleep -Milliseconds 400; $dlg = Get-SaveDialog }
            if ($dlg -ne [IntPtr]::Zero) {
                $out = @{ ok = $false
                          error = $(if ($pop.left) { "點了檔案之後同時冒出 LINE 提示框和另存為（分不出是不是過期），另存為已取消，提示框關不掉（留在畫面上）" }
                                    else { "點了檔案之後同時冒出 LINE 提示框和另存為（分不出是不是過期），提示框已關掉、另存為已取消" }) }
            } else {
                $out = @{ ok = $false; expired = $true
                          error = $(if ($pop.left) { "點了檔案之後 LINE 說這個檔已過期，提示框關不掉（留在畫面上）" } else { "點了檔案之後 LINE 說這個檔已過期，提示框已關掉" }) }
            }
        }
        elseif ($dlg -eq [IntPtr]::Zero) { $out = @{ ok = $false; error = "點了檔案，但沒有跳出另存為（可能已過期）" } }
        else {
            Start-Sleep -Milliseconds 500
            $edit = [LineBg]::FocusOf($dlg)   # 另存為一打開，游標就在檔名欄
            $default = if ([LineBg]::ClassName($edit) -eq "Edit") { [LineBg]::GetText($edit) } else { $null }
            if ($null -eq $default) { $out = @{ ok = $false; error = "另存為的檔名欄找不到，已取消" } }
            elseif ($default -ne $Expect -and [IO.Path]::GetFileNameWithoutExtension($Expect) -ne $default) {
                $out = @{ ok = $false; error = "點到的不是這個檔案（另存為預設檔名對不上），已取消" }
            } else {
                [LineBg]::SetText($edit, $Path)   # WM_SETTEXT
                if ([LineBg]::GetText($edit) -ne $Path) { $out = @{ ok = $false; error = "檔名欄填不進路徑，已取消" } }
                else {
                    [LineBg]::PressButton($dlg, 1)   # 按「儲存」（BM_CLICK）
                    Start-Sleep -Milliseconds 800
                    if ((Get-SaveDialog) -ne [IntPtr]::Zero) { $out = @{ ok = $false; error = "按了儲存但另存為沒關（可能檔名重複或路徑不對），已取消" } }
                    else { $out = @{ ok = $true; name = $default } }
                }
            }
        }
    } finally {
        # 沒存成功（含中途出例外）：另存為還開著就按「取消」（BM_CLICK）；清單視窗不是真正的前景才送 WM_KILLFOCUS
        if ($dlg -ne [IntPtr]::Zero -and -not ($out -and $out.ok)) { [LineBg]::PressButton($dlg, 2) }
        # BG-SPEC-5 審查後：另存為存完之後才冒出的提示框（點了檔案造成的）也關掉，不留在畫面上、搶著前景（關不掉的下一個 filedl 動手前會看到）
        if (-not $pop) { try { [void](Close-NewPopups $refs $pop0) } catch {} }
        if ([LineBg]::GetForegroundWindow() -ne $vh) { [LineBg]::FakeBlur($vh) }
    }
    if ($script:PopupClosed) { $out.popupClosed = [int]$script:PopupClosed }
    return $out
}

if ($Mode -eq "filedl") { Out-Result (Invoke-FileDl $main) }

function Invoke-Files($main, [string]$Name) {
    # files：開聊天室、打開「更多 → 文件」清單。回傳結果（不直接輸出：BG-SPEC-5 審查後改成函式，tests/test_ui_popup.py 會單獨跑它，
    # 「動手前看提示框」這段以前寫在最外層、沒有測試跑得到）。
    # BG-SPEC-5：動手前已經有 LINE 提示框開著（主視窗擁有，或在檔案清單視窗正中間）：老闆閒置 -PopupIdleSec 秒以上就關掉再做（popupClosed），
    # 不然不動（busy）；關不掉回「LINE 提示框關不掉」
    $err = Clear-OldPopups (Get-PopupRefs $main)
    # 12/16 第二輪審查：開聊天室之前也先看老闆閒置夠久、沒在用 LINE（line_sweep.py 換下一個聊天室前也會再看）
    if (-not $err) { $err = Test-FilesBusy $main }
    if (-not $err) { $err = Open-Chat $main $Name }
    if ($err) { return (Get-FilesError $err) }
    # 舊的清單可能是別的聊天室（例如上次被強制停掉留下的）：先關。老闆自己開著的也會被關（他已經閒置 -MinIdleSec 秒以上；
    # 分不出是誰開的，LINE 也可能重用同一個視窗，所以不改，README 寫明）
    Close-FileViewer
    $viewer = Open-FileViewer $main
    if ($viewer -is [string]) { return (Get-FilesError $viewer) }
    $title = $viewer.FindFirst($Scope::Descendants, (New-Object System.Windows.Automation.PropertyCondition($UIA::ClassNameProperty, "LcText")))
    if (-not $title -or $title.Current.Name -cne $Name) { Close-FileViewer; return @{ ok = $false; error = "檔案清單標題不是這個聊天室" } }
    # 確保在「文件」分頁（UIA Invoke，12/16 真機流程裡有這步）。清單視窗不在前景時不做：Invoke 可能把它叫到前面
    # （從選單「文件」打開的清單本來就在文件分頁；順序、檔名對不上時 filedl 的「另存為」檔名核對會擋）
    if ([LineBg]::GetForegroundWindow() -eq [IntPtr]$viewer.Current.NativeWindowHandle) { foreach ($fn in $FileItemNames) { if (Invoke-ByName $viewer $fn "LcButton") { break } } }
    Start-Sleep -Milliseconds 1500
    $fi = Get-FileItems $viewer
    return @{ ok = $true; viewer = [int64]$viewer.Current.NativeWindowHandle; count = @($fi.items).Count; via = $script:FileVia; popupClosed = [int]$script:PopupClosed }
}

if ($Mode -eq "files") { Out-Result (Invoke-Files $main (ConvertFrom-B64 $NameB64)) }
