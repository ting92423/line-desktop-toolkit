"""電腦版 LINE 的圖片／語音／影片：在本機快取裡認檔、解密（12/15 加）。

只讀：不開資料庫、不碰畫面、不寫 LINE 的任何檔案。給別的程式 import 用，本身沒有命令列：

  import line_media as M
  index = M.CacheIndex()                        # 同一次執行共用一個；第一次用到才掃快取（約 5 秒）
  result = M.locate(message, index)             # message＝_message 的一列（dict）
  kind, path_or_note = M.save(outdir, rowid, message, index)

message 要有 _chatId、_contentType、_contentInfo、_contentMetadata、_createdTime。
kind 是 原圖／縮圖／語音／影片／影片縮圖／失敗；失敗時 note 寫原因（收回、沒金鑰、沒下載、MAC 不對…）。

認檔規則（12/15 查清楚）：
  - 端對端加密的檔案＝AES-256-CTR＋檔尾 32 bytes HMAC，金鑰由該則 keyMaterial 用 HKDF 推出（同 line_reader）。
    快取裡的加密原檔大小＝FILE_SIZE＋32，用「這則的金鑰驗 MAC」認，對得上才算，不會認錯。
  - 圖片：先找自己聊天室資料夾 → 再找整個帳號快取裡同大小的檔 → 再照舊工具的規則試自己聊天室資料夾的其他檔
    （大小對不上的；先解第一個 16 bytes 看像不像檔頭，像才整個驗 MAC）→ 最後退回 thumbPath 縮圖。
  - 語音：電腦版要「播放或儲存」才會下載。唯一找到的實例是「沒有副檔名、明文 M4A、大小剛好＝FILE_SIZE」，
    而且不在那則訊息的聊天室資料夾，所以掃整個帳號快取：明文 ftyp 且大小＝FILE_SIZE（再用 mvhd 長度對
    DURATION ±400ms 排除同大小撞號），或大小＝FILE_SIZE＋32 且金鑰驗 MAC 過。
  - 影片：原檔（加密或明文 ftyp，同上）→ thumbPath 縮圖（同一把金鑰）。
  - 沒有 keyMaterial 的（非端對端加密）目前解不開，note 會寫清楚。
"""
import base64
import hashlib
import hmac
import json
import os
import re
import time
from collections import defaultdict, namedtuple
from datetime import datetime, timedelta, timezone

TPE = timezone(timedelta(hours=8))
DEFAULT_CACHE_ROOT = os.path.join(os.environ.get("LOCALAPPDATA", ""), "LINE", "Cache")

IMAGE, VIDEO, VOICE = 1, 2, 3
ORIGINAL, THUMB, VOICE_KIND, VIDEO_KIND, VIDEO_THUMB, FAIL = "原圖", "縮圖", "語音", "影片", "影片縮圖", "失敗"
KINDS = (ORIGINAL, THUMB, VOICE_KIND, VIDEO_KIND, VIDEO_THUMB, FAIL)
VOICE_TOLERANCE_MS = 400    # 明文語音：mvhd 長度和 DURATION 差多少以內才算同一則
VIDEO_TOLERANCE_MS = 1000   # 明文影片：影片的 DURATION 比較粗，放寬一點
HEAD = 16                   # 預先看的檔頭長度（剛好一個 AES 區塊）
HEX40 = re.compile(r"[0-9a-f]{40}")

Result = namedtuple("Result", "kind data ext note")


# ── 解密（從 line_reader 抄來；不 import 它，免得一 import 就改 stdout、載入 watcher）──────

def file_keys(key_material):
    """keyMaterial（base64）→ (AES 金鑰, HMAC 金鑰, CTR 起始值 12 bytes)。"""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    derived = HKDF(hashes.SHA256(), 76, None, b"FileEncryption").derive(base64.b64decode(key_material))
    return derived[:32], derived[32:64], derived[64:76]


