"""Extract one explicit deadline from a final Russian phrase, without retaining it."""

import re
from fractions import Fraction


_UNITS = {
    name: scale
    for scale, names in (
        (3600, "час часа часов часик часика часиков ч"),
        (60, "минута минуту минуты минут минутку минутки минуток минуточку минуточки минуточек мин"),
        (1, "секунда секунду секунды секунд секундочку секундочки секундочек сек с"),
    )
    for name in names.split()
}
_SINGULAR = set("час часик минуту минута минутку минуточку секунду секунда секундочку".split())
_HALVES = {"полчаса": 3600, "полчасика": 3600, "полминуты": 60}
_NUMBERS = {
    name: value
    for value, name in enumerate(
        "один два три четыре пять шесть семь восемь девять десять одиннадцать "
        "двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать "
        "восемнадцать девятнадцать".split(), 1
    )
}
_NUMBERS.update(одну=1, одна=1, две=2, пару=2, пара=2)
_NUMBERS.update(zip(
    "двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split(),
    range(20, 100, 10),
))
_NUMBERS.update(zip(
    "сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split(),
    range(100, 1000, 100),
))

# Explicit intent avoids triggering on match timers, scheduled events and stories.
_ACTIONS = set("""
    сделаю сделаем доделаю доделаем переделаю соберу соберем пофикшу починю починим
    исправлю исправим решу решим напишу допишу закончу закончим завершу завершим
    успею успеем управлюсь управимся справлюсь справимся разберусь разберемся
    покажу покажем отвечу скажу объясню расскажу скину отправлю загружу запущу
    запустим открою включу включим выключу поставлю настрою проверю проверим
    пройду пройдем выиграю выиграем затащу затащим добью добьем апну закрою
    начну начнем начинаем стартуем продолжу продолжим вернусь вернемся возвращаюсь
    приду выйду зайду зайдем прибегу подойду буду будем обещаю
""".split())
_REQUESTS = set("дай дайте подожди подождите погоди погодите ждите".split())
_UNCERTAIN = set("""
    не нет ни нельзя никогда вряд разве если вдруг может наверное возможно
    ли когда почему сколько зачем как кто правда сможешь успеешь можно
    думаете думаешь сомневаюсь надеюсь
    вчера раньше назад прошлый сказал сказала говорили говорил бы или
    пример например цитата фраза фразу повтори допустим представь спорим
""".split())
# Punctuation-free results can join a past event or a game timer to a future action.
_OTHER_EVENTS = set("""
    починил сделал успел закончил справился прошел выиграл сделала починила
    начнется закончится стартует осталось истекает истечет
""".split())
_FILLERS = set("всего буквально ровно эти примерно максимум еще".split())


def _number(words, i):
    word = words[i]
    if re.fullmatch(r"[0-9]{1,5}(?:[.,][0-9]{1,2})?", word):
        return Fraction(word.replace(",", ".")), i + 1
    if word in ("полтора", "полторы"):
        return Fraction(3, 2), i + 1
    value = _NUMBERS.get(word, 0)
    if not value:
        return None, i
    i += 1
    if value >= 100 and 0 < _NUMBERS.get(words[i], 0) < 100:
        value += _NUMBERS[words[i]]
        i += 1
    if value % 100 >= 20 and value % 10 == 0 and 0 < _NUMBERS.get(words[i], 0) < 10:
        value += _NUMBERS[words[i]]
        i += 1
    return value, i


def _part(words, i):
    """Return seconds, unit scale and token index immediately after one time part."""
    if words[i:i + 2] == ["четверть", "часа"]:
        return 900, 3600, i + 2
    if words[i] in _HALVES:
        unit = _HALVES[words[i]]
        return unit // 2, unit, i + 1
    if words[i] in _UNITS:
        # «через минут пять», «за час»
        unit = _UNITS[words[i]]
        value, end = _number(words, i + 1)
        if value is not None and words[end] not in _UNITS:
            return value * unit, unit, end
        if words[i] not in _SINGULAR:
            return None
        value = 1
    else:
        value, i = _number(words, i)
        if value is None:
            return None
        if words[i:i + 2] == ["с", "половиной"]:
            value += Fraction(1, 2)
            i += 2
        unit = _UNITS.get(words[i])
        if not unit:
            return None
    i += 1
    if words[i:i + 2] == ["с", "половиной"]:
        value += Fraction(1, 2)
        i += 2
    return value * unit, unit, i


def _duration(words, i):
    total, previous = 0, 86400
    for _ in range(3):
        part = _part(words, i)
        if part is None:
            break
        seconds, unit, end = part
        if unit >= previous or seconds <= 0:
            return None
        previous = unit
        total += seconds
        i = end + (words[end] == "и")
    if words[i] in {"до", "после", "плюс", "минус"}:
        return None
    if _number(words, i)[0] is not None:
        return None  # unfinished unit or a range, e.g. «минут пять десять»
    if 5 <= total <= 86400 and int(total) == total:
        return int(total)
    return None


def parse_promise(text: str) -> int | None:
    """Return 5..86400 seconds, or None for an unclear or unsupported promise."""
    if not isinstance(text, str) or not text or len(text) > 2048 or "?" in text:
        return None
    text = text.lower().replace("ё", "е")
    text = re.sub(r"\bпол\s+(часа|часика|минуты)\b", r"пол\1", text)
    text = re.sub(r"\b(где|какие|всего)[- ]то\b", "примерно", text)
    text = re.sub(r"\b(минут|часов|секунд)\s+(через|за)\b", r"\2 \1", text)
    # Keep separators in ranges, clock times and negative numbers as barriers.
    words = re.findall(r"[0-9]+(?:[.,][0-9]+)?|[а-яa-z]+|[-+:/–—−]", text)
    if _UNCERTAIN.intersection(words):
        return None
    words += ["", "", ""]  # bounded lookahead at the end of the phrase
    found = None
    for pos, word in enumerate(words):
        i = pos + 1
        if word in {"за", "через"}:
            nearby = set(words[max(0, pos - 7):pos + 11])
            if _OTHER_EVENTS & nearby:
                continue
            if not (_ACTIONS & nearby or ("будет" in nearby and "готово" in nearby)):
                continue
        elif word in _REQUESTS:
            if words[i] in {"мне", "нам"}:
                i += 1
        elif word == "мне" and words[i] in {"нужно", "надо", "понадобится"}:
            i += 1
        elif word == "на" and set(words[max(0, pos - 4):pos + 7]) & {"отойду", "отлучусь"}:
            pass
        else:
            continue
        while words[i] in _FILLERS:
            i += 1
        seconds = _duration(words, i)
        if seconds is not None:
            if found is not None and found != seconds:
                return None
            found = seconds
    return found
