"""照聊天室走 _message 的索引 (_chatId, _createdTime, _contentType, …) 跳查一段時間內的訊息，取代全表掃。

12/15 實測（約 62.8 萬則，tests/check_index_real.py）：全表掃 56～183 秒；走索引 26 小時 0.2～1 秒、7 天約 1 秒、
30 天約 4 秒；30 天／7 天／26 小時／全部時間，type 1/2/3/14 的筆數、rowid、欄位值跟全表掃完全一致。
只讀：不寫 LINE 資料庫，也不寫 line-watcher 的 state.json。

給別的程式用（一律 python -I；匯入前把這個資料夾 sys.path.insert 進去）：
    import line_index as X
    with line_reader.open_db() as source:
        found = X.messages(source, ["_contentInfo", "_contentMetadata"], since_ms=起始毫秒, types=(1, 2, 3, 14))
        found.route    # "index"（走索引）或 "scan"（全表掃）；退回全表掃時 found.reason 寫原因
        for rowid, message in found:   # message 一定有 _chatId、_createdTime、_contentType，再加指定欄位
            ...
  source 也可以給「開資料庫的函式」（例如 line_reader.open_db）或 None（＝line_reader.open_db）。
  讀到 LINE 寫一半的頁（PageError）會整個重讀，最多 4 次、每次隔 10 秒（同 line_sweep.py）；每次重讀都重開一份資料庫。
  傳進來的是已開好的 source 時，第 2 次起用同一個檔案重開（通行碼只從 passphrase.bin 讀，不掃記憶體）。

範圍規則（索引和全表掃兩條路完全一樣，tests/test_index.py 有對照）：
  - since_ms 含、until_ms 不含；有給其中一個時，_createdTime 不是數字（空的、文字）的訊息不算。
  - 兩個都沒給：該聊天室全部訊息（含 _createdTime 是空的）。
  - chats=None：所有聊天室。讀 _chat 表的全部 _id（不靠 _lastUpdatedTime 篩），再沿著索引把每個出現過的
    _chatId 都跳一次——_chat 表沒有、索引裡有的也會查到（stats 的 index_only_chats）；
    _chat 表有、索引裡沒有的聊天室一則訊息都沒有（索引涵蓋每一列），不用再查。
  - types：只要這些 _contentType；None＝全部。
  - 順序：走索引是一個聊天室接一個、各自時間由舊到新；全表掃是 rowid 順序。要排序請自己排。
  - 結果先整批讀完才一筆筆交出（讀到一半遇到 PageError 要整個重來，邊讀邊交會重複）。
"""
import bisect
import os
import re
import sys
import time
import weakref

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import line_reader as L  # noqa: E402  （順便把解密引擎的資料夾放進 sys.path）
from reader import Database, PageError, PageSource, SchemaError, Table, decode_record, varint  # noqa: E402

BASE_COLUMNS = ("_chatId", "_createdTime", "_contentType")  # 索引前三欄要剛好是這三個
INDEX_INTERIOR, INDEX_LEAF, TABLE_INTERIOR, TABLE_LEAF = 2, 10, 5, 13
MAX_DEPTH = 40          # B-tree 不會這麼深；超過就當頁面壞了（防止壞頁造成無限遞迴）
NODE_CACHE = 1024       # 解過的索引頁最多記幾頁（超過就清掉重來；上層頁很少，清掉也很快解回來）
ATTEMPTS, RETRY_WAIT = 4, 10


class IndexMismatch(Exception):
    """索引說有這列，資料表卻找不到、或欄位值不同（索引跟預期不一樣）。"""


class _Done(Exception):
    """走到範圍上限，整個走訪結束。"""


# ── 純函式：值的排序、範圍 ──────────────────────────────────────────────

def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _rank(value):
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return 1
    if isinstance(value, str):
        return 2
    return 3


def compare_values(a, b):
    """照 SQLite 索引的排序比兩個值：空值 < 數字 < 文字 < 位元組。回傳 -1／0／1。
    文字用 BINARY（逐位元組比 UTF-8）；Python 字串照 Unicode 碼位比，順序跟它一樣。"""
    ra, rb = _rank(a), _rank(b)
    if ra != rb:
        return -1 if ra < rb else 1
    if ra == 0:
        return 0
    return (a > b) - (a < b)


def compare_prefix(key, bound):
    """key 的前 len(bound) 欄跟 bound 比；前綴一樣就回 0。"""
    for a, b in zip(key, bound):
        result = compare_values(a, b)
        if result:
            return result
    return 0