def decrypt_blob(blob, keys):
    """MAC 對得上就回傳明文，對不上回傳 None。"""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    enc_key, mac_key, nonce = keys
    if len(blob) < 33 or not hmac.compare_digest(hmac.new(mac_key, blob[:-32], hashlib.sha256).digest(), blob[-32:]):
        return None
    return Cipher(algorithms.AES(enc_key), modes.CTR(nonce + b"\0\0\0\0")).decryptor().update(blob[:-32])


def decrypt_file(path, keys):
    try:
        with open(path, "rb") as handle:
            return decrypt_blob(handle.read(), keys)
    except OSError:
        return None


def first_block_stream(keys):
    """CTR 第一個區塊的金鑰流；拿來跟檔頭 XOR，就能先看解出來的前 16 bytes 像不像檔案（不用讀整個檔）。"""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    enc_key, _, nonce = keys
    encryptor = Cipher(algorithms.AES(enc_key), modes.ECB()).encryptor()
    return encryptor.update(nonce + b"\0\0\0\0") + encryptor.finalize()


def peek(head, stream):
    return bytes(a ^ b for a, b in zip(head, stream))


# ── 認檔頭、讀 mp4 長度 ─────────────────────────────────────────────────

def sniff(data):
    """檔頭 → 副檔名（不含點）；認不出來回傳 bin。ftyp 的 brand：M4A→m4a、qt→mov、其他→mp4。"""
    head = bytes(data[:16])
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"M4A ", b"M4B "):
            return "m4a"
        if brand == b"qt  ":
            return "mov"
        return "mp4"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"GIF8"):
        return "gif"
    if head.startswith(b"RIFF") and len(head) >= 12:
        return {b"WEBP": "webp", b"WAVE": "wav", b"AVI ": "avi"}.get(head[8:12], "bin")
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(b"#!AMR"):
        return "amr"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "mp3"
    if head[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "aac"
    if head.startswith(b"\x1aE\xdf\xa3"):
        return "webm"
    return "bin"


def _boxes(read_at, start, end):
    """依序列出 [start, end) 裡的 mp4 box：(種類, 內容開頭, box 結尾)。box 被截斷就把結尾截到 end 後停。"""
    pos = start
    while pos + 8 <= end:
        header = read_at(pos, 16)
        if len(header) < 8:
            return
        size, kind, body = int.from_bytes(header[:4], "big"), header[4:8], pos + 8
        if size == 1:
            if len(header) < 16:
                return
            size, body = int.from_bytes(header[8:16], "big"), pos + 16
        elif size == 0:
            size = end - pos
        if size < body - pos:
            return
        if pos + size > end:
            yield kind, body, end
            return
        yield kind, body, pos + size
        pos += size


def _duration(read_at, end):
    for kind, body, box_end in _boxes(read_at, 0, end):
        if kind != b"moov":
            continue
        for inner, start, inner_end in _boxes(read_at, body, box_end):
            if inner != b"mvhd":
                continue
            data = read_at(start, min(inner_end - start, 32))
            if len(data) >= 32 and data[0] == 1:
                scale, length, unknown = int.from_bytes(data[20:24], "big"), int.from_bytes(data[24:32], "big"), 2 ** 64 - 1
            elif len(data) >= 20 and data[0] == 0:
                scale, length, unknown = int.from_bytes(data[12:16], "big"), int.from_bytes(data[16:20], "big"), 2 ** 32 - 1
            else:
                return None
            if not scale or length == unknown:
                return None
            return round(length * 1000 / scale)
        return None
    return None


def mp4_duration_ms(source):
    """mp4／m4a 的總長度（毫秒），從 moov/mvhd 讀；讀不到回傳 None。
    source 可以是 bytes（檔頭；moov 不在這段裡就回傳 None）或檔案路徑（moov 在檔尾也讀得到，只讀 box 標頭）。"""
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = bytes(source)
        return _duration(lambda pos, size: data[pos:pos + size], len(data))
    try:
        with open(source, "rb") as handle:
            end = os.fstat(handle.fileno()).st_size

            def read_at(pos, size):
                handle.seek(pos)
                return handle.read(size)
            return _duration(read_at, end)
    except (OSError, TypeError, ValueError):
        return None


# ── 快取索引 ──────────────────────────────────────────────────────────

class CacheIndex:
    """LINE 快取（%LOCALAPPDATA%/LINE/Cache）裡所有帳號資料夾的檔案清單，同一次執行只掃一次。

    兩張表：「大小 → 路徑清單」、「聊天室資料夾（聊天室代碼的 SHA1）→ 路徑清單」；另外記住讀過的檔頭。
    帳號資料夾＝快取根目錄下 40 碼十六進位的資料夾（qmlcache 之類的不算）。
    LINE 在這次執行中途又存了新檔（例如剛點開原圖）時，呼叫 refresh() 重掃。"""

    def __init__(self, cache_root=None):
        self.cache_root = cache_root or DEFAULT_CACHE_ROOT
        self.scans = 0
        self.scan_seconds = 0.0
        self.file_count = 0
        self._sizes = self._chats = self._size_of = None
        self._heads = {}

    def refresh(self):
        self._sizes = self._chats = self._size_of = None
        self._heads = {}

    def _ensure(self):
        if self._sizes is None:
            self._scan()

    def _scan(self):
        started = time.perf_counter()
        sizes, chats, size_of = defaultdict(list), defaultdict(list), {}
        try:
            accounts = [e.path for e in os.scandir(self.cache_root) if e.is_dir() and HEX40.fullmatch(e.name)]
        except OSError:
            accounts = []
        for account in accounts:
            stack = [(account, None)]   # (資料夾, 所屬聊天室資料夾名；None＝帳號這層、""＝不是聊天室資料夾)
            while stack:
                folder, chat = stack.pop()
                try:
                    entries = list(os.scandir(folder))
                except OSError:
                    continue
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if chat is None:
                                stack.append((entry.path, entry.name if HEX40.fullmatch(entry.name) else ""))
                            else:
                                stack.append((entry.path, chat))
                            continue
                        size = entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
                    sizes[size].append(entry.path)
                    size_of[entry.path] = size
                    if chat:
                        chats[chat].append(entry.path)
        for table in (sizes, chats):
            for paths in table.values():
                paths.sort()
        self._sizes, self._chats, self._size_of = dict(sizes), dict(chats), size_of
        self.file_count = len(size_of)
        self.scans += 1
        self.scan_seconds = time.perf_counter() - started

    def paths_of_size(self, size):
        self._ensure()
        return list(self._sizes.get(size, ()))

    def chat_files(self, chat_id):
        """這個聊天室在所有帳號底下的快取檔（含子資料夾）。"""
        self._ensure()
        return list(self._chats.get(hashlib.sha1(str(chat_id).encode()).hexdigest(), ()))

    def size_of(self, path):
        self._ensure()
        return self._size_of.get(path)

    def head(self, path):
        """檔案前 16 bytes（讀過就記住）；讀不到回傳 b""。"""
        if path not in self._heads:
            try:
                with open(path, "rb") as handle:
                    self._heads[path] = handle.read(HEAD)
            except OSError:
                self._heads[path] = b""
        return self._heads[path]


_default_index = None


def default_index():
    global _default_index
    if _default_index is None:
        _default_index = CacheIndex()
    return _default_index


# ── 認檔 ──────────────────────────────────────────────────────────────

def _same(a, b):
    return bool(a) and bool(b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _fail(note):
    return Result(FAIL, None, None, note)


def _thumb_path(info):
    thumb = info.get("thumbPath") or ""
    return thumb.replace("/", os.sep) if isinstance(thumb, str) else ""


def _is_404(info, meta):
    return "404" in (str(info.get("mediaStatus")), str(meta.get("mediaStatus")))


def _find_encrypted(index, chat, keys, size, exclude="", deep=False):
    """找用這把金鑰加密的檔：自己聊天室資料夾同大小 → 全帳號同大小 →（deep）自己聊天室資料夾其他大小。
    回傳 (明文, 說明) 或 None。"""
    tried = set()

    def attempt(path):
        if path in tried or _same(path, exclude):
            return None
        tried.add(path)
        return decrypt_file(path, keys)

    own = index.chat_files(chat)
    if size:
        target = size + 32
        for path in [p for p in own if index.size_of(p) == target]:
            plain = attempt(path)
            if plain is not None:
                return plain, "在自己聊天室的快取資料夾（大小、金鑰都對）"
        for path in index.paths_of_size(target):
            plain = attempt(path)
            if plain is not None:
                return plain, "在別的快取資料夾（大小、金鑰都對）"
    if deep:
        # 舊工具（line_reader.find_original）會把聊天室資料夾裡每個檔都整個讀進來驗；
        # 這裡先用檔頭解第一個區塊，像檔案才整個驗 MAC，結果一樣但快很多（解出來認不出檔頭的會漏，極少見）
        stream = first_block_stream(keys)
        rest = [p for p in own if p not in tried and not _same(p, exclude)]
        for path in sorted(rest, key=lambda p: index.size_of(p) or 0, reverse=True):
            head = index.head(path)
            if len(head) < HEAD or sniff(peek(head, stream)) == "bin":
                continue
            plain = attempt(path)
            if plain is not None:
                why = "但大小和 FILE_SIZE 不同" if size else "這則沒有 FILE_SIZE"
                return plain, f"在自己聊天室的快取資料夾（金鑰對，{why}）"
    return None


def _find_plain_media(index, size, duration, tolerance):
    """全帳號快取裡大小＝size 的明文 ftyp 檔；有 DURATION 就用 mvhd 長度比對（差 tolerance 以內，取最接近的）。
    回傳路徑或 None。"""
    best, best_gap = None, None
    for path in index.paths_of_size(size):
        if index.head(path)[4:8] != b"ftyp":
            continue
        if duration:
            got = mp4_duration_ms(path)
            if got is None or abs(got - duration) > tolerance:
                continue
            gap = abs(got - duration)
        else:
            gap = 0
        if best_gap is None or gap < best_gap:
            best, best_gap = path, gap
    return best


def _read(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _locate_image(message, info, meta, index):
    if not info.get("keyMaterial"):
        return _fail("沒有 keyMaterial：這張圖非端對端加密，目前解不開（要原圖請發圖的人重傳，或從手機另存）")
    keys = file_keys(info["keyMaterial"])
    thumb = _thumb_path(info)
    found = _find_encrypted(index, message.get("_chatId"), keys, _int(meta.get("FILE_SIZE")), thumb, deep=True)
    if found:
        plain, where = found
        return Result(ORIGINAL, plain, sniff(plain), where)
    if not thumb or not os.path.isfile(thumb):
        if _is_404(info, meta):
            return _fail("伺服器上已經沒有這張（mediaStatus=404，可能過期），電腦版也沒有縮圖")
        return _fail("電腦版還沒下載這張（在電腦版捲到這則會下載縮圖）")
    plain = decrypt_file(thumb, keys)
    if plain is None:
        return _fail("縮圖 MAC 對不上，解不開")
    return Result(THUMB, plain, sniff(plain), "只有縮圖（要原圖：趁還沒過期在電腦版點開這張）")


def _locate_voice(message, info, meta, index):
    size = _int(meta.get("FILE_SIZE"))
    duration = _int(meta.get("DURATION") or meta.get("AUDLEN"))
    key = info.get("keyMaterial")
    if key and size:
        found = _find_encrypted(index, message.get("_chatId"), file_keys(key), size)
        if found:
            plain, where = found
            return Result(VOICE_KIND, plain, _voice_ext(plain), where)
    if size:
        path = _find_plain_media(index, size, duration, VOICE_TOLERANCE_MS)
        data = _read(path) if path else None
        if data is not None:
            how = "長度也對得上" if duration else "這則沒有 DURATION，只憑大小"
            return Result(VOICE_KIND, data, _voice_ext(data), f"明文檔，大小＝FILE_SIZE、{how}（不是用金鑰驗的）")
    if not key and not size:
        return _fail("沒有 keyMaterial 也沒有 FILE_SIZE：這則語音非端對端加密，目前解不開（認不出快取檔）")
    if _is_404(info, meta):
        return _fail("伺服器上已經沒有這則語音（mediaStatus=404，可能過期），電腦版也沒有存")
    return _fail("電腦版還沒播放過這則（要播放一次才會下載）")


def _voice_ext(data):
    ext = sniff(data)
    return "m4a" if ext in ("m4a", "mp4", "bin") else ext


def _locate_video(message, info, meta, index):
    size = _int(meta.get("FILE_SIZE"))
    duration = _int(meta.get("DURATION") or meta.get("duration"))
    key = info.get("keyMaterial")
    keys = file_keys(key) if key else None
    thumb = _thumb_path(info)
    if keys and size:
        found = _find_encrypted(index, message.get("_chatId"), keys, size, thumb)
        if found:
            plain, where = found
            return Result(VIDEO_KIND, plain, _video_ext(plain), where)
    if size:
        path = _find_plain_media(index, size, duration, VIDEO_TOLERANCE_MS)
        data = _read(path) if path else None
        if data is not None:
            return Result(VIDEO_KIND, data, _video_ext(data), "明文檔，大小＝FILE_SIZE（不是用金鑰驗的）")
    if not keys:
        return _fail("沒有 keyMaterial：這則影片非端對端加密，目前解不開")
    if not thumb or not os.path.isfile(thumb):
        if _is_404(info, meta):
            return _fail("伺服器上已經沒有這則影片（mediaStatus=404，可能過期），電腦版也沒有縮圖")
        return _fail("電腦版沒有這則影片的原檔，縮圖也還沒下載（捲到這則會下載縮圖；影片要在電腦版播放或儲存才會下載）")
    plain = decrypt_file(thumb, keys)
    if plain is None:
        return _fail("影片縮圖 MAC 對不上，解不開")
    return Result(VIDEO_THUMB, plain, sniff(plain), "只有影片縮圖（影片原檔要在電腦版播放或儲存才會下載）")


def _video_ext(data):
    ext = sniff(data)
    return "mp4" if ext == "bin" else ext


def locate(message, index=None):
    """在快取裡找這則圖片(1)／影片(2)／語音(3)，回傳 Result(kind, data, ext, note)；失敗時 data、ext 是 None。"""
    index = index or default_index()
    try:
        info = json.loads(message.get("_contentInfo") or "{}")
        meta = json.loads(message.get("_contentMetadata") or "{}")
    except (TypeError, ValueError):
        return _fail("欄位不是 JSON")
    if not isinstance(info, dict) or not isinstance(meta, dict):
        return _fail("欄位不是 JSON 物件")
    ctype = message.get("_contentType")
    label = {IMAGE: "這張圖", VIDEO: "這則影片", VOICE: "這則語音"}.get(ctype)
    if label is None:
        return _fail("不是圖片、影片或語音訊息")
    if meta.get("UNSENT"):
        return _fail(f"{label}已被收回，沒有內容")
    if ctype == IMAGE:
        return _locate_image(message, info, meta, index)
    if ctype == VOICE:
        return _locate_voice(message, info, meta, index)
    return _locate_video(message, info, meta, index)


def stamp(message):
    created = message.get("_createdTime")
    if isinstance(created, (int, float)):
        return datetime.fromtimestamp(created / 1000, TPE).strftime("%Y%m%d-%H%M%S")
    return "時間不明"


def save(outdir, rowid, message, index=None):
    """存成 <台北時間 YYYYmmdd-HHMMSS>_<rowid>_<kind>.<ext>；回傳 (kind, 路徑)，失敗回傳 ("失敗", 原因)。"""
    result = locate(message, index)
    if result.kind == FAIL:
        return FAIL, result.note
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, f"{stamp(message)}_{rowid}_{result.kind}.{result.ext}")
    with open(path, "wb") as handle:
        handle.write(result.data)
    return result.kind, path
