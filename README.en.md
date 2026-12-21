# LINE Desktop Toolkit

English ｜ [繁體中文](README.md)

Read the data that **LINE for PC stores on your own Windows computer**: search chats, dump conversations, extract images / voice messages / videos, transcribe voice messages, and optionally save new images, voice messages and files automatically every day.

Uses only the Python standard library and built-in Windows APIs. No login to any service; your data never leaves your computer.

> [!WARNING]
> **Unofficial. Not affiliated with LINE or LY Corporation.**
> - Decrypting the local database and driving the LINE window in the background **may violate LINE's Terms of Use**; in the worst case your account could be suspended. Use at your own risk.
> - **Use it only on your own account and your own computer.** Reading other people's conversations may be illegal.
> - It may break when LINE updates.

## Features

| Feature | Touches the LINE window? |
|---|---|
| Find a chat by name or by a sentence; dump a range of messages | No |
| Extract images (original or thumbnail), voice messages, videos | No |
| Transcribe voice messages (optional, faster-whisper) | No |
| Daily auto-save of new images, voice messages and unexpired files (PDF, Excel, …) | Yes, in the background, only while you are idle |

## How it works (short version)

1. LINE for PC keeps chat history in a local **encrypted SQLite database**.
2. `setup.cmd` reads LINE's process memory once to find the database passphrase, encrypts it with Windows DPAPI and stores it at `%LOCALAPPDATA%\pa-line-watcher\passphrase.bin` (only your Windows account can decrypt it).
3. After that, the database is opened **read-only and decrypted page by page on demand**; no LINE file is ever modified.
4. Images and voice messages: LINE's local cache is encrypted; the toolkit decrypts it with keys from the database. Original images you never opened in LINE for PC are not on disk, so only thumbnails are available.
5. Daily auto-save: uses Windows UI Automation in the background to locate messages and press "Save", writing into the folder you choose.

## Requirements

| Item | Notes |
|---|---|
| Windows 10 / 11 | LINE for PC installed and logged in |
| Python 3.11+ | From python.org; tick "Add python.exe to PATH" during install |
| (Optional) speech-to-text | `pip install faster-whisper opencc-python-reimplemented`; much faster with an NVIDIA GPU |

## First-time setup (once)

1. Download this repository (Code → Download ZIP) and unzip it, e.g. to `Documents\line-desktop-toolkit`.
2. Open LINE for PC and log in.
3. Double-click **`setup.cmd`**. `status=ok` means it worked.
   - Run it again after switching LINE accounts, or if the database stops opening after a big LINE update.

## Usage

Right-click an empty area in the folder, choose "Open in Terminal", then run the commands below. Replace `<…>` with your own values.

### 1. Find a chat

| Task | Command |
|---|---|
| By name | `python -I line_reader.py chats <part of the name>` |
| By something that was said (most precise, ~30–60 s) | `python -I line_reader.py find "<part of the sentence>"` |

This prints the **chat ID** (a long alphanumeric string) and message numbers (rowid) used below.

### 2. Dump a range of messages

```
python -I line_reader.py rows <chat ID> <first rowid> <last rowid>
```

### 3. Extract images

| Task | Command |
|---|---|
| Specific messages | `python -I line_reader.py image <output folder> <rowid> [more rowids]` |
| A date range | `python -I line_reader.py images <output folder> <chat ID> 2026-12-01 2026-12-15` |

- Images never opened in LINE for PC are only available as thumbnails. The tool lists the ones to open; open them in LINE and run again to get the originals.
- Expired images (gone from LINE's servers) cannot be recovered; ask the sender to resend.

### 4. Voice messages (with transcripts)

```
python -I line_reader.py voices <output folder> <chat ID> <from date> <to date>
```

- Only voice messages that were played in LINE for PC exist on disk; the tool lists the ones to play.
- Without the speech-to-text packages, add `--no-asr` to save the audio only.

### 5. Everything at once (images + voice + video)

```
python -I line_reader.py media <output folder> <chat ID> <from date> <to date>
```

> The output folder must not be inside LINE's own data folder (the tool refuses).

## Daily auto-save (optional)

Saves recent new images, voice messages (with transcripts) and files that have not expired yet (LINE keeps files for only 7 days).

1. Preview what it would do (no clicks, no saving): `python -I line_sweep.py --dry-run`
2. Run it once: `python -I line_sweep.py`
   - Saves to `Documents\LINE存檔\auto\<date>\<chat>\`; the log is `sweep-log.txt` in the same folder.
   - Chats with **unread messages** are skipped by default (opening them marks them read); add `--include-unread` to include them.
   - It waits until you are idle and never takes over your mouse or keyboard.
3. To run it every day at 06:00, paste this in a terminal (adjust the path):
   ```
   schtasks /Create /TN line-daily-sweep /SC DAILY /ST 06:00 /TR "pythonw -I \"%USERPROFILE%\Documents\line-desktop-toolkit\line_sweep.py\" --once-per-day"
   ```
   To remove it: `schtasks /Delete /TN line-daily-sweep /F`

Tips:

- LINE for PC **must not be minimized** (nothing can be saved while it is); keeping it behind other windows is fine.
- Make the LINE window **tall or maximized**: images taller than the visible chat area cannot be saved.
- Saving files opens LINE's file list window in front, so that part only runs after 10 minutes of idle time.

## Troubleshooting

| Message | What to do |
|---|---|
| LINE for PC database not found | LINE is not installed or was never logged in |
| Cannot open database: passphrase_missing | Keep LINE open and run `setup.cmd` again |
| Python for speech-to-text not found | Install the speech-to-text packages (see Requirements) or add `--no-asr` |
| Two chats with the same name | Auto-save skips them; download manually |
| "選單裡沒有「文件」" followed by the menu items | Your LINE UI language is not supported yet; please open an issue with that message |

## Tested on

- Windows 11, LINE for PC 26.7.0.4043.
- UI languages: **Simplified Chinese and Traditional Chinese**. With English, Japanese or other UI languages, daily auto-save may not find the buttons (reading chats and extracting media are unaffected). Button names live in `$MoreNames` and `$FileItemNames` at the top of `line_ui.ps1`; contributions for other languages are welcome.

## What's in the folder

| File | Purpose |
|---|---|
| `setup.cmd` | Finds the passphrase (once) |
| `line_reader.py` | Search chats, dump messages, extract images / voice / video |
| `line_sweep.py` | Daily auto-save |
| `line_media.py`, `line_index.py` | Decrypt image / voice cache, faster lookups |
| `line_asr.py`, `asr_worker.py` | Speech-to-text |
| `line_ui.ps1`, `LineBg.cs` | Background UI automation of LINE (for auto-save) |
| `engine\` | Database engine (`crypto.py` decryption, `reader.py` table reader, `watcher.py` passphrase finder) |

## Privacy

- No network access (faster-whisper downloads its model on first use; that is faster-whisper's own behaviour).
- The passphrase is stored locally, encrypted with Windows DPAPI.
- Code comments are the author's development notes in Traditional Chinese, kept because they explain why each design choice was made.

## License

[MIT](LICENSE)
