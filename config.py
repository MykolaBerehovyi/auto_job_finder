from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent
# Minimal .env support: KEY=value and quoted values; environment wins.
# No dotenv dependency and no execution or interpolation of file contents.
if (BASE_DIR / ".env").exists():
    for line in (BASE_DIR / ".env").read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if separator and key.isidentifier():
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            os.environ.setdefault(key, value)
DB_PATH = BASE_DIR / "workua.db"
LOG_DIR = BASE_DIR / "logs"
BROWSER_DATA_DIR = BASE_DIR / "browser_data"
BROWSER_CHANNEL = "chrome"  # Keep the same browser used for manual login; None uses Chromium.
SEARCH_QUERIES = ["python", "backend"]
DEFAULT_CITIES = ["Кременчук", "Дніпро", "Київ", "Дистанційно"]
# Slugs come from Work.ua search URLs. Add other cities here, then use their names in a mode.
SEARCH_LOCATIONS = {
    "Кременчук": "kremenchuk",
    "Дніпро": "dnipro",
    "Київ": "kyiv",
    "Дистанційно": "remote",
    "Вся Україна": "",
}
MODES = {
    "civilian": {
        "name": "Путь мирного мастера",
        "queries": ["python", "backend"],
        "cities": DEFAULT_CITIES.copy(),
        "workflow": True,
        "ai_prompt": """
Проверяй ТОЛЬКО исключения. Для каждой вакансии дай exclude=true или false.
Исключай:
1. Вакансии Минобороны, военных частей, подразделений, бригад, сил обороны,
   ЗСУ/ВСУ, СБС, Нацгвардии, пограничных военных подразделений, ТЦК и военных
   рекрутинговых центров. Исключай набор на военную службу и работу в таких
   организациях, включая Python/backend-разработку. Военный рекрутинговый
   центр исключается независимо от должности и технологий.
2. Работу школьным учителем и преподавание детям в школах, в том числе
   программирование, кружки и детские школы программирования.
Все остальные вакансии оставляй. НЕ оценивай релевантность, стек, опыт,
зарплату или то, является ли программирование основной работой.
Обычные кадровые агентства не являются военным рекрутингом. Одно упоминание
помощи армии, бронирования или военного опыта не делает гражданскую вакансию
военной. Не добавляй собственных исключений. При отсутствии оснований для
этих двух категорий возвращай exclude=false. Причину пиши коротко по-русски.
""".strip(),
    },
    "unfiltered": {
        "name": "Свободный путь",
        "queries": ["python", "backend"],
        "cities": DEFAULT_CITIES.copy(),
        "ai_prompt": None,  # Omit this key, use None or an empty string to disable AI.
    },
}
DEFAULT_MODE = "civilian"
MAX_APPLICATIONS_PER_RUN = 50
# Absolute ceiling of application attempts in one run. Settings, --limit and
# None can only lower it; nothing raises it.
HARD_MAX_APPLICATIONS_PER_RUN = 50
APPLICATION_DELAY = (3, 7)
REQUEST_DELAY = (1.5, 3)  # Sequential Work.ua navigation; no concurrent site requests.
AI_MODEL = os.environ.get("AI_MODEL", "gpt-5-nano")
AI_ENDPOINT = "https://api.openai.com/v1/responses"
AI_KEY_ENV = "OPENAI_API_KEY"
AI_BATCH_SIZE = int(os.environ.get("AI_BATCH_SIZE", "50"))
AI_BATCH_MAX_CHARS = int(os.environ.get("AI_BATCH_MAX_CHARS", "120000"))
AI_TIMEOUT_SECONDS = int(os.environ.get("AI_TIMEOUT_SECONDS", "120"))
AI_MAX_OUTPUT_TOKENS = int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "8192"))
AI_REASONING_EFFORT = os.environ.get("AI_REASONING_EFFORT", "low")
RESUME_TITLE = None  # None uses the site's selected resume, or the first saved resume.
PAGE_TIMEOUT_MS = 30_000
BASE_URL = "https://www.work.ua"

