using System; using System.Collections.Generic; using System.Drawing; using System.Drawing.Imaging; using System.Runtime.InteropServices; using System.Text;
// 背景操作電腦版 LINE：不動真滑鼠、不動真鍵盤、不叫任何視窗到最前面。給 line_ui.ps1 用（Add-Type -Path）。
// 12/15 在老闆的電腦、真的 LINE 上實測：
//   - PostMessage 送點擊：LINE 收不到 → 點擊一律用 SendMessage（WM_MOUSEMOVE → LBUTTONDOWN(wParam=1) → LBUTTONUP，客戶區座標）。
//   - PostMessage 送滾輪 WM_MOUSEWHEEL：有效（lParam 是螢幕座標、wParam 高位是 120×格數），聊天室和檔案清單都捲得動。
//   - LINE 不在作用中時，第一下點擊只會把 LINE 叫到最前面 → 點之前先送 WM_SETFOCUS（FakeFocus），讓 Qt 以為自己在作用中，
//     Windows 真正的前景不變；做完一定送 WM_KILLFOCUS（FakeBlur）還原。
//   - 第一下點擊只會「選取」那則訊息、第二下才會真的按下去 → 呼叫端要「點一下、檢查結果、沒有才點第二下」，不能盲點兩下。
//   - PrintWindow(hwnd, 3)：LINE 在別的視窗後面也拍得到即時畫面，所以位置都從截圖找。
// 這裡刻意沒有任何真滑鼠／真鍵盤／搶前景的 API。
// 12/16 審查後：SendMessage 一律有時限（SendMessageTimeout，5 秒）。LINE 卡住、或點擊觸發 LINE 自己的對話迴圈時，
// 不會讓 line_ui.ps1 一直等到被 Python 強制停掉（被停掉的話 finally 的 WM_KILLFOCUS 就送不出去）。
public static class LineBg {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, IntPtr l, uint flags, uint ms, out IntPtr result);
  [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")] static extern IntPtr SendMessageTimeoutSb(IntPtr h, uint m, IntPtr w, StringBuilder l, uint flags, uint ms, out IntPtr result);
  [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")] static extern IntPtr SendMessageTimeoutStr(IntPtr h, uint m, IntPtr w, string l, uint flags, uint ms, out IntPtr result);
  [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int attr, out int value, int size);
  const uint SMTO_ABORTIFHUNG = 0x0002;
  // 每個 SendMessage 最多等幾毫秒（LINE 沒回應就放棄這一步，不會卡住）
  public static uint SendTimeoutMs = 5000;
  static IntPtr Send(IntPtr h, uint m, IntPtr w, IntPtr l) { IntPtr r; SendMessageTimeout(h, m, w, l, SMTO_ABORTIFHUNG, SendTimeoutMs, out r); return r; }
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr h, ref PT p);
  [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref PT p);
  [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out RC r);
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint f);
  [DllImport("user32.dll")] static extern bool GetCursorPos(out PT p);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
  [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr h, IntPtr pid);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr h, int id);
  [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, uint cmd);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RC r);
  delegate bool EnumCB(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumCB cb, IntPtr l);
  [StructLayout(LayoutKind.Sequential)] struct LII { public uint cb; public uint t; }
  [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LII p);
  [StructLayout(LayoutKind.Sequential)] struct GTI { public int cbSize; public int flags; public IntPtr active, focus, capture, menuOwner, moveSize, caret; public RC rc; }
  [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(int tid, ref GTI g);
  public struct PT { public int X, Y; }
  struct RC { public int L, T, R, B; }
  static IntPtr LP(int x, int y) { return (IntPtr)(((y & 0xFFFF) << 16) | (x & 0xFFFF)); }

  // ── 老闆有沒有在用電腦、我們有沒有動到東西 ─────────────────────────
  // 老闆多久沒碰真的滑鼠鍵盤（秒）。我們送的 SendMessage／PostMessage 不算輸入，不會把它歸零。
  public static uint IdleSeconds() { var l = new LII(); l.cb = 8; GetLastInputInfo(ref l); return ((uint)Environment.TickCount - l.t) / 1000; }
  // 最後一次真的滑鼠鍵盤輸入的時間戳記：前後兩次一樣＝這段時間老闆沒碰電腦（用來分辨畫面的變化是不是他弄的）。
  public static uint LastInputTick() { var l = new LII(); l.cb = 8; GetLastInputInfo(ref l); return l.t; }
  // 真滑鼠游標位置（"x,y"）：做完比對，證明沒動到。
  public static string Cursor() { PT p; GetCursorPos(out p); return p.X + "," + p.Y; }
  public static int ProcessOf(IntPtr h) { int pid; GetWindowThreadProcessId(h, out pid); return pid; }
  // 主視窗看得到才能背景操作：縮到最小或藏到系統匣時 PrintWindow 拍不到、點擊也沒用。
  public static bool Usable(IntPtr h) { return IsWindowVisible(h) && !IsIconic(h); }
  // 視窗被 Windows「隱藏」（在別的虛擬桌面等）：看起來 visible，但 PrintWindow 拍到的是黑畫面。
  public static bool Cloaked(IntPtr h) { try { int v; return DwmGetWindowAttribute(h, 14, out v, 4) == 0 && v != 0; } catch { return false; } }
  // 客戶區左上角在螢幕上的位置（UIA 給螢幕座標，截圖和點擊用客戶區座標）。
  public static PT Origin(IntPtr h) { var o = new PT(); ClientToScreen(h, ref o); return o; }

  // ── 點擊、滾輪 ───────────────────────────────────────────────────
  // 用客戶區座標點一下（移過去→按下→放開），全部用 SendMessage（PostMessage 的點擊 LINE 收不到）。
  public static void ClickClient(IntPtr h, int x, int y) {
    Send(h, 0x0200, IntPtr.Zero, LP(x - 1, y)); System.Threading.Thread.Sleep(60);
    Send(h, 0x0200, IntPtr.Zero, LP(x, y)); System.Threading.Thread.Sleep(60);
    Send(h, 0x0201, (IntPtr)1, LP(x, y)); System.Threading.Thread.Sleep(90);
    Send(h, 0x0202, IntPtr.Zero, LP(x, y));
  }
  public static void ClickScreen(IntPtr h, int sx, int sy) { var p = new PT { X = sx, Y = sy }; ScreenToClient(h, ref p); ClickClient(h, p.X, p.Y); }
  // 滾輪：正數往上（看較舊的訊息）、每格 120；lParam 是螢幕座標。用 PostMessage（實測有效，不動真滑鼠）。
  public static void WheelScreen(IntPtr h, int sx, int sy, int notches) {
    int d = 120 * notches; PostMessage(h, 0x020A, (IntPtr)((d & 0xFFFF) << 16), LP(sx, sy));
  }
  // WM_MOUSELEAVE：捲完、點完讓 LINE 知道「滑鼠」走了，不留懸停效果。
  public static void Leave(IntPtr h) { PostMessage(h, 0x02A3, IntPtr.Zero, IntPtr.Zero); }
  // 讓 Qt 以為這個視窗在作用中：只送 WM_SETFOCUS，Windows 真正的前景、鍵盤焦點都不變。
  // 12/15 實測：LINE 不在作用中時，第一下點擊只會把自己叫到最前面、不會真的按下去。做完一定要 FakeBlur。
  // 12/16：FakeBlur 只在 LINE 不是真正的前景時才送（line_ui.ps1 判斷）；LINE 本來就在前景時送了，老闆打字可能沒反應。
  public static void FakeFocus(IntPtr h) { Send(h, 0x0007, IntPtr.Zero, IntPtr.Zero); }
  public static void FakeBlur(IntPtr h) { Send(h, 0x0008, IntPtr.Zero, IntPtr.Zero); }
  public static void Close(IntPtr h) { PostMessage(h, 0x0010, IntPtr.Zero, IntPtr.Zero); }

  // ── 對話框（另存為；點錯時跳出來的對話框）──────────────────────────
  // 這些行程底下所有看得見的標準對話框（#32770），例如「另存為」。
  public static IntPtr[] Dialogs(int[] pids) {
    var o = new List<IntPtr>();
    EnumWindows((h, l) => {
      if (IsWindowVisible(h) && Array.IndexOf(pids, ProcessOf(h)) >= 0 && ClassName(h) == "#32770") o.Add(h);
      return true;
    }, IntPtr.Zero);
    return o.ToArray();
  }
  // 按對話框裡的按鈕（1＝確定／儲存、2＝取消），BM_CLICK 用 SendMessage，不動真滑鼠。
  public static void PressButton(IntPtr dlg, int id) { IntPtr b = GetDlgItem(dlg, id); if (b != IntPtr.Zero) Send(b, 0x00F5, IntPtr.Zero, IntPtr.Zero); }
  public static string ClassName(IntPtr h) { var b = new StringBuilder(128); GetClassName(h, b, 128); return b.ToString(); }
  public static IntPtr FocusOf(IntPtr h) { var g = new GTI(); g.cbSize = Marshal.SizeOf(g); GetGUIThreadInfo(GetWindowThreadProcessId(h, IntPtr.Zero), ref g); return g.focus; }

  // ── LINE 自己的提示框（BG-SPEC-5）──────────────────────────────────
  // 12/16 07:00 真機：對已過期的圖按「保存」，LINE 跳出「此内容已过期，无法加载。」＋綠色「确定」的小提示框：
  // 類別 Qt663QWindowToolSaveBits、280×128、剛好在主視窗正中間，一出現就變成前景視窗。它不是 #32770（Dialogs 認不出），
  // UIA 桌面根節點底下也看不到（line_ui.ps1 的 Get-LineTop 找不到），所以另外用 EnumWindows 列。送 WM_CLOSE（Close）關得掉，
  // 關掉之後前景落在 LINE 主視窗（它的擁有者）。這裡只讀；關掉一律由 line_ui.ps1 用 Close（PostMessage WM_CLOSE）。
  // 這些行程底下看得見的最上層視窗裡，類別以 QWindowToolSaveBits 結尾的（LinePopup.PopupClass；工具提示 ToolTipSaveBits 不算）：
  // 每個的視窗代碼、矩形（螢幕座標）、擁有者（GetWindow GW_OWNER）。是不是提示框由 LinePopup.IsPopup 判定。
  public static LineTopWin[] ToolWindows(int[] pids) {
    var o = new List<LineTopWin>();
    EnumWindows((h, l) => {
      if (IsWindowVisible(h) && Array.IndexOf(pids, ProcessOf(h)) >= 0) {
        string c = ClassName(h);
        if (LinePopup.PopupClass(c)) {
          RC r; GetWindowRect(h, out r);
          o.Add(new LineTopWin { Hwnd = h, Owner = GetWindow(h, 4), L = r.L, T = r.T, R = r.R, B = r.B, Cls = c });   // 4＝GW_OWNER
        }
      }
      return true;
    }, IntPtr.Zero);
    return o.ToArray();
  }
  // 視窗矩形（螢幕座標）{左, 上, 右, 下}；讀不到回全 0（LinePopup.IsPopup 就不用「在正中間」那條）。
  public static int[] WindowRect(IntPtr h) { RC r; if (!GetWindowRect(h, out r)) return new int[] { 0, 0, 0, 0 }; return new int[] { r.L, r.T, r.R, r.B }; }
  public static string GetText(IntPtr h) { var b = new StringBuilder(2048); IntPtr r; SendMessageTimeoutSb(h, 0x000D, (IntPtr)2048, b, SMTO_ABORTIFHUNG, SendTimeoutMs, out r); return b.ToString(); }
  public static void SetText(IntPtr h, string s) { IntPtr r; SendMessageTimeoutStr(h, 0x000C, IntPtr.Zero, s, SMTO_ABORTIFHUNG, SendTimeoutMs, out r); }

  // ── 截圖、找位置 ─────────────────────────────────────────────────
  public static Bitmap Capture(IntPtr h) {
    RC r; GetClientRect(h, out r); var bmp = new Bitmap(Math.Max(1, r.R), Math.Max(1, r.B), PixelFormat.Format32bppArgb);
    using (var g = Graphics.FromImage(bmp)) { IntPtr dc = g.GetHdc(); PrintWindow(h, dc, 3); g.ReleaseHdc(dc); } return bmp;
  }
  static byte[] Pixels(Bitmap b, out int stride) {
    var d = b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
    stride = d.Stride; var a = new byte[d.Stride * b.Height]; Marshal.Copy(d.Scan0, a, 0, a.Length); b.UnlockBits(d); return a;
  }
  static bool White(byte[] p, int s, int x, int y) { int i = y * s + x * 4; return p[i] > 245 && p[i + 1] > 245 && p[i + 2] > 245; }
  // 截圖整張同一個顏色（全黑、全白），或小到不像視窗＝拍不到畫面（LINE 在別的虛擬桌面、中途縮小、PrintWindow 失敗）。
  public static bool Blank(Bitmap bmp) {
    int W = bmp.Width, H = bmp.Height; if (W < 50 || H < 50) return true;
    int s; var p = Pixels(bmp, out s);
    for (int y = 0; y < H; y += 5) for (int x = 0; x < W; x += 5) {
      int i = y * s + x * 4; if (p[i] != p[0] || p[i + 1] != p[1] || p[i + 2] != p[2]) return false; }
    return true;
  }
  // 兩張截圖在某個區域（客戶區座標）裡有幾個像素明顯不同；大小不同回 -1。
  public static int DiffCount(Bitmap a, Bitmap b, int x0, int y0, int w, int h) {
    if (a.Width != b.Width || a.Height != b.Height) return -1; int sa, sb; var pa = Pixels(a, out sa); var pb = Pixels(b, out sb); int n = 0;
    for (int y = Math.Max(0, y0); y < Math.Min(a.Height, y0 + h); y++) for (int x = Math.Max(0, x0); x < Math.Min(a.Width, x0 + w); x++) {
      int i = y * sa + x * 4; if (Math.Abs(pa[i] - pb[i]) + Math.Abs(pa[i + 1] - pb[i + 1]) + Math.Abs(pa[i + 2] - pb[i + 2]) > 24) n++; }
    return n;
  }
  static bool Bubble(byte[] p, int s, int W, int H, int x, int y) {
    if (x < 0 || y < 0 || x >= W || y >= H) return false; int i = y * s + x * 4; int B = p[i], G = p[i + 1], R = p[i + 2];
    bool grey = R >= 225 && R <= 248 && Math.Abs(R - G) < 6 && Math.Abs(G - B) < 6;   // 別人傳的：淺灰 239
    bool green = G >= 225 && R >= 160 && R <= 220 && B >= 120 && B <= 190;          // 自己傳的：淺綠 195,246,157
    return grey || green;
  }
  // 在一列訊息（客戶區矩形）裡找語音播放鍵：深色、向右的實心三角形，左右兩邊是對話泡泡的底色。
  // 回傳 {中心x, 中心y, 寬, 高}；找不到回 null（正在播時是暫停鍵，也找不到）。
  public static int[] FindPlay(Bitmap bmp, int x0, int y0, int w, int h) {
    int s; var p = Pixels(bmp, out s); int W = bmp.Width, H = bmp.Height;
    int xa = Math.Max(0, x0), ya = Math.Max(0, y0), xb = Math.Min(W, x0 + w), yb = Math.Min(H, y0 + h);
    if (xa >= xb || ya >= yb) return null;
    var seen = new bool[W * H]; var q = new Queue<int>();
    Func<int, int, bool> dark = (x, y) => { int i = y * s + x * 4; return Math.Max(p[i], Math.Max(p[i + 1], p[i + 2])) < 90; };
    for (int y = ya; y < yb; y++) for (int x = xa; x < xb; x++) {
      if (seen[y * W + x] || !dark(x, y)) continue;
      int minx = x, maxx = x, miny = y, maxy = y, cnt = 0; var pts = new List<int>(); q.Enqueue(y * W + x); seen[y * W + x] = true;
      while (q.Count > 0) { int k = q.Dequeue(); int cx = k % W, cy = k / W; cnt++; pts.Add(k);
        if (cx < minx) minx = cx; if (cx > maxx) maxx = cx; if (cy < miny) miny = cy; if (cy > maxy) maxy = cy;
        int[] nx = { cx - 1, cx + 1, cx, cx }, ny = { cy, cy, cy - 1, cy + 1 };
        for (int j = 0; j < 4; j++) { int ux = nx[j], uy = ny[j]; if (ux < xa || uy < ya || ux >= xb || uy >= yb) continue; int kk = uy * W + ux; if (seen[kk] || !dark(ux, uy)) continue; seen[kk] = true; q.Enqueue(kk); } }
      int bw = maxx - minx + 1, bh = maxy - miny + 1; double fill = cnt / (double)(bw * bh);
      if (bw < 7 || bw > 20 || bh < 10 || bh > 24 || bh <= bw || fill < 0.38 || fill > 0.78) continue;
      int left = 0, right = 0; foreach (int k in pts) { if (k % W == minx) left++; if (k % W == maxx) right++; }
      if (left < 0.6 * bh || right > 0.45 * bh) continue;                       // 左邊高、右邊尖：向右的三角形
      int my = (miny + maxy) / 2;
      if (!Bubble(p, s, W, H, minx - 4, my) || !Bubble(p, s, W, H, maxx + 4, my)) continue;
      return new int[] { (minx + maxx) / 2, my, bw, bh };
    }
    return null;
  }

  // 找一列訊息裡的圖片或對話泡泡：沿著列的 1/2、1/3、2/3 高度找最長一段「不是白底」的像素。
  // 回傳 {中點x, 那條線的y, 長度, 左緣x}；太短（<80）回 null。
  public static int[] FindImage(Bitmap bmp, int x0, int y0, int w, int h) {
    int s; var p = Pixels(bmp, out s); int W = bmp.Width, H = bmp.Height; int best = 0, bestStart = -1;
    foreach (int dy in new int[] { h / 2, h / 3, 2 * h / 3 }) {
      int y = y0 + dy; if (y < 0 || y >= H) continue; int run = 0, start = -1;
      for (int x = Math.Max(0, x0); x < Math.Min(W, x0 + w); x++) {
        if (!White(p, s, x, y)) { if (run == 0) start = x; run++; if (run > best) { best = run; bestStart = start; } } else run = 0;
      }
      if (best >= 80) return new int[] { bestStart + best / 2, y, best, bestStart };
    }
    return null;
  }

  // 圖片／語音泡泡下面那排小字「保存｜修改名称后保存｜分享…」裡「保存」的位置（第一個詞一定是「保存」）。
  // 12/16 改（審查發現：白底的圖片裡有一段全白時，舊做法把那段當成圖片的底，點到圖片裡面的字，第二下會開看圖視窗）：
  // 不再找「圖片的底」，改成從 imgY 往下一排一排看，只認長得像「保存｜…」的那排——
  // 第一個詞約兩個字寬（16～32；真截圖 9 列量起來都是 24）、隔 3～10 像素（真截圖 6）是一條 1～2 像素寬、
  // 夠高的直線「｜」（真截圖 1 像素、#CCCCCC）、再隔 3～10 像素是下一個詞。圖片裡的價格、標題、截圖裡的字不會長這樣。
  //   1. 只看圖片寬度範圍（左右各多 2 像素）分出一排排的字：上面至少 3 行全白、高 6～24、沒被這列的下緣切掉才算一排。
  //   2. 那排的字從圖片範圍內第一個有字的欄往左右延伸（空白超過 16 像素就停）；自己傳的訊息泡泡靠右，
  //      那排字可能從圖片左邊更外面開始。最右邊 20 像素（捲軸）不看。
  //   3. 字距 3 像素以內算同一個詞（中文字之間常有 1 像素空白），再檢查開頭「詞｜詞」的形狀。
  // rowX、rowW：這列訊息的左緣和寬度；imgY、runStart、runLen：FindImage 給的那條線、左緣、長度；
  // yLimit：最多找到這裡（這列的下緣）。回傳 {點的x, 點的y, 上面那個東西的底, 那排最左, 那排最右}；找不到回 null。
  // 12/16 審查（第二輪）：白底截圖類的圖片（沒有框），圖片裡如果有一排「首页｜关于我们｜联系」這種用「｜」分隔的字，
  // 舊做法取「往下第一排像『保存｜…』的」，會點到圖片裡面（第二下開看圖視窗）。「保存｜…」一定是這列最下面的東西，
  // 所以一路看到底、取最下面那排像的。只有一排像的時候結果跟舊做法完全一樣（遇到被下緣切掉的排一樣停，前面找到的照用）。
  public static int[] FindSaveLink(Bitmap bmp, int rowX, int rowW, int imgY, int runStart, int runLen, int yLimit) {
    int s; var p = Pixels(bmp, out s); int W = bmp.Width, H = Math.Min(bmp.Height, yLimit);
    int xa = Math.Max(0, runStart + 2), xb = Math.Min(W, runStart + runLen - 2);
    int ra = Math.Max(0, rowX), rb = Math.Min(W, rowX + rowW - 20);
    if (xb - xa < 10 || imgY < 0 || imgY >= H || rb - ra < 40) return null;
    Func<int, bool> ink = y => { for (int x = Math.Max(0, xa - 2); x < Math.Min(W, xb + 2); x++) if (!White(p, s, x, y)) return true; return false; };
    int whiteRun = 0; int[] last = null;
    for (int y = imgY + 1; y < H; y++) {
      if (!ink(y)) { whiteRun++; continue; }
      if (whiteRun < 3) { whiteRun = 0; continue; }
      int top = y, end = y; while (end < H && ink(end)) end++;
      if (end >= H) return last;                                  // 這排被這列的下緣切掉：不完整，不猜（前面找到的照用）
      if (end - top >= 6 && end - top <= 24) {
        var hit = SaveWords(p, s, W, ra, rb, xa, xb, top, end);
        if (hit != null) last = new int[] { hit[0], (top + end) / 2, top - whiteRun - 1, hit[1], hit[2] };
      }
      y = end - 1; whiteRun = 0;
    }
    return last;
  }
  // 備用找法（12/16 真機：白底截圖類的圖片 FindImage 找不到，自己傳的圖又靠右）：不找圖片，
  // 從這一列的下緣往上找「最下面那一排字」——「保存｜…」一定是一列裡最下面的東西。只看那一排：
  // 高 6～24、上面至少 3 排全白、下面沒被列的下緣切掉，而且開頭要長得像「保存｜…」（SaveWords）；不像就回 null，不往上找別排。
  // 那排字從整列寬度裡最左邊有字的欄開始（自己傳的靠右，「保存」在圖片左下方）。最右邊 20 像素（捲軸）不看。
  // rowX、rowY、rowW、rowH：這列訊息（客戶區座標）。回傳 {點的x, 點的y, 0, 那排最左, 那排最右}；找不到回 null。
  public static int[] FindSaveLinkBottom(Bitmap bmp, int rowX, int rowY, int rowW, int rowH) {
    int s; var p = Pixels(bmp, out s); int W = bmp.Width, H = bmp.Height;
    int ra = Math.Max(0, rowX), rb = Math.Min(W, rowX + rowW - 20);
    int y0 = Math.Max(0, rowY), y1 = Math.Min(H - 1, rowY + rowH - 1);
    if (rb - ra < 40 || y1 - y0 < 20) return null;
    Func<int, bool> ink = y => { for (int x = ra; x < rb; x++) if (!White(p, s, x, y)) return true; return false; };
    int yy = y1;
    if (ink(yy)) return null;                                     // 列的最下面一排就有字：可能被切掉，不猜
    while (yy >= y0 && !ink(yy)) yy--;
    if (yy < y0) return null;
    int end = yy + 1; while (yy >= y0 && ink(yy)) yy--; int top = yy + 1;
    int white = 0; while (yy >= y0 && !ink(yy)) { white++; yy--; }
    if (end - top < 6 || end - top > 24 || white < 3 || yy < y0) return null;   // 上面要有東西（圖片／泡泡），不是整列只有一排字
    var hit = SaveWords(p, s, W, ra, rb, ra, rb, top, end);
    if (hit == null) return null;
    return new int[] { hit[0], (top + end) / 2, 0, hit[1], hit[2] };
  }

  // 一排字（top..end-1）像不像「保存｜…」：像的話回傳 {「保存」中間的x, 那排最左, 那排最右}。
  // 12/16 審查（第二輪）：第一個詞還要是「灰字」——真截圖量到「保存」最濃的像素彩度只有 60（ClearType 的彩色邊），
  // 沒有任何像素超過 100；表情符號（黃、紅等彩色）幾乎每個像素都超過 100。沒有框的表情回應「表情 1 表情 1」
  // 長得也像「詞｜詞」，靠這個排除。彩度超過 100 的像素佔第一個詞的 1/5 以上就不算。
  static int[] SaveWords(byte[] p, int s, int W, int ra, int rb, int xa, int xb, int top, int end) {
    var col = new bool[W]; var ink = new int[W];
    for (int x = ra; x < rb; x++) for (int y = top; y < end; y++) if (!White(p, s, x, y)) { col[x] = true; ink[x]++; }
    int seed = -1; for (int x = Math.Max(ra, xa - 2); x < Math.Min(rb, xb + 2); x++) if (col[x]) { seed = x; break; }
    if (seed < 0) return null;
    int left = seed, right = seed, gap = 0;
    for (int x = seed - 1; x >= ra; x--) { if (col[x]) { left = x; gap = 0; } else if (++gap > 16) break; }
    gap = 0; for (int x = seed + 1; x < rb; x++) { if (col[x]) { right = x; gap = 0; } else if (++gap > 16) break; }
    if (right - left < 40) return null;
    var words = new List<int[]>();
    for (int x = left; x <= right; x++) {
      if (!col[x]) continue;
      if (words.Count > 0 && x - words[words.Count - 1][1] - 1 <= 3) words[words.Count - 1][1] = x; else words.Add(new int[] { x, x });
    }
    if (words.Count < 3) return null;
    int w0 = words[0][1] - words[0][0] + 1, g1 = words[1][0] - words[0][1] - 1;
    int w1 = words[1][1] - words[1][0] + 1, g2 = words[2][0] - words[1][1] - 1, bar = 0;
    for (int x = words[1][0]; x <= words[1][1]; x++) bar = Math.Max(bar, ink[x]);
    if (w0 < 16 || w0 > 32 || g1 < 3 || g1 > 10 || w1 > 2 || bar < 0.6 * (end - top) || g2 < 3 || g2 > 10) return null;
    int inked = 0, colored = 0;
    for (int x = words[0][0]; x <= words[0][1]; x++) for (int y = top; y < end; y++) {
      if (White(p, s, x, y)) continue; int i = y * s + x * 4; inked++;
      if (Math.Max(p[i], Math.Max(p[i + 1], p[i + 2])) - Math.Min(p[i], Math.Min(p[i + 1], p[i + 2])) > 100) colored++;
    }
    if (colored * 5 > inked) return null;                         // 第一個詞是彩色的（表情符號）：不是「保存」
    return new int[] { words[0][0] + w0 / 2, left, right };
  }
}

