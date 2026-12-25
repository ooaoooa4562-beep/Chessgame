import asyncio
import edge_tts
import json
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SOURCE = ROOT / "game/static/nex/languages.js"
OUTPUT = ROOT / "game/static/nex/audio/voice"

LANGUAGES = {
    "uz": "uz-UZ-SardorNeural",
    "ru": "ru-RU-DmitryNeural",
    "en": "en-US-GuyNeural"
}

RATE = "+20%"
DELAY = 3
MAX_RETRIES = 3

OUTPUT.mkdir(parents=True, exist_ok=True)

print("Запуск генератора трех языков...")

source = SOURCE.read_text(encoding="utf-8")
source = source.split("let voiceMode =", 1)[0]

result = subprocess.run(
    ["node", "-"],
    input=source + "\nconsole.log(JSON.stringify(LEX));",
    capture_output=True,
    encoding="utf-8",
    check=False
)

if result.returncode != 0:
    print("Ошибка JavaScript:")
    print(result.stderr)
    raise SystemExit(1)

dictionary = json.loads(result.stdout)

dictionary.update({
    "Голосовое сопровождение": [
        "Voice guidance",
        "Ovozli hamrohlik"
    ],
    "Шах": [
        "Check",
        "Kish"
    ],
    "Шах и мат": [
        "Checkmate",
        "Kish va mot"
    ],
    "Ничья": [
        "Draw",
        "Durang"
    ],
    "Вы победили": [
        "You won",
        "Siz g‘alaba qozondingiz"
    ],
    "Вы проиграли": [
        "You lost",
        "Siz yutqazdingiz"
    ],
    "Ваш ход": [
        "Your turn",
        "Sizning navbatingiz"
    ],
    "Ход соперника": [
        "Opponent's turn",
        "Raqibning navbati"
    ]
})

manifest_file = OUTPUT / "manifest.json"

if manifest_file.exists():
    manifest = json.loads(
        manifest_file.read_text(encoding="utf-8")
    )
else:
    manifest = {}


def save_manifest():
    temp = manifest_file.with_suffix(".tmp")

    temp.write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    temp.replace(manifest_file)


async def generate_language(lang, voice):

    folder = OUTPUT / lang
    folder.mkdir(parents=True, exist_ok=True)

    total = len(dictionary)
    success = 0
    skipped = 0
    errors = 0
    consecutive_errors = 0

    print(f"[{lang.upper()}] Запуск")
    print(f"[{lang.upper()}] Голос: {voice}")
    print(f"[{lang.upper()}] Всего фраз: {total}")

    for index, (key, translations) in enumerate(
        dictionary.items(), 1
    ):

        if not isinstance(translations, list):
            continue

        if len(translations) < 2:
            continue

        if lang == "ru":
            phrase = key

        elif lang == "en":
            phrase = translations[0]

        else:
            phrase = translations[1]

        if not isinstance(phrase, str):
            continue

        if not phrase.strip():
            continue

        file_id = hashlib.sha256(
            phrase.encode("utf-8")
        ).hexdigest()[:20]

        file = folder / f"{file_id}.mp3"
        temp = folder / f"{file_id}.tmp"

        prefix = f"[{lang.upper()}] [{index}/{total}]"

        if file.exists() and file.stat().st_size > 0:

            manifest.setdefault(key, {})[lang] = (
                f"{lang}/{file_id}.mp3"
            )

            save_manifest()

            skipped += 1

            print(f"{prefix} Уже существует")

            continue

        print(f"{prefix} {phrase}", flush=True)

        generated = False

        for attempt in range(MAX_RETRIES):

            try:

                tts = edge_tts.Communicate(
                    text=phrase,
                    voice=voice,
                    rate=RATE,
                    volume="+0%",
                    pitch="+0Hz"
                )

                await asyncio.wait_for(
                    tts.save(str(temp)),
                    timeout=90
                )

                if not temp.exists():
                    raise RuntimeError(
                        "Файл не создан"
                    )

                if temp.stat().st_size == 0:
                    raise RuntimeError(
                        "Пустой аудиофайл"
                    )

                temp.replace(file)

                manifest.setdefault(key, {})[lang] = (
                    f"{lang}/{file_id}.mp3"
                )

                save_manifest()

                success += 1
                consecutive_errors = 0
                generated = True

                print(f"{prefix} УСПЕШНО")

                await asyncio.sleep(DELAY)

                break

            except Exception as error:

                print(
                    f"{prefix} "
                    f"Ошибка {attempt + 1}/{MAX_RETRIES}: "
                    f"{error}"
                )

                temp.unlink(missing_ok=True)

                if attempt < MAX_RETRIES - 1:

                    wait = 20 * (attempt + 1)

                    print(
                        f"[{lang.upper()}] "
                        f"Ожидание {wait} секунд"
                    )

                    await asyncio.sleep(wait)

        if not generated:

            errors += 1
            consecutive_errors += 1

            if consecutive_errors >= 3:

                print(
                    f"[{lang.upper()}] "
                    "Сервис недоступен. "
                    "Пауза на 5 минут."
                )

                await asyncio.sleep(300)

                consecutive_errors = 0

    print("\n" + "=" * 50)
    print(f"ЯЗЫК {lang.upper()} ЗАВЕРШЕН")
    print(f"Создано: {success}")
    print(f"Уже существовало: {skipped}")
    print(f"Ошибок: {errors}")
    print("=" * 50)

    return success, skipped, errors


async def main():

    print("=" * 50)
    print("ПАРАЛЛЕЛЬНАЯ ГЕНЕРАЦИЯ")
    print("Русский + Английский + Узбекский")
    print(f"Фраз на язык: {len(dictionary)}")
    print(f"Всего записей: {len(dictionary) * 3}")
    print("=" * 50)

    results = await asyncio.gather(
        generate_language(
            "uz",
            LANGUAGES["uz"]
        ),
        generate_language(
            "ru",
            LANGUAGES["ru"]
        ),
        generate_language(
            "en",
            LANGUAGES["en"]
        )
    )

    total_success = sum(r[0] for r in results)
    total_skipped = sum(r[1] for r in results)
    total_errors = sum(r[2] for r in results)

    print("\n" + "=" * 50)
    print("ГЕНЕРАЦИЯ ВСЕХ ЯЗЫКОВ ЗАВЕРШЕНА")
    print(f"Создано MP3: {total_success}")
    print(f"Уже существовало: {total_skipped}")
    print(f"Ошибок: {total_errors}")
    print(f"Папка: {OUTPUT}")
    print("=" * 50)


if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:

        print("\nГенерация остановлена.")
        print("Прогресс сохранен.")