def before_range(key, lower, strict=False):
    """key 在下限之前（不要的那一側）。strict＝前綴等於下限也算之前。"""
    result = compare_prefix(key, lower)
    return result < 0 or (strict and result == 0)


def after_range(key, upper, strict=False):
    """key 在上限之後。strict＝前綴等於上限也算之後（上限不含）。"""
    result = compare_prefix(key, upper)
    return result > 0 or (strict and result == 0)


def chat_bounds(chat_id, since_ms=None, until_ms=None):
    """一個聊天室在索引裡的範圍：回傳 (下限, 下限是否不含, 上限, 上限是否不含)。"""
    lower = (chat_id,) if since_ms is None else (chat_id, since_ms)
    if until_ms is None:
        return lower, False, (chat_id,), False
    return lower, False, (chat_id, until_ms), True


def in_window(created, since_ms=None, until_ms=None):
    """兩條路共用的時間規則：since 含、until 不含；有窗時 _createdTime 要是數字。"""
    if since_ms is None and until_ms is None:
        return True
    if not is_number(created):
        return False
    return (since_ms is None or created >= since_ms) and (until_ms is None or created < until_ms)


# ── 讀 B-tree 頁（SQLite 檔案格式 1.6 節）─────────────────────────────────

def usable_size(source):
    """每頁可用的位元組數＝頁大小－保留位元組（資料庫標頭第 20 位元組）。"""
    page = source.get(1)
    return len(page) - page[20]


def local_size(size, usable, table_leaf=False):
    """格子的 payload 有多少放在本頁，其餘接溢位頁。索引頁和資料表葉頁的上限不同。"""
    max_local = usable - 35 if table_leaf else (usable - 12) * 64 // 255 - 23
    min_local = (usable - 12) * 32 // 255 - 23
    if size <= max_local:
        return size
    k = min_local + (size - min_local) % (usable - 4)
    return k if k <= max_local else min_local


def _payload(page, position, size, local, usable, get_page):
    end = position + local
    if end > usable:
        raise PageError()
    data = bytearray(page[position:end])
    if size > local:
        if end + 4 > usable:
            raise PageError()
        next_page = int.from_bytes(page[end:end + 4], "big")
        seen = set()
        while len(data) < size:
            if not next_page or next_page in seen:
                raise PageError()
            seen.add(next_page)
            overflow = get_page(next_page)
            data.extend(overflow[4:4 + min(size - len(data), usable - 4)])
            next_page = int.from_bytes(overflow[:4], "big")
    return bytes(data)


def read_index_cell(page, position, usable, get_page):
    """解一個索引格子；position 指向 payload 長度的 varint。回傳欄位值 list（最後一個是 rowid）。"""
    size, position = varint(page, position)
    return decode_record(_payload(page, position, size, local_size(size, usable), usable, get_page))


def read_table_cell(page, position, usable, get_page):
    """解一個資料表葉頁的格子：回傳 (rowid, 欄位值 list)。"""
    size, position = varint(page, position)
    rowid, position = varint(page, position)
    return rowid, decode_record(_payload(page, position, size, local_size(size, usable, True), usable, get_page))


def parse_page(page, number, usable, kinds):
    """頁首 → (種類, 各格子位置, 最右邊的子頁)；種類不在 kinds 或格子位置超出範圍就丟 PageError。"""
    offset = 100 if number == 1 else 0
    kind = page[offset]
    if kind not in kinds:
        raise PageError()
    interior = kind in (INDEX_INTERIOR, TABLE_INTERIOR)
    head = 12 if interior else 8
    count = int.from_bytes(page[offset + 3:offset + 5], "big")
    start = offset + head + 2 * count
    cells = [int.from_bytes(page[offset + head + 2 * i:offset + head + 2 * i + 2], "big") for i in range(count)]
    if start > usable or any(cell < start or cell >= usable for cell in cells):
        raise PageError()
    return kind, cells, int.from_bytes(page[offset + 8:offset + 12], "big") if interior else None


