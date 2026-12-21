"""電腦版 LINE 本機資料庫的解密讀取引擎（開源版：只留找通行碼、開資料庫、讀資料表；從私人工具抽出，打包時自動產生）。"""
import sys
import csv
import ctypes
import glob
import json
import os
import re
import subprocess
import time
from ctypes import byref, c_size_t, c_void_p, create_string_buffer, wintypes
from pathlib import Path
from crypto import MODULI, cbc, matches_passphrase, page_iv
from reader import Database, PageError, PageSource

DAY_MS = 86400000


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def protect(data):
    buffer = create_string_buffer(data)
    source = DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    output = DATA_BLOB()
    if not _crypt32.CryptProtectData(byref(source), None, None, None, None, 0, byref(output)):
        raise RuntimeError("dpapi_failed")
    try:
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        _kernel32.LocalFree(output.pbData)


def unprotect(data):
    buffer = create_string_buffer(data)
    source = DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    output = DATA_BLOB()
    if not _crypt32.CryptUnprotectData(byref(source), None, None, None, None, 0, byref(output)):
        raise RuntimeError("dpapi_failed")
    try:
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        _kernel32.LocalFree(output.pbData)


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", c_void_p), ("AllocationBase", c_void_p),
                ("AllocationProtect", wintypes.DWORD), ("RegionSize", c_size_t),
                ("State", wintypes.DWORD), ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD)]


def line_pid():
    # 排程用 pythonw 跑、沒有主控台；不加 CREATE_NO_WINDOW 的話 tasklist 每次都會閃一個黑色視窗、搶走打字焦點
    result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq LINE.exe", "/FO", "CSV", "/NH"],
                            capture_output=True, text=True, errors="replace", check=False,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    for row in csv.reader(result.stdout.splitlines()):
        if len(row) > 1 and row[0].lower() == "line.exe":
            return int(row[1])
    return None


def find_passphrase(pid, head):
    """只在主人執行一般掃描且沒有有效通行碼時呼叫。"""
    _kernel32.OpenProcess.restype = c_void_p
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.VirtualQueryEx.restype = c_size_t
    _kernel32.VirtualQueryEx.argtypes = [c_void_p, c_void_p, ctypes.POINTER(MBI), c_size_t]
    _kernel32.ReadProcessMemory.restype = wintypes.BOOL
    _kernel32.ReadProcessMemory.argtypes = [c_void_p, c_void_p, c_void_p, c_size_t, ctypes.POINTER(c_size_t)]
    _kernel32.CloseHandle.argtypes = [c_void_p]
    handle = _kernel32.OpenProcess(0x0410, False, pid)
    if not handle:
        return None
    ascii_pattern = re.compile(rb"(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])")
    wide_pattern = re.compile(rb"(?<![0-9a-fA-F]\x00)(?:[0-9a-fA-F]\x00){32}(?![0-9a-fA-F]\x00)")
    seen = set()
    address = 0
    region = MBI()
    buffer = create_string_buffer(1 << 20)
    try:
        while _kernel32.VirtualQueryEx(handle, address, byref(region), ctypes.sizeof(region)):
            base = region.BaseAddress or 0
            size = region.RegionSize
            protection = region.Protect & 0xFF
            if region.State == 0x1000 and not region.Protect & 0x100 and protection not in (0, 1) and size <= 1 << 30:
                offset = 0
                while offset < size:
                    read = c_size_t()
                    if _kernel32.ReadProcessMemory(handle, base + offset, buffer,
                                                   min(len(buffer), size - offset), byref(read)) and read.value:
                        chunk = buffer.raw[:read.value]
                        candidates = [match.group() for match in ascii_pattern.finditer(chunk)]
                        candidates += [match.group().decode("utf-16-le").encode("ascii")
                                       for match in wide_pattern.finditer(chunk)]
                        for candidate in candidates:
                            if candidate not in seen:
                                seen.add(candidate)
                                if matches_passphrase(candidate, head):
                                    return candidate
                    offset += len(buffer) - 128
            address = base + size
            if address >= 1 << 47:
                break
    finally:
        _kernel32.CloseHandle(handle)
    return None


def data_directory(argument=None):
    return Path(argument or os.environ.get("PA_LINE_WATCHER_DATA_DIR") or
                (Path(os.environ["LOCALAPPDATA"]) / "pa-line-watcher"))


STATE_EXTRA = ("dbId", "dbAnchor", "convDbId", "convDbAnchor", "convLastOk", "convFailures", "dbReset")


def read_state(directory):
    try:
        state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
        return {**{key: state[key] for key in STATE_EXTRA if key in state},
                "cursor": state.get("cursor"), "backlog": state.get("backlog", []),
                "lastScan": state.get("lastScan", 0), "lastUpdateCheck": state.get("lastUpdateCheck", 0), "convCursor": state.get("convCursor"),
                "convBackfill": state.get("convBackfill"), "convOldStreak": state.get("convOldStreak", 0)}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"cursor": None, "backlog": [], "lastScan": 0, "lastUpdateCheck": 0, "convCursor": None, "convBackfill": None,
                "convOldStreak": 0}


