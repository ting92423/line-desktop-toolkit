"""唯讀查電腦版 LINE 的對話紀錄、取出圖片／語音／影片（借私人助理 line-watcher 的解密引擎）。

用法（一律加 -I，避免從目前資料夾載入別的模組）：
  python -I line_reader.py find <一句話的片段> [更多片段...]
      全表掃描，列出含這句話的訊息：rowid、台北時間、聊天室代碼、前 40 字。約 30～60 秒。
  python -I line_reader.py rows <聊天室代碼> <起始 rowid> <結束 rowid>
      列出該聊天室在這段 rowid 內的所有訊息完整欄位（走索引，1 秒內）；圖片訊息（_contentType=1）會帶 thumbPath。
  python -I line_reader.py chats <名稱片段>
      從聯絡人（含老闆取的暱稱）與群組名稱找聊天室代碼（找不到就改用 find）。
  python -I line_reader.py image <存放資料夾> <rowid> [更多 rowid...]
      把這幾則圖片訊息解密存成圖檔；本機有原圖就存原圖，沒有就存縮圖並列出要在電腦版點開的訊息。
  python -I line_reader.py images <存放資料夾> <聊天室代碼> <起日 YYYY-MM-DD> <迄日 YYYY-MM-DD>
      同上，取出該聊天室在這段日期（台北時間，含迄日）內的所有圖片。走索引，通常幾秒。
  python -I line_reader.py voice <存放資料夾> <rowid> [更多 rowid...] [--no-asr]
  python -I line_reader.py voices <存放資料夾> <聊天室代碼> <起日> <迄日> [--no-asr]
      語音訊息：本機有檔就存成 .m4a 並在本機轉成繁中逐字稿（旁邊的同名 .txt），逐則印「rowid 時間 長度 逐字稿」；
      還沒下載的列出「要在電腦版播放一次的 rowid」。--no-asr 只存檔不轉文字。
  python -I line_reader.py media <存放資料夾> <聊天室代碼> <起日> <迄日> [--no-asr]
      圖片＋語音（含逐字稿）＋影片一次取出，照時間排序，最後印統計。

只讀：不寫 LINE 資料庫、不寫 LINE 的資料夾，也不寫 line-watcher 的 state.json（通行碼只從 passphrase.bin 讀，不掃記憶體）。
限制與完整流程見同資料夾 README.md。
"""
import collections
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

if sys.stdout:  # 排程用 pythonw 跑時沒有 stdout
    sys.stdout.reconfigure(encoding="utf-8")  # -I 會忽略 PYTHONIOENCODING，中文要自己設
HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.environ.get("LINE_ENGINE_DIR") or os.path.join(HERE, "engine")
for _folder in (ENGINE, HERE):  # -I 不會把腳本所在資料夾放進 sys.path
    if _folder not in sys.path:
        sys.path.insert(0, _folder)
import watcher  # noqa: E402
from reader import Database, PageError, PageSource  # noqa: E402
import line_media as M  # noqa: E402  （不開資料庫、不碰畫面；line_index、line_asr 用到才載入）

TPE = timezone(timedelta(hours=8))
IMAGE, VIDEO, VOICE = 1, 2, 3
LINE_DIR = os.path.join(os.environ["LOCALAPPDATA"], "LINE") if os.environ.get("LOCALAPPDATA") else None


def when(ms):
    return datetime.fromtimestamp(ms / 1000, TPE).strftime("%Y-%m-%d %H:%M:%S") if isinstance(ms, (int, float)) else "?"


def open_db():
    path = watcher.database_path()
    if not path:
        sys.exit("找不到電腦版 LINE 資料庫（LINE 沒裝或沒登入過）")
    passphrase, reason = watcher.get_passphrase(watcher.data_directory(), path, {"lastScan": 0}, allow_scan=False)
    if reason:
        sys.exit(f"打不開資料庫：{reason}（passphrase.bin 沒有這個資料庫的通行碼；要由老闆跑一次 watcher.py --find-key）")
    return PageSource(path, passphrase)