class IndexTree:
    """一棵索引 B-tree。把解過的頁和 key 記起來，同一份資料庫連續跳查很多個聊天室時不用重解上層頁。"""

    def __init__(self, source, root):
        self.source, self.root, self.usable = source, root, usable_size(source)
        self._nodes = {}

    def node(self, number):
        page = self.source.get(number)
        hit = self._nodes.get(number)
        if hit is None or hit[0] is not page:  # reader 換過這頁（重讀）就重解
            if len(self._nodes) >= NODE_CACHE:
                self._nodes.clear()
            kind, cells, right = parse_page(page, number, self.usable, (INDEX_INTERIOR, INDEX_LEAF))
            hit = self._nodes[number] = (page, kind, cells, right, {})
        return hit

    def key(self, node, i):
        page, kind, cells, _, keys = node
        if i not in keys:
            keys[i] = read_index_cell(page, cells[i] + (4 if kind == INDEX_INTERIOR else 0), self.usable, self.source.get)
        return keys[i]

    def walk(self, lower=None, lower_strict=False, upper=None, upper_strict=False, stopped=None):
        """依序產生落在 [lower, upper] 的 key（都是前綴，None＝不限）。
        stopped 給一個 list 時，會放進「第一個超過上限的 key」（走到索引尾就不放）。"""
        def before(key):
            return lower is not None and before_range(key, lower, lower_strict)

        def after(key):
            return upper is not None and after_range(key, upper, upper_strict)

        try:
            yield from self._walk(self.root, before, after, stopped, 0)
        except _Done:
            return

    def _walk(self, number, before, after, stopped, depth):
        if depth > MAX_DEPTH:
            raise PageError()
        node = self.node(number)
        page, kind, cells, right, _ = node
        low, high = 0, len(cells)  # 二分找第一個不在下限之前的格子；它左邊的子樹整個都在下限之前
        while low < high:
            middle = (low + high) // 2
            if before(self.key(node, middle)):
                low = middle + 1
            else:
                high = middle
        for i in range(low, len(cells)):
            if kind == INDEX_INTERIOR:
                yield from self._walk(int.from_bytes(page[cells[i]:cells[i] + 4], "big"), before, after, stopped, depth + 1)
            key = self.key(node, i)
            if after(key):
                if stopped is not None:
                    stopped.append(key)
                raise _Done()
            yield key
        if kind == INDEX_INTERIOR:
            yield from self._walk(right, before, after, stopped, depth + 1)

    def first(self, lower=None, strict=False):
        walker = self.walk(lower, strict)
        try:
            return next(walker, None)
        finally:
            walker.close()

    def chat_window(self, chat_id, since_ms=None, until_ms=None, stopped=None):
        lower, lower_strict, upper, upper_strict = chat_bounds(chat_id, since_ms, until_ms)
        for key in self.walk(lower, lower_strict, upper, upper_strict, stopped):
            if len(key) < 4 or not isinstance(key[-1], int):
                raise PageError()
            if in_window(key[1], since_ms, until_ms):
                yield key[-1], key[1], key[2]

    def chats(self):
        """索引裡出現過的每個 _chatId，一個聊天室只跳一次。"""
        key = self.first()
        while key is not None:
            yield key[0]
            nxt = self.first((key[0],), True)
            if nxt is not None and compare_values(nxt[0], key[0]) <= 0:
                raise PageError()  # 沒往前走＝索引順序壞了
            key = nxt

    def all_chats_window(self, since_ms=None, until_ms=None, seen=None):
        """所有聊天室的時間窗：產生 (chat, rowid, createdTime, contentType)。
        一個聊天室只跳一次：走完它的窗時停下來的那個 key 就是下一個聊天室的第一則。"""
        key = self.first()
        while key is not None:
            chat = key[0]
            if seen is not None:
                seen.append(chat)
            stopped = []
            for rowid, created, kind in self.chat_window(chat, since_ms, until_ms, stopped):
                yield chat, rowid, created, kind
            if not stopped:
                return  # 走到索引尾
            key = stopped[0]
            if compare_values(key[0], chat) == 0:  # 停在同一個聊天室 until 之後的訊息，另外跳到下一個聊天室
                key = self.first((chat,), True)
            if key is not None and compare_values(key[0], chat) <= 0:
                raise PageError()


_trees = weakref.WeakKeyDictionary()


def _tree(source, root):
    """同一個 source、同一個根頁共用一個 IndexTree（解過的頁不重解）。"""
    try:
        trees = _trees.setdefault(source, {})
    except TypeError:  # 這個 source 不能弱參照：每次新開一個
        return IndexTree(source, root)
    if root not in trees:
        trees[root] = IndexTree(source, root)
    return trees[root]


