"""A HR-kritikus szempontrendszere pozíciószintenként.

Más szint, más szempontok: pályakezdőnél a projektek és a tanulmányok
számítanak, tapasztalt jelentkezőnél a mérhető eredmények és a felelősség.
"""

from __future__ import annotations

from .models import Level

_ENTRY = [
    ("Kulcsszó-illeszkedés", "A hirdetés kötelező elvárásai és kulcsszavai megjelennek-e az anyagban."),
    ("Projektek és tanulmányok", "A releváns egyetemi és saját projektek elöl vannak-e, konkrétan leírva."),
    ("Motiváció és tanulási készség", "Látszik-e, miért ezt a pozíciót akarja, és hogy gyorsan tanul."),
    ("Áttekinthetőség", "Egy toborzó fél perc alatt megtalálja-e a lényeget; nincs-e töltelék."),
    ("Levél személyre szabottsága", "A motivációs levél erre a cégre és pozícióra szól-e, nem sablon."),
]

_MID = [
    ("Kulcsszó-illeszkedés", "A hirdetés kötelező elvárásai és kulcsszavai megjelennek-e az anyagban."),
    ("Releváns tapasztalat", "A munkatapasztalat a pozícióhoz illő részei vannak-e kiemelve."),
    ("Mérhető eredmények", "Az állítások mögött van-e szám, hatás, konkrét eredmény."),
    ("Önállóság", "Látszik-e, hogy önállóan visz végig feladatokat."),
    ("Levél személyre szabottsága", "A motivációs levél erre a cégre és pozícióra szól-e, nem sablon."),
]

_SENIOR = [
    ("Kulcsszó-illeszkedés", "A hirdetés kötelező elvárásai és kulcsszavai megjelennek-e az anyagban."),
    ("Hatás és mérhető eredmények", "Üzleti és műszaki hatás számokkal, nem feladatlista."),
    ("Vezetés és mentorálás", "Csapatvezetés, mentorálás, mások fejlesztésének bizonyítékai."),
    ("Felelősségi kör és architektúra", "Rendszerszintű döntések, tulajdonosi szemlélet (ownership)."),
    ("Tömörség", "A hosszú szakmai múlt a hirdetéshez igazítva, röviden szerepel-e."),
]

RUBRICS: dict[Level, list[tuple[str, str]]] = {
    "gyakornok": _ENTRY,
    "junior": _ENTRY,
    "medior": _MID,
    "senior": _SENIOR,
}


def rubric_for(level: Level) -> list[dict[str, str]]:
    return [{"criterion": name, "description": description} for name, description in RUBRICS[level]]