def read_db(work, attempts=4, wait=10):
    """開資料庫跑 work(source) 並回傳結果；讀到 LINE 寫一半的頁（PageError）就整個重開重讀，最多 attempts 次。"""
    for attempt in range(1, attempts + 1):
        try:
            with open_db() as source:
                return work(source)
        except PageError:
            if attempt == attempts:
                raise
            print(f"讀到 LINE 寫一半的頁，{wait} 秒後整個重讀（第 {attempt + 1} 次）", file=sys.stderr, flush=True)
            time.sleep(wait)


def day_range(start, end):
    """台北時間的起日、迄日（含）→ (起始毫秒, 結束毫秒)，結束不含。"""
    low = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=TPE)
    high = datetime.strptime(end, "%Y-%m-%d").replace(tzinfo=TPE) + timedelta(days=1)
    return int(low.timestamp() * 1000), int(high.timestamp() * 1000)


def cmd_find(markers):
    with open_db() as source:
        table, columns = Database(source).table("_message", ("_chatId", "_createdTime", "_text"))
        ci, ti, xi = columns.index("_chatId"), columns.index("_createdTime"), columns.index("_text")
        count = 0
        # 要搜全文，索引幫不上忙；rowid 不照時間排（舊訊息可能晚同步進來），所以一律全表掃，不用時間提早停
        for rowid, row in table.rows():
            count += 1
            text = row[xi]
            if isinstance(text, str) and any(m in text for m in markers):
                print(rowid, when(row[ti]), row[ci], text[:40].replace("\n", " "))
        print(f"掃了 {count} 列")


def chat_rows(source, chat, low, high):
    """該聊天室 rowid 在 [low, high] 的訊息 → (欄位名, [(rowid, 欄位值 list)])，rowid 由小到大。
    先沿 (_chatId, _createdTime, …) 索引拿到這個聊天室的 rowid，再只取需要的列；沒有索引就全表掃到 high。"""
    import line_index as X
    table, columns = Database(source).table("_message", ("_id", "_chatId"))
    ci = columns.index("_chatId")
    root = X.find_index_root(source)
    if root is not None:
        try:
            wanted = [rowid for rowid, _, _ in X.iter_chat_rowids(source, root, chat) if low <= rowid <= high]
            found = X.fetch_rows(source, table.root, wanted, table.width)
            if len(found) == len(set(wanted)) and all(values[ci] == chat for values in found.values()):
                return columns, sorted(found.items())
        except PageError:
            raise
        except Exception:  # 索引跟預期不同：照舊全表掃，不要整個失敗
            pass
    rows = []
    for rowid, row in table.rows(minimum=low - 1):
        if rowid > high:
            break
        if row[ci] == chat:
            rows.append((rowid, row))
    return columns, rows


def cmd_rows(chat, low, high):
    columns, rows = read_db(lambda source: chat_rows(source, chat, low, high))
    for rowid, row in rows:
        message = dict(zip(columns, row))
        slim = {k: (v if not isinstance(v, (bytes, bytearray)) else f"<bytes {len(v)}>")
                for k, v in message.items() if v not in (None, "", 0) and k != "_chatId"}
        print(rowid, when(message.get("_createdTime")), json.dumps(slim, ensure_ascii=False, default=str)[:1500])


def contact_names(contact):
    """聯絡人的各種名字：老闆取的暱稱（_friendDetail）、對方的個人檔名稱（_targetProfileDetail）、舊欄位。"""
    names = [str(contact.get(k) or "") for k in ("_displayName", "_displayNameOverridden")]
    for column, path in (("_targetProfileDetail", ("profileName",)), ("_friendDetail", ("user", "overriddenName"))):
        try:
            value = json.loads(contact.get(column) or "{}")
            for key in path:
                value = value.get(key) if isinstance(value, dict) else None
        except (TypeError, ValueError):
            value = None
        names.append(value if isinstance(value, str) else "")
    return [n for n in dict.fromkeys(names) if n]