def fetch_rows(source, root, rowids, width=0):
    """一次取多列：回傳 {rowid: 欄位值 list}（不足 width 欄補 None；找不到的不放）。
    rowid 先排序，再只往需要的子樹走，每頁只讀一次（reader 的 Table.get 一列從頭找一次，慢很多）。"""
    usable = usable_size(source)
    found = {}

    def visit(number, items, depth):
        if depth > MAX_DEPTH:
            raise PageError()
        page = source.get(number)
        kind, cells, right = parse_page(page, number, usable, (TABLE_INTERIOR, TABLE_LEAF))
        if kind == TABLE_LEAF:
            want = set(items)
            for position in cells:
                _, after_size = varint(page, position)
                rowid, _ = varint(page, after_size)
                if rowid in want:
                    values = read_table_cell(page, position, usable, source.get)[1]
                    found[rowid] = values + [None] * (width - len(values))
            return
        start = 0
        for position in cells:  # 內部頁：左邊子樹的 rowid 都 <= 這格的 key
            if start >= len(items):
                return
            key, _ = varint(page, position + 4)
            end = bisect.bisect_right(items, key, start)
            if end > start:
                visit(int.from_bytes(page[position:position + 4], "big"), items[start:end], depth + 1)
                start = end
        if start < len(items):
            visit(right, items[start:], depth + 1)

    wanted = sorted(set(rowids))
    if wanted:
        visit(root, wanted, 0)
    return found


# ── 對外介面 ──────────────────────────────────────────────────────────

_INDEX_SQL = re.compile(r"^\s*CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?\S+\s+ON\s+"
                        r"[\"`\[]?(\w+)[\"`\]]?\s*\((.*)\)\s*;?\s*$", re.I | re.S)


def index_columns(sql):
    """CREATE INDEX 語句 → (表名, 欄位名 list)。部分索引（WHERE）、DESC、COLLATE、運算式一律回傳 None（排序跟預期不同）。"""
    if not sql or re.search(r"\bWHERE\b", sql, re.I):
        return None
    hit = _INDEX_SQL.match(sql)
    if not hit:
        return None
    names = []
    for part in hit.group(2).split(","):
        column = re.fullmatch(r"\s*[\"`\[]?(\w+)[\"`\]]?\s*(?:ASC\s*)?", part, re.I)
        if not column:
            return None
        names.append(column.group(1))
    return hit.group(1), names


def _master(source):
    return [row for _, row in Table(source, 1).rows()]


def _binary_column(table_sql, column):
    """這個欄位沒有指定 BINARY 以外的排序規則（NOCASE 之類會讓索引順序跟這裡的比法不同）。"""
    hit = re.search(r"[\(,]\s*[\"`\[]?" + column + r"[\"`\]]?\s+([^,]*)", table_sql)
    collate = re.search(r"COLLATE\s+[\"`\[]?(\w+)", hit.group(1) if hit else "", re.I)
    return not collate or collate.group(1).upper() == "BINARY"


def find_index_root(source):
    """在 sqlite_master 找 _message 上前三欄是 (_chatId, _createdTime, _contentType) 的完整索引，回傳根頁號；沒有就 None。"""
    rows = _master(source)
    table_sql = next((row[4] for row in rows if row[0] == "table" and row[1] == "_message"), None)
    if not isinstance(table_sql, str) or "WITHOUT ROWID" in table_sql.upper() or not _binary_column(table_sql, "_chatId"):
        return None
    for row in rows:
        if row[0] != "index" or row[2] != "_message" or not isinstance(row[3], int) or row[3] < 1:
            continue
        parsed = index_columns(row[4])
        if parsed and parsed[0] == "_message" and tuple(parsed[1][:3]) == BASE_COLUMNS:
            return row[3]
    return None


def iter_chat_rowids(source, root, chat_id, since_ms=None, until_ms=None):
    """依索引產生這個聊天室在時間窗內的 (rowid, _createdTime, _contentType)，時間由舊到新。"""
    yield from _tree(source, root).chat_window(chat_id, since_ms, until_ms)


def iter_index_chats(source, root):
    """索引裡出現過的每個 _chatId（照索引順序），一個聊天室只跳一次，不用整個走完。"""
    yield from _tree(source, root).chats()


