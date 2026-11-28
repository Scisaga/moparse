"""Source-local keywords and bounded comparisons for ordinary printed clauses."""

from collections import defaultdict, deque
from functools import lru_cache
import hashlib
from importlib import metadata
from pathlib import Path
import re

from .action_forms import NARRATIVE_ACTION_FORMS
from .business_labels import is_amount_role
from .measurement_evidence import _CURRENCY_TEXT
from .quantity import canonical_currency, exact_number, normalize_quantity


DICTIONARY_SHA256 = '7197c3211ddd98962b036cdf40324d1ea2bfaa12bd028e68faa70111a88e12a8'
_HAN = re.compile(r'[\u3400-\u9fff]+')
_OP = {
    '如果': 'if', '若': 'if', '除非': 'unless', '不得': 'must_not', '必须': 'must', '必須': 'must',
    '可以': 'may', '仅': 'only', '僅': 'only', '不能': 'cannot', '不可': 'cannot', '不': 'not',
    '至少': 'at_least', '至多': 'at_most', '不超过': 'at_most', '不超過': 'at_most',
    **{w: w for w in ('if', 'unless', 'not', 'only', 'must', 'may', 'before', 'after', 'or', 'and',
                          'never', 'all', 'every', 'each', 'most', 'some', 'none', 'both')},
}
_CURRENCY = rf'(?<![A-Za-z])(?:{_CURRENCY_TEXT})(?![A-Za-z])'
_NUMBER = r'[+\-−]?\d+(?:,\d{3})*(?:\.\d+)?'
_UNIT = r'个百分点|個百分點|百分点|百分點|百万元|百萬元|亿元|億元|万元|萬元|元|[%％‰]|(?:million|billion|thousand)s?\b'
_MEASURE = re.compile(rf'(?:(?P<currency>{_CURRENCY})\s*)?(?P<number>{_NUMBER})(?:\s*(?P<unit>{_UNIT}|{_CURRENCY}))?', re.I)
_CARDINALS = {word: number for number, word in enumerate(
    'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split())}
_DURATION_COUNT = rf'(?:\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?|{"|".join(_CARDINALS)}'
_DURATION = re.compile(
    rf'(?<![\w.+\-−])(?<!\d,)(?P<duration_number>{_DURATION_COUNT})'
    rf'(?:(?:[ \t]+to[ \t]+|[ \t]*[–—][ \t]*)(?P<duration_end>{_DURATION_COUNT}))?[ \t]+'
    r'(?P<duration_unit>(?:(?:business|working|calendar)[ \t]+days?|'
    r'seconds?|minutes?|hours?|days?|weeks?|months?|quarters?|years?))(?![\w-])', re.I)
_FEATURE = re.compile(rf'{_MEASURE.pattern}|(?P<standalone>{_CURRENCY})', re.I)
_COMPARISON_FEATURE = re.compile(rf'{_DURATION.pattern}|{_FEATURE.pattern}', re.I)
_DECLARATION = re.compile(
    r'(?:^|(?<=[，。；,;]))\s*(?P<name>[\u3400-\u9fff]{2,30}(?:公司|集團|集团|銀行|银行)|'
    r'[A-Z][A-Za-z-]+(?:\s+[A-Z][A-Za-z-]+){1,4})\s*[（(]\s*'
    r'(?:以下简?称|以下簡?稱|hereinafter referred to as)\s*[“「"](?P<alias>[\u3400-\u9fffA-Za-z -]{1,30})[”」"]\s*[）)]')
_WORD = re.compile(r'[A-Za-z]+(?:[-’\'][A-Za-z]+)*|[\u3400-\u9fff]+')
_OPERATORS = re.compile('|'.join(sorted((w for w in _OP if _HAN.fullmatch(w)), key=len, reverse=True)))
_CLAUSE = re.compile(r'[^,，。.!?！？;；\n]+')
_GUARD = re.compile(r'^(如果|若|if\b)\s*', re.I)
_QUOTED = re.compile(r'[“”「」『』"？！?！;；]|\b(?:unless|otherwise)\b|除非|否则|否則', re.I)
_METRIC_NOUN = re.compile(r'.+(?:率|额|額|量)|成本|毛利|收益|负债|負債|资产|資產|支出|'
                          r'cash|margin|turnover|sales|costs?|expenses?|assets?|liabilit(?:y|ies)', re.I)
_EN_FUNCTION = {'a', 'an', 'the', 'this', 'that', 'these', 'those', 'it', 'they', 'we', 'its', 'our'}
_INSTITUTION_SUFFIX = re.compile(r'(?:公司|集团|集團|银行|銀行|大学|大學|基金会|基金會|研究所)')
_MODAL_PAIR = re.compile(r'\b(?:may|must|shall|can|will|should)\s+([a-z]+)\s+(and|or)\s+([a-z]+)\b', re.I)
_DIRECTION = re.compile(
    r'(?P<up>提高|提升|增加|增[长長]|上升|\b(?:increas(?:e[ds]?|ing)|rais(?:e[ds]?|ing)|ris(?:e[sn]?|ing)|rose|strengthen(?:s|ed|ing)?)\b)'
    r'|(?P<down>降低|下降|[减減]少|\b(?:decreas(?:e[ds]?|ing)|reduc(?:e[ds]?|ing)|lower(?:ed|s|ing)?|fall(?:s|en|ing)?|fell|weaken(?:s|ed|ing)?)\b)', re.I)


@lru_cache(maxsize=1)
def dictionary_identity():
    dist = metadata.distribution('jieba')
    digest = hashlib.sha256(Path(dist.locate_file('jieba/dict.txt')).read_bytes()).hexdigest()
    if dist.version != '0.42.1' or digest != DICTIONARY_SHA256:
        raise ValueError('the evaluator needs its locked jieba dictionary and version')
    return digest


@lru_cache(maxsize=1)
def _tagger():
    dictionary_identity()
    import jieba.posseg

    tokenizer = jieba.Tokenizer()
    tokenizer.FREQ, tokenizer.total = tokenizer.gen_pfdict(tokenizer.get_dict_file())
    tokenizer.initialized = True
    return jieba.posseg.POSTokenizer(tokenizer)


@lru_cache(maxsize=512)
def nominal_metric_label(text):
    """Recognize the word sequence of a short printed record label."""
    label = text.strip()
    if not label or len(label) > 80:
        return False
    if _HAN.fullmatch(label):
        tokens = list(_tagger().cut(label))
        return bool(tokens and tokens[-1].flag.startswith('n') and all(
            token.flag.startswith(('n', 'a')) or token.word in {'的', '及', '和', '与', '與', '每'}
            for token in tokens
        ))
    return bool(re.fullmatch(r'[A-Za-z][A-Za-z &/\s-]{1,79}', label) and len(label.split()) <= 9)


def bilingual_nominal_label(text):
    """A standalone Latin identifier and a Chinese name with no printed predicate."""
    match = re.fullmatch(r'[A-Za-z]{2,12}[ \t]+([\u3400-\u9fff]{3,20})', text.strip())
    if not match:
        return False
    words = list(_tagger().cut(match[1]))
    if len(words) == 1:
        return words[0].flag == 'nt'
    return (len(words) >= 2 and words[0].flag in {'nr','ns','nt','nz'}
            and all(w.flag in {'n','nr','ns','nt','nz'} for w in words))


@lru_cache(maxsize=2048)
def _word_starts(run):
    offsets, cursor = set(), 0
    for token, _tag in _tagger().cut(run):
        offsets.add(cursor)
        cursor += len(token)
    return offsets


def printed_operator(text, match):
    """A conjunction cannot begin inside the preceding lexical word (扣除 + 非…)."""
    if match[0] != '除非' or not match.start():
        return True
    begin, end = match.span()
    while begin and _HAN.fullmatch(text[begin - 1]):
        begin -= 1
    while end < len(text) and _HAN.fullmatch(text[end]):
        end += 1
    return match.start() - begin in _word_starts(text[begin:end])


@lru_cache(maxsize=1024)
def counted_nominal_label(text):
    if not _HAN.fullmatch(text):
        return False
    words = list(_tagger().cut(text))
    return (bool(words) and words[0].flag.startswith('n') and words[-1].flag.startswith('n')
            and all(tag.startswith('n') or word in {'和', '及', '与', '與'} for word, tag in words))


@lru_cache(maxsize=512)
def legal_name_label(text):
    """A single printed CJK legal name with no other subject or finite predicate."""
    match = re.fullmatch(r'([\u3400-\u9fff]{2,60}?)(?:股份)?(?:有限[責责]任公司|有限公司)', text)
    if not match or re.search(r'公司|集团|集團|本行|[銀银]行|[董监監理事]{2,}会|我[们們]|[将將已应應]', match[1]):
        return False
    return all(tag.startswith('n') or tag == 'vn' for _, tag in _tagger().cut(match[1]))


def standalone_legal_name(text):
    """A printed organization signature with a named prefix and legal suffix."""
    name = text.strip().removesuffix('。')
    if not name.endswith('公司') or not legal_name_label(name):
        return False
    first = next(_tagger().cut(name))
    return first.flag.startswith(('nr', 'ns', 'nt', 'nz'))


def signer_name(text, *, labelled=False):
    pair = re.fullmatch(r'(?:[签簽]署[人方]|[发發]行人|保[荐薦](?:机构|機構|人)|[承受委]托[人方]|主承[销銷]商)'
                        r'(?:[（(][^()（）:：]{1,20}[）)])?\s*[:：]\s*(.+)', text)
    if labelled and not pair:
        return False
    name = pair[1] if pair else text
    return legal_name_label(re.sub(r'[（(](?:集[团團]|控股)[）)]', '', name))


def signed_date_offset(text):
    from .period_evidence import DATE_PATTERN, calendar_date

    date = re.search(rf'(?P<date>{DATE_PATTERN})\s*$', text, re.I)
    if date and calendar_date(date['date']) and signer_name(text[:date.start()].strip(), labelled=True):
        return date.start()


def _duration_feature(text, hit):
    """Keep an explicitly printed time unit and the original cardinal cut."""
    spelling = hit['duration_number'].casefold()
    # A final word in an unsupported compound numeral is not its value.
    prefix = text[:hit.start()].rstrip().casefold().split()
    if prefix and (prefix[-1] in _CARDINALS
                   or re.fullmatch(r'(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)', prefix[-1])
                   or prefix[-1] == 'and' and len(prefix) > 1 and prefix[-2] in {'hundred', 'thousand', 'million', 'billion'}):
        return None
    value = exact_number(str(_CARDINALS.get(spelling, spelling)))
    unit = ' '.join(hit['duration_unit'].casefold().split()).removesuffix('s')
    key = (value.numerator, value.denominator, 'duration', unit)
    end = hit['duration_end']
    if end:
        end = end.casefold()
        upper = exact_number(str(_CARDINALS.get(end, end)))
        key = (value.numerator, value.denominator, upper.numerator, upper.denominator, 'duration_range', unit)
    return {'span': list(hit.span()), 'text': hit[0], 'role': 'measurement',
            'key': str(key),
            'bound_dimension': True, 'number_span': list(hit.span('duration_number')),
            **({'range_end_span': list(hit.span('duration_end'))} if end else {}),
            'unit_span': list(hit.span('duration_unit'))}


def duration_shape(text):
    """Locate the surrounding structure independently of a printed duration."""
    return _DURATION.sub(lambda match: '0' if _duration_feature(text, match) else match[0], text)


_DURATION_TRIGGER = re.compile(
    r'^\s*(after|before)\s+([^\n.!?;]+?)(?:,\s*(except when|unless|only if|if)\s+([^\n.!?;]+?))?\.?\s*$', re.I)
_NOTICE_EVENT = re.compile(r'(?P<actor>(?:the|an|a)\s+[A-Za-z]+(?:[ \t]+[A-Za-z]+){0,4})\s+'
                           r'(?P<predicate>gives?|sends?|delivers?)\s+(?P<notice>(?:written\s+)?notice\b.*)', re.I)


def _duration_decision(required, actual):
    def slots(text):
        segments, measures, cursor = [], [], 0
        for hit in _DURATION.finditer(text):
            if duration := _duration_feature(text, hit):
                segments.append(text[cursor:hit.start()])
                measures.append(duration)
                cursor = hit.end()
        return segments + [text[cursor:]], measures

    shape, left = slots(required)
    other_shape, right = slots(actual)
    if not left or not right:
        return None
    same = [term['key'] for term in left] == [term['key'] for term in right]
    if shape == other_shape:
        return {'status': 'equivalent' if same else 'conflict', 'rule': 'duration_in_same_printed_slot',
                'required': left, 'actual': right}
    if len(left) != 1 or len(right) != 1 or shape[0] != other_shape[0]:
        return None
    triggers = [_DURATION_TRIGGER.fullmatch(parts[-1]) for parts in (shape, other_shape)]
    if not all(triggers):
        return None
    first, second = [trigger.groups() for trigger in triggers]
    notice = [_NOTICE_EVENT.fullmatch(group[1]) for group in (first, second)]
    difference = None
    if first[1] == second[1]:
        if first[0] != second[0]:
            difference = 'different_time_relation_to_same_trigger'
        elif (first[2:] != second[2:] and (not first[2] or not second[2] or first[3] == second[3])):
            difference = 'changed_printed_condition_on_same_trigger'
    elif all(notice) and notice[0]['notice'] == notice[1]['notice']:
        if notice[0]['actor'] != notice[1]['actor'] and notice[0]['predicate'] == notice[1]['predicate']:
            difference = 'different_notice_actor_in_same_printed_term'
        elif notice[0]['actor'] == notice[1]['actor'] and not same:
            difference = 'different_duration_at_same_printed_notice_event'
    if difference:
        return {'status': 'conflict', 'rule': difference, 'required': left, 'actual': right,
                'trigger_texts': [trigger[0] for trigger in triggers]}
    return None


def _keywords(text, *, durations=False):
    """Every feature has a half-open character span in this exact source string."""
    result = []

    def add(start, end, role, key):
        result.append({'span': [start, end], 'text': text[start:end], 'role': role, 'key': key})

    negative_words = {}
    for marked in _NEGATIVE.finditer(text):
        if marked['long']:
            split = marked.end('long')
            negative_start = marked.end() - 3
        else:
            split = negative_start = marked.end() - 3
        negative_words[marked.start()] = (_auxiliary(marked), split, negative_start, marked.end())

    def words(start, end):
        consumed = start
        for hit in _WORD.finditer(text, start, end):
            if hit.start() < consumed:
                continue
            word = hit[0]
            if not _HAN.fullmatch(word):
                key = word.casefold().replace("’", "'")
                if hit.start() in negative_words:
                    auxiliary, split, nstart, consumed = negative_words[hit.start()]
                    add(hit.start(), split, 'operator', auxiliary)
                    add(nstart, consumed, 'operator', 'not')
                elif re.fullmatch(r"(?:i|we|you|they|he|she|it)'(?:re|s|m|ll|d|ve)", key):
                    offset = hit.start()+key.index("'")
                    add(offset,hit.end(),'verb',key[key.index("'"):])
                elif key in _OP:
                    add(*hit.span(), 'operator', _OP[key])
                elif key in NARRATIVE_ACTION_FORMS:
                    add(*hit.span(), 'verb', NARRATIVE_ACTION_FORMS[key])
                elif is_amount_role(word) or _METRIC_NOUN.fullmatch(word):
                    add(*hit.span(), 'metric', key)
                elif word[0].isupper() and key not in _EN_FUNCTION:
                    add(*hit.span(), 'name', key)
                continue
            cursor = hit.start()
            # Preserve protected operators even if the statistical segmenter
            # would join them to the following action.
            for operator in [*(m for m in _OPERATORS.finditer(word) if printed_operator(word, m)), None]:
                stop = hit.start() + operator.start() if operator else hit.end()
                for token, tag in _tagger().cut(text[cursor:stop]):
                    end_pos = cursor + len(token)
                    if (result and result[-1]['role'] == 'name' and result[-1]['span'][1] == cursor
                            and _INSTITUTION_SUFFIX.fullmatch(token)):
                        begin = result.pop()['span'][0]
                        add(begin, end_pos, 'name', text[begin:end_pos])
                    elif is_amount_role(token) or _METRIC_NOUN.fullmatch(token):
                        add(cursor, end_pos, 'metric', token)
                    elif tag.startswith(('nr', 'ns', 'nt', 'nz', 'v', 'm', 'q')) or tag in {'t', 'j'}:
                        role = ('verb' if tag.startswith('v') else 'number' if tag.startswith('m')
                                else 'classifier' if tag.startswith('q') else 'name')
                        add(cursor, end_pos, role, token)
                    cursor = end_pos
                if operator:
                    cursor = hit.start() + operator.end()
                    add(stop, cursor, 'operator', _OP[operator[0]])

    cursor = 0
    for hit in (_COMPARISON_FEATURE if durations else _FEATURE).finditer(text):
        words(cursor, hit.start())
        if durations and hit['duration_number']:
            if duration := _duration_feature(text, hit):
                result.append(duration)
            else:
                words(*hit.span())
            cursor = hit.end()
            continue
        if hit['standalone']:
            add(*hit.span(), 'currency', canonical_currency(hit[0]))
            cursor = hit.end()
            continue
        number, unit, currency = hit.group('number', 'unit', 'currency')
        start = hit.start('currency') if currency else hit.start('number')
        end = hit.end('unit') if unit else hit.end('number')
        unit_text = (currency + ' ' + (unit or '')).strip() if currency else unit
        operand = normalize_quantity({'value': number, 'unit': unit_text, 'currency': currency})
        if (unit or currency) and operand['matched']:
            dimension = operand['unit']
            value = operand['value']
            key = str((value['numerator'], value['denominator'], dimension['dimension'], dimension['family'],
                       dimension['quantity_role'], dimension['currency']))
        else:
            key = (canonical_currency(currency) or '') + number + (unit or '')
        add(start, end, 'measurement' if (unit or currency) and operand['matched'] else 'number', key)
        if result[-1]['role'] == 'measurement':
            result[-1]['bound_dimension'] = dimension['dimension'] != 'money' or bool(dimension['currency'])
        cursor = end
    words(cursor, len(text))
    declarations = {}
    for match in _DECLARATION.finditer(text):
        for spelling in (match['name'], match['alias']):
            declarations.setdefault(spelling, []).append({'name': match['name'], 'span': list(match.span())})
    # An explicit declaration has only local scope. Two competing names cannot
    # license substitution, and unrelated containing words retain their POS.
    for spelling, proofs in sorted(declarations.items(), key=lambda pair: -len(pair[0])):
        if len({p['name'] for p in proofs}) != 1:
            continue
        for match in re.finditer(re.escape(spelling), text):
            start, stop = match.span()
            contained = [w for w in result if w['span'][0] < stop and start < w['span'][1]]
            if (any(term['span'][0] < start or term['span'][1] > stop for term in contained)
                    or spelling.isascii() and (re.search(r'[A-Za-z]$', text[:start]) or re.match(r'[A-Za-z]', text[stop:]))):
                continue
            result = [w for w in result if w not in contained]
            add(start, stop, 'entity', proofs[0]['name'].casefold())
            result[-1]['declaration_span'] = proofs[0]['span']
            result.sort(key=lambda term: term['span'])
    return result


def describes_action(text):
    """A printed predicate in running prose; numerals alone cannot establish one."""
    return any(term['role'] == 'verb' for term in _keywords(text))


def self_qualified_prose_numbers(text):
    """Return literal evidence if every numeral in running prose has a printed unit or date."""
    if not re.search(r'\d', text):
        return []
    terms = _keywords(text)
    measures = [term for term in terms if term['role'] == 'measurement']
    if not measures or not any(term['role'] == 'verb' for term in terms):
        return []
    from .period_evidence import DATE_PATTERN

    dates = [{'role': 'period', 'span': list(hit.span()), 'text': hit[0]}
             for hit in re.finditer(rf'{DATE_PATTERN}|(?:19|20)\d{{2}}年(?:度|末)?', text, re.I)]
    proofs = [*measures, *dates]
    if all(any(a <= number.start() < number.end() <= b for a, b in (proof['span'] for proof in proofs))
           for number in re.finditer(r'\d+', text)):
        return proofs
    return []


def _bound_keywords(text):
    terms = _keywords(text, durations=True)
    guard = guard_parts(text)
    for clause in re.finditer(r'[^,，;；。!?！？\n]+', text):
        words = [term for term in terms if clause.start() <= term['span'][0] < clause.end()]
        scope = next((role for role, (part, pos) in (guard or {}).items()
                      if clause.start() <= pos < pos + len(part) <= clause.end()), '')
        verbs = [t for t in words if t['role'] == 'verb']
        verb = verbs[0] if len(verbs) == 1 else None
        actors = [w for w in words if verb and w['role'] in {'name', 'entity'}
                  and w['span'][1] <= verb['span'][0]]
        for term in words:
            relation = (scope,) if scope and term['key'] != 'if' else ()
            if verb and len(actors) == 1:
                if term == verb:
                    relation += ('predicate', actors[0]['key'])
                elif term in actors:
                    relation += ('subject', verb['key'])
                elif term['role'] in {'name', 'entity', 'metric', 'measurement', 'number'} and term['span'][0] >= verb['span'][1]:
                    relation += ('object', verb['key'], actors[0]['key'])
                if len(relation) > int(bool(scope)):
                    term['predicate_span'] = verb['span']
                    term['actor_span'] = actors[0]['span']
            term['binding'] = list(relation)
    return terms


def lexical_overlap(required, actual):
    left, right = _bound_keywords(required), _bound_keywords(actual)
    def identity(term):
        return term['role'], term['key'], tuple(term.get('binding', ()))

    available = defaultdict(deque)
    for i, term in enumerate(right):
        available[identity(term)].append(i)
    pairs = []
    for i, term in enumerate(left):
        matches = available[identity(term)]
        if matches:
            pairs.append([i, matches.popleft()])
    size = len(left) + len(right)
    return {'required': left, 'actual': right, 'matches': pairs,
            'f1': 2 * len(pairs) / size if size else None}


def measurement_shape(text):
    return _MEASURE.sub(lambda m: '#Q' if m['currency'] or m['unit'] else '#', text)


def _clauses(text):
    """Admit only two complete declarative clauses with one printed comma."""
    if _QUOTED.search(text) or not re.fullmatch(r'\s*[^,，。.!?！？;；\n]+[,，][^,，。.!?！？;；\n]+[。.]?\s*', text):
        return []
    return [(m[0].strip(), m.start() + len(m[0]) - len(m[0].lstrip())) for m in _CLAUSE.finditer(text)]


def guard_parts(text):
    parts = _clauses(text)
    guards = [(i, _GUARD.match(s)) for i, (s, _) in enumerate(parts) if _GUARD.match(s)]
    if len(guards) != 1:
        return None
    i, marker = guards[0]
    guard, start = parts[i]
    action, at = parts[1 - i]
    body = guard[marker.end():]
    if (not body or _GUARD.search(action) or re.search(r'如果|除非|\b(?:if|unless|then)\b', body + ' ' + action, re.I)
            or not action):
        return None
    return {'condition': [body, start + marker.end()], 'consequence': [action, at]}


def _direct_action(text):
    body = text.strip().rstrip('.。')
    if re.search(r'[,，;；:：!?？！“”"。]|\b(?:by|from|to|if|not)\b|[被由向对對]|不得|如果', body, re.I):
        return None
    verbs = [t for t in _keywords(body) if t['role'] == 'verb']
    if len(verbs) != 1:
        return None
    v = verbs[0]
    a, b = v['span']
    left, right = body[:a].strip(), body[b:].strip()
    if not left or not right:
        return None
    return left.casefold(), v['key'], right.casefold()


_EXCEPTION = re.compile(r'\bunless\b|除非', re.I)
_ALTERNATIVE = re.compile(r'\s+or\s+(?:\([ivx\d]+\)\s*)?|或者|或是', re.I)
_ENUMERATED_OR = re.compile(r'\s+or\s+\(([ivx]+|\d+)\)\s*', re.I)


def exception_parts(text):
    """Locate an outer conjunction without splitting references quoted inside either arm."""
    from .prose_requirements import _enclosed, _sentence_spans

    if len(_sentence_spans(text)) != 1 or re.search(r'[;；!?！？\n]', text):
        return None
    markers = [m for m in _EXCEPTION.finditer(text) if printed_operator(text, m) and not _enclosed(text, m.start())]
    if len(markers) != 1:
        return None
    marker = markers[0]
    def part(start, end):
        while start < end and text[start] in ' \t，,':
            start += 1
        while start < end and text[end - 1] in ' \t，,.。':
            end -= 1
        return {'text': text[start:end], 'span': [start, end]}

    if text[:marker.start()].strip():
        default = part(0, marker.start())
        start, end = marker.end(), len(text)
    else:
        split = re.match(r'[^，,]+[，,]\s*(?:否则|否則|otherwise\b)?\s*', text[marker.end():], re.I)
        if not split:
            return None
        comma = re.search(r'[，,]', split[0])
        start, end = marker.end(), marker.end() + comma.start()
        default = part(marker.end() + split.end(), len(text))
    prefix = re.match(r'\s*\((i|1)\)\s*', text[start:end], re.I)
    if prefix:
        start += prefix.end()
    exceptions = []
    separators = [m for m in (_ENUMERATED_OR if prefix else _ALTERNATIVE).finditer(text, start, end)
                  if not _enclosed(text, m.start())]
    if prefix:
        sequence = ('i', 'ii', 'iii', 'iv', 'v') if prefix[1].lower() == 'i' else ('1', '2', '3', '4', '5')
        if not separators or [m[1].lower() for m in separators] != list(sequence[1:1 + len(separators)]):
            return None
    for sep in separators:
        exceptions.append(part(start, sep.start()))
        start = sep.end()
    exceptions.append(part(start, end))
    if not all(p['text'] for p in [default, *exceptions]):
        return None
    return {'marker': {'text': marker[0], 'span': list(marker.span())}, 'default': default, 'exceptions': exceptions}


def _exception_decision(left, right):
    """A substitution across two bound slots, or an expressly missing alternative."""
    if not left or not right:
        return None
    def tokens(slot):
        return re.findall(r'[a-z\d]+|[\u3400-\u9fff]|[^\s]', slot['text'].casefold())
    lhs, rhs = ([tokens(p) for p in [item['default'], *item['exceptions']]] for item in (left, right))
    if lhs == rhs:
        status, rule = 'equivalent', 'same_printed_default_and_exceptions'
    elif lhs[0] == rhs[0] and (set(map(tuple, lhs[1:])) < set(map(tuple, rhs[1:]))
                              or set(map(tuple, rhs[1:])) < set(map(tuple, lhs[1:]))):
        status, rule = 'conflict', 'different_printed_exception_alternatives'
    elif len(lhs) == len(rhs):
        differences = []
        for a, b in zip(lhs, rhs):
            if a == b:
                continue
            while a and b and a[0] == b[0]:
                a, b = a[1:], b[1:]
            while a and b and a[-1] == b[-1]:
                a, b = a[:-1], b[:-1]
            differences.append((a, b))
        if len(differences) != 2 or not all(differences[0]) or differences[0] != differences[1][::-1]:
            return None
        status, rule = 'conflict', 'exchanged_operands_between_default_or_exception_slots'
    else:
        return None
    return {'status': status, 'rule': rule, 'required': left, 'actual': right}


def _declared_unit_slots(text):
    from .quantity import normalize_unit
    from .series_requirements import measure_cutoff_context, read_series_context

    if not re.search(r'(?:[单單]位|Units?)\s*[:：]', text, re.I):
        declaration = measure_cutoff_context(text, {'path': 'local-clause'})
    else:
        declaration = read_series_context(text, {'path': 'local-clause'})
    if not declaration or not declaration['matched'] or declaration['blockers']:
        return None
    slots = list(declaration.get('attribute_units', {}).values())
    slots.extend(rule for rules in declaration.get('row_unit_overrides', {}).values() for rule in rules if rule.get('unit'))
    if 'unit' in declaration['qualifiers']:
        slots.append({'unit': declaration['qualifiers']['unit'], 'source': declaration['qualifier_sources']['unit']})
    currency = declaration['qualifier_sources'].get('currency')
    if currency:
        a, b = currency['text_span']
        if not any(s['source']['text_span'][0] <= a < b <= s['source']['text_span'][1] for s in slots):
            slots.append({'unit': declaration['qualifiers']['currency'], 'source': currency})
    parts, values, end = [], [], 0
    for slot in sorted(slots, key=lambda s: s['source']['text_span']):
        a, b = slot['source']['text_span']
        unit = normalize_unit(slot['unit'])
        if a < end or not unit['matched'] or text[a:b] != slot['unit']:
            return None
        parts.append(text[end:a])
        values.append({k: unit[k] for k in ('dimension', 'family', 'scale', 'currency', 'quantity_role')})
        end = b
    return (parts + [text[end:]], values) if values else None


_COMPOUND_MODIFIER = re.compile(r'\b(?:[a-z]{3,}-based|[a-z]{3,}-to-?[A-Z]{2,8})\b(?=\s+(?:\([A-Za-z -]+\)\s+)?[A-Za-z]+)')
_DEFINED_EXPRESSION = re.compile(r'\b(?:calculated|computed|defined)\s+as\s+(?P<expr>.+?)\s*[,，]\s*where\b', re.I | re.S)
_WRAPPED_EQUALITY = re.compile(r'(?<=[A-Za-z\u3400-\u9fff])\s*[（(]\s*[=＝]\s*[)）]\s*(?=[A-Za-z\u3400-\u9fff])')
_NUMBERED_TITLE = re.compile(r'《(?P<title>[^《》\n]{2,}第[0-9〇零一二三四五六七八九十百千]+[号號])(?P<sep>——|――|一一)(?P<subtitle>[^《》\n]+)》')


_SUBSCRIPT_CHARS = '₀₁₂₃₄₅₆₇₈₉₊₋ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ'
_SUBSCRIPT_ASCII = str.maketrans(_SUBSCRIPT_CHARS, '0123456789+-aehijklmnoprstuvx')
_MATH_MARKUP = re.compile(r'\\\((?P<inline>[^$]*?)\\\)|\$(?P<dollar>[^$]+)\$')
_MATH_IDENTIFIER = re.compile(r'[A-Za-z]+(?:[' + _SUBSCRIPT_CHARS + ']+)')
_MATH_TOKEN = re.compile(r'\\(?:mathrm|text)\s*\{\s*([A-Za-z]+)\s*\}|'
    r'_\s*\{\s*([A-Za-z0-9]+(?:\s*[+−-]\s*[A-Za-z0-9]+)*)\s*\}|'
    r'([' + _SUBSCRIPT_CHARS + r']+)|\\times\b|\\div\b|[A-Za-z]+|\d+(?:\.\d+)?|[()+=*/×÷−-]')


def _printed_math_tokens(raw):
    text = raw.strip()
    wrapper = _MATH_MARKUP.fullmatch(text)
    if wrapper:
        text = wrapper['inline'] if wrapper['inline'] is not None else wrapper['dollar']
    tokens, offset, depth = [], 0, 0
    for token in _MATH_TOKEN.finditer(text):
        if text[offset:token.start()].strip():
            return None
        kind = 'symbol'
        if token[2] or token[3]:
            if not tokens or tokens[-1][0] != 'name':
                return None
            kind = 'index'
            value = ''.join((token[2] or token[3].translate(_SUBSCRIPT_ASCII)).split()).replace('−', '-')
        else:
            value = token[1] or token[0]
            value = {r'\times': '×', r'\div': '÷', '−': '-'}.get(value, value)
            if value.isalpha():
                kind = 'name'
            elif value[0].isdigit():
                kind = 'number'
            depth += int(value == '(') - int(value == ')')
            if depth < 0:
                return None
        tokens.append((kind, value))
        offset = token.end()
    return tokens if tokens and not depth and not text[offset:].strip() else None


def _printed_math_definitions(text):
    """Retain all prose, replacing each printed subscripted variable with its own tokens."""
    segments, cursor = [], 0
    pattern = re.compile(_MATH_MARKUP.pattern + '|' + _MATH_IDENTIFIER.pattern)
    for match in pattern.finditer(text):
        variable = _printed_math_tokens(match[0])
        if not variable or [kind for kind, _ in variable] != ['name', 'index']:
            return None
        segments.extend((' '.join(text[cursor:match.start()].split()), variable))
        cursor = match.end()
    segments.append(' '.join(text[cursor:].split()))
    return segments


def _printed_technical_clause(required, actual):
    if (any(_WRAPPED_EQUALITY.search(text) for text in (required, actual))
            and all(re.search(r'[/÷×+−-]', text) for text in (required, actual))):
        if _WRAPPED_EQUALITY.sub('=', required).replace('＝', '=') == _WRAPPED_EQUALITY.sub('=', actual).replace('＝', '='):
            return {'status': 'equivalent', 'rule': 'same_printed_equations_with_wrapped_equal_sign',
                    'required': [list(m.span()) for m in _WRAPPED_EQUALITY.finditer(required)],
                    'actual': [list(m.span()) for m in _WRAPPED_EQUALITY.finditer(actual)]}
    if '《' in required and '《' in actual:
        left, right = _NUMBERED_TITLE.search(required), _NUMBERED_TITLE.search(actual)
        if (left and right and left['sep'] != right['sep']
                and required[:left.start('sep')] == actual[:right.start('sep')]
                and required[left.end('sep'):] == actual[right.end('sep'):]):
            return {'status': 'equivalent', 'rule': 'same_quoted_document_title_number_and_subtitle',
                    'required': list(left.span()), 'actual': list(right.span()),
                    'title_and_number': left['title'], 'subtitle': left['subtitle']}
    if ('-based' in required or '-based' in actual or '-to-' in required or '-to-' in actual):
        # Only prose modifiers with a productive suffix or an acronym ratio.
        # Identifiers, quoted labels, numeric signs and arbitrary compounds keep their spelling.
        protected = r'["“”`]|\b(?:identifier|code|ticker|filename|URL)\b'
        if not any(re.search(protected, text, re.I) for text in (required, actual)):
            compact = lambda text: _COMPOUND_MODIFIER.sub(lambda match: match[0].replace('-', ''), text)
            if required != actual and compact(required) == compact(actual):
                return {'status': 'equivalent', 'rule': 'same_printed_compound_modifier',
                        'required': [list(m.span()) for m in _COMPOUND_MODIFIER.finditer(required)],
                        'actual': [list(m.span()) for m in _COMPOUND_MODIFIER.finditer(actual)]}
    if 'where' not in required.lower() or 'where' not in actual.lower():
        return None
    left, right = _DEFINED_EXPRESSION.search(required), _DEFINED_EXPRESSION.search(actual)
    if (left and right and required[:left.start()].strip() == actual[:right.start()].strip()
            and (_MATH_MARKUP.search(left['expr']) or _MATH_MARKUP.search(right['expr']))):
        tokens = [_printed_math_tokens(match['expr']) for match in (left, right)]
        definitions = [_printed_math_definitions(text[match.end():]) for text, match in ((required, left), (actual, right))]
        if (all(tokens) and all(definitions) and definitions[0] == definitions[1]
                and [kind for kind, _ in tokens[0]] == [kind for kind, _ in tokens[1]]):
            return {'status': 'equivalent' if tokens[0] == tokens[1] else 'conflict',
                    'rule': 'printed_formula_operators_indices_and_source_definitions',
                    'required': {'span': list(left.span('expr')), 'tokens': tokens[0]},
                    'actual': {'span': list(right.span('expr')), 'tokens': tokens[1]}}
    if (left and right and required[:left.start('expr')] == actual[:right.start('expr')]
            and '(' in left['expr'] and left['expr'].count('(') == left['expr'].count(')')
            and right['expr'].count('(') != right['expr'].count(')')
            and all(re.search(r'[×÷*/=−]', m['expr']) for m in (left, right))):
        return {'status': 'conflict', 'rule': 'unbalanced_delimiters_in_the_locally_defined_formula',
                'required': {'text': left['expr'], 'span': list(left.span('expr'))},
                'actual': {'text': right['expr'], 'span': list(right.span('expr'))}}
    return None


# Each contracted spelling has exactly one expanded negative auxiliary.
_NEGATIVE_BASE = {key: key for key in ('are', 'is', 'was', 'were', 'do', 'does', 'did', 'have', 'has',
                                      'had', 'would', 'should', 'could', 'must', 'might', 'need', 'ought')}
_NEGATIVE_BASE.update(ca='can', wo='will', sha='shall')
_NEGATIVE_SHORT = '|'.join(_NEGATIVE_BASE)
_AUXILIARIES = '|'.join(sorted(set(_NEGATIVE_BASE.values()) | {'may'}, key=len, reverse=True))
_NEGATIVE = re.compile(rf"\b(?:(?P<stem>{_NEGATIVE_SHORT})n['’]t|(?P<joined>cannot)|"
                       rf"(?P<long>{_AUXILIARIES})\s+not)\b", re.I)
_AUX_SLOT = re.compile(rf"{_NEGATIVE.pattern}|\b(?P<plain>{_AUXILIARIES})\b", re.I)
_QUOTE_PAIR = {'“': '”', '"': '"'}
_EXPLANATORY_DASH = re.compile(r'(?<=[A-Za-z])[—–-](?=(?:across|including|namely|especially|specifically)\b[^.;!?]{1,160}\b(?:and|or)\b)', re.I)


def _auxiliary(match):
    if match['stem']:
        return _NEGATIVE_BASE[match['stem'].casefold()]
    return 'can' if match['joined'] else match['long'].casefold()


def quoted_statement(text):
    """A whole quoted utterance with a printed sentence ending and a personal subject plus predicate."""
    left = len(text) - len(text.lstrip())
    right = len(text.rstrip())
    literal = text[left:right]
    if len(literal) < 4 or _QUOTE_PAIR.get(literal[0]) != literal[-1] or literal[-2] not in '.!?。！？':
        return None
    body = literal[1:-1]
    if any(ch in body for ch in ('"', '“', '”')) or not re.search(
        r"\b(?:I|you|we|they|he|she|it)(?:['’](?:re|m|s|ll|ve|d)|\s+[a-z]+(?:['’][a-z]+)?)\b\s+\w|"
        r"(?:我们|我們|他们|他們|我方|本公司)[\u3400-\u9fff]{3,}", body, re.I):
        return None
    return {'span': [left+1,right-1], 'text': body}


def _statement_shape(speech):
    text = _EXPLANATORY_DASH.sub('—', speech['text']) if not re.search(
        r'\b(?:code|symbol|identifier|filename|URL|ticker)\b|[\\<>=]', speech['text'], re.I) else speech['text']
    text = re.sub(r"(?<=[A-Za-z])’(?=[A-Za-z])", "'", text)
    return re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)*|[+−-]?\d+(?:,\d{3})*(?:\.\d+)?|[^\w\s]|\w", text)


def _english_polarity(required, actual):
    if not (_NEGATIVE.search(required) or _NEGATIVE.search(actual)):
        return None

    def positions(text):
        parts, slots = [], []
        previous = 0
        for hit in _AUX_SLOT.finditer(text):
            negated = not hit['plain']
            auxiliary = _auxiliary(hit) if negated else hit['plain'].casefold()
            parts.extend((text[previous:hit.start()], auxiliary))
            slots.append({'span':list(hit.span()), 'text':hit[0], 'auxiliary':auxiliary, 'negative':negated})
            previous = hit.end()
        parts.append(text[previous:])
        return parts, slots

    left, a = positions(required)
    right, b = positions(actual)
    if (left != right or not a or len(a) != len(b)
            or any(re.match(r'\s+(?:only|just|necessarily|always|until|even|merely)\b', part, re.I)
                   for part in left[2::2])):
        return None
    changed = [i for i,(x,y) in enumerate(zip(a,b,strict=True)) if x['negative'] != y['negative']]
    # A named literal or identifier is not an independently asserted affirmative/negative proposition.
    if any(ch in required+actual for ch in '`"“”《》') or not all(
        re.search(r'(?:^|\W)[A-Za-z][A-Za-z\'’.-]*\s*$', left[2*i])
        and re.match(r'\s+[A-Za-z]+\b', left[2*i+2]) for i in (changed or range(len(a)))):
        return None
    result = {'status': 'conflict' if changed else 'equivalent',
              'rule': 'opposite_polarity_in_same_auxiliary_slot' if changed else 'same_printed_negative_auxiliary',
              'required': a, 'actual': b, 'changed_slots': changed}
    if changed and len(a) > 1:
        clauses = [list(re.finditer(r'[^;；。.!?\n]+[;；。.!?]*', t)) for t in (required, actual)]
        if len(clauses[0]) == len(clauses[1]) == len(a) and all(
                c.start() <= x['span'][0] < x['span'][1] <= c.end()
                for side, slots in zip(clauses, (a, b), strict=True)
                for c, x in zip(side, slots, strict=True)):
            result['facts'] = [{'expected_span': list(x.span()), 'actual_span': list(y.span()),
                                'weight': len(x[0]), 'correct': i not in changed}
                               for i, (x, y) in enumerate(zip(*clauses, strict=True))]
    return result


def clause_decision(required, actual):
    """Sufficient local proofs; a different wording alone is inconclusive."""
    if required != actual and _DURATION.search(required) and _DURATION.search(actual):
        if duration := _duration_decision(required, actual):
            return duration
    if required != actual and (polarity := _cjk_existential_polarity(required, actual)):
        return polarity
    if required != actual:
        reported = [quoted_statement(t) for t in (required, actual)]
        if all(reported):
            left, right = reported
            if _statement_shape(left) == _statement_shape(right):
                return {'status': 'equivalent', 'rule':'same_words_in_reported_sentence',
                        'required':left,'actual':right}
            polarity = _english_polarity(left['text'], right['text'])
            if polarity:
                return {**polarity, 'quoted_clause_sources':reported}
        elif (polarity := _english_polarity(required, actual)):
            return polarity
    if required != actual and (paper := _printed_technical_clause(required, actual)):
        return paper
    if required != actual and re.search(r'(?:[单單]位|Units?)\s*[:：]|[)）]\s*[,，]\s*(?:[於于]|截至|截止)', required, re.I):
        left, right = _declared_unit_slots(required), _declared_unit_slots(actual)
        if left and right and left[0] == right[0]:
            return {'status': 'equivalent' if left[1] == right[1] else 'conflict', 'rule': 'units_in_same_printed_columns',
                    'required': left[1], 'actual': right[1]}
    if _EXCEPTION.search(required) or _EXCEPTION.search(actual):
        left_exception, right_exception = exception_parts(required), exception_parts(actual)
        local = _exception_decision(left_exception, right_exception)
        if local:
            return local
        if bool(left_exception) != bool(right_exception):
            exception, original, other = ((left_exception, required, actual) if left_exception else
                                          (right_exception, actual, required))
            marker = exception['marker']
            a, b = marker['span']
            replacement = 'if' if marker['text'].isascii() else '如果'
            if (original[:a] + replacement + original[b:]).casefold() == other.casefold():
                return {'status': 'conflict', 'rule': 'opposite_condition_in_same_printed_slot',
                        'exception': exception, 'other_marker_span': [a, a + len(replacement)]}
    if _QUOTED.search(required) or _QUOTED.search(actual):
        return None
    directions = _direction_conflict(required, actual)
    if directions:
        return directions
    from .action_forms import AUDITED_ACTION_FORMS

    def modal_pairs(text):
        return [m for m in _MODAL_PAIR.finditer(text) if m[1].lower() != m[3].lower()
                and all(w.lower() in AUDITED_ACTION_FORMS or w.lower() == 'transfer' for w in (m[1], m[3]))]

    if _MODAL_PAIR.search(required) and _MODAL_PAIR.search(actual):
        left, right = modal_pairs(required), modal_pairs(actual)
        if len(left) == len(right):
            for a, b in zip(left, right):
                if (a[2].lower() != b[2].lower() and required[:a.start(2)].casefold() == actual[:b.start(2)].casefold()
                        and required[a.end(2):].casefold() == actual[b.end(2):].casefold()):
                    return {'status': 'conflict', 'rule': 'different_connective_between_same_modal_actions',
                            'actions': [a[1], a[3]], 'required_span': list(a.span(2)), 'actual_span': list(b.span(2))}
    currencies = re.compile(_CURRENCY, re.I)
    if currencies.search(required) and currencies.sub('#', required) == currencies.sub('#', actual):
        lhs, rhs = ([canonical_currency(hit[0]) for hit in currencies.finditer(text)] for text in (required, actual))
        if lhs != rhs:
            return {'status': 'conflict', 'rule': 'different_currency_in_same_slot', 'required': lhs, 'actual': rhs}
    if re.search(r'\d', required) and re.search(r'\d', actual):
        def measured_slots(text):
            measures = [term for term in _keywords(text) if term['role'] == 'measurement']
            segments, cursor = [], 0
            for term in measures:
                start, end = term['span']
                segments.append(text[cursor:start])
                cursor = end
            return segments + [text[cursor:]], measures
        shape, lhs = measured_slots(required)
        other_shape, rhs = measured_slots(actual)
        if lhs and shape == other_shape and all(t['bound_dimension'] for t in lhs + rhs):
            same = [t['key'] for t in lhs] == [t['key'] for t in rhs]
            return {'status': 'equivalent' if same else 'conflict', 'rule': 'quantities_in_same_printed_slots',
                    'required': lhs, 'actual': rhs}
    left, right = guard_parts(required), guard_parts(actual)
    if left and right:
        def actor_action(clause):
            terms = _keywords(clause)
            action = next((w for w in terms if w['role'] in {'verb', 'operator'}), None)
            if action:
                start = action['span'][0]
                actor = clause[:start].strip()
                if actor and actor.casefold() not in {'it', 'they', 'he', 'she', '其', '它', '他们', '他們'}:
                    return actor, clause[start:].strip()
            return '', ''
        if (all(left[k][0].casefold() == right[k][0].casefold() for k in left)
                and all(all(actor_action(left[k][0])) for k in left)):
            return {'status': 'equivalent', 'rule': 'same_condition_and_consequence', 'required': left, 'actual': right}
        # A pure exchange of printed participants leaves the rest of each
        # clause intact. Do not generalize a spelling change into a conflict.
        def participants(k):
            a, b = left[k][0], right[k][0]
            actor, action = actor_action(a)
            other_actor, other_action = actor_action(b)
            return (actor, other_actor) if action and action == other_action else ('', '')
        g, e = participants('condition'), participants('consequence')
        if all(g) and e == g[::-1] and g[0] != g[1]:
            return {'status': 'conflict', 'rule': 'exchanged_condition_participants', 'required': left, 'actual': right}
    a, b = _direct_action(required), _direct_action(actual)
    if a and b and a[0] != a[2] and a == (b[2], b[1], b[0]):
        return {'status': 'conflict', 'rule': 'reversed_actor_and_object', 'required': list(a), 'actual': list(b)}
    left, right = _clauses(required), _clauses(actual)
    if len(left) == len(right) == 2:
        neg = re.compile(r'不|未|沒有|没有|\bnot\b', re.I)
        plain = lambda s: ' '.join(neg.sub('', s).casefold().split())
        if (all(plain(l[0]) == plain(r[0]) for l, r in zip(left, right))
                and any(bool(neg.search(l[0])) != bool(neg.search(r[0])) for l, r in zip(left, right))):
            return {'status': 'conflict', 'rule': 'changed_negation_attachment',
                    'required': [list(part) for part in left], 'actual': [list(part) for part in right]}
    return None


_CJK_EXISTENTIAL = re.compile(r"(?:没有|沒有|并无|並無|无|無|具有|存在|有)(?=(?:重大|实质|實質|明显|明顯)?(?:"
                              r"影响|影響|变化|變化|差异|差異|风险|風險|损失|損失|义务|義務|关联|關聯))")


def _cjk_existential_polarity(required, actual):
    from .source_spans import identity_text

    def slots(text):
        matches = list(_CJK_EXISTENTIAL.finditer(text))
        shape = _CJK_EXISTENTIAL.sub("\0", identity_text(text))
        return matches, shape

    left, left_shape = slots(required)
    right, right_shape = slots(actual)
    if len(left) != 1 or len(right) != 1 or left_shape != right_shape:
        return None
    negative = {"没有", "沒有", "并无", "並無", "无", "無"}
    same = (left[0][0] in negative) == (right[0][0] in negative)
    return {"status": "equivalent" if same else "conflict",
            "rule": "same_existential_polarity" if same else "opposite_existential_polarity",
            "required": {"text": left[0][0], "span": list(left[0].span())},
            "actual": {"text": right[0][0], "span": list(right[0].span())}}


def _direction_conflict(required, actual):
    """Compare directions only in otherwise identical, independently located operands."""
    sides = [list(_DIRECTION.finditer(text)) for text in (required, actual)]
    if not sides[0] or len(sides[0]) != len(sides[1]):
        return None
    if _DIRECTION.sub('<direction>', required).casefold() != _DIRECTION.sub('<direction>', actual).casefold():
        return None
    if re.search(r'《|》|[未不非無无]|\b(?:not|never|neither|no)\b', required, re.I):
        return None
    results = []
    for index, (lhs, rhs) in enumerate(zip(*sides)):
        end = sides[0][index + 1].start() if index + 1 < len(sides[0]) else len(required)
        operand = required[lhs.end():end]
        remainder = re.split(r'[，,、。；;.!?！？]|\s+and\s+|以及|并且|並且', operand, maxsplit=1, flags=re.I)[0].strip()
        # Intransitive forms can take their subject on the left. A bare
        # title, unsupported compound or adjacent directional words give no operand.
        if not remainder and not required[:lhs.start()].strip():
            return None
        if not remainder and index + 1 < len(sides[0]):
            return None
        results.append({'expected_span': list(lhs.span()), 'actual_span': list(rhs.span()),
                        'operand': remainder or required[:lhs.start()].strip(),
                        'weight': end - (lhs.start() if index else 0),
                        'correct': lhs.lastgroup == rhs.lastgroup})
    if not all(item['correct'] for item in results):
        return {'status': 'conflict', 'rule': 'opposite_direction_in_same_printed_fact', 'facts': results}
    return None
