"""唯讀、按需解密的 SQLite table b-tree 讀取器。"""
import os
import sqlite3
import struct
from collections import OrderedDict

from crypto import PAGE, base_key, decrypt_page


class PageError(Exception):
    pass


class SchemaError(Exception):
    pass


def varint(data, offset):
    value = 0
    for index in range(9):
        if offset + index >= len(data):
            raise PageError()
        byte = data[offset + index]
        if index == 8:
            return (value << 8) | byte, offset + 9
        value = (value << 7) | (byte & 127)
        if not byte & 128:
            return value, offset + index + 1
    raise PageError()


def decode_record(payload):
    header_size, position = varint(payload, 0)
    if header_size > len(payload) or header_size < position:
        raise PageError()
    types = []
    while position < header_size:
        value, position = varint(payload, position)
        types.append(value)
    values = []
    position = header_size
    for serial in types:
        if serial == 0:
            values.append(None)
            continue
        if serial in (8, 9):
            values.append(serial - 8)
            continue
        if serial in (10, 11):
            values.append(None)
            continue
        length = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 8, 7: 8}.get(serial)
        if length is None:
            length = (serial - 12) // 2
        chunk = payload[position:position + length]
        if len(chunk) != length:
            raise PageError()
        position += length
        if serial <= 6:
            values.append(int.from_bytes(chunk, "big", signed=True))
        elif serial == 7:
            values.append(struct.unpack(">d", chunk)[0])
        elif serial % 2:
            values.append(chunk.decode("utf-8", "replace"))
        else:
            values.append(chunk)
    return values


class PageSource:
    def __init__(self, path, passphrase):
        path = os.fspath(path)
        self.path = path
        self.base = base_key(passphrase)
        self.file = open(path, "rb")
        self.wal = None
        self.cache = OrderedDict()
        self.reads = 0
        self.main_pages = os.fstat(self.file.fileno()).st_size // PAGE
        self.wal_index = {}
        wal_path = path + "-wal"
        if os.path.isfile(wal_path):
            self.wal = open(wal_path, "rb")
            self._index_wal()
        self.limit = self.main_pages + (os.fstat(self.wal.fileno()).st_size // (PAGE + 24) if self.wal else 0)

    def _index_wal(self):
        self.wal.seek(0)
        header = self.wal.read(32)
        if len(header) != 32:
            return
        salts = header[16:24]
        pending = {}
        while True:
            offset = self.wal.tell()
            frame = self.wal.read(24)
            if len(frame) < 24 or frame[8:16] != salts:
                break
            page, commit = struct.unpack(">II", frame[:8])
            if page < 1 or page > 1 << 24 or self.wal.seek(PAGE, 1) > os.fstat(self.wal.fileno()).st_size:
                break
            pending[page] = offset + 24
            if commit:
                self.wal_index.update(pending)
                pending.clear()

    def get(self, number):
        if number in self.cache:
            self.cache.move_to_end(number)
            return self.cache[number]
        if number < 1 or number > self.limit:
            raise PageError()
        if number in self.wal_index:
            source, offset = self.wal, self.wal_index[number]
        else:
            source, offset = self.file, (number - 1) * PAGE
        try:
            source.seek(offset)
            raw = source.read(PAGE)
        except OSError as error:
            raise PageError() from error
        try:
            plain = decrypt_page(self.base, raw, number, self.limit)
        except (ValueError, RuntimeError) as error:
            raise PageError() from error
        self.cache[number] = plain
        if len(self.cache) > 4096:
            self.cache.popitem(last=False)
        self.reads += 1
        return plain

    def close(self):
        self.file.close()
        if self.wal:
            self.wal.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class Table:
    def __init__(self, source, root, width=0):
        self.source = source
        self.root = root
        self.width = width  # 舊資料列可能比目前的表少欄位（後來才加的），不足的補 None

    def _cells(self, page, number):
        offset = 100 if number == 1 else 0
        kind = page[offset]
        if kind not in (5, 13):
            raise PageError()
        count = int.from_bytes(page[offset + 3:offset + 5], "big")
        header = 12 if kind == 5 else 8
        positions = [int.from_bytes(page[offset + header + 2*i:offset + header + 2*i + 2], "big")
                     for i in range(count)]
        if any(pos < offset + header + 2*count or pos >= PAGE for pos in positions):
            raise PageError()
        return kind, positions

    def _leaf(self, page, position):
        size, position = varint(page, position)
        rowid, position = varint(page, position)
        max_local = PAGE - 35
        minimum = ((PAGE - 12) * 32 // 255) - 23
        local = size if size <= max_local else minimum + (size - minimum) % (PAGE - 4)
        if local > max_local:
            local = minimum
        payload = bytearray(page[position:position + local])
        if len(payload) != local:
            raise PageError()
        if size > local:
            next_page = int.from_bytes(page[position + local:position + local + 4], "big")
            seen = set()
            while len(payload) < size:
                if not next_page or next_page in seen:
                    raise PageError()
                seen.add(next_page)
                overflow = self.source.get(next_page)
                payload.extend(overflow[4:4 + min(size - len(payload), PAGE - 4)])
                next_page = int.from_bytes(overflow[:4], "big")
        values = decode_record(payload)
        return rowid, values + [None] * (self.width - len(values))

    def rows(self, minimum=None, reverse=False):
        class StopWalk(Exception):
            pass

        def visit(number):
            page = self.source.get(number)
            kind, cells = self._cells(page, number)
            if kind == 13:
                for position in (reversed(cells) if reverse else cells):
                    row = self._leaf(page, position)
                    if reverse and minimum is not None and row[0] <= minimum:
                        raise StopWalk()
                    if minimum is None or row[0] > minimum:
                        yield row
            else:
                children = [int.from_bytes(page[pos:pos + 4], "big") for pos in cells]
                offset = 100 if number == 1 else 0
                children.append(int.from_bytes(page[offset + 8:offset + 12], "big"))
                for child in (reversed(children) if reverse else children):
                    yield from visit(child)
        try:
            yield from visit(self.root)
        except StopWalk:
            return

    def get(self, wanted):
        number = self.root
        while True:
            page = self.source.get(number)
            kind, cells = self._cells(page, number)
            if kind == 13:
                for position in cells:
                    _, rowid_end = varint(page, position)
                    rowid, _ = varint(page, rowid_end)
                    if rowid == wanted:
                        return self._leaf(page, position)[1]
                return None
            offset = 100 if number == 1 else 0
            chosen = int.from_bytes(page[offset + 8:offset + 12], "big")
            for position in cells:
                child = int.from_bytes(page[position:position + 4], "big")
                key, _ = varint(page, position + 4)
                if wanted <= key:
                    chosen = child
                    break
            number = chosen


class Database:
    def __init__(self, source):
        self.source = source
        self.master = {}
        for _, row in Table(source, 1).rows():
            if row[0] == "table" and row[1] in ("_message", "_contact", "_groupChat", "_profile"):
                self.master[row[1]] = (row[3], row[4])
        self.columns = {}

    def table(self, name, required=()):
        if name not in self.master:
            raise SchemaError()
        root, statement = self.master[name]
        if name not in self.columns:
            connection = sqlite3.connect(":memory:")
            try:
                connection.execute(statement)
                self.columns[name] = [row[1] for row in connection.execute(f'PRAGMA table_info("{name}")')]
            except sqlite3.DatabaseError as error:
                raise SchemaError() from error
            finally:
                connection.close()
        if not set(required).issubset(self.columns[name]):
            raise SchemaError()
        return Table(self.source, root, len(self.columns[name])), self.columns[name]
