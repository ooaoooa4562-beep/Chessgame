"""Compile narration locally. Never imported by Django or the Docker build."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "game/static/nex"
PUBLIC = STATIC / "audio/voice"
BUILD = ROOT / ".voice-build"
PROFILES = {
    "normal": ("-3%", "+0Hz"),
    "urgent": ("+7%", "+3Hz"),
    "excited": ("+3%", "+6Hz"),
    "soft": ("-7%", "-3Hz"),
}
FILTER = (
    "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.045,"
    "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.085,"
    "areverse,loudnorm=I=-18:LRA=7:TP=-2,afade=t=in:d=0.006,"
    "areverse,afade=t=in:d=0.008,areverse"
)


@lru_cache(maxsize=2)
def executable(name):
    """Resolve once per process, including when VS Code inherited an old PATH."""
    path = shutil.which(name)
    if path:
        return str(Path(path).resolve())
    if name == "node":
        if os.name == "nt":
            for folder in ("ProgramFiles", "ProgramFiles(x86)"):
                root = os.environ.get(folder)
                if root:
                    candidate = Path(root) / "nodejs" / "node.exe"
                    if candidate.is_file():
                        return str(candidate)
        try:
            import nodejs_wheel
        except ImportError:
            return None
        candidate = Path(nodejs_wheel.__file__).parent / (
            "node.exe" if os.name == "nt" else "bin/node"
        )
        return str(candidate) if candidate.is_file() else None
    if name == "ffmpeg":
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
            return get_ffmpeg_exe()
        except (ImportError, RuntimeError, OSError):
            return None
    raise ValueError(name)


def check_tools(need_audio):
    missing = []
    for name, flag, package in (
        ("node", "--version", "nodejs-wheel-binaries"),
        ("ffmpeg", "-version", "imageio-ffmpeg"),
    ):
        if name == "ffmpeg" and not need_audio:
            continue
        path = executable(name)
        if path:
            try:
                version = subprocess.check_output(
                    [path, flag], stderr=subprocess.STDOUT, timeout=10,
                    encoding="utf8", errors="replace"
                ).splitlines()
                if version:
                    print(f"{name} OK ({version[0]}) — {path}")
                    continue
            except (OSError, subprocess.SubprocessError) as error:
                print(f"{name}: {path} — {error}", file=sys.stderr)
        print(f"{name}: не найден или не запускается", file=sys.stderr)
        missing.append(package)
    return missing


def digest(data):
    return hashlib.sha256(data).hexdigest()[:20]


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def save(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def sources():
    js = """
    const {LEX,RU} = require('./languages.js'), lines=require('./voice-lines.js');
    console.log(JSON.stringify(lines.languages.map(lang=>[
      lang,lines.voices[lang],lines.catalog(lang,LEX,RU)
    ])));
    """
    return json.loads(subprocess.check_output([executable("node"), "-e", js], cwd=STATIC, encoding="utf8"))


def valid(path):
    if not path.is_file() or path.stat().st_size < 256:
        return False
    try:
        data = subprocess.check_output(
            [
                executable("ffmpeg"),
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-f",
                "mp3",
                "-i",
                str(path),
                "-ac",
                "1",
                "-ar",
                "8000",
                "-f",
                "s16le",
                "pipe:1",
            ],
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        return len(data) > 1200 and any(abs(x) > 160 for x in memoryview(data).cast("h"))
    except (subprocess.SubprocessError, OSError):
        return False


def checked(paths):
    with ThreadPoolExecutor(max_workers=3) as pool:
        return set(p for p, ok in zip(paths, pool.map(valid, paths)) if ok)


def publish(name, voice, clips, partial=False):
    # Chunks are content-addressed. Switch the public index last.
    files, entries, buf = [], {}, bytearray()

    def flush():
        if not buf:
            return
        path = "packs/" + digest(buf) + ".bin"
        atomic(PUBLIC / path, buf)
        files.append([path, len(buf)])
        buf.clear()

    for text, src in clips.items():
        size = src.stat().st_size
        if partial:
            entries[text] = [len(files), 0, size]
            files.append([src.relative_to(PUBLIC).as_posix(), size])
        else:
            if len(buf) + size > 524288:
                flush()
            entries[text] = [len(files), len(buf), size]
            buf.extend(src.read_bytes())
    flush()
    version = digest(json.dumps([files, entries, voice]).encode())
    index = dict(voice=voice, version=version, files=files, clips=entries, partial=partial)
    if not partial:
        index["sources"] = {text: src.stem for text, src in clips.items()}
    save(PUBLIC / (name + ".json"), index)


def legacy(rows, build_index):
    failures = 0
    manifest = json.loads((PUBLIC / "manifest.json").read_text("utf8"))
    for lang, names, phrases in rows:
        paths = sorted((PUBLIC / lang).glob("*.mp3"))
        good = checked(paths)
        broken = set(paths) - good
        missing = {
            v[lang] for v in manifest.values() if lang in v and not (PUBLIC / v[lang]).is_file()
        }
        failures += len(broken) + len(missing)
        print(
            f"[{lang.upper()}] MP3 {len(paths)}, OK {len(good)}, повреждено {len(broken)}, отсутствует {len(missing)}"
        )
        for p in [*broken, *missing]:
            logging.error("Legacy %s", p)
        if build_index and not missing and not broken:
            by_id = {p.stem: p for p in good}
            for i, gender in enumerate("mf"):
                name = lang + "-" + gender
                index = PUBLIC / (name + ".json")
                if index.exists() and not json.loads(index.read_text("utf8"))["partial"]:
                    continue
                clips = {
                    x: by_id[digest(x.encode())]
                    for x in phrases
                    if i == 0 and digest(x.encode()) in by_id
                }
                publish(name, names[i], clips, True)
    return failures


def key(text, voice, mood):
    return digest(json.dumps([text, voice, PROFILES[mood], FILTER]).encode())


def normalize(src, dest):
    subprocess.run(
        [
            executable("ffmpeg"),
            "-y",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(src),
            "-af",
            FILTER,
            "-ar",
            "24000",
            "-ac",
            "1",
            "-b:a",
            "64k",
            str(dest),
        ],
        timeout=60,
        check=True,
    )
    if not valid(dest):
        raise ValueError("MP3 не прошёл проверку")


class Pacing:
    """One shared delay for all voices. No parallel retries."""

    def __init__(self):
        self.delay = 2.0
        self.successes = 0

    def slow_down(self):
        self.delay = min(20.0, self.delay * 2)
        self.successes = 0

    async def after_success(self):
        await asyncio.sleep(self.delay + random.random())
        self.successes += 1
        if self.successes >= 10:
            self.delay = max(2.0, self.delay * 0.75)
            self.successes = 0


def remaining_time(samples, remaining):
    if not remaining:
        return "0 мин"
    if len(samples) < 10:
        return "расчёт после 10 новых записей"
    minutes = round(sum(samples) * remaining / (60 * len(samples)))
    if minutes < 1:
        return "меньше минуты"
    hours, minutes = divmod(minutes, 60)
    return f"~{hours} ч {minutes} мин" if hours else f"~{minutes} мин"


async def synth(text, voice, mood, dest, pacing=None):
    import edge_tts

    pacing = pacing or Pacing()
    rate, pitch = PROFILES[mood]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        raw, out = Path(d) / "source.mp3", Path(d) / "clean.mp3"
        for attempt in range(4):
            try:
                # Avoid multiplying the library's own retries by our four attempts.
                client = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, max_retries=0)
                await asyncio.wait_for(client.save(str(raw)), 65)
                normalize(raw, out)
                os.replace(out, dest)
                return True
            except Exception as exc:
                logging.error("%s %s попытка %s: %s", voice, dest.name, attempt + 1, exc)
                dropped = getattr(exc, "close_code", None) == 1006 or "close code 1006" in str(exc)
                if dropped:
                    pacing.slow_down()
                detail = "1006 — соединение прервалось до получения звука" if dropped else str(exc)
                prefix = f"{voice} {attempt + 1}/4: {detail}"
                if attempt == 3:
                    print(f"{prefix}. Фраза не сохранена, для повтора используйте --resume", flush=True)
                    break
                pause = (15, 45, 120)[attempt] if dropped else 5 * 2**attempt
                wait = max(pause, int(pacing.delay)) + random.randint(0, 2)
                print(f"{prefix}. Повтор через {wait} с", flush=True)
                await asyncio.sleep(wait)
    return False


def restore(name, clips, repair=False):
    """Recover only identical, verified source versions, even on a fresh clone."""
    index = PUBLIC / (name + ".json")
    try:
        info = json.loads(index.read_text("utf8"))
        if info["partial"]:
            return
        sources = info["sources"]
        packed = {}
        for text, path in clips.items():
            if sources.get(text) != path.stem or (path.exists() and not repair):
                continue
            idx, start, length = info["clips"][text]
            if idx not in packed:
                filename, size = info["files"][idx]
                src = PUBLIC / filename
                buf = src.read_bytes() if src.exists() else b""
                packed[idx] = buf if len(buf) == size and digest(buf) == src.stem else None
            buf = packed[idx]
            if buf and 0 <= start < start + length <= len(buf):
                if not path.exists() or not valid(path):
                    atomic(path, buf[start : start + length])
    except (OSError, ValueError, IndexError, KeyError, TypeError) as exc:
        logging.warning("Cannot restore %s: %s", name, exc)


def check_pack(name, voice, phrases):
    path = PUBLIC / (name + ".json")
    if not path.exists():
        return False
    try:
        info = json.loads(path.read_text("utf8"))
    except ValueError:
        return False
    covered = len(set(phrases).intersection(info["clips"]))
    print(f"{name}: {covered}/{len(phrases)}")
    if info["partial"] or info["voice"] != voice or covered != len(phrases):
        return False
    if any(
        info.get("sources", {}).get(text) != key(text, voice, mood)
        for text, mood in phrases.items()
    ):
        return False
    for filename, size in info["files"]:
        f = PUBLIC / filename
        if not f.exists() or f.stat().st_size != size or f.stem != digest(f.read_bytes()):
            return False
    with tempfile.TemporaryDirectory() as d:
        clips = list(phrases)
        files = []
        buffers = [(PUBLIC / f).read_bytes() for f, _ in info["files"]]
        for i, text in enumerate(clips):
            idx, start, length = info["clips"][text]
            if not 0 <= idx < len(buffers) or not 0 <= start < start + length <= len(buffers[idx]):
                return False
            clip = Path(d) / f"{i}.mp3"
            clip.write_bytes(buffers[idx][start : start + length])
            files.append(clip)
        return len(checked(files)) == len(files)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language")
    parser.add_argument("--voice", choices=["m", "f", "both"], default="both")
    for arg in ["all", "resume", "repair", "verify", "legacy-index", "list-voices"]:
        parser.add_argument("--" + arg, action="store_true")
    parser.add_argument("--check-tools", action="store_true", help="Проверить Node.js и FFmpeg без сети")
    args = parser.parse_args()
    missing = check_tools(args.check_tools or args.verify or args.legacy_index or not args.list_voices)
    if missing:
        parser.error("Установите недостающее: python -m pip install " + " ".join(missing))
    if args.check_tools:
        return 0
    BUILD.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=BUILD / "errors.log",
        encoding="utf8",
        level=logging.ERROR,
        format="%(asctime)s %(message)s",
    )
    progress = BUILD / "progress.json"
    if args.resume and progress.exists() and not args.language and not args.all:
        saved = json.loads(progress.read_text("utf8"))
        args.language, args.voice = saved["language"], saved["gender"]
    rows = [r for r in sources() if args.language in (None, r[0])]
    if not rows:
        parser.error("Неизвестный язык")
    plans = [
        (lang, g, names[i], phrases)
        for lang, names, phrases in rows
        for i, g in enumerate("mf")
        if args.voice in (g, "both")
    ]
    if args.legacy_index:
        return bool(legacy(rows, True))
    if args.verify:
        errors = legacy(rows, False)
        for lang, g, voice, phrases in plans:
            if not check_pack(lang + "-" + g, voice, phrases):
                errors += 1
        return bool(errors)
    try:
        import edge_tts
    except ImportError:
        parser.error("python -m pip install -r requirements-voice.txt")
    if not args.list_voices:
        import inspect
        if "max_retries" not in inspect.signature(edge_tts.Communicate).parameters:
            parser.error("Обновите edge-tts: python -m pip install -r requirements-voice.txt")
        save(progress, dict(language=args.language, gender=args.voice, completed=0))
    try:
        available = {x["ShortName"] for x in await asyncio.wait_for(edge_tts.list_voices(), 30)}
    except Exception as exc:
        logging.error("Voice list: %s", exc)
        print("Каталог Edge TTS недоступен:", exc)
        if args.list_voices:
            return 1
        available = None
    if args.list_voices:
        for _, _, v, _ in plans:
            print(v, "OK" if v in available else "—")
        return int(any(v not in available for _, _, v, _ in plans))
    pacing = Pacing()
    samples = deque(maxlen=40)
    total = sum(len(x[3]) for x in plans)
    print(f"Голосов: {len(plans)}. Всего фраз по всем голосам: {total}", flush=True)
    done = created = errors = consecutive = 0
    # Serial requests intentionally cap the whole run at one WebSocket.
    for lang, g, voice, phrases in plans:
        name = lang + "-" + g
        clips = {
            text: BUILD / name / (key(text, voice, mood) + ".mp3") for text, mood in phrases.items()
        }
        restore(name, clips, args.repair)
        good = checked([p for p in clips.values() if p.exists()])
        if len(good) != len(clips) and available is not None and voice not in available:
            print(voice, "недоступен")
            errors += 1
            done += len(clips)
            continue
        pending = len(clips) - len(good)
        for i, (text, path) in enumerate(clips.items(), 1):
            if path in good:
                status = "Проверено"
            else:
                start = time.monotonic()
                pending -= 1
                if await synth(text, voice, phrases[text], path, pacing):
                    good.add(path)
                    created += 1
                    consecutive = 0
                    status = "Создано"
                    await pacing.after_success()
                    samples.append(time.monotonic() - start)
                else:
                    consecutive += 1
                    errors += 1
                    status = "Ошибка"
            done += 1
            eta = remaining_time(samples, pending)
            save(
                progress,
                dict(
                    language=args.language,
                    gender=args.voice,
                    completed=done,
                    total=total,
                    created=created,
                    errors=errors,
                    voice=voice,
                ),
            )
            print(
                f"[{lang.upper()}] [{i}/{len(clips)}] {voice} {status} | {done/total:.1%} | "
                f"Создано {created} | Ошибок {errors} | До конца прохода по голосу: {eta}",
                flush=True,
            )
            if consecutive >= 3:
                print("Сервис недоступен. После восстановления запустите --resume")
                return 1
        if len(good) == len(clips):
            publish(name, voice, clips)
    return int(bool(errors))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("Остановлено. Для продолжения запустите --resume")
        sys.exit(130)