def modified_at(path):
    """最近一次寫入的時間；新訊息可能只寫在旁邊的 -wal 檔"""
    times = []
    for name in (path, path + "-wal"):
        try:
            times.append(os.path.getmtime(name))
        except OSError:
            continue
    return max(times, default=0)


def database_paths():
    matches = glob.glob(str(Path(os.environ["LOCALAPPDATA"]) / "LINE" / "Data" / "db" / "*.edb"))
    return sorted(matches, key=modified_at, reverse=True)


def database_path():
    """最近有在寫入的那個；挑最大的話，換帳號後會一直讀舊帳號"""
    return next(iter(database_paths()), None)


def locate_database(directory, state, allow_scan=True):
    """回傳（路徑、通行碼、問題）。從最近寫入的開始試，跳過不是放訊息的資料庫"""
    first = database_path()
    if not first:
        return None, None, "line_not_running"
    paths = database_paths()
    if first not in paths:
        paths = [first]
    problem = None
    for path in paths:
        # 最近的那個打不開時，只接受同一天內也有在寫入的；太舊的多半是以前的帳號
        if path != first and modified_at(first) - modified_at(path) > DAY_MS / 1000:
            break
        passphrase, reason = get_passphrase(directory, path, state, allow_scan)
        if reason:
            problem = problem or reason
            continue
        if len(paths) > 1:
            try:
                with PageSource(path, passphrase) as source:
                    if "_message" not in Database(source).master:
                        problem = problem or "schema_changed"
                        continue
            except PageError:
                pass  # 剛好在寫入，交給掃描重試與回報
        return path, passphrase, None
    return None, None, problem


def get_passphrase(directory, path, state, allow_scan=True):
    with open(path, "rb") as source:
        head = source.read(16)
    saved = directory / "passphrase.bin"
    if saved.exists():
        try:
            # 可能有好幾個資料庫（例如換過帳號），每個的通行碼都留著
            for candidate in unprotect(saved.read_bytes()).split(b"\n"):
                if matches_passphrase(candidate, head):
                    return candidate, None
        except (OSError, RuntimeError):
            pass
    pid = line_pid()
    if pid is None:
        return None, "line_not_running"
    if not allow_scan:
        return None, "passphrase_missing"
    now = int(time.time())
    if now - state["lastScan"] < 3600:
        return None, "passphrase_missing"
    state["lastScan"] = now
    candidate = find_passphrase(pid, head)
    if candidate is None:
        return None, "passphrase_missing"
    directory.mkdir(parents=True, exist_ok=True)
    candidate = candidate.encode("ascii") if isinstance(candidate, str) else candidate
    try:
        older = [key for key in unprotect(saved.read_bytes()).split(b"\n") if key and key != candidate] if saved.exists() else []
    except (OSError, RuntimeError):
        older = []
    saved.write_bytes(protect(b"\n".join([candidate, *older[:4]])))
    state["lastScan"] = 0  # 有找到就不限次數，另一個資料庫才能接著找
    return candidate, None


def text_or_none(value):
    return value if isinstance(value, str) and value else None


def named_rows(db, name, required):
    table, columns = db.table(name, required)
    return ({column: row[index] for index, column in enumerate(columns)} for _, row in table.rows())


def contact_name(contact):
    """新版 LINE 的名字放在 JSON 欄位，舊欄位都是空的；優先用主人自己幫對方取的名字"""
    def detail(column):
        try:
            value = json.loads(contact.get(column) or "{}")
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}
    friend = detail("_friendDetail").get("user")
    return text_or_none(friend.get("overriddenName") if isinstance(friend, dict) else None) \
        or text_or_none(detail("_targetProfileDetail").get("profileName")) \
        or text_or_none(contact.get("_displayNameOverridden")) or text_or_none(contact.get("_displayName"))


def find_key(directory):
    """只找通行碼並存好，不連網。主人第一次安裝時自己執行，之後可以先用 --dry-run 看數量"""
    state = read_state(directory)
    state["lastScan"] = 0
    return locate_database(directory, state)[2] or "ok"


def selftest():
    key = bytes(range(16))
    plain = bytes.fromhex("00112233445566778899aabbccddeeff")
    assert cbc(key, bytes(16), plain, True).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"
    assert cbc(key, bytes(16), cbc(key, bytes(16), plain, True)) == plain
    for mod in MODULI:
        assert len(page_iv(7, mod)) == 16
    print("selftest_ok")


def main():
    import argparse
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, OSError, TypeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="LINE 本機資料庫引擎")
    parser.add_argument("--data-dir")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--selftest", action="store_true")
    actions.add_argument("--find-key", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return
    print("status=" + find_key(data_directory(args.data_dir)))


if __name__ == "__main__":
    main()