def cmd_chats(fragment):
    def work(source):
        db = Database(source)
        found = []
        for c in watcher.named_rows(db, "_contact", ("_mid", "_displayName")):
            names = contact_names(c)
            if any(fragment in n for n in names):
                found.append(("聯絡人", c["_mid"], *names))
        for g in watcher.named_rows(db, "_groupChat", ("_chatMid", "_chatName")):
            if fragment in str(g.get("_chatName") or ""):
                found.append(("群組", g["_chatMid"], g["_chatName"]))
        return found
    for line in read_db(work):
        print(*line)


# ── 圖片／語音／影片 ──────────────────────────────────────────────────
# 認檔、解密都在 line_media.py（12/15 起；舊版的 find_original 每張圖都重掃聊天室快取，慢約 9 倍）：
# .eimg 是 LINE「端對端加密」的檔案原樣；每則訊息的 _contentInfo.keyMaterial 推出 AES-CTR 金鑰和 HMAC 金鑰，
# 檔尾 32 bytes 的 HMAC 對得上才算解對。縮圖（thumbPath）和原圖用同一把金鑰。語音是明文 m4a（大小＝FILE_SIZE）。

def parsed(message):
    try:
        info = json.loads(message.get("_contentInfo") or "{}")
        meta = json.loads(message.get("_contentMetadata") or "{}")
    except (TypeError, ValueError):
        return {}, {}
    return (info if isinstance(info, dict) else {}), (meta if isinstance(meta, dict) else {})


def follow_up(message, kind):
    """失敗或只拿到縮圖時，老闆在電腦版點開／播放一次有沒有用：有用回傳 True。
    收回的、伺服器上已經沒有的（mediaStatus=404，多半過期）、沒有金鑰又認不出檔的，點了也拿不到。"""
    if kind not in (M.FAIL, M.THUMB, M.VIDEO_THUMB):
        return False
    info, meta = parsed(message)
    if meta.get("UNSENT") or "404" in (str(info.get("mediaStatus")), str(meta.get("mediaStatus"))):
        return False
    ctype = message.get("_contentType")
    if ctype == IMAGE:
        return bool(info.get("keyMaterial"))
    if ctype == VOICE:
        return bool(info.get("keyMaterial") or meta.get("FILE_SIZE"))
    return bool(info.get("keyMaterial"))


def duration_text(message, fallback=None):
    """語音／影片長度（_contentMetadata 的 DURATION 毫秒）→ m:ss；沒有就用 fallback（秒）。"""
    meta = parsed(message)[1]
    try:
        ms = int(meta.get("DURATION") or meta.get("AUDLEN") or 0)
    except (TypeError, ValueError):
        ms = 0
    seconds = round(ms / 1000) if ms else (round(fallback) if isinstance(fallback, (int, float)) else None)
    return "?:??" if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"


def check_outdir(outdir):
    """存放資料夾不能在 LINE 自己的資料夾裡（只讀 LINE，不寫它的檔案）。"""
    if LINE_DIR:
        root = os.path.normcase(os.path.abspath(LINE_DIR)).rstrip("\\/") + os.sep
        if (os.path.normcase(os.path.abspath(outdir)).rstrip("\\/") + os.sep).startswith(root):
            sys.exit("存放資料夾不能放在 LINE 的資料夾裡，請換一個位置")


Record = collections.namedtuple("Record", "rowid message kind detail")   # detail：存檔路徑或失敗原因


def save_all(outdir, items, index=None):
    """每則照 line_media 的規則認檔、存檔；同一次執行共用一份快取索引（只掃一次快取）。回傳 [Record]。"""
    check_outdir(outdir)
    os.makedirs(outdir, exist_ok=True)
    index = index or M.CacheIndex()
    return [Record(rowid, message, *M.save(outdir, rowid, message, index)) for rowid, message in items]


