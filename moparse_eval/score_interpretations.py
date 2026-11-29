"""Source-bound alternative readings of a coordinated noun or an explicitly movable note."""

import re
from difflib import SequenceMatcher
from itertools import product

from rapidfuzz.distance import Levenshtein

from .prose_requirements import _sentence_spans
from .score_evidence import calculate, calculation, component

# Both modifiers must be independent nominal expressions. A determiner, an
# additional predicate or a second coordination puts the phrase outside this grammar.
_WORD = r"[A-Za-z][A-Za-z-]*"
_NOUN = rf"{_WORD}(?:\s+{_WORD}){{0,2}}(?:\s+\([A-Z][A-Z0-9-]+\))?"
_COORD = re.compile(
    rf"\b(?P<frame>investments? in|invest(?:s|ed|ing)? in|funding for|expenditures? on|spending on|"
    rf"capacity for|access to)\s+(?P<phrase>(?P<left>{_NOUN})\s+and\s+(?P<right>{_NOUN})\s+"
    r"(?P<head>infrastructure|facilities|equipment|services|systems|platforms|networks))\b", re.I)
_STOP = set("a an the its their our his her this these those and or to of in for on by with from other not".split())
_NOTE = re.compile(
    r"^(?P<label>Note(?:\s+\d+)?|附[注註](?:\s*\d+)?)\s*[（(]\s*"
    r"(?:may (?:appear|be placed) under\s+|可列[于於在]|可放[在於])"
    r"(?P<left>[^():：（）;；]{1,70}?)\s*(?:\bor\b|或)\s*(?P<right>[^():：（）;；]{1,70}?)"
    r"\s*[）)]\s*[:：]\s*(?P<body>.+)$", re.I | re.S)


def _spellings(term):
    alias = re.fullmatch(r"(.+?)\s*\(([A-Z][A-Z0-9-]+)\)", term)
    return (term, alias[1], alias[2]) if alias else (term,)


def source_readings(block):
    text = block["text"]
    note = _NOTE.fullmatch(text)
    if note and note["left"].casefold() != note["right"].casefold():
        return {"kind": "note_owner", "owners": [note["left"].strip(), note["right"].strip()],
                "span": list(note.span()), "label": note["label"], "body": note["body"]}
    phrases = {}
    for match in _COORD.finditer(text):
        left, right, head = (match[name] for name in ("left", "right", "head"))
        words = (left + " " + right).casefold().split()
        if _STOP.intersection(words) or head.casefold() in words or left.casefold() == right.casefold():
            continue
        phrase = match["phrase"]
        node = phrases.setdefault(phrase.casefold(), {"text": phrase, "spans": [], "forms": {}})
        node["spans"].append(list(match.span("phrase")))
        for a, b in product(_spellings(left), _spellings(right)):
            node["forms"][f"{a} and {b} {head}".casefold()] = ["shared_head", "right_head"]
            for form in (f"{a} {head} and {b} {head}", f"{head} for {a} and {b}",
                         f"{head} for both {a} and {b}"):
                node["forms"][form.casefold()] = ["shared_head"]
            for form in (f"{a} and {head} for {b}", f"{a} and in {b} {head}"):
                node["forms"][form.casefold()] = ["right_head"]
    if phrases:
        return {"kind": "coordinated_head", "phrases": list(phrases.values())}
    return None


def _sentences(text):
    return [text[lo:hi].strip() for lo, hi in _sentence_spans(text) if text[lo:hi].strip()]


def _surface(text, phrase):
    """Substitute only printed, bounded forms. The longest expression owns its span."""
    forms = phrase["forms"]
    rules = sorted(forms, key=len, reverse=True)
    expression = r"(?<![\w-])(?:" + "|".join(re.escape(form).replace(r"\ ", r"\s+") for form in rules) + r")(?![\w-])"
    allowed = []
    def replace(match):
        allowed.append(forms[" ".join(match[0].casefold().split())])
        return phrase["text"]
    return re.sub(expression, replace, text, flags=re.I), allowed


