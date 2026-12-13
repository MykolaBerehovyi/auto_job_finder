"""Exclusions that always take priority over the model's review."""
import re


TEACHING_TITLE = re.compile(
    r"\b(?:викладач\w*|преподавател\w*|вчител\w*|учител\w*|репетитор\w*|"
    r"інструктор\w*|инструктор\w*|тренер\w*|teacher\w*|tutor\w*|"
    r"instructor\w*|lecturer\w*|(?:coding|programming|technical)\s+(?:coach|trainer))\b"
    r"|\b(?:для|в|до)\s+(?:дитяч\w*|детск\w*)\s+(?:[\w-]+\s+){0,2}школ\w*",
    re.IGNORECASE,
)
TEACHING_DUTIES = re.compile(
    r"\b(?:шукаємо|потрібен|потрібна|ищем|требуется|hiring|seeking|looking\s+for)\b"
    r"(?:\s+[\w-]+){0,5}\s+(?:викладач\w*|преподавател\w*|репетитор\w*|teacher\w*|instructor\w*)\b"
    r"|\b(?:проводити|провести|проведення|проводить|проведение|вести|lead|conduct|teach|deliver)\b"
    r"(?:\s+[\w-]+){0,4}\s+(?:занят\w*|урок\w*|лекці\w*|лекци\w*|lessons?|classes|lectures|training\s+sessions)\b"
    r"|\b(?:навчати|навчання|обучать|обучение|teach|train|training)\s+"
    r"(?:дітей|учнів|слухачів|студентів|співробітників|колег|детей|учеников|студентов|"
    r"сотрудников|коллег|students|pupils|children|employees|colleagues|staff)\b",
    re.IGNORECASE,
)
DEFENSE_DOMAIN = re.compile(
    r"\b(?:mil[\s-]?tech|defen[cs]e[\s-]?tech|def[\s-]?tech|military recruitment|"
    r"зсу|всу|тцк|міноборони|минобороны|нацгварді\w*|нацгварди\w*|"
    r"сил[аи]\s+оборон\w*|військов\w*\s+(?:служб\w*|частин\w*|підрозділ\w*|бригад\w*|"
    r"рекрут\w*|технік\w*|дрон\w*|систем\w*|замовник\w*)|"
    r"военн\w*\s+(?:служб\w*|част\w*|подразделен\w*|бригад\w*|рекрут\w*|техник\w*|"
    r"дрон\w*|систем\w*|заказчик\w*)|"
    r"оборонн\w*\s+(?:технолог\w*|промислов\w*|промышлен\w*|про[еє]кт\w*|сектор\w*)|"
    r"military\s+(?:systems?|drones?|clients?|customers?|contracts?|products?|units?|service)|"
    r"defen[cs]e\s+(?:industry|contracts?|customers?|sector|systems?)|"
    r"для\s+(?:військових|военных|армії|армии))\b", re.IGNORECASE,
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