def transcribe(records, asr=True, transcriber=None):
    """存好的語音轉逐字稿（line_asr，本機、低優先權）：回傳 {rowid: line_asr 的結果 dict}。asr=False 就不轉。"""
    voices = [r for r in records if r.kind == M.VOICE_KIND]
    if not asr or not voices:
        return {}
    if transcriber is None:
        import line_asr

        def progress(line):   # 轉文字程式的進度（載入模型、第幾個、轉到第幾秒；不含逐字稿）印在 stderr
            if line.strip():
                print(f"  {line}", file=sys.stderr, flush=True)

        def transcriber(paths):
            return line_asr.transcribe(paths, log=progress)
    print(f"（本機轉文字中：{len(voices)} 則語音。要先載入模型，通常 10～30 秒；硬碟冷或電腦很忙時可能好幾分鐘，"
          f"下面會印進度）", file=sys.stderr, flush=True)
    results = transcriber([r.detail for r in voices])
    return {r.rowid: result for r, result in zip(voices, results)}


def voice_text(record, texts, asr=True):
    """語音那一行的「逐字稿」欄。"""
    if record.kind != M.VOICE_KIND:
        return f"（{record.detail}）"
    result = texts.get(record.rowid)
    if not asr or result is None:
        return f"（沒轉文字）{record.detail}"
    if result.get("error"):
        return f"（轉文字失敗：{result['error']}）{record.detail}"
    return result.get("text") or "（聽不出內容）"


def need_list(records, kinds=None):
    picked = [r for r in records if follow_up(r.message, r.kind) and (kinds is None or r.message.get("_contentType") in kinds)]
    return [f"{r.rowid}（{when(r.message.get('_createdTime'))}）" for r in picked]


def print_list(title, entries, limit=30):
    if entries:
        print(title)
        print("  " + "、".join(entries[:limit]) + (f"……等 {len(entries)} 則" if len(entries) > limit else ""))


def report_images(outdir, items, index=None):
    records = save_all(outdir, items, index)
    tally = collections.Counter(r.kind for r in records)
    for r in records:
        print(r.kind, r.rowid, when(r.message.get("_createdTime")), r.detail)
    print(f"共 {len(records)} 張：原圖 {tally[M.ORIGINAL]}、縮圖 {tally[M.THUMB]}、失敗 {tally[M.FAIL]}")
    print_list("要原圖：趁還沒過期，在電腦版 LINE 點開這幾則的大圖（看圖視窗按左右鍵可以一張張切過去），再跑一次本工具：",
               need_list(records))
    return records


def report_voices(outdir, items, asr=True, index=None, transcriber=None):
    records = save_all(outdir, items, index)
    texts = transcribe(records, asr, transcriber)
    for r in records:
        fallback = (texts.get(r.rowid) or {}).get("duration")
        print(r.rowid, when(r.message.get("_createdTime")), duration_text(r.message, fallback), voice_text(r, texts, asr))
    print(voice_summary(records, texts, asr))
    print_list("要在電腦版播放一次的 rowid（播放後再跑一次本工具就會存到、轉成文字）：", need_list(records))
    return records, texts


def voice_summary(records, texts, asr=True):
    saved = [r for r in records if r.kind == M.VOICE_KIND]
    failed = [r for r in records if r.kind != M.VOICE_KIND]
    play = sum(follow_up(r.message, r.kind) for r in failed)
    if asr:
        results = [texts.get(r.rowid) or {"error": "沒有結果"} for r in saved]
        done = sum(1 for x in results if not x.get("error") and not x.get("skipped"))
        skipped = sum(1 for x in results if not x.get("error") and x.get("skipped"))
        how = f"轉好 {done}、已轉過 {skipped}、轉文字失敗 {len(results) - done - skipped}"
    else:
        how = "沒轉文字"
    return (f"共 {len(records)} 則語音：存了 {len(saved)} 則（{how}）、還沒下載 {play} 則、"
            f"拿不到 {len(failed) - play} 則（收回、伺服器已沒有或非端對端加密）")