def compare_paragraph(required, actual, spec, compare, parameters):
    """Choose one coherent reading for every occurrence governed by that choice."""
    phrases = spec["phrases"]
    reference = _sentences(required)
    candidate = _sentences(actual)
    normalized, evidence = [], []
    for sentence in candidate:
        present = []
        for phrase in phrases:
            sentence, matches = _surface(sentence, phrase)
            present.append(matches)
        normalized.append(sentence)
        evidence.append(present)
    # Ordered sentence correspondence keeps an omitted or duplicated sentence
    # from consuming the evidence for a different fact.
    def keys(sequence):
        return [" ".join(s.casefold().split()) for s in sequence]
    left, right = keys(reference), keys(normalized)
    pairs = {}
    for op, a, b, c, d in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if op == "equal":
            pairs.update(zip(range(a, b), range(c, d), strict=True))
        elif op == "replace":
            cursor = c
            for i in range(a, b):
                if cursor >= d:
                    break
                j = max(range(cursor, d), key=lambda k: Levenshtein.normalized_similarity(left[i], right[k]))
                if Levenshtein.normalized_similarity(left[i], right[j]) >= parameters.interpretation_sentence_similarity:
                    pairs[i] = j
                    cursor = j + 1
    branches = []
    for choices in product(("shared_head", "right_head"), repeat=len(phrases)):
        checks = []
        for index, sentence in enumerate(reference):
            j = pairs.get(index)
            credit = compare(sentence, normalized[j], parameters)[0] if j is not None else 0.0
            for pos, phrase in enumerate(phrases):
                if phrase["text"].casefold() not in sentence.casefold():
                    continue
                # Repetitions of the same claim in this passage must agree.
                linked = [k for k in range(len(candidate)) if j is not None and
                          (k == j or normalized[k].casefold() == normalized[j].casefold())]
                supported = [m for k in linked for m in evidence[k][pos]]
                if not supported or not all(choices[pos] in m for m in supported):
                    credit = 0.0
            checks.append({"expected_sentence": index, "candidate_sentence": j, "credit": credit})
        calculation_trace = calculation(parameters, "compound_fact", [
            component("fact", reference[i], candidate[j] if j is not None else None, check["credit"])
            for i, check in enumerate(checks) for j in [check["candidate_sentence"]]
        ])
        branches.append({"choices": list(choices), "credit": calculate(calculation_trace),
                         "facts": checks, "calculation": calculation_trace})
    best = max(branch["credit"] for branch in branches)
    return best, {"kind": spec["kind"], "source_phrases": phrases, "branches": branches,
                  "selected": [branch["choices"] for branch in branches if branch["credit"] == best]}


def compare_note(wanted, answers):
    """Evaluate the ownership and wording of the same note at the same saved positions."""
    from .score_business import _prose_credit
    from .score_document import View, label_match

    rule = wanted["readings"]
    label, body = rule["label"], rule["body"]
    prefix = re.compile(r"^" + re.escape(label) + r"\s*[:：]\s*", re.I)
    options = []
    for part in answers.document.parts:
        declaration = _NOTE.fullmatch(part.text)
        marker = prefix.match(part.text)
        if not declaration and not marker:
            continue
        if declaration and not label_match(label, declaration["label"]):
            continue
        printed = declaration["body"] if declaration else part.text[marker.end():]
        content = _prose_credit(body, printed, answers.parameters)[0]
        if not re.search(r"\d", label) and Levenshtein.normalized_similarity(
                body.casefold(), printed.casefold()) < 0.48:
            continue
        owners = set()
        if part.headings:
            parents = iter(part.headings[:-1])
            if all(any(label_match(label, parent) for parent in parents) for label in wanted["scope"]):
                owners = {i for i, owner in enumerate(rule["owners"]) if label_match(part.headings[-1], owner)}
        if (declaration and not owners and len(part.headings) == len(wanted["scope"]) and
                all(label_match(s, t) for s, t in zip(part.headings, wanted["scope"], strict=True))):
            owners = {i for i, expected in enumerate(rule["owners"]) if any(
                label_match(expected, declaration[key]) for key in ("left", "right"))}
        options.append((content, owners, View((part,)).sources, part))
    if not options:
        return None
    branches = []
    for k, owner in enumerate(rule["owners"]):
        placed = [opt for opt in options if k in opt[1]]
        entries = placed or options
        layout = float(bool(placed))
        business = min(opt[0] for opt in entries) if placed else 0.0
        sources = [source for opt in entries for source in opt[2]]
        for _, _, _, part in placed:
            scopes = answers.alignment.scope_sources({"scope": [owner]}, part, structural=True)
            if scopes:
                sources.extend(View(scopes).sources)
        branches.append({"owner": owner, "L": layout, "B": business, "actual": sources})
    def contribution(branch):
        return sum(branch[layer] / answers.reference["denominators"][layer] for layer in ("L", "B")
                   if answers.reference["denominators"][layer])
    best = max(map(contribution, branches))
    tied = [branch for branch in branches if contribution(branch) == best]
    return tied[0], {"kind": rule["kind"], "source_span": rule["span"], "branches": branches,
                     "selected": [branch["owner"] for branch in tied]}