def chat_table_ids(source):
    """_chat 表的全部 _id（不看 _lastUpdatedTime）。沒有 _chat 表就回空 list。
    有「第一欄是 _id 的完整索引」就走那個索引（LINE 有 _chat__id__midType__status__firstUnreadId）：
    _chat 每列都很大（12/15 實測整張表讀一次要 5 千多頁），索引只有幾十頁。"""
    rows = _master(source)
    for row in rows:
        if row[0] == "index" and row[2] == "_chat" and isinstance(row[3], int) and row[3] > 0:
            parsed = index_columns(row[4])
            if parsed and parsed[0] == "_chat" and parsed[1][:1] == ["_id"]:
                ids = []
                for key in IndexTree(source, row[3]).walk():
                    if key[0] is not None and (not ids or compare_values(key[0], ids[-1])):
                        ids.append(key[0])
                return ids
    db = Database(source)  # reader 預設只載入 4 張表，自己補 _chat
    for row in rows:
        if row[0] == "table" and row[1] == "_chat":
            db.master["_chat"] = (row[3], row[4])
    try:
        table, columns = db.table("_chat", ("_id",))
    except SchemaError:
        return []
    position = columns.index("_id")
    return [row[position] for _, row in table.rows() if row[position] is not None]


def _message_table(source, columns):
    extra = () if columns is None else tuple(columns)
    table, names = Database(source).table("_message", BASE_COLUMNS + extra)
    wanted = names if columns is None else list(dict.fromkeys(BASE_COLUMNS + extra))
    return table, [(name, names.index(name)) for name in wanted]


def _index_route(source, root, columns, chats, since_ms, until_ms, types, stats):
    table, picks = _message_table(source, columns)
    tree = _tree(source, root)
    hits = []
    if chats is None:
        listed, seen = set(chat_table_ids(source)), []
        found = tree.all_chats_window(since_ms, until_ms, seen)
    else:
        found = ((chat, *hit) for chat in chats for hit in tree.chat_window(chat, since_ms, until_ms))
    for chat, rowid, created, kind in found:
        stats["keys"] += 1
        if types is None or kind in types:
            hits.append((chat, rowid, created, kind))
    if chats is None:
        stats.update(chat_table=len(listed), index_chats=len(seen), index_only_chats=len(set(seen) - listed))
    stats["chats"] = len(seen) if chats is None else len(chats)
    where = dict(picks)
    ci, wi, ti = where["_chatId"], where["_createdTime"], where["_contentType"]
    fetched = fetch_rows(source, table.root, [hit[1] for hit in hits], table.width)
    rows = []
    for chat, rowid, created, kind in hits:
        values = fetched.get(rowid)
        if values is None:
            raise IndexMismatch(f"索引有 rowid {rowid}，資料表沒有")
        if compare_values(values[ci], chat) or compare_values(values[wi], created) or compare_values(values[ti], kind):
            raise IndexMismatch(f"rowid {rowid} 的索引值和資料表不同")
        rows.append((rowid, {name: values[i] for name, i in picks}))
    return rows


def _scan_route(source, columns, chats, since_ms, until_ms, types, stats):
    table, picks = _message_table(source, columns)
    where = dict(picks)
    ci, wi, ti = where["_chatId"], where["_createdTime"], where["_contentType"]
    wanted = None if chats is None else set(chats)
    rows = []
    for rowid, values in table.rows():
        stats["scanned"] += 1
        if wanted is not None and _plain(values[ci]) not in wanted:
            continue
        if not in_window(values[wi], since_ms, until_ms):
            continue
        if types is not None and _plain(values[ti]) not in types:
            continue
        rows.append((rowid, {name: _plain(values[i]) for name, i in picks}))
    return rows


def _plain(value):
    """reader 的 Table 把位元組欄位解成 bytearray（不能放進 set）；統一成 bytes，跟走索引那條路一樣。"""
    return bytes(value) if isinstance(value, bytearray) else value


def reopen(source):
    """用同一個資料庫檔重開一份新的 PageSource（重試用）。通行碼只從 passphrase.bin 讀，不掃 LINE 記憶體。"""
    path = getattr(source, "path", None)
    if not path:
        raise RuntimeError("沒辦法重開資料庫：source 沒有 path，請改傳開資料庫的函式（例如 line_reader.open_db）")
    passphrase, reason = L.watcher.get_passphrase(L.watcher.data_directory(), path, {"lastScan": 0}, allow_scan=False)
    if reason:
        raise RuntimeError(f"沒辦法重開資料庫：{reason}")
    return PageSource(path, passphrase)


