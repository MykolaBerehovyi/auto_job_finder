"""Deterministic rules that always take priority over the model's review.

Two kinds of decisions live here and neither depends on OpenAI:
* hard_exclusion — military/defense work and teaching are never applied to;
* special_instruction — the employer asks for something beyond Work.ua's
  standard form (external form, test assignment, direct contact); such a
  vacancy goes to the manual queue instead of an automatic application.
"""
import re


TEACHING_TITLE = re.compile(
    r"\b(?:викладач\w*|викладацьк\w*|преподавател\w*|вчител\w*|учител\w*|репетитор\w*|"
    r"інструктор\w*|инструктор\w*|тренер\w*|ментор\w*|наставник\w*|teacher\w*|tutor\w*|mentor\w*|"
    r"instructor\w*|lecturer\w*|(?:coding|programming|technical)\s+(?:coach|trainer))\b"
    r"|\b(?:для|в|до)\s+(?:дитяч\w*|детск\w*)\s+(?:[\w-]+\s+){0,2}школ\w*",
    re.IGNORECASE,
)
_PEOPLE = (r"(?:дітей|учнів|слухачів|студентів|співробітників|колег|детей|учеников|студентов|"
           r"сотрудников|коллег|джуніор\w*|джуниор\w*|новачк\w*|початківц\w*|новичк\w*|стажер\w*|стажист\w*|"
           r"students|pupils|children|employees|colleagues|staff|juniors?|beginners|interns|trainees)")
TEACHING_DUTIES = re.compile(
    r"\b(?:шукаємо|потрібен|потрібна|ищем|требуется|hiring|seeking|looking\s+for)\b"
    r"(?:\s+[\w-]+){0,5}\s+(?:викладач\w*|преподавател\w*|репетитор\w*|ментор\w*|teacher\w*|instructor\w*|mentor\w*)\b"
    r"|\b(?:проводити|провести|проведення|проводить|проводитимете|проведение|вести|ведіть|ведення|lead|conduct|teach|deliver)\b"
    r"(?:\s+[\w-]+){0,4}\s+(?:занят\w*|урок\w*|лекці\w*|лекци\w*|курс\w*|course\w*|bootcamp\w*|тренінг\w*|"
    r"тренинг\w*|воркшоп\w*|lessons?|classes|lectures|training\s+sessions)\b"
    r"|\b(?:навчати|навчання|обучать|обучение|teach|train|training)\s+" + _PEOPLE + r"\b"
    r"|\b(?:викладати|викладання|преподавать|преподавание|teaching)\b"
    r"|\b(?:буде\s+потрібно|потрібно|необхідно|нужно|обязанности:?)\s+навчати\b",
    re.IGNORECASE,
)
_MILITARY_UK = (r"служб\w*|частин\w*|підрозділ\w*|бригад\w*|рекрут\w*|технік\w*|дрон\w*|систем\w*|замовник\w*|"
                r"компані\w*|галуз\w*|сфер\w*|застосуван\w*|обладнанн\w*|зв.язк\w*|контракт\w*|"
                r"проєкт\w*|проект\w*|софт\w*|замовленн\w*|розробк\w*|технолог\w*|продукт\w*|напрям\w*")
_MILITARY_RU = (r"служб\w*|част\w*|подразделен\w*|бригад\w*|рекрут\w*|техник\w*|дрон\w*|систем\w*|заказчик\w*|"
                r"компани\w*|отрасл\w*|сфер\w*|применен\w*|оборудован\w*|связ\w*|контракт\w*|"
                r"проект\w*|софт\w*|заказ\w*|разработ\w*|технолог\w*|продукт\w*|направлен\w*")
DEFENSE_DOMAIN = re.compile(
    r"\b(?:mil[\s-]?tech|defen[cs]e[\s-]?tech|def[\s-]?tech|military recruitment|"
    r"зсу|всу|тцк|сбс|міноборони|минобороны|нацгварді\w*|нацгварди\w*|"
    r"міністерств\w*\s+оборони|министерств\w*\s+обороны|ministry\s+of\s+defen[cs]e|"
    r"збройн\w*\s+сил\w*|вооружённ\w*\s+сил\w*|вооруженн\w*\s+сил\w*|armed\s+forces|"
    r"сил[аи]\s+(?:оборон\w*|безпек\w*)|сил\w*\s+безпек\w*\s+(?:та|і|и)\s+оборон\w*|територіальн\w*\s+оборон\w*|"
    r"військов\w*\s+(?:" + _MILITARY_UK + r")|"
    r"военн\w*\s+(?:" + _MILITARY_RU + r")|"
    r"військово-промислов\w*|военно-промышлен\w*|"
    r"(?:в|у|для|у\s+сфері|в\s+сфере)\s+(?:сфер[іиае]\s+)?оборон[иі]\b|"
    r"оборонн\w*\s+(?:технолог\w*|промислов\w*|промышлен\w*|про[еє]кт\w*|сектор\w*|сфер\w*|галуз\w*|"
    r"комплекс\w*|замовленн\w*|контракт\w*|компані\w*|підприємств\w*|отрасл\w*|предприят\w*|заказ\w*)|"
    r"military\s+(?:systems?|drones?|clients?|customers?|contracts?|products?|units?|service|software|"
    r"applications?|industry|sector|projects?|technolog\w*|equipment|forces|personnel|use)|"
    r"defen[cs]e\s+(?:industry|contracts?|customers?|sector|systems?|projects?|software|clients?)|"
    r"для\s+(?:військових|военных|армії|армии)|for\s+(?:the\s+)?(?:ukrainian\s+)?army|"
    r"(?:замовник|заказчик|клієнт|клиент|customer|client)\w*\s*[:—–-]\s*(?:збройн\w*\s+сил\w*\s+)?(?:армі\w*|арми\w*|army))\b",
    re.IGNORECASE,
)


