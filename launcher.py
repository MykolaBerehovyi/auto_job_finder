"""Simple console menu for run.bat."""
import os
import sys
import subprocess
from datetime import datetime

import config
from runtime_control import read_attention


def run_bot(arguments):
    # A long-lived menu must not keep main/ai_filter loaded across runs.
    # Inherit the console so manual login/CAPTCHA prompts remain interactive.
    command = [sys.executable, "-X", "utf8", "-u",
               str(config.BASE_DIR / "main.py"), *arguments]
    return subprocess.run(command, cwd=str(config.BASE_DIR)).returncode


def run_statistics(arguments=()):
    command = [sys.executable, "-X", "utf8", str(config.BASE_DIR / "stats_report.py"), *arguments]
    return subprocess.run(command, cwd=str(config.BASE_DIR)).returncode


def schedule_menu():
    header()
    print("Ежедневный запуск Windows\n")
    script = str(config.BASE_DIR / "schedule.ps1")
    prefix = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script]
    subprocess.run([*prefix, "-Action", "Status"], cwd=str(config.BASE_DIR))
    print("\n1. Включить существующее расписание")
    print("2. Отключить расписание")
    print("3. Установить / изменить ежедневное время")
    print("0. Назад")
    answer = input("\nВаш выбор: ").strip()
    arguments = {"1": ["-Action", "Enable"], "2": ["-Action", "Disable"]}.get(answer)
    if answer == "3":
        import re
        time = input("Время по часам этого ПК, ЧЧ:ММ (Enter — 06:00): ").strip() or "06:00"
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time):
            print("Неверный формат времени.")
            return
        arguments = ["-Action", "Install", "-Time", time]
    if arguments:
        subprocess.run([*prefix, *arguments], cwd=str(config.BASE_DIR))


def header(clear=True):
    if clear and sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")
    print("Work.ua — автоматические отклики\n")


def show_attention():
    attention = read_attention()
    if attention is None:
        return
    print("! ПОСЛЕДНИЙ ЗАПУСК ОСТАНОВЛЕН: НУЖНО РУЧНОЕ ДЕЙСТВИЕ")
    reason = str(attention.get("reason") or "Проверьте сообщения в логе.")
    if "captcha" in reason.lower() or "connection check" in reason.lower():
        reason = "Work.ua требует проверки Cloudflare / CAPTCHA. Поиск и отклики остановлены."
    print(reason)
    try:
        recorded = datetime.fromisoformat(attention["recorded_at"]).astimezone()
        print("Последняя остановка: " + recorded.strftime("%d.%m.%Y %H:%M"))
    except (KeyError, TypeError, ValueError):
        pass
    print("Пункт 4: открыть обычный Chrome с сохранённым профилем бота и пройти проверку.")
    print("Затем закройте все окна этого профиля и выберите 3 для проверки поиска без откликов.")
    print("Автоматический запуск закрывает браузер при такой остановке и возвращает код 2.\n")


def render_menu(mode_id, ai_disabled=False, clear=True):
    mode = config.MODES[mode_id]
    enabled = bool((mode.get("ai_prompt") or "").strip()) and not ai_disabled
    header(clear)
    show_attention()
    print(f"Режим: {mode['name']}")
    print("Запросы: " + ", ".join(mode["queries"]))
    print("Города: " + ", ".join(mode.get("cities", config.DEFAULT_CITIES)))
    ai_status = f"включён ({config.AI_MODEL})" if enabled else "отключён"
    print(f"ИИ: {ai_status}")
    limit = config.HARD_MAX_APPLICATIONS_PER_RUN
    if config.MAX_APPLICATIONS_PER_RUN is not None:
        limit = min(limit, config.MAX_APPLICATIONS_PER_RUN)
    print(f"Лимит попыток: {limit}\n")
    print("1. Начать отправку откликов")
    print("2. Проверить 3 вакансии без отправки откликов")
    print("3. Только собрать ссылки на вакансии")
    print("4. Открыть браузер для входа в Work.ua")
    print("5. Выбрать режим")
    print("6. Включить / отключить ИИ")
    print("7. Открыть статистику в браузере (без откликов и ИИ-запросов)")
    print("8. Ежедневный запуск: статус, время, включение / отключение")
    print("0. Выход")


def choose_mode(current):
    header()
    print("Выберите режим:\n")
    keys = list(config.MODES)
    for number, mode_id in enumerate(keys, 1):
        mode = config.MODES[mode_id]
        state = "ИИ-исключения" if (mode.get("ai_prompt") or "").strip() else "без ИИ"
        print(f"{number}. {mode['name']} ({state})")
        print("   Запросы: " + ", ".join(mode["queries"]))
    print("0. Назад")
    answer = input("\nНомер режима: ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(keys):
        return keys[int(answer) - 1]
    return current


def launch(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--menu-preview"]:
        render_menu(config.DEFAULT_MODE, clear=False)
        return 0
    if argv and argv[0] == "--stats":
        return run_statistics(argv[1:])
    if argv:
        return run_bot(argv)
    mode_id, ai_disabled = config.DEFAULT_MODE, False
    try:
        while True:
            render_menu(mode_id, ai_disabled)
            answer = input("\nВаш выбор: ").strip()
            if answer == "0":
                return 0
            if answer == "5":
                mode_id = choose_mode(mode_id)
                ai_disabled = False
                continue
            if answer == "6":
                if (config.MODES[mode_id].get("ai_prompt") or "").strip():
                    ai_disabled = not ai_disabled
                else:
                    input("\nВ этом режиме нет ИИ-промпта. ИИ уже отключён. Нажмите Enter.")
                continue
            if answer in ("7", "8"):
                try:
                    if answer == "7":
                        status = run_statistics()
                        if status:
                            print(f"Не удалось построить статистику (код {status}).")
                    else:
                        schedule_menu()
                except Exception as error:
                    print(f"Ошибка: {error}")
                input("\nНажмите Enter, чтобы вернуться в меню.")
                continue
            actions = {"1": [], "2": ["--dry-run", "--max-vacancies", "3"],
                       "3": ["--search-only"], "4": ["--login"]}
            if answer not in actions:
                continue
            arguments = ["--mode", mode_id, *actions[answer]]
            if ai_disabled:
                arguments.append("--no-ai")
            print("\nЗапуск...\n", flush=True)
            try:
                status = run_bot(arguments)
                if status == 2:
                    print("\nЗапуск остановлен: нужно ручное действие. Отклики не продолжены.")
                    show_attention()
                    print(f"Лог последнего запуска: {config.LOG_DIR / 'latest.log'}")
                elif status:
                    print(f"\nЗапуск завершён с кодом {status}. Проверьте сообщения выше.")
                    print(f"Лог последнего запуска: {config.LOG_DIR / 'latest.log'}")
            except SystemExit as error:
                print(f"\nЗапуск остановлен: {error.code}")
            except Exception as error:
                print(f"\nОшибка: {error}")
            input("\nНажмите Enter, чтобы вернуться в меню.")
    except (KeyboardInterrupt, EOFError):
        print("\nРабота завершена.")
        return 0


if __name__ == "__main__":
    raise SystemExit(launch())