def report_media(outdir, items, asr=True, index=None, transcriber=None):
    records = save_all(outdir, items, index)
    texts = transcribe(records, asr, transcriber)
    for r in records:
        stamp = when(r.message.get("_createdTime"))
        if r.message.get("_contentType") == VOICE:
            fallback = (texts.get(r.rowid) or {}).get("duration")
            label = r.kind if r.kind == M.FAIL else "語音"
            print(label, r.rowid, stamp, duration_text(r.message, fallback), voice_text(r, texts, asr))
        else:
            print(r.kind, r.rowid, stamp, r.detail)
    tally = collections.Counter(r.kind for r in records)
    print(f"共 {len(records)} 則：" + "、".join(f"{k} {tally[k]}" for k in M.KINDS))
    voices = [r for r in records if r.message.get("_contentType") == VOICE]
    if voices:
        print("語音：" + voice_summary(voices, texts, asr).split("：", 1)[1])
    print_list("要原圖：趁還沒過期，在電腦版 LINE 點開這幾張圖的大圖，再跑一次本工具：", need_list(records, (IMAGE,)))
    print_list("要語音：在電腦版播放一次這幾則，再跑一次本工具：", need_list(records, (VOICE,)))
    print_list("要影片原檔：在電腦版播放或儲存這幾則，再跑一次本工具：", need_list(records, (VIDEO,)))
    return records, texts


MEDIA_COLUMNS = ("_chatId", "_contentType", "_createdTime", "_contentInfo", "_contentMetadata")


def messages_by_rowid(rowids):
    """指定的 rowid → {rowid: 訊息 dict}（找不到的不放）。一次取完，不用一列一列從頭找。"""
    import line_index as X

    def work(source):
        table, columns = Database(source).table("_message", MEDIA_COLUMNS)
        found = X.fetch_rows(source, table.root, rowids, table.width)
        return {rowid: dict(zip(columns, values)) for rowid, values in found.items()}
    return read_db(work)


def messages_in_days(chat, start, end, types):
    """該聊天室在這段日期（台北時間，含迄日）內指定種類的訊息，照時間排序。走索引（找不到索引才全表掃）。"""
    import line_index as X
    low, high = day_range(start, end)
    found = X.messages(open_db, list(MEDIA_COLUMNS[3:]), chats=[chat], since_ms=low, until_ms=high, types=types)
    return sorted(found, key=lambda item: (item[1]["_createdTime"], item[0]))


def pick(rowids, rows, ctype, label):
    items = []
    for rowid in rowids:
        message = rows.get(rowid)
        if not message or message.get("_contentType") != ctype:
            print("跳過", rowid, f"不是{label}訊息" if message else "找不到這個 rowid")
            continue
        items.append((rowid, message))
    return items


def cmd_image(outdir, rowids):
    report_images(outdir, pick(rowids, messages_by_rowid(rowids), IMAGE, "圖片"))


def cmd_images(outdir, chat, start, end):
    report_images(outdir, messages_in_days(chat, start, end, (IMAGE,)))


def cmd_voice(outdir, rowids, asr=True):
    report_voices(outdir, pick(rowids, messages_by_rowid(rowids), VOICE, "語音"), asr)


def cmd_voices(outdir, chat, start, end, asr=True):
    report_voices(outdir, messages_in_days(chat, start, end, (VOICE,)), asr)


def cmd_media(outdir, chat, start, end, asr=True):
    report_media(outdir, messages_in_days(chat, start, end, (IMAGE, VIDEO, VOICE)), asr)


def main(argv):
    asr = "--no-asr" not in argv
    args = [a for a in argv if a != "--no-asr"]
    command = args[0] if args else ""
    if len(args) >= 3 and command == "image":
        cmd_image(args[1], [int(r) for r in args[2:]])
    elif len(args) == 5 and command == "images":
        cmd_images(*args[1:5])
    elif len(args) >= 3 and command == "voice":
        cmd_voice(args[1], [int(r) for r in args[2:]], asr)
    elif len(args) == 5 and command == "voices":
        cmd_voices(*args[1:5], asr=asr)
    elif len(args) == 5 and command == "media":
        cmd_media(*args[1:5], asr=asr)
    elif len(args) >= 2 and command == "find":
        cmd_find(args[1:])
    elif len(args) == 4 and command == "rows":
        cmd_rows(args[1], int(args[2]), int(args[3]))
    elif len(args) == 2 and command == "chats":
        cmd_chats(args[1])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