def hard_exclusion(vacancy):
    title = vacancy.get("title") or ""
    company = vacancy.get("company") or ""
    description = vacancy.get("description") or ""
    if match := TEACHING_TITLE.search(title) or TEACHING_DUTIES.search(description):
        return f"Преподавание или обучение других людей: «{match.group()}»."
    if match := DEFENSE_DOMAIN.search("\n".join((title, company, description))):
        return f"Военная или оборонная сфера: «{match.group()}»."
    return ""


_CONTACT = (r"(?:[тt][гg]\b|telegram|телеграм|viber|вайбер|whats\s?app|вотсап|ватсап|signal|linkedin|"
            r"e-?mail|пошт\w*|почт\w*|@)")
SPECIAL_ROUTE_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    # external forms, messengers and documents
    r"(?:docs|forms)\.google\.com/|forms\.gle/|(?:https?://)?(?:t\.me|telegram\.me|wa\.me|viber\.com)/",
    r"(?:forms\.office\.com|forms\.microsoft\.com|typeform\.com|jotform\.com|airtable\.com/|tally\.so|"
    r"surveymonkey\.com|notion\.(?:so|site)|forms\.yandex|docs\.google)",
    r"mailto:|[\w.+-]+@[\w-]+\.[\w.-]+|(?<![\w@])@[A-Za-z][\w]{3,}",
    # an application questionnaire / form to fill out
    r"(?:заповн|заполн|fill out|fill in|complete).{0,40}(?:форм|анкет|questionnaire|form)",
    r"(?:анкет\w*|форм\w*|questionnaire).{0,40}(?:посиланн|ссылк|link|за адресою|https?://)",
    # test assignments and assessments
    r"(?:тестов[а-яіїє]+\s+(?:завдан|задан|робот)|test assignment|test task|take.home (?:test|task)|coding challenge)",
    r"(?:hackerrank|codility|testgorilla|codewars|leetcode|devskiller)",
    r"(?:пройд|виконай|выполн|пройти|complete|take|solve).{0,30}(?:тест|test|assessment|завдан|задан)",
    # asking to write / send / call directly
    r"(?:напиш|пишіть|пишите|писати|писать|надсила|надішл|надіш|відправ|отправ|пришл|присил|send |contact |"
    r"write to|reach out|зв.яж|свяж|телефон|дзвон|call ).{0,80}" + _CONTACT,
    r"(?:viber|вайбер|whats\s?app|вотсап|ватсап|telegram|телеграм)\s*[:\-–]",
    r"(?:телефон|дзвон|звон|call|тел\.).{0,40}\+?\d[\d\s()-]{7,}",
    # applying outside Work.ua
    r"(?:apply|подай|подати|подава|залиш|оформ|реєстр|регистр).{0,60}https?://",
    # questions and extra content the employer requires
    r"(?:відповід|ответ|answer).{0,40}(?:запитан|питан|вопрос|question)",
    r"(?:супровідн|сопроводительн|cover letter|в листі|в письме|у листі).{0,60}(?:обов.язков|обязательн|must|обов|вкаж|укаж|include|mention)",
    r"(?:обов.язков|обязательн|must|вкаж|укаж|include|mention).{0,60}(?:супровідн|сопроводительн|cover letter|у листі|в листі|в письме)",
    r"(?:прикріп|прикреп|attach).{0,40}(?:відео|видео|video|портфоліо|портфолио|portfolio|github|приклад|пример)",
))


def special_instruction(job):
    """First description line that sends the candidate beyond the standard application."""
    for line in (job.get("description") or "").splitlines():
        if any(pattern.search(line) for pattern in SPECIAL_ROUTE_PATTERNS):
            return line.strip()[:500]
    return ""