// ==== 提示框判定（純函式，不碰任何視窗；tests 會把這段原樣抽出來配假的 LineBg 跑）開始 ====
// 這段不能有錢字號和反引號（測試把它放進 PowerShell 的字串裡編譯）。
public class LineTopWin { public IntPtr Hwnd, Owner; public int L, T, R, B; public string Cls; }
public static class LinePopup {
  // 12/16 真機量到的提示框類別是 Qt663QWindowToolSaveBits（數字是 Qt 版本，會變，所以只看結尾）。
  // 工具提示是 Qt663QWindowToolTipSaveBits：結尾是 ToolTipSaveBits，不算。
  public const string Suffix = "QWindowToolSaveBits";
  public static bool PopupClass(string cls) { return cls != null && cls.EndsWith(Suffix, StringComparison.Ordinal); }
  // 是不是 LINE 的提示框（BG-SPEC-5 E1）：類別對、而且同時符合
  //   1. 擁有者是參考視窗（LINE 主視窗；filedl 另外拿檔案清單視窗來比），或中心點落在參考視窗中心 ±60 像素內；
  //   2. 寬 120～600、高 60～400（真機 280×128）。
  // LINE 的新訊息通知如果也是這個類別，通常在螢幕角落、不是主視窗擁有的：兩條都不符合，不算。
  // rl、rt、rr、rb：參考視窗的矩形（螢幕座標）；讀不到（寬或高不是正的）就只看擁有者。
  public static bool IsPopup(LineTopWin w, IntPtr refWin, int rl, int rt, int rr, int rb) {
    if (w == null || !PopupClass(w.Cls)) return false;
    int width = w.R - w.L, height = w.B - w.T;
    if (width < 120 || width > 600 || height < 60 || height > 400) return false;
    if (refWin != IntPtr.Zero && w.Owner == refWin) return true;
    if (rr <= rl || rb <= rt) return false;
    double cx = (w.L + w.R) / 2.0, cy = (w.T + w.B) / 2.0, mx = (rl + rr) / 2.0, my = (rt + rb) / 2.0;
    return Math.Abs(cx - mx) <= 60 && Math.Abs(cy - my) <= 60;
  }
}
// ==== 提示框判定 結束 ====