class Messages:
    """messages() 的結果：for rowid, message in 結果。

    route：  "index"＝走索引；"scan"＝全表掃（reason 寫為什麼沒走索引）
    attempts：第幾次讀成功（PageError 會整個重讀）
    stats：  chats（查了幾個聊天室）、chat_table／index_chats／index_only_chats（chats=None 時：_chat 表幾個、
             索引裡幾個、只在索引裡的幾個）、keys（索引在時間窗內的 key 數）、scanned（全表掃讀了幾列）、page_reads
    """

    def __init__(self):
        self.rows, self.route, self.reason, self.attempts, self.seconds, self.stats = [], None, "", 0, 0.0, {}

    def __iter__(self):
        return iter(self.rows)

    def __len__(self):
        return len(self.rows)

    def describe(self):
        way = "走索引" if self.route == "index" else f"全表掃（{self.reason}）" if self.reason else "全表掃"
        return f"line_index：{way}，{len(self.rows)} 則，{self.seconds:.2f} 秒，第 {self.attempts} 次讀成功"


def messages(source, columns=None, chats=None, since_ms=None, until_ms=None, types=None, *,
             route="auto", attempts=ATTEMPTS, wait=RETRY_WAIT, log=None):
    """查訊息，回傳 Messages（可直接 for rowid, message in ...）。

    source：已開的 PageSource、開資料庫的函式，或 None（＝line_reader.open_db）
    columns：要多帶的欄位（list）；None＝全部欄位。_chatId、_createdTime、_contentType 一定會帶。
    chats：聊天室代碼 list；None＝全部聊天室。
    route：  "auto"（預設：走索引，找不到索引或索引讀取出錯就退回全表掃）、"index"（只准走索引，不行就丟錯）、"scan"（全表掃）
    log：    要記錄就給一個收字串的函式（例如 print）；會記用了哪條路、重讀幾次。
    """
    if route not in ("auto", "index", "scan"):
        raise ValueError("route 只能是 auto／index／scan")
    for bound in (since_ms, until_ms):
        if bound is not None and not is_number(bound):
            raise TypeError("since_ms／until_ms 要是毫秒數字")
    if isinstance(columns, str):
        columns = [columns]
    if isinstance(chats, str):
        chats = [chats]
    chats = None if chats is None else list(dict.fromkeys(chats))
    if isinstance(types, int):
        types = (types,)
    types = None if types is None else frozenset(types)
    opener = L.open_db if source is None else source if callable(source) else None
    result, started, index_errors = Messages(), time.perf_counter(), 0
    for attempt in range(1, attempts + 1):
        own, stage, stats = None, "open", {"keys": 0, "scanned": 0}
        try:
            if opener:
                current = own = opener()
            elif attempt > 1:
                current = own = reopen(source)  # 呼叫端給的 source 不關，我們自己開的才關
            else:
                current = source
            reads = getattr(current, "reads", None)
            rows, reason = None, ""
            use_index = route == "index" or (route == "auto" and index_errors < 2)
            if route == "auto" and not use_index:
                reason = "索引連續兩次讀到寫一半的頁"
            if use_index:
                stage = "schema"
                root = find_index_root(current)
                if root is None:
                    if route == "index":
                        raise LookupError("找不到 _message 的 (_chatId, _createdTime, _contentType) 索引")
                    reason = "找不到可用的 (_chatId, _createdTime, _contentType) 索引"
                else:
                    stage = "index"
                    try:
                        rows = _index_route(current, root, columns, chats, since_ms, until_ms, types, stats)
                    except PageError:
                        raise
                    except Exception as error:  # 索引結構或內容跟預期不同：退回全表掃，不要整個失敗
                        if route == "index":
                            raise
                        reason = f"索引讀取出錯：{type(error).__name__} {error}"[:200]
            if rows is None:
                stage = "scan"
                rows = _scan_route(current, columns, chats, since_ms, until_ms, types, stats)
        except PageError:
            if stage == "index":
                index_errors += 1
            if attempt == attempts:
                raise
            if log:
                log(f"line_index：讀到 LINE 寫一半的頁（PageError，在 {stage} 階段），{wait:g} 秒後整個重讀（第 {attempt + 1} 次）")
            time.sleep(wait)
        else:
            if reads is not None:
                stats["page_reads"] = current.reads - reads
            result.rows, result.route, result.reason = rows, ("index" if stage == "index" else "scan"), reason
            result.attempts, result.stats, result.seconds = attempt, stats, time.perf_counter() - started
            if log:
                log(result.describe())
            return result
        finally:
            if own is not None:
                own.close()
