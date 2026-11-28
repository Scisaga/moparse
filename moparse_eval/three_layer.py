"""Source-only syntax and typed evidence shared by evaluation readers."""

from __future__ import annotations

import copy
import re
from collections import Counter
from typing import Any


from app.utils.measurement import measurement_kind, source_credit_label, unit_applicable, unit_kind

from .business_labels import DOCUMENT_NUMBER_LABEL, is_amount_role
from .cjk_narrative_requirements import read_cjk_narrative
from .compact_requirements import read_compact_requirements, read_compact_schema
from .context_evidence import printed_card_fields, read_contexts, refers_to_this_table
from .entity_requirements import read_entity_requirements
from .enumeration_binding import (
    bind_interpreted_members,
    inherit_omitted_subject,
    member_for_source,
    plan_from_syntax,
)
from .enumeration_context import category_record_labels, list_record_axes, printed_list_ancestors, read_enumeration_intro
from .expected_readback import _context_continues, elements, tight_markdown_lead
from .explicit_reference_requirements import read_explicit_references
from .field_sequence_requirements import definition_list_subject, read_field_sequence_requirements, read_labelled_record
from .financial_group_context import (
    bind_financial_group_facts,
    bind_financial_notes,
    bind_financial_summaries,
    financial_statement_kind,
    read_financial_attribution_context,
    read_financial_group_context,
    read_financial_summary_intro,
)
from .header_path_requirements import read_header_path_requirements
from .matrix_evidence import read_matrix
from .measurement_evidence import read_measurement_label, read_measurement_literal, read_scalar_field, read_unit_token
from .metrics import normalize_text
from .narrative_requirements import read_narrative
from .proposition_requirements import read_propositions
from .prose_requirements import _sentence_spans, read_prose_requirements, read_prose_sequence
from .representations import visible_text
from .series_requirements import (
    _CAPTION_WITH_UNIT,
    following_table_declaration,
    is_ordinary_scalar_field,
    measure_cutoff_context,
    read_series_context,
    read_series_requirements,
)
from .source_requirements import plan_field_body, plan_mixed_source
from .text_projection import (
    combine_text_projections,
    project_compact_text,
    project_header_path_text,
    project_metric_declaration,
    project_table_text,
)
from .toc_evidence import project_toc_text, read_toc

IDENTITY = re.compile(r"(?:Name|Entity|Company|Subject|Identifier|ID|Code|Ticker|Role|Type|Market|Region|名称|姓名|主体|公司名称|证券代码|证券简称|类型|职务|市场|地区)", re.I)
_IDENTIFIER_LABEL = re.compile(rf"(?:Identifier|ID|Code|Ticker|证券代码|{DOCUMENT_NUMBER_LABEL})", re.I)
_INLINE_IDENTIFIER_FIELD = re.compile(rf"(?<!\S)({IDENTITY.pattern}|{DOCUMENT_NUMBER_LABEL})[ \t]*[:：][ \t]*", re.I)
_IDENTIFIER_VALUE = re.compile(r"[A-Za-z0-9]+(?:[./‐‑－-][\w]+)*")
_PUBLICATION_NUMBER = re.compile(r"(?:[〈（(<][\u3400-\u9fff]{1,6}[〉）)>]\s*)?\d{4}(?:/第\s*\d+\s*号|[-‐－]\d+)")
_SECURITY_CODE_LIST = re.compile(r"[A-Za-z0-9]+(?:\s*[,、，]\s*[A-Za-z0-9]+)+")
_NAMED_VALUE = re.compile(r"[\w.（）()·&/‐‑-]+(?:[ \t]+[\w.（）()·&/‐‑-]+)*")
PRIMARY = re.compile(r"Name|Entity|Company|Subject|名称|姓名|主体|公司名称", re.I)
QUALIFIER = re.compile(r"(?:Units?|Currency|Period|Year|Scope|Note|Condition|Exception|单位|币种|期间|年度|口径|附注|条件|例外)", re.I)
LOGICAL = re.compile(r"\b(?:must|shall|unless|except|if|not|no|only|obligation)\b|不能|不可|不得|必须|应当|不应|只有|如果|除外|除非|仅限|条件|不适用|不包括|否认|禁止", re.I)
IMPORTANT_RELATION = re.compile(
    r"\b(?:owns?|owned|acquir(?:e[sd]?|ing)|sold|merg(?:e[sd]?|ing)|issued?|issuance|"
    r"approv(?:e[sd]?|al)|declar(?:e[sd]?|ation)|dividends?|repay(?:s|ment|ments)?|guarantee[sd]?|"
    r"borrow(?:s|ed|ing)?|lend(?:s|ing)?|vot(?:e[sd]?|ing)|obligations?|entitl(?:ed|ement)|"
    r"invest(?:s|ed|ing)?|report(?:s|ed|ing)?)\b"
    r"|持有|持股|收[购購]|[发發]行|批准|[审審]批|派[发發]|[偿償][还還]|[担擔]保|表[决決]", re.I)
NUMERIC = re.compile(r"[+\-−]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)\s*(?:[%‰]|万元|亿元|元|万元人民币|人民币|美元|人|股|万股|吨|件)?$")
UNBOUND_NUMBERS = re.compile(r"\s*[+\-−]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)[%‰]?(?:\s+[+\-−]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)[%‰]?)*\s*")
_CITED_DEFINITION = re.compile(
    r'[^，,。；;《》\d]{1,65}(?:[根依]据|依據|依照|按照)《([^《》]+)》的(?:定[義义]|[規规]定)(?:[計计]算|[編编]制|[釐厘]定)[。.]?')
PAIR = re.compile(r"^([^:：=\n]{1,100}?)\s*[:：=]\s*(.*)$", re.S)
CLAUSAL_LABEL = re.compile(
    r"\b(?:am|is|are|was|were|have|has|had|will|shall|must|should|cannot|owns?|owned|acquired|approved)\b"
    r"|[。！？!?]|(?:我们|本公司|本集团|管理层|董事会)(?:正在|已经|将|拟|计划|决定|宣布)", re.I)


def canonical(text: str) -> str:
    """Preserve internal words, signs and digits, including numeric spaces."""
    text = re.sub(r"(?<=[\u3400-\u9fff])[^\S\n]*\n\s*(?=[\u3400-\u9fff])", "", text)
    text = normalize_text(text, collapse_whitespace=True).strip()
    # Only full Latin-containing terms at CJK boundaries have display spaces.
    text = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[A-Za-z]|\d+[A-Za-z])", "", text)
    text = re.sub(r"([A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*)\s+(?=[\u3400-\u9fff])", r"\1", text)
    return text


def _read_narrative(text, source, *, scope=()):
    from .cjk_narrative_requirements import join_following_explanations

    sentences = join_following_explanations(text, _sentence_spans(text), source=source)
    if len(sentences) > 1 and re.search(r"[\u3400-\u9fff]", text):
        # Language dispatch belongs to an independent statement. Selecting
        # the reader with the most leaves over a whole bilingual paragraph
        # silently discarded valid statements read by the other language.
        parts = []
        offset = source.get("text_span", [0])[0]
        for ordinal, (start, end) in enumerate(sentences):
            origin = {**copy.deepcopy(source), "text_span": [offset + start, offset + end]}
            part = _read_narrative(text[start:end], origin, scope=scope)
            identifiers = {fact["id"]: f"statement:{ordinal}:{fact['id']}"
                           for key in ("facts", "semantic_operands") for fact in part.get(key, []) if fact.get("id")}

            def rebind(value, local_ids=identifiers):
                if isinstance(value, dict):
                    for key, child in value.items():
                        if key in {"id", "fact_id"} and isinstance(child, str) and child in local_ids:
                            value[key] = local_ids[child]
                        else:
                            rebind(child)
                elif isinstance(value, list):
                    for child in value:
                        rebind(child)

            rebind(part)
            parts.append(part)
        result = copy.deepcopy(parts[0])
        for key in ("facts", "relations", "logic", "semantic_operands", "semantic_operand_relations",
                    "unresolved", "blockers", "pending_requirements", "issues", "controls"):
            result[key] = [copy.deepcopy(item) for part in parts for item in part.get(key, [])]
        result["required_matcher_features"] = sorted({feature for part in parts for feature in part.get("required_matcher_features", [])})
        origin = {**copy.deepcopy(source), "text_span": [offset, offset + len(text)]}
        result.update(source=copy.deepcopy(source), raw_text=text, syntax_language="mixed",
                      matched=any(part["matched"] for part in parts),
                      complete=all(part["complete"] for part in parts),
                      semantic_complete=all(part["complete"] for part in parts),
                      text_atoms=[{"text": text, "role": "literal", "source": origin}],
                      consumed_spans=[{"text": text, "role": "literal", "span": [0, len(text)], "source": origin}])
        return result
    english = read_narrative(text, source, scope=scope)
    english["syntax_language"] = "en"
    if english["complete"]:
        return english
    cjk = read_cjk_narrative(text, source, scope=scope)
    cjk["syntax_language"] = "zh"
    if cjk["matched"] and (cjk["complete"] or len(cjk["logic"]) > len(english["logic"])):
        return cjk
    return english


def _bind_field_body(result, label, label_source):
    """Retain a printed body owner without replacing the asserted actors."""
    if not label or not label_source:
        return result
    proof = {"text": label, "source": copy.deepcopy(label_source), "role": "printed_field_label"}

    def bind(value):
        if isinstance(value, dict):
            if isinstance(value.get("scope"), list) and (not value["scope"] or value["scope"][-1] != label):
                value["scope"].append(label)
            if value.get("kind") == "proposition":
                value["field_label_evidence"] = copy.deepcopy(proof)
            for child in value.values():
                bind(child)
        elif isinstance(value, list):
            for child in value:
                bind(child)

    # Sources contain no scope labels. Every semantic endpoint belongs to the
    # same explicitly printed field, including its conditional operands.
    bind(result)
    for fact in [*result.get("facts", []), *result.get("semantic_operands", [])]:
        fact.update(printed_label=label, label_source=copy.deepcopy(label_source),
                    field_label_evidence=copy.deepcopy(proof))
    for edge in [*result.get("relations", []), *result.get("semantic_operand_relations", [])]:
        edge["field_label_evidence"] = copy.deepcopy(proof)
    return result


def _adopt_comparison_tree(result, narrative):
    """Add a complete AST only when independently read role sources agree."""
    if not narrative["complete"] or result.get("blockers"):
        return result
    roles = ("attribute", "object", "subject_source", "predicate_source", "object_source")

    def signature(fact):
        return repr([str(fact.get("subject", "")).casefold(), *[fact.get(key) for key in roles]])

    facts = result.get("facts", [])
    if Counter(map(signature, facts)) != Counter(map(signature, narrative["facts"])):
        return result
    for key in ("logic", "semantic_operands", "semantic_operand_relations"):
        result[key] = copy.deepcopy(narrative.get(key, []))

    def bind(node):
        if isinstance(node, dict):
            if node.get("kind") == "proposition":
                matching = [fact for fact in facts if signature(fact) == signature(node)]
                if len(matching) == 1:
                    fact = matching[0]
                    node["identity_facets"] = copy.deepcopy(fact.get("identity_facets", {}))
                    if fact.get("record_evidence"):
                        node["record_evidence"] = copy.deepcopy(fact["record_evidence"])
            for value in node.values():
                bind(value)
        elif isinstance(node, list):
            for value in node:
                bind(value)

    bind(result["logic"])
    result["required_matcher_features"] = sorted(set(result.get("required_matcher_features", []))
        | set(narrative.get("required_matcher_features", [])))
    return result


def _discharge_superseded_clause_pending(data, text, source):
    """Close only the exact clause a later complete source reading explained."""
    def superseded(issue):
        if issue.get("reason") != "prose_clause_semantics_unsupported":
            return False
        own = issue.get("source", {})
        if any(own.get(key) != source.get(key) for key in ("path", "lines", "cell", "block")):
            return False
        outer, inner = source.get("text_span"), own.get("text_span")
        return bool(outer and inner and outer[0] <= inner[0] <= inner[1] <= outer[1]
                    and canonical(issue.get("text", "")).rstrip(".!?。！？") == canonical(text).rstrip(".!?。！？"))

    for key in ("blockers", "pending_requirements"):
        data[key] = [issue for issue in data.get(key, []) if not superseded(issue)]


def _source(path: str, lines: list[int] | tuple[int, int], **extra: Any) -> dict[str, Any]:
    return {"path": path, "lines": list(lines), **extra}


def _qualifier_key(label: str) -> str:
    value = canonical(label).lower()
    for key, pattern in {
        "unit": r"units?|单位", "currency": r"currency|币种", "period": r"period|year|期间|年度",
        "scope": r"scope|口径", "note": r"note|附注", "condition": r"condition|条件", "exception": r"exception|例外",
    }.items():
        if re.fullmatch(pattern, value):
            return key
    raise ValueError("unclassified qualifier")


def _wrapped_unit(literal: str):
    wrapper = re.fullmatch(r'[(（]?([^()（）]+)[)）]?', literal)
    if (wrapper and wrapper[1] != literal and read_unit_token(wrapper[1])['matched']):
        return wrapper
    return None


def _paired_formulas(text: str) -> list[tuple[str, str]]:
    """Read comma-delimited assignments only when each value is a complete arithmetic expression."""
    if not re.search(r'[,，]', text) or len(re.findall(r'[:：]', text)) < 2:
        return []
    # A comma in the introductory label is printed text. Only a comma after a
    # complete expression can introduce the next independently labelled formula.
    label, rest = re.split(r'[:：]', text, maxsplit=1)
    result = []
    atom = r'(?:[A-Za-z][A-Za-z0-9_]*|\d+(?:\.\d+)?)'
    while True:
        value, comma, tail = re.fullmatch(r'([^,，]*)([,，]?)(.*)', rest, re.S).groups()
        expression = value.strip() if comma else re.sub(r'[.。]$', '', value.strip()).rstrip()
        if (not label.strip() or not re.search(r'[A-Za-z]', expression)
                or not re.fullmatch(atom + r'(?:\s*[+×*/÷−-]\s*' + atom + r')+', expression)):
            return []
        result.append((label.strip(), expression))
        if not comma:
            break
        parts = re.split(r'[:：]', tail, maxsplit=1)
        if len(parts) != 2 or re.search(r'[,，;；\n]', parts[0]):
            return []
        label, rest = parts
    return result if len(result) >= 2 else []


_ROW_REF = r'(?:\(\d{1,3}\)|（\d{1,3}）)'
_ROW_FORMULA = _ROW_REF + r'\s*[=＝]\s*' + _ROW_REF + r'(?:\s*[-+*/÷×−]\s*' + _ROW_REF + r')+'
_FORMULA_FIELD = re.compile(r'([^:：=;；\n]{1,100}' + _ROW_FORMULA + r')\s*[:：]\s*(.+)')
_FORMULA_RATIO = re.compile(r'.+[（(]([%‰])[)）]\s*' + _ROW_FORMULA)


def _field_pair(text: str):
    if formula := _FORMULA_FIELD.fullmatch(text):
        value = formula[2].rstrip('。.')
        if read_measurement_literal(value)['matched']:
            return formula
    match = PAIR.fullmatch(text)
    if not match or text[match.end(1):match.start(2)] not in {':', '：'}:
        return match
    label, value = match.groups()
    if value.startswith('//') and re.search(r'\b[a-z][a-z0-9+.-]*$', label, re.I):
        return None
    hour = re.search(r'(?<![0-9])(?:[01]?\d|2[0-3])$', label)
    if hour and re.match(r'[0-5]\d(?!\d)', value):
        before = label[:hour.start()].rstrip()
        if (not before or re.search(r'(?:\b(?:at|by|from|until|before|after|between|around)|上午|下午|凌晨|中午|傍晚|时间|時間|于|於)$', before, re.I)
                or re.match(r'[0-5]\d\s*(?:[ap]\.m\.|[ap]m\b|[（(][^()（）]*(?:time|时间|時間))', value, re.I)):
            return None
    return match


def _pairs(text: str) -> list[tuple[str, str]]:
    """Only the first explicit delimiter in a clause binds its value.

    Times, URLs, negatives and ordinary terminal numbers remain literal.
    Semicolons split only if every clause is independently labelled.
    """
    if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*://', text.strip()):
        return []
    from .measurement_evidence import adjacent_currency_key

    if (split := adjacent_currency_key(text)) is not None:
        return [*_pairs(text[:split]), *_pairs(text[split:])]
    if formulas := _paired_formulas(text):
        return formulas
    pieces = re.split(r"[;；]\s*|\u3000+(?=[^:：=;；\u3000]+[:：=])", text.strip())
    if pieces and not pieces[-1]:
        pieces.pop()
    matches = [_field_pair(piece) for piece in pieces]
    # An enclosing parenthesis is not part of an attribute on one side of
    # the colon and part of its value on the other. Preserve the whole body
    # for the content contract rather than manufacture two unbalanced roles.
    if len(matches) == 1 and (one := matches[0]) and re.fullmatch(r'Units?|单位|單位', one[1].strip(), re.I) and _wrapped_unit(one[2].strip()):
        return [(one[1].strip(), one[2].strip())]
    if any(match and any(match[1].count(a) != match[1].count(b)
                         or match[2].count(a) != match[2].count(b)
                         for a, b in [('(', ')'), ('（', '）'), ('[', ']')]) for match in matches):
        return []
    if matches and all(matches):
        if len(matches) > 1:
            from .record_ast import read_list_record

            if read_list_record(text, {}):
                return []  # The dated groups own their named child fields.
        return [(match[1].strip(), match[2].strip()) for match in matches if match]
    match = _field_pair(text.strip())
    return [(match[1].strip(), match[2].strip())] if match else []


def _inline_identifier_pairs(text: str) -> list[tuple[str, str]]:
    """Recognize one printed identity record even with ordinary spaces between its labels."""
    if text.count(":") + text.count("：") < 2 or "\n" in text:
        return []
    own = text.strip()
    labels = list(_INLINE_IDENTIFIER_FIELD.finditer(own))
    if (len(labels) < 2 or labels[0].start() != 0
            or len({m[1].casefold() for m in labels}) != len(labels)
            or not any(_IDENTIFIER_LABEL.fullmatch(m[1]) for m in labels)):
        return []
    pairs = []
    for i, label in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(own)
        value = own[label.end():end].strip()
        pattern = _IDENTIFIER_VALUE if _IDENTIFIER_LABEL.fullmatch(label[1]) else _NAMED_VALUE
        publication = re.fullmatch(DOCUMENT_NUMBER_LABEL, label[1], re.I) and _PUBLICATION_NUMBER.fullmatch(value)
        codes = re.fullmatch(r"证券代码|Ticker", label[1], re.I) and _SECURITY_CODE_LIST.fullmatch(value)
        if not (pattern.fullmatch(value) or publication or codes) or LOGICAL.search(value):
            return []
        pairs.append((label[1], value))
    return pairs


def _pair_sources(text: str, source: dict[str, Any], pairs=None) -> list[tuple[str, str, dict[str, Any], dict[str, Any]]]:
    """Record each printed label and value span before interpreting its role."""
    if pairs is None:
        pairs = _pairs(text)
    cursor = 0
    result = []
    for key, value in pairs:
        start = text.find(key, cursor)
        delimiter = re.search(r"[:：=]", text[start + len(key):])
        if start < 0 or delimiter is None:
            raise ValueError("explicit pair has no source span")
        after = start + len(key) + delimiter.end()
        value_start = text.find(value, after) if value else after
        if value_start < 0:
            raise ValueError("explicit pair value has no source span")
        offset = source.get("text_span", [0])[0]
        key_source = {**source, "text_span": [offset + start, offset + start + len(key)]}
        value_source = {**source, "text_span": [offset + value_start, offset + value_start + len(value)],
                        "attribute_source": copy.deepcopy(key_source)}
        result.append((key, value, key_source, value_source))
        cursor = value_start + len(value)
    return result


def _printed_unit_declaration(value: str, source: dict[str, Any]) -> dict[str, Any]:
    """A terminal sentence mark is control only after a whole unit token."""
    result = read_unit_token(value, source)
    if not result["matched"] and value.endswith(("。", ".")):
        result = read_unit_token(value[:-1], source)
        if result["matched"]:
            parent_span = source.get("text_span")
            offset = parent_span[0] if isinstance(parent_span, (list, tuple)) and len(parent_span) == 2 and type(parent_span[0]) is int else 0
            result["controls"].append({"text": value[-1], "source": {**copy.deepcopy(source),
                "text_span": [offset + len(value) - 1, offset + len(value)]},
                "reason": "explicit_unit_declaration_terminator"})
    return result


def _compound_metric_series(text: str, source: dict[str, Any]) -> dict[str, Any] | None:
    """Retain a plain prefix and field slots whose joint roles are unresolved."""
    from .field_sequence_requirements import printed_field_spans

    parts = printed_field_spans(text)
    if len(parts) < 2 or _field_pair(text[slice(*parts[0])]):
        return None
    parent_span = source.get("text_span")
    offset = parent_span[0] if isinstance(parent_span, (list, tuple)) and len(parent_span) == 2 and type(parent_span[0]) is int else 0

    def span(start: int, end: int) -> dict[str, Any]:
        return {**copy.deepcopy(source), "text_span": [offset + start, offset + end]}

    segments, periods = [], 0
    for start, end in parts[1:]:
        match = _field_pair(text[start:end])
        if match is None:
            return None
        label, value = match[1].strip(), match[2].strip()
        label_start = start + match.start(1) + len(match[1]) - len(match[1].lstrip())
        value_start = start + match.start(2) + len(match[2]) - len(match[2].lstrip())
        segments.append({"label": label, "value": value,
                         "label_source": span(label_start, label_start + len(label)),
                         "value_source": span(value_start, value_start + len(value))})
        year = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", label)
        period_role = re.search(r"\b(?:year|period|quarter|months?|as\s+of)\b|截至|年度|期間|期间|期末|年", label, re.I)
        if year and (period_role or re.fullmatch(r"(?:19|20)\d{2}年?", label)):
            periods += 1
    if not periods and len(segments) < 2:
        return None
    prefix = {"text": text[slice(*parts[0])], "source": span(*parts[0])}
    if periods:
        return {"kind": "compound_metric_series", "reason": "compound_metric_series_interpretation_unsupported",
                "text": text, "source": span(0, len(text)), "metric": prefix,
                "segments": segments, "layers": ["B", "L"]}
    return {"kind": "prefixed_field_sequence", "reason": "prefixed_field_sequence_interpretation_unsupported",
            "text": text, "source": span(0, len(text)), "prefix": prefix,
            "segments": segments, "layers": ["B", "L"]}


def _toc_syntax_blocks(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Translate already-read syntax and its own parent references, not answers."""
    blocks, seen = [], []
    for target in targets:
        source = {**copy.deepcopy(target["reference"]), "block": target["id"]}
        block = {"id": target["id"], "text": target["text"], "text_format": "plain", "source": source,
                 "kind": "heading" if target["kind"] == "heading" else "toc_group" if target.get("has_children") else "text"}
        if target.get("heading_level"):
            block["heading_level"] = target["heading_level"]
        if target.get('navigation_directory'):
            block['kind'] = 'document_index'
        if target.get("cells"):
            block.update(kind="table", cells=copy.deepcopy(target["cells"]))
        external = {item.get("text") for item in target.get("outside_selection_context", []) if item.get("kind") == "list_parent"}
        for parent in reversed(target.get("parents", [])):
            match = next((old for old in reversed(seen) if old["text"] == parent and old.get("list_span") == target.get("list_span")), None)
            if parent not in external and match is not None:
                block["parent_id"] = match["id"]
                break
        blocks.append(block)
        seen.append(target)
    return blocks


class _Graph:
    def __init__(self, sample_id: str, *, candidate: bool = False) -> None:
        self.data: dict[str, Any] = {"sample_id": sample_id, "text": [], "business": [],
                                     "relations": [], "blockers": [], "syntax": [], "scope_context": []}
        self.candidate = candidate
        self.qualifiers: dict[str, str] = {}
        self.subject = ""
        self.headings: list[str] = []
        self.heading_stack: list[tuple[int, str]] = []
        self.continuity_segment = 0
        self.identity_facets: dict[str, str] = {}
        self.record_start = 0
        self.fact_serial = 0
        self.compact_schema: dict[str, Any] | None = None
        self.series_context: dict[str, Any] | None = None
        self.qualifier_evidence: dict[str, dict[str, Any]] = {}
        self.qualifier_levels: dict[str, str] = {}
        self.record_id: str | None = None
        self.record_sources: dict[str, str] = {}
        self.text_projections: list[dict[str, Any]] = []
        self.list_qualifier_rows: set[str] = set()
        self.public_unit_captions: set[str] = set()
        self.inline_dated_records = {}
        self.list_field_qualifiers: dict[str, dict] = {}
        self.peer_columns: dict[str, dict] = {}
        self.change_column_peers: dict[str, dict] = {}
        self.series_note_marks: dict[str, dict] = {}
        self.section_choices: dict[str, dict] = {}
        self.table_group_titles: dict[str, dict] = {}
        self.table_group_ends: dict[str, dict] = {}
        self.shared_record_notes: dict[str, dict] = {}
        self.scoped_record_qualifiers: dict[str, dict] = {}
        self.grouped_series_contexts: dict[str, dict] = {}
        self.dated_measure_captions: dict[str, dict] = {}
        self.dated_list_units: dict[str, tuple[str, str, dict]] = {}
        self.dated_list_starts: dict[str, dict] = {}

    def index_peer_columns(self, entries):
        from .field_sequence_requirements import repeated_column_schemas

        entries = list(entries)
        for row, following in zip(entries, entries[1:]):
            kind, text, parents, _, source = row[:5]
            next_kind, answer, next_parents, _, target = following[:5]
            a = source.get('block_lines') or source.get('lines')
            b = target.get('block_lines') or target.get('lines')
            if (kind != 'text' or next_kind != 'text' or parents or next_parents or not a or not b
                    or not 0 < b[0] - a[-1] <= 2 or source.get('page') != target.get('page')
                    or source.get('path') != target.get('path') and not all(
                        re.fullmatch(r'markdown:L\d+:\d+', s.get('path') or '') for s in (source, target))):
                continue
            if (re.search(r'(?:[說说]明(?:原因)?|[情狀状][況况])[。.]?$', text)
                    and not re.search(r'\d', re.sub(r'《[^《》]*》', '', text))
                    and re.fullmatch(r'(?:[√✓☑]\s*[適适]用\s*[□☐]\s*不[適适]用|[□☐]\s*[適适]用\s*[√✓☑]\s*不[適适]用)[。.]?', answer)):
                self.section_choices[self.source_key(source)] = {'text': answer, 'source': target}
        # Printed list numbers survive in the native Markdown even though
        # their rendered items expose just the body. Restrict a note to the
        # immediately preceding table-like list in the same input stream.
        import itertools
        bands = [(band, list(rows)) for band, rows in itertools.groupby(entries, key=lambda e: tuple(e[3] or ()))]
        positions = {self.source_key(e[4]): i for i, e in enumerate(entries)}
        boundaries = []
        for (_, before), (band, records) in zip(bands, bands[1:]):
            previous = before[-1]
            kind, title, parents, _, origin = previous[:5]
            lines = origin.get('block_lines') or origin.get('lines')
            if (not band or kind != 'text' or parents or not lines or not 0 < band[0] - lines[-1] <= 2
                    or len(records) < 2 or not re.fullmatch(r'[\w -]{2,60}', title)):
                continue
            first = _pair_sources(records[0][1], records[0][4])
            if len(first) < 2 or title not in re.split(r'[和与與及、]|\s+and\s+', first[0][0]):
                continue
            axis = first[0][0]
            rows = []
            for record in records:
                source = record[4]
                if (record[0] not in {'item', 'list_item'} or record[2] or source.get('page') != origin.get('page')
                        or origin.get('path') != source.get('path') and not all(
                            re.fullmatch(r'markdown:L\d+:\d+', s.get('path') or '') for s in (origin, source))):
                    break
                row = _pair_sources(record[1], source)
                if len(row) < 2 or row[0][0] != axis:
                    break
                rows.append(row)
            totals = [row[0] for row in rows if row[0][1].strip().rstrip('。.') in
                      {title + '小计', title + '小計', title + ' subtotal'}]
            if len(rows) >= 2 and len(totals) == 1:
                proof = {
                    'axis': axis, 'axis_source': rows[0][0][2], 'subtotal_source': totals[0][3]}
                self.table_group_titles[self.source_key(origin)] = proof
                following = positions[self.source_key(records[len(rows) - 1][4])] + 1
                if following < len(entries):
                    boundaries.append((self.source_key(entries[following][4]), proof))
        for key, proof in boundaries:
            if self.table_group_titles.get(key, {}).get('axis') != proof['axis']:
                self.table_group_ends[key] = proof
        for (table, records), (notes, numbered) in zip(bands, bands[1:]):
            if not table or not notes or not 0 <= notes[0] - table[-1] <= 2:
                continue
            sources = [row[4] for row in (*records, *numbered)]
            if len({s.get('page') for s in sources}) != 1:
                continue
            paths = {s.get('path', '') for s in sources}
            if len(paths) != 1 and not all(re.fullmatch(r'markdown:L\d+:\d+', path or '') for path in paths):
                continue
            markers = {}
            for i, row in enumerate(numbered, 1):
                raw = row[5] if len(row) > 5 else ''
                marker = re.fullmatch(r'\s*(\d+)[.)]\s+(.+?)\s*', raw, re.S)
                if not marker or int(marker[1]) != i or marker[2] != row[1] or row[0] != 'item':
                    break
                markers[str(i)] = {'marker': marker[1], 'text': row[1], 'source': row[4]}
            else:
                if len(records) >= 2 and markers:
                    for row in records:
                        if row[0] == 'item' and re.search(r'[0-9][⁰¹²³⁴⁵⁶⁷⁸⁹]+', row[1]):
                            self.series_note_marks[self.source_key(row[4])] = markers
        entries = [row[:5] for row in entries]
        from .series_requirements import repeated_change_columns

        self.change_column_peers.update((self.source_key(s), peer) for s, peer in repeated_change_columns(entries))
        from .enumeration_context import same_printed_stream, shared_record_note

        units = [dict(kind=k, text=t, parents=p, list_span=b, source=s) for k, t, p, b, s in entries]
        for i, item in enumerate(units):
            if i and re.match(r'(?:下列|以下)各', item['text']) and (note := shared_record_note(units, i)):
                prev = units[i - 1]
                declared = read_series_context(prev['text'], prev['source'])
                if (prev['kind'] == 'text' and same_printed_stream(prev['source'], item['source'])
                        and declared['qualifiers'].get('unit') and not declared['blockers']):
                    self.shared_record_notes[self.source_key(item['source'])] = note
                    proof = {k: {'text': v, 'source': declared['qualifier_sources'][k]}
                             for k, v in declared['qualifiers'].items() if k in {'unit', 'currency'}}
                    for row in note['members']:
                        self.scoped_record_qualifiers[self.source_key(row['row_source'])] = proof
                    last = note['members'][-1]['row_source']
                    last_index = next(j for j in range(i + 1, len(units)) if units[j]['source'] == last)
                    if last_index + 1 < len(units):
                        total = units[last_index + 1]
                        if (total['kind'] == 'item' and not total['parents'] and total['list_span'] == units[last_index]['list_span']
                                and same_printed_stream(last, total['source']) and re.match(r'(?:合|[总總])[计計]\s*[；;]', total['text'])):
                            previous = read_labelled_record(units[last_index]['text'], last)
                            subtotal = read_labelled_record(total['text'], total['source'])
                            columns = {f['attribute'] for f in previous['facts']}
                            amounts = {f['attribute'] for f in subtotal['facts'] if f.get('semantic_type') == 'financial_quantity'}
                            if (previous['text_projection_complete'] and not previous['blockers'] and amounts and amounts <= columns
                                    and subtotal['text_projection_complete'] and not subtotal['blockers']):
                                self.scoped_record_qualifiers[self.source_key(total['source'])] = proof
        self.peer_columns.update((self.source_key(source), schema) for source, schema in repeated_column_schemas(entries))
        self.index_dated_list_units(entries)
        self.index_grouped_series_units(entries)
        self.index_matrix_captions(entries)

    def index_matrix_captions(self, entries):
        """A printed title and cutoff qualify only the following list of complete dated matrix rows."""
        from .enumeration_context import same_printed_stream
        from .field_sequence_requirements import _source as field_source, dated_record_group

        for i, (kind, text, parents, _, origin) in enumerate(entries[:-1]):
            if kind != 'text' or parents:
                continue
            caption = re.fullmatch(r'([^，,。；;：:\d]{1,60})[，,]\s*((?:截至|截止)(?:1[0-2]|0?[1-9])月'
                                   r'(?:3[01]|[12]\d|0?[1-9])日)[。.]?', text)
            if not (band := entries[i + 1][3]):
                continue
            # A parenthesized complete unit and an explicit date above a
            # single dated list apply to its year columns, including nested rows.
            cutoff = measure_cutoff_context(text, origin)
            signed = None
            if not cutoff and re.search(r'[）)]\s*/', text):
                declaration = read_series_context(text, origin)
                if declaration['text_projection_complete'] and not declaration['blockers'] and (sign := declaration.get('sign_convention')):
                    signed = {**declaration, 'qualifiers': {**declaration['qualifiers'], 'display_sign': sign['text']},
                              'qualifier_sources': {**declaration['qualifier_sources'], 'display_sign': sign['source']}}
            if cutoff or signed:
                years = None
                for role, row, _, interval, source in entries[i + 1:]:
                    if role not in {'item', 'parent_label'} or interval != band or not same_printed_stream(origin, source):
                        break
                    parsed = read_series_requirements(row, source)
                    dates = tuple(f['qualifiers'].get('period') for f in parsed['facts'])
                    if (not parsed['text_projection_complete'] or parsed['blockers'] or len(set(dates)) < 2
                            or any(not re.fullmatch(r'(?:19|20)\d{2}年', date or '') for date in dates)
                            or years and dates != years):
                        break
                    years = dates
                    self.grouped_series_contexts[self.source_key(source)] = cutoff or signed
                if years and cutoff:
                    self.dated_measure_captions[self.source_key(origin)] = cutoff
                continue
            if not caption:
                if not re.search(r'(?:[單单]位|Units?)\s*[:：]', text, re.I):
                    continue
                named = read_series_context(text, origin)
                if not named['attribute_units'] or named['blockers'] or not named['text_projection_complete']:
                    continue
                group = None
                for role, row, row_parents, interval, source in entries[i + 1:]:
                    if role not in {'item', 'parent_label'} or interval != band or not same_printed_stream(origin, source):
                        break
                    if not row_parents and dated_record_group(row, source):
                        group = (row, source)
                        continue
                    fields = read_labelled_record(row, source)
                    if not fields.get('dated_matrix') or not fields['text_projection_complete'] or fields['blockers']:
                        break
                    if group and list(row_parents) == [group[0]] and named['qualifiers'].get('unit'):
                        self.dated_list_starts[self.source_key(group[1])] = {
                            'text': named['qualifiers']['unit'], 'source': named['qualifier_sources']['unit'],
                            'level': 'caption_shared'}
                    key = self.source_key(source)
                    self.grouped_series_contexts[key] = named
                    self.scoped_record_qualifiers.setdefault(key, {}).update({
                        name: {'text': value, 'source': named['qualifier_sources'][name]}
                        for name, value in named['qualifiers'].items()})
                continue
            proof = {role: {'text': caption[n], 'source': field_source(origin, *caption.span(n))}
                     for n, role in [(1, 'table_caption'), (2, 'period_basis')]}
            for role, row, _, interval, source in entries[i + 1:]:
                if role not in {'item', 'parent_label'} or interval != band or not same_printed_stream(origin, source):
                    break
                fields = read_labelled_record(row, source)
                if not fields.get('dated_matrix') or fields['blockers'] or not fields['text_projection_complete']:
                    break
                self.scoped_record_qualifiers.setdefault(self.source_key(source), {}).update(proof)

    def index_grouped_series_units(self, entries):
        """A caption before a list can cover date columns through physically nested row groups."""
        from .enumeration_context import same_printed_stream
        from .field_sequence_requirements import dated_record_group

        for i, (kind, text, parents, _, origin) in enumerate(entries[:-1]):
            if kind != 'text' or parents or not re.search(r'(?:[單单]位|Units?)\s*[:：]', text, re.I):
                continue
            first_kind, title, first_parents, band, group_source = entries[i + 1]
            if first_kind not in {'item', 'parent_label'} or first_parents or not band:
                continue
            trailing = following_table_declaration(text, origin)
            context = trailing or read_series_context(text, origin)
            # A shared money declaration above an initial run of dated rows can
            # continue through nested headings in the very same printed list.
            initial_rows = (not dated_record_group(title, group_source) and
                            unit_kind(context['qualifiers'].get('unit', '')) == 'money')
            if context['blockers'] or not context['qualifiers'].get('unit') or not (initial_rows or context['attribute_units']):
                continue
            row_sources, group_sources, axes, group = [], [], None, None
            group_has_rows = False
            for role, row, stack, interval, source in entries[i + 1:]:
                if role not in {'item', 'parent_label'} or interval != band or not same_printed_stream(origin, source):
                    break
                if not stack and dated_record_group(row, source):
                    if group is not None and not group_has_rows:
                        break
                    group, group_has_rows = row, False
                    group_sources.append(source)
                    continue
                if stack and list(stack) != [group]:
                    break
                parsed = read_series_requirements(row, source, context=context)
                years = [f['qualifiers']['period'] for f in parsed['facts'] if
                         f.get('role_basis', {}).get('period_selector', {}).get('kind') == 'year']
                if (parsed['blockers'] or len(set(years)) < 2 or len(years) != len(set(years))
                        or axes is not None and years != axes):
                    break
                if stack:
                    group_has_rows = True
                elif not group_has_rows and not (initial_rows and group is None):
                    break
                axes = years
                row_sources.append(source)
            if row_sources and (group_has_rows or trailing and len(row_sources) >= 2):
                proof = {'text': context['qualifiers']['unit'], 'source': context['qualifier_sources']['unit'], 'level': 'caption_shared'}
                self.dated_list_starts.update((self.source_key(src), proof) for src in group_sources)
                self.grouped_series_contexts.update((self.source_key(src), context) for src in row_sources)

    def index_dated_list_units(self, items):
        """A unit line followed immediately by rows with the same printed year columns."""
        for i, (kind, text, parents, _, src) in enumerate(items[:-1]):
            if kind != 'text' or parents or not re.match(r'\s*(?:(?:金[额額]|[货貨][币幣])?[单單]位|Units?)\s*[:：]', text, re.I):
                continue
            pairs = _pair_sources(text, src)
            if len(pairs) != 1:
                continue
            unit = _printed_unit_declaration(pairs[0][1], pairs[0][3])
            if not unit['matched']:
                continue
            band = items[i + 1][3]
            rows, period_keys, cursor = [], None, i + 1
            while cursor < len(items) and band:
                role, label, ancestors, group, root = items[cursor]
                if role != 'item' or ancestors or group != band or not label.strip() or _pairs(label):
                    break
                children = []
                cursor += 1
                while cursor < len(items):
                    role, child, ancestors, group, origin = items[cursor]
                    if role != 'item' or group != band or list(ancestors) != [label]:
                        break
                    fields = _pair_sources(child, origin)
                    if len(fields) != 1:
                        break
                    column, raw, _, field_source = fields[0]
                    literal = read_measurement_literal(raw.rstrip('。'), field_source)
                    if not literal['matched']:
                        break
                    if re.fullmatch(r'(?:19|20)\d{2}(?:年(?:度)?)?', column):
                        children.append((column, origin, literal))
                    elif not literal['unit']:
                        break
                    cursor += 1
                years = [column for column, _, _ in children]
                if len(set(years)) < 2 or len(set(years)) != len(years) or period_keys and years != period_keys:
                    break
                period_keys = years
                rows.append((label, root, children))
            if len(rows) < 2 or len({label for label, _, _ in rows}) < 2:
                continue
            proof = {'text': unit['unit'], 'source': unit['sources']['unit'], 'level': 'caption_shared'}
            self.dated_list_starts[self.source_key(rows[0][1])] = proof
            for label, _, children in rows:
                for year, origin, literal in children:
                    if not literal['unit'] and unit_applicable(unit['unit'], [year], [label]):
                        self.dated_list_units[self.source_key(origin)] = (label, year, proof)

    def index_public_list_fields(self, entries):
        """Use actual list-item occurrences for qualifier ownership, including trailing siblings."""
        stack = []
        children: dict[int, list[int]] = {}
        items = list(entries)
        previous_band = None
        preceding_title = preceding_unit = None
        list_titles, list_units = {}, {}
        for index, (kind, _text, parents, band, _source) in enumerate(items):
            if kind != "item" or not band:
                stack.clear()
                previous_band = None
                current = {"text": _text.strip(), "source": _source}
                if kind == "text" and (wrapped := _wrapped_unit(current["text"])):
                    preceding_unit = (wrapped[1], _source)
                else:
                    preceding_unit = None
                    preceding_title = current if kind in {"text", "heading"} else None
                continue
            if band != previous_band:
                stack.clear()
                list_titles[tuple(band)] = preceding_title
                list_units[tuple(band)] = preceding_unit
                preceding_title = preceding_unit = None
            previous_band = band
            stack = stack[:len(parents)]
            if [items[i][1] for i in stack] != list(parents):
                stack.clear()
                continue
            if stack:
                children.setdefault(stack[-1], []).append(index)
            stack.append(index)
        from .record_ast import read_scoped_year_fields

        for kind, text, _, band, origin in items:
            if kind != "item" or not band or not (title := list_titles.get(tuple(band))):
                continue
            record = read_scoped_year_fields(text, origin)
            if record and canonical(title["text"]) == canonical(record["scope"]["text"]):
                record["title_proof"] = {"inline": True, "title": title, "record": origin, "field": origin,
                    "declaration": record["scope"]["source"], "list_span": list(band)}
                self.inline_dated_records[self.source_key(origin)] = record
                caption = list_units.get(tuple(band))
                if caption and any(f["measurement"] and canonical(caption[0]) == canonical(f["measurement"]["unit"])
                                   for f in record["fields"]):
                    self.public_unit_captions.add(self.source_key(caption[1]))
        for parent, members in children.items():
            if _pairs(items[parent][1]):
                continue
            fields = []
            shared = []
            for item in members:
                pairs = _pairs(items[item][1])
                if len(pairs) != 1:
                    continue
                label, value = pairs[0]
                if QUALIFIER.fullmatch(label) or label in {"范围", "範圍"}:
                    shared.append(item)
                elif read_measurement_literal(value)["matched"] and (
                        re.search(r"(?:19|20)\d{2}|年度|年末", label) or item in children):
                    fields.append(item)
            for item in fields:
                target = self.source_key(items[item][4])
                declarations = {}
                for child in [*shared, *children.get(item, [])]:
                    source = items[child][4]
                    pairs = _pair_sources(items[child][1], source)
                    if len(pairs) != 1 or child in children:
                        continue
                    name, literal, _, proof = pairs[0]
                    if not literal or not (QUALIFIER.fullmatch(name) or name in {"范围", "範圍"}):
                        continue
                    key = "scope" if name in {"范围", "範圍"} else _qualifier_key(name)
                    self.list_qualifier_rows.add(self.source_key(source))
                    if key == "unit":
                        wrapper = _wrapped_unit(literal)
                        if wrapper:
                            a = proof["text_span"][0] + wrapper.start(1)
                            proof = {**proof, "text_span": [a, a + len(wrapper[1])]}
                            literal = wrapper[1]
                        caption = list_units.get(tuple(items[item][3]))
                        if caption and canonical(caption[0]) == canonical(literal):
                            self.public_unit_captions.add(self.source_key(caption[1]))
                    level = "record_explicit" if child in shared else "field_inline"
                    previous = declarations.get(key)
                    if previous and previous["level"] == level and previous["text"] != literal:
                        declarations[key] = {"ambiguous": True, "text": literal, "source": proof, "level": level}
                    elif not previous or previous["level"] != level or not previous.get("ambiguous"):
                        declarations[key] = {"text": literal, "source": proof, "level": level}
                        title = list_titles.get(tuple(items[item][3]))
                        if (child in shared and name in {"范围", "範圍", "Scope"} and title
                                and canonical(title["text"]) == canonical(literal)):
                            declarations[key]["printed_table_title"] = {
                                "title": title, "record": items[parent][4], "field": items[item][4],
                                "declaration": proof, "list_span": list(items[item][3])}
                if declarations:
                    self.list_field_qualifiers[target] = declarations

    def bind_public_list_fields(self):
        for fact in self.data["business"]:
            location = self.source_key(fact["source"])
            declarations = self.list_field_qualifiers.get(location, {})
            shared = self.dated_list_units.get(location)
            if (shared and fact.get('attribute') == shared[0] and fact['qualifiers'].get('period') == shared[1]
                    and 'unit' not in fact['qualifiers'] and 'unit' not in declarations):
                declarations = {**declarations, 'unit': shared[2]}
            for key, proof in declarations.items():
                if proof.get("ambiguous"):
                    self.block("conflicting_printed_field_qualifiers", proof["source"], layers=["L", "B"])
                    continue
                value = proof["text"]
                if title_proof := proof.get("printed_table_title"):
                    fact["printed_table_title"] = copy.deepcopy(title_proof)
                    if fact["scope"][-1:] != [value]:
                        fact["scope"] = [*fact["scope"], value]
                    continue
                fact["qualifiers"][key] = value
                fact.setdefault("qualifier_provenance", {})[key] = copy.deepcopy(proof)
                fact.setdefault("qualifier_sources", {})[key] = copy.deepcopy(proof["source"])
                edges = [e for e in self.data["relations"] if e.get("fact_id") == fact["id"]]
                for edge in edges:
                    edge["right"]["qualifiers"] = copy.deepcopy(fact["qualifiers"])
                edge = next((e for e in edges if e["type"] == "qualifier_scope" and e["left"]["type"] == key), None)
                if edge:
                    edge.update(left={"type": key, "text": value}, source=copy.deepcopy(proof["source"]))
                elif edges:
                    self.relation("qualifier_scope", {"type": key, "text": value},
                                  copy.deepcopy(edges[0]["right"]), copy.deepcopy(proof["source"]))
                    edge = self.data["relations"][-1]
                    edge["fact_id"] = fact["id"]
                if edge:
                    edge.setdefault("binding_evidence", {}).update(
                        statement_source=copy.deepcopy(fact.get("statement_source", fact["source"])),
                        qualifier_source=copy.deepcopy(proof["source"]))

            if title_proof := fact.get("printed_table_title"):
                for edge in self.data["relations"]:
                    if edge.get("fact_id") == fact["id"]:
                        edge["right"]["scope"] = list(fact["scope"])
                        edge["printed_table_title"] = copy.deepcopy(title_proof)

    @staticmethod
    def source_key(source: dict[str, Any]) -> str:
        return repr((source.get("path"), source.get("lines"), source.get("block"), source.get("block_lines"), source.get("cell")))

    def enter_heading(self, text: str, level: int | None) -> None:
        if level is None:
            self.heading_stack = []
        else:
            self.heading_stack = [(depth, label) for depth, label in self.heading_stack if depth < level]
            if text.strip():
                self.heading_stack.append((level, text))
        self.headings = [label for _, label in self.heading_stack]
        self.clear_heading_state()

    def clear_heading_state(self) -> None:
        self.subject = ""
        self.identity_facets = {}
        self.record_id = None
        self.qualifiers = {}
        self.qualifier_levels = {}
        self.qualifier_evidence = {}
        self.compact_schema = None
        self.series_context = None

    def record_id_for(self, source: dict[str, Any]) -> str:
        key = self.source_key(source)
        if key not in self.record_sources:
            self.record_sources[key] = f"record:{len(self.record_sources)}:{key}"
        return self.record_sources[key]

    def open_record(self, source: dict[str, Any]) -> str:
        self.record_id = self.record_id_for(source)
        return self.record_id

    def identity_attribute(self, attribute: str, value: str) -> None:
        if PRIMARY.fullmatch(attribute):
            for key in list(self.qualifiers):
                if self.qualifier_levels.get(key) == "record_explicit":
                    self.qualifiers.pop(key, None)
                    self.qualifier_levels.pop(key, None)
                    self.qualifier_evidence.pop(key, None)
            self.subject = value
            self.identity_facets = {}
            self.record_start = len(self.data["business"])
            if self.data["syntax"]:
                self.open_record(self.data["syntax"][-1]["source"])
        elif IDENTITY.fullmatch(attribute):
            self.identity_facets[attribute] = value
            for fact in self.data["business"][self.record_start:]:
                if fact["role"] != "identity":
                    fact["identity_facets"][attribute] = value

    def block(self, reason: str, source: dict[str, Any], **detail: Any) -> None:
        self.data["blockers"].append({"reason": reason, "source": source, **detail})

    def literal(self, text: str, source: dict[str, Any], role: str = "literal") -> str | None:
        if not text.strip():
            return None
        identifier = f"T:{len(self.data['text'])}"
        self.data["text"].append({"id": identifier, "text": text.strip(), "role": role, "source": source,
                                  "syntax_kind": self.data["syntax"][-1]["kind"] if self.data["syntax"] else None,
                                  "continuity_segment": self.continuity_segment, "scope": list(self.headings)})
        if self.data["syntax"]:
            item_source = self.data["syntax"][-1].get("syntax_evidence", {}).get("item_source")
            if item_source:
                self.data["text"][-1]["list_item_source"] = copy.deepcopy(item_source)
            if self.data["syntax"][-1].get("enumeration_declaration"):
                self.data["text"][-1]["enumeration_declaration"] = True
        return identifier

    def relation(self, kind: str, left: Any, right: Any, source: dict[str, Any]) -> None:
        edge = {"id": f"L:{len(self.data['relations'])}", "type": kind, "left": left, "right": right, "source": source}
        self.data["relations"].append(edge)

    def declare_qualifier(self, key: str, value: str, source: dict[str, Any], *, record: bool) -> None:
        if key in {"unit", "currency"}:
            printed = _printed_unit_declaration(value, source)
            if printed["matched"] and printed.get(key):
                value, source = printed[key], printed["sources"][key]
        self.qualifiers[key] = value
        level = "record_explicit" if record else "caption_shared"
        proof = {"text": value, "source": copy.deepcopy(source), "level": level}
        self.qualifier_levels[key] = level
        self.qualifier_evidence[key] = proof
        if not record or not self.record_id:
            return
        for item in self.data["business"]:
            if item["record_id"] != self.record_id or item["role"] == "identity":
                continue
            if item.get("qualifier_provenance", {}).get(key, {}).get("level") in {"field_inline", "header_explicit"}:
                continue
            item["qualifiers"][key] = value
            item.setdefault("qualifier_provenance", {})[key] = copy.deepcopy(proof)
            edges = [edge for edge in self.data["relations"] if edge.get("fact_id") == item["id"]]
            for edge in edges:
                edge["right"]["qualifiers"][key] = value
                if edge["type"] == "qualifier_scope" and edge["left"]["type"] == key:
                    edge["left"]["text"] = value
            if not any(edge["type"] == "qualifier_scope" and edge["left"]["type"] == key for edge in edges):
                self.relation("qualifier_scope", {"type": key, "text": value}, copy.deepcopy(edges[0]["right"]), source)
                self.data["relations"][-1]["fact_id"] = item["id"]

    def end_caption_measurements(self, kind, text, source, rule, **evidence):
        for key in ('unit', 'currency', 'table_caption'):
            if self.qualifier_levels.get(key) == 'caption_shared':
                proof = self.qualifier_evidence.pop(key)
                self.qualifier_levels.pop(key)
                self.qualifiers.pop(key, None)
                self.data.setdefault('unit_scope_terminations', []).append({
                    'declaration': proof, 'boundary': {'kind': kind, 'text': text, 'source': copy.deepcopy(source)},
                    'rule_id': rule, **evidence})
        self.series_context = None

    def unresolved_unit_boundary(self, text: str, source: dict[str, Any], kind: str, parents: list[str]) -> None:
        proof = self.qualifier_evidence.get("unit")
        if not proof:
            return
        if kind == 'parent_label' and self.dated_list_starts.get(self.source_key(source)) == proof:
            return  # Each shared unit is bound to its own dated cell in bind_public_list_fields.
        if choice := self.section_choices.get(self.source_key(source)):
            self.data.setdefault('unit_scope_terminations', []).append({'declaration': copy.deepcopy(proof),
                'boundary': {'kind': kind, 'text': text, 'source': copy.deepcopy(source)}, 'choice': copy.deepcopy(choice),
                'rule_id': 'separate_applicability_prompt_ends_dated_table'})
            return
        if kind == 'image_caption':
            self.data.setdefault('unit_scope_terminations', []).append({'declaration': copy.deepcopy(proof),
                'boundary': {'kind': kind, 'text': text, 'source': copy.deepcopy(source)},
                'rule_id': 'declared_media_caption_ends_prior_record_unit_default'})
            return
        if kind in {'text', 'item'} and not parents and _CITED_DEFINITION.fullmatch(text):
            self.data.setdefault('unit_scope_terminations', []).append({'declaration': copy.deepcopy(proof),
                'boundary': {'kind': kind, 'text': text, 'source': copy.deepcopy(source)},
                'rule_id': 'printed_definition_cites_an_independent_reference'})
            return
        if kind == 'text' and not parents:
            same_note = next((plan for plan in reversed(self.data.get('source_interpretation_plans', ()))
                              if self.source_key(plan['source']) == self.source_key(source)
                              and any(f['source'] == source for f in plan['fragments'])), None)
            fragments = [f['text'] for f in same_note['fragments']] if same_note else [text]
            if (re.match(r'^(?:注|附[注註]|Note)\s*[:：]', fragments[0], re.I)
                    and any(re.search(r'包括|不包括|指(?:的?是)?|means\b|includes?\b', f, re.I) for f in fragments)
                    and not any(re.search(r'[0-9０-９零〇一二三四五六七八九十百千万萬亿億%‰]', f) for f in fragments)):
                self.data.setdefault('unit_scope_terminations', []).append({'declaration': copy.deepcopy(proof),
                    'boundary': {'kind': kind, 'text': fragments[0], 'source': copy.deepcopy(
                        same_note['fragments'][0]['source'] if same_note else source)},
                    'rule_id': 'printed_definition_note_closes_amount_columns'})
                return
        reading = _read_narrative(text, source, scope=self.headings) if not parents and kind in {"text", "field_body"} else None
        offset = source.get('text_span', [0])[0]
        references = []
        for fact in (reading or {}).get('facts', []):
            for role, origin in fact.get('qualifier_sources', {}).items():
                if role not in {'period', 'from_period', 'to_period'} and not (
                        role == 'page_range' and fact.get('logic', {}).get('kind') == 'document_composition'):
                    continue
                if isinstance(origin, dict) and 'text_span' in origin and all(
                        origin.get(k) == source.get(k) for k in ('path', 'lines', 'cell', 'block', 'native_path')):
                    references.append({'role': role, 'source': origin})
        spans = [ref['source']['text_span'] for ref in references]
        only_references = all(any(a <= offset + m.start() < offset + m.end() <= b for a, b in spans)
                              for m in re.finditer(r'\d+', text))
        explicit = bool(reading and reading.get("facts") and (reading['complete'] and only_references or all(fact.get("qualifier_sources", {}).get("unit")
            for fact in reading["facts"]) and (reading["complete"] or all(
                not re.search(r"\d", fragment.get("text", "")) for issue in reading.get("unresolved", [])
                for fragment in issue.get("fragments", [issue])))))
        if explicit:
            termination = {"declaration": copy.deepcopy(proof),
                "boundary": {"kind": kind, "text": text, "source": copy.deepcopy(source)},
                "rule_id": "independent_prose_inline_units_end_the_table_default"}
            if reading['complete'] and only_references and any(ref['role'] == 'page_range' for ref in references):
                termination.update(rule_id='independent_prose_with_printed_page_reference', references=copy.deepcopy(references))
                self.data['syntax'][-1]['unit_scope_end'] = copy.deepcopy(termination)
            self.data.setdefault("unit_scope_terminations", []).append(termination)
            return
        if not parents and kind == 'text' and len(self.data['syntax']) >= 2 and self.data['syntax'][-2]['kind'] == 'item':
            from .lexical_content import self_qualified_prose_numbers

            numbers = self_qualified_prose_numbers(text)
            if numbers:
                self.data.setdefault('unit_scope_terminations', []).append({'declaration': copy.deepcopy(proof),
                    'boundary': {'kind': kind, 'text': text, 'source': copy.deepcopy(source)},
                    'rule_id': 'prose_numbers_carry_their_own_measurements_and_dates',
                    'references': [{'role': n['role'], 'text': n['text'], 'source': {**source,
                        'text_span': [offset + p for p in n['span']]}} for n in numbers]})
                return
        original = next((item for item in reversed(self.data["syntax"][:-1])
                         if self.source_key(item["source"]) == self.source_key(proof["source"])), None)
        printed = read_unit_token(proof["text"], proof["source"])
        pending = {"kind": "unit_scope", "reason": "unit_scope_boundary_unresolved",
                   "text": original["text"] if original else proof["text"],
                   "source": copy.deepcopy(original["source"] if original else proof["source"]),
                   "unit": proof["text"], "currency": printed["currency"],
                   "unit_source": copy.deepcopy(proof["source"]),
                   "currency_source": copy.deepcopy(printed["sources"].get("currency")),
                   "scope": copy.deepcopy(original["scope"] if original else self.headings),
                   "boundary": {"kind": kind, "text": text, "source": copy.deepcopy(source)},
                   "affected": {"role": "unit_application_to_following_fields", "scope": list(self.headings),
                                "parent_context": list(parents), "boundary_text": text},
                   "layers": ["B", "L"]}
        self.data["blockers"].append(copy.deepcopy(pending))
        self.data.setdefault("pending_requirements", []).append(pending)

    def financial_heading(self) -> dict[str, Any] | None:
        actual = next((item for item in reversed(self.data["syntax"])
                       if item["kind"] == "heading" and item["scope"] == self.headings
                       and self.headings and item["text"] == self.headings[-1]), None)
        return {"text": actual["text"], "source": copy.deepcopy(actual["source"])} if actual else None

    def end_financial_unit_scope(self, text: str, source: dict[str, Any], kind: str, parents: list[str]) -> None:
        if not financial_statement_kind(self.financial_heading()) or not self.qualifier_evidence.get("unit"):
            return
        self.unresolved_unit_boundary(text, source, kind, parents)
        self.qualifiers = {}
        self.qualifier_levels = {}
        self.qualifier_evidence = {}
        self.series_context = None

    def fact(self, attribute: str, value: str, source: dict[str, Any], *,
             subject: str | None = None, qualifiers: dict[str, str] | None = None,
             identity: bool | None = None, role: str | None = None,
             identity_facets: dict[str, str] | None = None, inherit_qualifiers: bool = True,
             scope: list[str] | None = None, record_id: str | None = None,
             attribute_source: dict[str, Any] | None = None,
             measurement_source: dict[str, Any] | None = None, record_axis: dict[str, Any] | None = None,
             qualifier_sources: dict[str, dict[str, Any]] | None = None, row_groups=()) -> dict[str, Any]:
        identity = bool(IDENTITY.fullmatch(attribute)) if identity is None else identity
        q = {**(self.qualifiers if inherit_qualifiers else {}), **(qualifiers or {})}
        provenance = copy.deepcopy(self.qualifier_evidence) if inherit_qualifiers else {}
        for key, origin in (qualifier_sources or {}).items():
            if (key in {"unit", "currency", "period", "period_basis", "from_period", "to_period", "column_currency",
                        "scale", "restatement", "column_role", "printed_superscript", "table_caption", "column_group_start",
                        "conversion_input", "conversion_input_unit", "conversion_operator", "comparison_column_1", "comparison_column_2"}
                    and key in q and isinstance(origin, dict) and origin.get("path")):
                provenance[key] = {"text": q[key], "source": copy.deepcopy(origin), "level": "source_explicit"}
        if (inherit_qualifiers and not re.search(r'\d', value) and not is_amount_role(attribute)
                and measurement_kind([attribute]) != 'money'
                and unit_kind(q.get('unit') or q.get('currency', '')) == 'money'):
            for key in ('unit', 'currency'):
                if provenance.get(key, {}).get('level') == 'caption_shared':
                    q.pop(key, None)
                    provenance.pop(key, None)
        if inherit_qualifiers and (identity or (q.get("unit") and self.qualifier_levels.get("unit") != "record_explicit"
                                               and not unit_applicable(q["unit"], [attribute]))):
            q.pop("unit", None)
            provenance.pop("unit", None)
        if inherit_qualifiers and provenance.get('currency', {}).get('level') == 'caption_shared':
            denomination = q['unit'] if unit_kind(q.get('unit', '')) == 'money' else q['currency']
            if identity or not unit_applicable(denomination, [attribute]):
                q.pop('currency', None)
                provenance.pop('currency', None)
        if not identity and attribute_source and (formula_unit := _FORMULA_RATIO.fullmatch(attribute)):
            start = attribute_source.get('text_span', [0])[0]
            origin = {**attribute_source, 'text_span': [start + i for i in formula_unit.span(1)]}
            q['unit'] = formula_unit[1]
            provenance['unit'] = {'text': formula_unit[1], 'source': origin, 'level': 'header_explicit'}
            q.pop('currency', None)
            provenance.pop('currency', None)
        original_value = value
        measured_source = measurement_source or source
        header, measurement = read_scalar_field(attribute, attribute_source or source, value, measured_source,
            shared_unit=q.get('unit'), terminal=not identity and attribute_source is not None and measurement_source is None,
            record_field=(record_axis or {}).get('role') in {'category', 'identifier'})
        if not identity and header["matched"]:
            attribute = header["label"]
            for key in ("unit", "currency"):
                if header[key] and not (not inherit_qualifiers and key in (qualifier_sources or {})):
                    q[key] = header[key]
                    provenance[key] = {"text": header[key], "source": header["sources"][key], "level": "header_explicit"}
        if not identity and measurement["matched"]:
            value = measurement["value"]
            for key in ("unit", "currency"):
                if measurement[key]:
                    q[key] = measurement[key]
                    provenance[key] = {"text": measurement[key], "source": measurement["sources"][key], "level": "field_inline"}
        if (provenance.get('currency', {}).get('level') == 'caption_shared'
                and unit_kind(q.get('unit', '')) == 'ratio'):
            q.pop('currency', None)
            provenance.pop('currency', None)
        # An explicitly printed currency name inside the actual unit is its
        # currency proof. Symbols such as $ never select a default currency.
        unit = read_unit_token(q.get("unit", ""), provenance.get("unit", {}).get("source", source))
        if not identity and unit["matched"] and unit["currency"] and "currency" not in q:
            q["currency"] = unit["currency"]
            provenance["currency"] = {"text": unit["currency"], "source": unit["sources"]["currency"],
                                      "level": provenance.get("unit", {}).get("level", "explicit_unit"), "derived_from": "unit"}
        facets = dict(self.identity_facets if identity_facets is None else identity_facets)
        if identity:
            # The identifying value cannot supply its own identity. A printed
            # parent such as the office above a person's name still applies.
            facets = {k: v for k, v in (identity_facets or {}).items() if k == "list_parents"}
            if row_groups and list(row_groups) == (identity_facets or {}).get('group'):
                facets['group'] = list(row_groups)
        item = {"id": f"B:{self.fact_serial}", "subject": self.subject if subject is None else subject,
                "attribute": attribute, "value": value, "role": role or ("identity" if identity else "metric"),
                "qualifiers": q, "scope": list(self.headings if scope is None else scope), "source": source,
                "identity_facets": facets,
                "qualifier_provenance": {key: proof for key, proof in provenance.items() if key in q},
                "record_id": record_id or self.record_id or self.open_record(source)}
        self.fact_serial += 1
        if not identity and measurement["matched"]:
            item["raw_value"] = original_value
            item["value_source"] = copy.deepcopy(measurement["sources"]["value"])
            item["source"] = copy.deepcopy(measured_source)
            if measured_source != source:
                item["statement_source"] = copy.deepcopy(source)
        if identity and canonical(item["value"]) == canonical(item["subject"]):
            item["subject"] = ""
        self.data["business"].append(item)
        logical_scope = list(item["scope"])
        group = item["identity_facets"].get("group")
        group_path = group if isinstance(group, list) else [group] if group else []
        if group_path and logical_scope[-len(group_path):] != group_path:
            logical_scope.extend(group_path)
        endpoint = {"subject": item["subject"], "attribute": attribute, "scope": logical_scope,
                    "qualifiers": dict(q), "identity_facets": dict(item["identity_facets"])}
        self.relation("field_binding", {"subject": item["subject"], "attribute": attribute}, endpoint, source)
        self.data["relations"][-1]["fact_id"] = item["id"]
        if record_axis:
            item['record_axis'] = copy.deepcopy(record_axis)
            self.data['relations'][-1]['binding_evidence'] = {'record_axis': copy.deepcopy(record_axis)}
        for key, literal in q.items():
            origin = provenance.get(key, {}).get("source", source)
            self.relation("qualifier_scope", {"type": key, "text": literal}, endpoint, origin)
            self.data["relations"][-1]["fact_id"] = item["id"]
            self.data["relations"][-1]["binding_evidence"] = {
                "statement_source": copy.deepcopy(source), "qualifier_source": copy.deepcopy(origin)}
        return item

    def ingest(self, result: dict[str, Any], *, compact: bool = False, logical_prose: bool = False, toc: bool = False,
               series: bool = False,
               record_source: dict[str, Any] | None = None) -> None:
        imported_facts = []
        fact_ids = {}
        self.data.setdefault("pending_requirements", []).extend(copy.deepcopy(result.get("pending_requirements", [])))
        for blocker in result.get("blockers", []):
            self.data["blockers"].append(copy.deepcopy(blocker))
        for original_fact in result.get("facts", []):
            fact = copy.deepcopy(original_fact) if series else original_fact
            if series:
                proof = self.qualifier_evidence.get("unit", {})
                sources = fact.get("source", {}).get("qualifier_sources", {})
                unit = fact.get("qualifiers", {}).get("unit")
                if (unit and proof.get("level") == "caption_shared" and unit == proof.get("text")
                        and sources.get("unit") == proof.get("source")
                        and not unit_applicable(unit, [fact["attribute"]])):
                    application = "shared_amount_role_does_not_qualify_this_non_amount_field"
                    rejected = {**copy.deepcopy(proof), "application": application, "status": "not_applied"}
                    fact["qualifiers"].pop("unit")
                    fact.setdefault("qualifier_provenance", {})["unit"] = rejected
                    printed = read_unit_token(unit, proof["source"])
                    if (printed["currency"] and fact["qualifiers"].get("currency") == printed["currency"]
                            and sources.get("currency") == printed["sources"].get("currency")):
                        fact["qualifiers"].pop("currency")
                        fact["qualifier_provenance"]["currency"] = {
                            "text": printed["currency"], "source": copy.deepcopy(sources["currency"]),
                            "level": "caption_shared", "derived_from": "unit", "application": application,
                            "status": "not_applied"}
            facets = copy.deepcopy(fact.get("identity_facets", {}))
            if compact and self.headings and "group" not in facets:
                facets["group"] = self.headings[-1]
            first_edge = len(self.data["relations"])
            qualifier_sources = {key: proof["source"] for key, proof in fact.get("qualifier_provenance", {}).items()
                                 if isinstance(proof, dict) and isinstance(proof.get("source"), dict)}
            qualifier_sources.update(fact.get("source", {}).get("qualifier_sources", {}))
            qualifier_sources.update(fact.get("qualifier_sources", {}))
            item = self.fact(fact["attribute"], fact["value"], fact["source"],
                             subject=fact["subject"], qualifiers=fact.get("qualifiers", {}),
                             identity=fact.get("role") == "identity", role=fact.get("role", "metric"),
                             identity_facets=facets, inherit_qualifiers=False,
                             record_axis=fact.get('record_axis'),
                             row_groups=[r['text'] for r in fact.get('row_evidence', []) if r['role'] == 'row_group'],
                             scope=fact.get("scope"), attribute_source=fact.get("attribute_source"),
                             measurement_source=fact.get("value_source") if "raw_value" not in fact else None,
                             qualifier_sources=qualifier_sources,
                             record_id=fact.get("record_id") or (self.open_record(record_source) if record_source else None))
            imported_facts.append(item)
            if fact.get("id"):
                fact_ids[fact["id"]] = item["id"]
            if logical_prose or toc:
                additional = [edge for edge in self.data["relations"][first_edge:] if logical_prose
                              and edge["type"] == "qualifier_scope" and edge["left"]["type"] not in fact.get("qualifiers", {})]
                del self.data["relations"][first_edge:]
                for edge in additional:
                    edge["id"] = f"L:{len(self.data['relations'])}"
                    self.data["relations"].append(edge)
            for key in ("header_evidence", "row_evidence", "data_evidence", "row_path", "column_path", "raw_value", "role_basis", "issue_ids", "ambiguous_qualifiers", "qualifier_compositions", "qualifier_provenance"):
                if key in fact:
                    item[key] = ({**item.get(key, {}), **copy.deepcopy(fact[key])}
                                 if key == "qualifier_provenance" else copy.deepcopy(fact[key]))
            for key in ("logic", "qualifier_sources", "value_source", "attribute_source", "subject_source", "predicate", "object", "predicate_source", "object_source", "rule_id", "printed_label", "label_source",
                        "semantic_type", "semantic_role", "directory_evidence", "field_label_evidence", "record_evidence", "quoted_nominals", "subject_binding_evidence", "accounting_sign_sources",
                        "statement_source", "statement_boundary_evidence", "subject_phrase", "object_phrase", "prepositional_complements", "compact_column", "value_logic",
                        "series_field_source", "series_record_source"):
                if key in fact:
                    if key == "value_source" and item["value"] != fact["value"]:
                        continue
                    item[key] = copy.deepcopy(fact[key])
            data = fact.get("data_evidence", {})
            for edge in self.data["relations"][first_edge:]:
                edge.update(object_anchor=data.get("native_id"),
                            header_anchors=[h["native_id"] for h in fact.get("header_evidence", []) if h.get("native_id")],
                            row_anchors=[h["native_id"] for h in fact.get("row_evidence", []) if h.get("native_id")],
                            binding_evidence={**edge.get("binding_evidence", {}), "data": copy.deepcopy(data), "headers": copy.deepcopy(fact.get("header_evidence", [])),
                                              "rows": copy.deepcopy(fact.get("row_evidence", []))})
        if logical_prose or toc or result.get('record_composition'):
            for edge in result["relations"]:
                copied = {**copy.deepcopy(edge), "id": f"L:{len(self.data['relations'])}"}
                if copied.get("fact_id") in fact_ids:
                    copied["fact_id"] = fact_ids[copied["fact_id"]]
                elif copied["type"] == "field_binding":
                    # A reader's local IDs are not global graph identities. In
                    # readers without IDs, exact role origins identify a fact;
                    # repeated words or a shared S/P endpoint alone do not.
                    binding = copied.get("binding_evidence", {})
                    matches = [fact for fact in imported_facts
                               if all(binding.get(name) == fact.get(name) for name in
                                      ("subject_source", "predicate_source", "object_source"))
                               and binding.get("statement_source") == fact.get("statement_source", fact["source"])
                               and all(copied.get("right", {}).get(name) == fact.get(name)
                                       for name in ("subject", "attribute"))]
                    if len(matches) == 1:
                        copied["fact_id"] = matches[0]["id"]
                self.data["relations"].append(copied)
        self.data.setdefault("candidate_issues", []).extend(copy.deepcopy(result.get("issues", [])))

    def toc(self, result: dict[str, Any]) -> set[str]:
        if not result["matched"]:
            return set()
        for fact in result["facts"]:
            fact["scope"] = []  # Navigation identity is its own title/parent path.
        self.ingest(result, toc=True)
        self.text_projections.append(project_toc_text(result))
        self.data["toc_evidence"] = {key: copy.deepcopy(result[key]) for key in
                                      ("entries", "unresolved", "handled_block_ids")}
        if result["title_only_entries"]:
            self.data["toc_evidence"]["title_only_entries"] = copy.deepcopy(result["title_only_entries"])
        return set(result["handled_block_ids"])

    def navigation_heading(self, text: str, source: dict[str, Any], level: int) -> None:
        # Navigation atoms already own the literal; the printed heading still
        # owns its independent document hierarchy, outside entry parentage.
        self.continuity_segment += 1
        self.data['syntax'].append({'kind': 'heading', 'text': text, 'source': source,
            'scope': list(self.headings), 'heading_level': level, 'semantic_role': 'toc'})
        if len(self.headings) > 1:
            self.relation('heading_parent', self.headings[-2], self.headings[-1], source)
            self.data['relations'][-1]['required_scope'] = list(self.headings)

    def compact_projection(self, result: dict[str, Any], text: str, source: dict[str, Any]) -> None:
        if result.get("text_projection_complete"):
            projection = project_compact_text(result, self.compact_schema, source, raw_text=text)
            for atom in projection["atoms"]:
                atom.update(continuity_segment=self.continuity_segment, scope=list(self.headings))
            self.text_projections.append(projection)
        else:
            self.literal(text, source)
            self.block("compact_text_projection_incomplete", source, layers=["T"])

    def narrative(self, result: dict[str, Any], source: dict[str, Any]) -> None:
        self.ingest(result, logical_prose=True, record_source=source)
        self.data.setdefault("logical_statements", []).extend(copy.deepcopy(result["logic"]))
        operands = self.data.setdefault("semantic_operands", [])
        imported = copy.deepcopy(result.get("semantic_operands", []))
        identities = {item["id"]: f"operand:{len(operands) + index}" for index, item in enumerate(imported)}
        for item in imported:
            item["id"] = identities[item["id"]]
        operands.extend(imported)
        edges = copy.deepcopy(result.get("semantic_operand_relations", []))
        for edge in edges:
            if edge.get("fact_id") in identities:
                edge["fact_id"] = identities[edge["fact_id"]]
        self.data.setdefault("semantic_operand_relations", []).extend(edges)
        self.data["required_matcher_features"] = sorted(set(self.data.get("required_matcher_features", []))
            | set(result.get("required_matcher_features", [])))

    def printed_column_fields(self, record):
        """Expose the same bound leaves to the field and document comparisons."""
        from .series_requirements import printed_comparison_basis

        *parents, metric = record['row_path']
        record_id = self.open_record(record['source'])
        groups = [p['text'] for p in parents]
        for child in record['children']:
            period = child.get('kind') == 'period'
            for field in child['children'] if period else [child]:
                label = field['label']
                value = field.get('number') or field.get('status') or field['value']
                q = {k: field[k]['text'] for k in ('unit','currency') if k in field}
                origins = {k: field[k]['source'] for k in q}
                if period:
                    q['period'] = child['label']['text']
                    origins['period'] = field['period_source']
                elif basis := printed_comparison_basis(label['text'], label['source']):
                    q['comparison_basis'], origins['comparison_basis'] = basis['text'], basis['source']
                source = field['value']['source']
                item = self.fact(label['text'], value['text'], source, subject='' if field.get('period_value') else metric['text'],
                                 attribute_source=label['source'], qualifiers=q, qualifier_sources=origins, inherit_qualifiers=False,
                                 record_id=record_id, identity_facets={'group': groups} if groups else None, row_groups=groups)
                item.update(value_source=value['source'], raw_value=field['value']['text'], qualifier_sources=origins)
                if not field.get('period_value'):
                    item['subject_source'] = metric['source']
                if parents:
                    item['row_evidence'] = [{'role':'row_group', **p} for p in parents]
                if field.get('accounting_sign_sources'):
                    item['accounting_sign_sources'] = field['accounting_sign_sources']

    def printed_axis_fields(self, record):
        """Keep column categories available to the same comparison as list parents."""
        record_id = self.open_record(record['source'])
        for field in record['fields']:
            label, origin = field['label'], field['value']['source']
            value = field.get('number') or field['value']
            qualifiers = {key: field[key]['text'] for key in ('unit', 'currency') if key in field}
            sources = {key: field[key]['source'] for key in qualifiers}
            headers = field['column_path']
            item = self.fact(label['text'], value['text'], origin, subject='', identity=False,
                             attribute_source=label['source'], qualifiers=qualifiers, qualifier_sources=sources,
                             inherit_qualifiers=False, record_id=record_id,
                             identity_facets={'list_parents': [field['column_label']['text']]})
            item.update(value_source=value['source'], raw_value=field['value']['text'], qualifier_sources=sources,
                        attribute_source=label['source'], header_evidence=headers,
                        printed_column_path=field['column_label'])
            for edge in self.data['relations'][-(len(qualifiers) + 1):]:
                edge.setdefault('binding_evidence', {}).update(headers=headers, record_source=record['source'])

    def prose(self, text: str, source: dict[str, Any], kind: str = "text", parents: list[str] | None = None,
              parent_evidence: list[dict[str, Any]] | None = None,
              syntax_evidence: dict[str, Any] | None = None) -> None:
        if group := self.table_group_ends.get(self.source_key(source)):
            self.end_caption_measurements(kind, text, source, 'end_of_named_table_records', group=group)
        syntax_evidence = copy.deepcopy(syntax_evidence or {})
        if syntax_evidence.get("kind", kind) in {"item", "list_item"} and "item_source" not in syntax_evidence:
            syntax_evidence["item_source"] = copy.deepcopy(source)
            syntax_evidence["item_text"] = text
        inline = self.inline_dated_records.get(self.source_key(source))
        if not inline and kind not in {"heading", "parent_label", "image", "image_caption", "table_caption"}:
            plan = plan_mixed_source(text, source)
            if plan:
                self.data.setdefault("source_interpretation_plans", []).append({"source": copy.deepcopy(source), **plan})
                self.text_projections.append({"atoms": [], "controls": plan["controls"], "complete": True,
                    "source_fragments": [{"source": copy.deepcopy(source), "text": text}]})
                for fragment in plan["fragments"]:
                    evidence = ({**syntax_evidence, fragment["syntax"]: True}
                                if fragment["syntax"] in {"glossary_title", "glossary_definition"} else syntax_evidence)
                    self.prose(fragment["text"], fragment["source"], kind, parents, parent_evidence, evidence)
                return
        if kind == "heading":
            self.clear_heading_state()
        if kind in {"heading", "table", "image", "picture", "figure", "unknown", "table_caption", "page_header", "page_footer"}:
            self.continuity_segment += 1
        self.data["syntax"].append({"kind": kind, "text": text, "source": source,
                                    "scope": list(self.headings), "parents": list(parents or []),
                                    "parent_evidence": copy.deepcopy(parent_evidence or []),
                                    "syntax_evidence": copy.deepcopy(syntax_evidence or {})})
        if kind in {'text', 'checkbox_selected', 'checkbox_unselected'} and len(self.data['syntax']) >= 2 and text.lstrip().startswith(('√','✓','☑','□','☐','$',r'\(')):
            from .field_sequence_requirements import adjacent_printed_choice

            for count in (2, 3):
                band = self.data['syntax'][-count:]
                if len(band) != count or not (answer := adjacent_printed_choice(*band)):
                    continue
                self.ingest({'facts': [answer]})
                band[0]['polar_question_source'] = answer['attribute_source']
                for option in band[1:]:
                    option['polar_answer_source'] = answer['value_source']
                    option['polar_owner'] = {'text': answer['attribute'], 'source': answer['attribute_source']}
                    option['polar_options'] = [c['text'] for c in answer['role_basis']['choices']
                                               if self.source_key(c['source']) == self.source_key(option['source'])]
                self.literal(text, source)
                return
        # A spaced identifier separator may otherwise look like a numeric
        # series. Ordinary single-field identifiers already use the field reader.
        document_id = re.fullmatch(
            rf'\s*({DOCUMENT_NUMBER_LABEL})\s*[:：]\s*'
            r'([A-Za-z0-9]+(?:[ \t]*[-‐‑][ \t]*[A-Za-z0-9]+)+)[。.]?\s*', text, re.I)
        if document_id and re.search(r'[ \t][-‐‑]|[-‐‑][ \t]', document_id[2]):
            key, raw = document_id.groups()
            offset = source.get('text_span', [0])[0]
            label = {**source, 'text_span': [offset + pos for pos in document_id.span(1)]}
            value = {**source, 'text_span': [offset + pos for pos in document_id.span(2)], 'attribute_source': label}
            self.fact(key, raw, value, subject='', attribute_source=label, inherit_qualifiers=False)
            self.literal(key, label, 'label')
            self.literal(raw, value, 'value')
            return
        if syntax_evidence.get('glossary_title'):
            self.literal(text, source, 'label')
            return
        if note := self.shared_record_notes.get(self.source_key(source)):
            self.clear_heading_state()
            self.data['syntax'][-1]['shared_record_note'] = note
            self.literal(text, source)
            return
        if group := self.table_group_titles.get(self.source_key(source)):
            self.data['syntax'][-1].update(semantic_role='table_group_label', table_group_evidence=group,
                                           semantic_propositions_complete=True)
            self.literal(text, source)
            return
        if (kind == 'text' and not parents and re.fullmatch(
                r'(?:19|20)\d{2}年\s*[,，][^:：。！？\n]*[,，][^:：。！？\n]*(?:以下|下列)[^:：。！？\n]*[:：]', text)):
            self.literal(text, source)
            self.block('business_preamble_interpretation_unsupported', source, text=text, layers=['B', 'L'])
            return
        if kind == 'image_caption':
            self.unresolved_unit_boundary(text, source, kind, list(parents or []))
            self.qualifiers, self.qualifier_levels, self.qualifier_evidence = {}, {}, {}
            self.series_context = self.compact_schema = None
            self.literal(text, source)
            if parents:
                rows = printed_list_ancestors(self.data['syntax'], len(self.data['syntax']) - 1)
                for parent in parents:
                    origin = next((r['source'] for r in rows if r['text'] == parent), None)
                    self.block('list_group_scope_interpretation_unsupported', source, parent=parent, parent_source=origin)
                if rows:
                    self.relation('list_membership', parents[-1], {'text': text, 'parents': list(parents)}, source)
                    edge = self.data['relations'][-1]
                    edge['binding_evidence'] = {'rows': rows}
                    self.data['syntax'][-1]['list_caption_relation'] = edge['id']
            return
        if inline:
            self.data["syntax"][-1]["printed_record_scope"] = copy.deepcopy(inline["title_proof"])
            self.literal(text, source, "literal")
            for field in inline["fields"]:
                measure, year, value = field["measurement"], field["period"], field["value"]
                qualifiers = {"period": year["text"]}
                sources = {"period": year["source"]}
                if measure:
                    for key in ("unit", "currency"):
                        if measure.get(key):
                            qualifiers[key], sources[key] = measure[key], measure["sources"][key]
                if inline["note"]:
                    qualifiers["note"], sources["note"] = inline["note"]["text"], inline["note"]["source"]
                first_edge = len(self.data["relations"])
                fact = self.fact(inline["metric"]["text"], value["text"], value["source"], subject="",
                    inherit_qualifiers=False, qualifiers=qualifiers, qualifier_sources=sources,
                    record_id="list:" + self.source_key(source),
                    identity_facets={"group": [g["text"].rstrip(':：') for g in inline["groups"]]} if inline["groups"] else {},
                    scope=[inline["scope"]["text"]], attribute_source=inline["metric"]["source"])
                fact["qualifier_provenance"].update({key: {"text": qualifiers[key], "source": copy.deepcopy(origin),
                    "level": "field_inline"} for key, origin in sources.items() if key in qualifiers})
                fact["value_source"] = copy.deepcopy((measure or {}).get("sources", {}).get("value", value["source"]))
                fact["qualifier_sources"] = copy.deepcopy(sources)
                fact["printed_table_title"] = inline["title_proof"]
                if inline["groups"]:
                    fact["row_evidence"] = [{**g, "role": "row_group"} for g in inline["groups"]]
                for edge in self.data["relations"][first_edge:]:
                    edge["printed_table_title"] = inline["title_proof"]
            return
        if self.source_key(source) in self.public_unit_captions:
            self.data["syntax"][-1]["semantic_role"] = "unit_declaration"
            self.literal(text, source, "unit")
            return
        if self.source_key(source) in self.list_qualifier_rows:
            for name, value, label_source, value_source in _pair_sources(text, source):
                self.literal(name, label_source, "label")
                self.literal(value, value_source, "qualifier")
            return
        if kind == 'text' and not parents and re.search(r'(?:各|每)(?:年|期)(?:分别|分別)?列', text):
            from .record_ast import read_record_unit_declaration

            declaration = read_record_unit_declaration(text, source)
            if declaration and declaration['labels']:
                # The record AST applies this declaration to the matching
                # period columns, including rows nested within that list.
                # The column inventory is itself part of the printed caption.
                self.clear_heading_state()
                self.data['syntax'][-1]['declared_period_columns'] = declaration
                self.literal(text, source)
                return
        if kind == 'heading' and self.heading_stack and self.heading_stack[-1][1] == text:
            self.data['syntax'][-1]['heading_level'] = self.heading_stack[-1][0]
        if kind == 'heading' and _pairs(text) and not all(QUALIFIER.fullmatch(key) for key, _ in _pairs(text)):
            self.literal(text, source, 'heading')
            if len(self.headings) > 1:
                self.relation('heading_parent', self.headings[-2], self.headings[-1], source)
                self.data['relations'][-1]['required_scope'] = list(self.headings)
            return
        declaration = read_enumeration_intro(text, source, scope=self.headings) if kind not in {
            "heading", "image", "image_caption", "table_caption"} else {"matched": False}
        if declaration["matched"]:
            self.unresolved_unit_boundary(text, source, kind, list(parents or []))
            self.qualifiers, self.qualifier_levels, self.qualifier_evidence = {}, {}, {}
            self.compact_schema, self.series_context = None, None
            self.subject, self.identity_facets, self.record_id = "", {}, None
            self.data["syntax"][-1].update(semantic_role="enumeration_declaration", enumeration_declaration=declaration)
            self.literal(text, source)
            return
        if kind == 'text' and not parents and self.qualifier_levels.get('unit') == 'caption_shared':
            if (re.fullmatch(r'[^：:。；;]{2,70}[:：]', text) and len(self.data['syntax']) >= 2
                    and self.data['syntax'][-2]['kind'] in {'item', 'list_item', 'parent_label'}
                    and re.match(r'(?:合|[总總])[计計][;；]',self.data['syntax'][-2]['text'])):
                self.end_caption_measurements(kind, text, source, 'new_list_introduction_after_total')
            note = re.fullmatch(r'(?:[注註]|附[注註])\s*[:：]\s*(.+)', text)
            if (note and len(self.data['syntax']) >= 2 and self.data['syntax'][-2]['kind'] in {'item', 'parent_label'}
                    and not self.data['syntax'][-1].get('syntax_evidence', {}).get('list_span')):
                self.end_caption_measurements(kind, text, source, 'separate_note_after_a_printed_list')
            elif note and _CITED_DEFINITION.fullmatch(note[1]):
                self.end_caption_measurements(kind, text, source, 'printed_definition_cites_an_independent_reference')
        summary = read_financial_summary_intro(text, source, scope=self.headings) if kind == 'text' else None
        if summary:
            self.literal(summary['prefix'], summary['prefix_source'])
            start = summary['cue_source']['text_span'][0] - source.get('text_span', [0])[0]
            self.literal(text[start:], summary['cue_source'], 'label')
            self.narrative(summary['reading'], summary['prefix_source'])
            self.data['syntax'][-1]['semantic_propositions_complete'] = True
            return
        if cutoff := self.dated_measure_captions.get(self.source_key(source)):
            self.end_caption_measurements(kind, text, source, 'new_measure_and_cutoff_declaration')
            self.compact_projection(cutoff, text, source)
            self.data['syntax'][-1].update(semantic_role='qualifier_declaration', qualifier_caption=copy.deepcopy(cutoff))
            return
        if _CAPTION_WITH_UNIT.fullmatch(text):
            context = read_series_context(text, source, scope=self.headings)
            if context.get('caption'):
                self.series_context = context
                self.compact_schema = None
                self.ingest(context)
                self.compact_projection(context, text, source)
                self.data['syntax'][-1].update(semantic_role='qualifier_declaration', qualifier_caption=copy.deepcopy(context))
                for key, value in context['qualifiers'].items():
                    self.qualifiers[key] = value
                    self.qualifier_levels[key] = 'caption_shared'
                    self.qualifier_evidence[key] = {'text': value, 'source': copy.deepcopy(context['qualifier_sources'][key]), 'level': 'caption_shared'}
                return
        if (self.candidate and not parents and (kind in {'item', 'list_item'} or syntax_evidence.get('kind') == 'item'
                and syntax_evidence.get('list_span') and syntax_evidence.get('item_source') == source
                and syntax_evidence.get('item_text') == text)):
            from .record_ast import read_axis_record

            if record := read_axis_record(text, source):
                self.data['syntax'][-1]['printed_axis_record'] = True
                self.literal(text, source)
                self.printed_axis_fields(record)
                return
        body = (plan_field_body(text, source) if not syntax_evidence.get("glossary_definition")
                and kind not in {"heading", "parent_label", "image", "image_caption", "table_caption"} else None)
        if body:
            self.end_financial_unit_scope(text, source, kind, list(parents or []))
            self.literal(body["label"], body["label_source"], "label")
            self.data["syntax"].append({"kind": "field_body", "text": body["body"], "source": body["body_source"],
                "scope": list(self.headings), "parents": list(parents or []),
                "field_container_source": {**copy.deepcopy(source), "text_span": [
                    source.get("text_span", [0])[0], source.get("text_span", [0])[0] + len(text)]},
                "parent_evidence": copy.deepcopy(parent_evidence or []),
                "syntax_evidence": copy.deepcopy(syntax_evidence or {}),
                "printed_label": body["label"], "label_source": copy.deepcopy(body["label_source"])})
            self.literal(body["body"], body["body_source"])
            self.text_projections.append({"atoms": [], "complete": True, "controls": body["controls"]})
            return
        identity = next((fact for fact in reversed(self.data["business"])
                         if fact["role"] == "identity" and fact["value"] == self.subject), None)
        record_parents = []
        financial_parents = []
        for depth, parent in enumerate(parents or []):
            declared = next((p for p in parent_evidence or [] if p['text'] == parent), None)
            candidates = [p for p in self.data['syntax'][:-1] if p['text'] == parent and p.get('kind') == 'parent_label'
                          and p.get('parents', []) == list(parents or [])[:depth] and p.get('scope') == self.headings]
            if declared:
                candidates = [p for p in candidates if self.source_key(p['source']) == self.source_key(declared['source'])]
            else:
                candidates = [p for p in candidates if p.get('syntax_evidence', {}).get('list_span')
                              and p['syntax_evidence']['list_span'] == syntax_evidence.get('list_span')
                              and p['syntax_evidence'].get('list_stream') == syntax_evidence.get('list_stream')]
            record_parents.append({'text': parent, 'source': copy.deepcopy(candidates[-1]['source'])} if candidates else parent)
            owner = candidates[-1] if candidates else None
            if owner is None and not declared and not syntax_evidence.get('list_span') and syntax_evidence.get('kind') in {'item', 'list_item'}:
                # Some source streams declare ancestry per item, without a list span.
                # Only the still-open item at this depth can own the field.
                for prior in reversed(self.data['syntax'][:-1]):
                    syntax = prior.get('syntax_evidence', {})
                    if (syntax.get('kind') not in {'item', 'list_item'} or syntax.get('list_span')
                            or syntax.get('list_stream') != syntax_evidence.get('list_stream') or prior.get('scope') != self.headings):
                        break
                    if len(prior.get('parents', [])) <= depth:
                        if prior['kind'] == 'parent_label' and prior['text'] == parent and prior.get('parents', []) == list(parents)[:depth]:
                            owner = prior
                        break
            financial_parents.append({'text': parent, 'source': owner['source'],
                'financial_group_context': owner.get('financial_group_context')} if owner else {'text': parent})
        scoped = self.scoped_record_qualifiers.get(self.source_key(source), {})
        record = (read_labelled_record(text, source, scope=self.headings, parents=record_parents,
            definition_context=definition_list_subject(self.data['syntax']),
            series_context=self.grouped_series_contexts.get(self.source_key(source), self.series_context),
            qualifiers={**self.qualifiers, **{k: p['text'] for k, p in scoped.items()}},
            qualifier_sources={k: p['source'] for k, p in {**self.qualifier_evidence, **scoped}.items()})
                  if self.compact_schema is None else {'matched': False})
        if record['matched']:
            self.ingest(record, series=True, record_source=source)
            projection = project_header_path_text(record)
            for atom in projection['atoms']:
                atom.update(continuity_segment=self.continuity_segment, scope=list(self.headings))
            self.text_projections.append(projection)
            self.data['syntax'][-1]['semantic_role'] = 'labelled_data_record'
            return
        from .field_sequence_requirements import dated_column_default

        amount_columns = dated_column_default(self.data['syntax']) if re.search(r'[;；]', text) else None
        field_sequence = read_field_sequence_requirements(text, source, scope=self.headings, amount_columns=amount_columns,
            peer_schema=self.peer_columns.get(self.source_key(source)),
            subject=self.subject, subject_source=identity.get("source") if identity else None,
            qualifiers=self.qualifiers, qualifier_sources={key: proof["source"] for key, proof in self.qualifier_evidence.items()},
            identity_facets=self.identity_facets, record_id=self.record_id)
        if field_sequence["matched"]:
            if field_sequence.get('amount_column_axes'):
                self.data['syntax'][-1]['amount_column_axes'] = field_sequence['amount_column_axes']
            self.ingest(field_sequence, record_source=source)
            projection = project_header_path_text(field_sequence)
            for atom in projection["atoms"]:
                atom.update(continuity_segment=self.continuity_segment, scope=list(self.headings))
            self.text_projections.append(projection)
            return
        if re.search(r"续表|續表|\btable\s+continued\b|\bcontinued\s+table\b", text, re.I):
            self.block("cross_page_relation_interpretation_unsupported", source, text=text)
        financial_context = read_financial_group_context(text, source, kind=kind,
            heading=self.financial_heading(), parents=financial_parents, unit=self.qualifier_evidence.get("unit"))
        if kind == "parent_label" and financial_context["matched"]:
            self.data["syntax"][-1].update(semantic_role="financial_statement_classification",
                                           financial_group_context=copy.deepcopy(financial_context))
            self.data.setdefault("financial_group_contexts", []).append(copy.deepcopy(financial_context))
            self.literal(text, source, "locator")
            return
        unbound_parents = []
        for parent in parents or []:
            parent_pairs = _pairs(parent)
            if not financial_context["matched"] and (not parent_pairs or any(not (IDENTITY.fullmatch(key) or QUALIFIER.fullmatch(key))
                                       for key, _ in parent_pairs)):
                actual = next((item for item in reversed(self.data["syntax"][:-1]) if item["text"] == parent), None)
                self.block("list_group_scope_interpretation_unsupported", source, parent=parent,
                           parent_source=copy.deepcopy(actual["source"]) if actual else None)
                unbound_parents.append(self.data["blockers"][-1])
        schema = read_compact_schema(text, source, qualifiers=self.qualifiers)
        if schema["matched"]:
            self.compact_schema = schema.get("schema")
            if self.compact_schema:
                self.data.setdefault("compact_schemas", []).append({"text": text, "schema": copy.deepcopy(self.compact_schema)})
                if "compact_column_binding" not in self.data.setdefault("required_matcher_features", []):
                    self.data["required_matcher_features"].append("compact_column_binding")
            self.ingest(schema)
            self.compact_projection(schema, text, source)
            return
        if (kind in {'item', 'list_item'} or syntax_evidence.get('kind') == 'item'
                and syntax_evidence.get('list_span') and syntax_evidence.get('item_source') == source
                and syntax_evidence.get('item_text') == text):
            from .record_ast import read_explicit_column_record

            if record := read_explicit_column_record(text, source):
                self.data['syntax'][-1].update(kind='item', explicit_column_record=True)
                self.literal(text, source)
                self.printed_column_fields(record)
                return
        header_path = read_header_path_requirements(text, source, scope=self.headings)
        if header_path["matched"]:
            self.ingest(header_path, record_source=source)
            projection = project_header_path_text(header_path)
            for atom in projection["atoms"]:
                atom.update(continuity_segment=self.continuity_segment, scope=list(self.headings))
            self.text_projections.append(projection)
            return
        inline_identifiers = (_inline_identifier_pairs(text) if self.candidate
                              and kind in {"text", "item", "list_item", "header", "page_header"} else [])
        pairs = inline_identifiers or _pairs(text)
        if (kind == 'text' and not parents and len(pairs) == 1 and source_credit_label(pairs[0][0])
                and pairs[0][1].strip() and len(self.data['syntax']) >= 2
                and self.data['syntax'][-2]['kind'] in {'item', 'list_item', 'table'}):
            self.end_caption_measurements(kind, text, source, 'printed_source_credit_after_records')
        preambles = [key for key, _value in pairs if not (IDENTITY.fullmatch(key) or QUALIFIER.fullmatch(key))
                     and CLAUSAL_LABEL.search(key)]
        if preambles:
            # A declarative clause before a colon is itself asserted content,
            # not an answer-bearing field name for a later supported clause.
            self.literal(text, source)
            self.data["syntax"][-1]["unresolved_prose_preamble"] = True
            self.block("business_preamble_interpretation_unsupported", source, text=text, layers=["L", "B"],
                       policy="preamble_and_enumeration_require_interpretation_not_retrieval_identity")
            self.data.setdefault("pending_requirements", []).append({"text": text, "source": copy.deepcopy(source),
                "reason": "business_preamble_interpretation_unsupported"})
            return
        named_units = (kind == 'text' and len(pairs) >= 2 and
                       all(re.fullmatch(r'[^;；:：。\d]{1,60}(?:單位|单位)', k) for k, _ in pairs))
        if named_units or (re.match(r"^(?:截至|於|于|(?:19|20)\d{2}年|(?:金[額额]|[货貨][币幣])?(?:單位|单位)|Units?|本年\s*[:：]|上年\s*[:：])", text, re.I)
                and not (pairs and all(QUALIFIER.fullmatch(key) for key, _ in pairs))):
            context = read_series_context(text, source, scope=self.headings)
            if context["matched"] and (not named_units or context['attribute_units'] and not context['blockers']):
                # A fresh reporting year and unit introduce a new table period.
                if ('period' in context['qualifiers'] and 'unit' in context['qualifiers']
                        and not context['blockers'] and self.qualifier_levels.get('period_basis') == 'caption_shared'):
                    for mapping in (self.qualifiers, self.qualifier_levels, self.qualifier_evidence):
                        mapping.pop('period_basis', None)
                if self.compact_schema and set(context['qualifiers']) == {'period_basis'}:
                    self.qualifiers.clear()
                    self.qualifier_levels.clear()
                    self.qualifier_evidence.clear()
                self.series_context = context
                self.compact_schema = None
                self.ingest(context)
                self.compact_projection(context, text, source)
                for key, value in context["qualifiers"].items():
                    self.qualifiers[key] = value
                    self.qualifier_levels[key] = "caption_shared"
                    self.qualifier_evidence[key] = {"text": value, "source": copy.deepcopy(context["qualifier_sources"][key]),
                                                    "level": "caption_shared"}
                return
        if not pairs and kind != "parent_label":
            self.end_financial_unit_scope(text, source, kind, list(parents or []))
        if self.compact_schema and kind == "parent_label" and not _pairs(text):
            self.open_record(source)
            self.literal(text, source, "locator")
            return
        parent_declarations = []
        for parent in parents or []:
            actual = next((item for item in reversed(self.data["syntax"][:-1]) if item["text"] == parent), None)
            parent_declarations.append({"text": parent, "source": copy.deepcopy(actual["source"])} if actual else parent)
        compact = read_compact_requirements(text, source, schema=self.compact_schema,
                                            parents=parent_declarations, subject=self.subject,
                                            qualifiers=self.qualifiers, identity_facets=self.identity_facets)
        if (not compact["facts"] and self.compact_schema is None
                and not (pairs and all(QUALIFIER.fullmatch(key) or IDENTITY.fullmatch(key) for key, _ in pairs))):
            series_parents = printed_list_ancestors(self.data['syntax'], len(self.data['syntax']) - 1) or financial_parents
            row_context = self.grouped_series_contexts.get(self.source_key(source), self.series_context)
            series = read_series_requirements(text, source, context=row_context, subject=self.subject,
                peer_change=self.change_column_peers.get(self.source_key(source)),
                note_marks=self.series_note_marks.get(self.source_key(source)),
                parents=parents or [], parent_declarations=series_parents,
                subject_source=identity.get("source") if identity else None, qualifiers=self.qualifiers,
                qualifier_sources={key: proof["source"] for key, proof in self.qualifier_evidence.items()},
                identity_facets=self.identity_facets, scope=self.headings)
            if series["matched"] and (series["facts"] or not compact["matched"]):
                if series.get("series_membership"):
                    ancestors = [p["source"] for p in series["series_membership"]["ancestors"]]
                    self.data["blockers"] = [issue for issue in self.data["blockers"] if not (
                        issue.get("reason") == "list_group_scope_interpretation_unsupported" and issue.get("source") == source
                        and issue.get("parent_source") in ancestors)]
                attribution_context = read_financial_attribution_context(series, heading=self.financial_heading(),
                    syntax=self.data["syntax"], pending=self.data.get("pending_requirements", []), parents=financial_parents)
                if attribution_context["matched"]:
                    unit_proof = attribution_context["unit"]
                    self.qualifiers["unit"] = unit_proof["text"]
                    self.qualifier_levels["unit"] = "caption_shared"
                    self.qualifier_evidence["unit"] = copy.deepcopy(unit_proof)
                    restored_context = attribution_context.get('series_context')
                    if restored_context:
                        self.series_context = restored_context
                        for key, value in restored_context['qualifiers'].items():
                            self.qualifiers[key] = value
                            self.qualifier_levels[key] = 'caption_shared'
                            self.qualifier_evidence[key] = {'text': value, 'source': copy.deepcopy(restored_context['qualifier_sources'][key]),
                                                            'level': 'caption_shared'}
                    series = read_series_requirements(text, source, context=self.series_context, subject=self.subject,
                        note_marks=self.series_note_marks.get(self.source_key(source)),
                        parents=parents or [], parent_declarations=series_parents,
                        subject_source=identity.get("source") if identity else None, qualifiers=self.qualifiers,
                        qualifier_sources={key: proof["source"] for key, proof in self.qualifier_evidence.items()},
                        identity_facets=self.identity_facets, scope=self.headings)
                    for collection in ("blockers", "pending_requirements"):
                        self.data[collection] = [issue for issue in self.data.get(collection, []) if not (
                            issue.get("reason") == "unit_scope_boundary_unresolved"
                            and issue.get("boundary") == attribution_context["boundary"]
                            and issue.get("source") == attribution_context["pending_source"])]
                    self.data.setdefault("financial_attribution_contexts", []).append(copy.deepcopy(attribution_context))
                    financial_context = attribution_context["outer_group_context"]
                    if financial_context["matched"]:
                        proven_parents = {self.source_key(row["source"]) for row in financial_context["row_evidence"]}
                        bound_sources = {self.source_key(source), self.source_key(attribution_context["boundary"]["source"])}
                        self.data["blockers"] = [issue for issue in self.data["blockers"] if not (
                            issue.get("reason") == "list_group_scope_interpretation_unsupported"
                            and self.source_key(issue.get("source", {})) in bound_sources
                            and self.source_key(issue.get("parent_source") or {}) in proven_parents)]
                bind_financial_group_facts(series, financial_context)
                list_path = []
                if (unbound_parents and not financial_context['matched'] and not series.get('parent_bindings')
                        and not series.get('series_membership') and not series['blockers'] and series['facts']
                        and all(not f.get('row_evidence') and self.source_key(f['source']) == self.source_key(source)
                                for f in series['facts'])
                        and len({f['qualifiers']['period'] for f in series['facts']
                                 if isinstance(f.get('role_basis'), dict) and f['role_basis'].get('period_selector')
                                 and f['qualifiers'].get('period')}) >= 2):
                    list_path = printed_list_ancestors(self.data['syntax'], len(self.data['syntax']) - 1)
                    if any(re.search(r'\d|[:：]\s*\S', row['text']) for row in list_path):
                        # A parent's own amounts, dates or notes are not a
                        # business group. Dated parents use the series reader.
                        list_path = []
                    for fact in series['facts']:
                        if list_path:
                            fact['row_evidence'] = copy.deepcopy(list_path)
                            fact.setdefault('identity_facets', {})['list_parents'] = [r['text'] for r in list_path]
                start = len(self.data['business'])
                self.ingest(series, series=True, record_source=source)
                if list_path:
                    self.data['syntax'][-1]['dated_list_field_ids'] = [f['id'] for f in self.data['business'][start:]]
                if series.get("parent_bindings"):
                    for binding in series["parent_bindings"]:
                        parent = binding["parent"]
                        parent_key = self.source_key(parent["source"])
                        self.data["text"] = [atom for atom in self.data["text"] if not (
                            self.source_key(atom["source"]) == parent_key
                            and atom["text"].rstrip(":：").strip() == parent["text"])]
                        for syntax in self.data["syntax"]:
                            if self.source_key(syntax["source"]) == parent_key and syntax["text"].rstrip(":：").strip() == parent["text"]:
                                syntax["semantic_role"] = "metric_declaration"
                        self.data["blockers"] = [issue for issue in self.data["blockers"] if not (
                            issue["reason"] == "list_group_scope_interpretation_unsupported" and issue.get("parent_source")
                            and self.source_key(issue["parent_source"]) == parent_key)]
                    projection = project_header_path_text(series)
                    for atom in projection["atoms"]:
                        atom.update(continuity_segment=self.continuity_segment, scope=list(self.headings))
                    self.text_projections.append(projection)
                    self.data.setdefault("parent_bindings", []).extend(copy.deepcopy(series["parent_bindings"]))
                else:
                    self.compact_projection(series, text, source)
                return
        if compact["matched"]:
            for declaration in compact.get("metric_declarations", []):
                parent_key = self.source_key(declaration["parent_source"])
                self.data["text"] = [atom for atom in self.data["text"] if self.source_key(atom["source"]) != parent_key]
                removed = {fact["id"] for fact in self.data["business"] if self.source_key(fact["source"]) == parent_key
                           and re.fullmatch(r"Metric|指标|指標", fact["attribute"], re.I)}
                self.data["business"] = [fact for fact in self.data["business"] if fact["id"] not in removed]
                self.data["relations"] = [edge for edge in self.data["relations"] if edge.get("fact_id") not in removed]
                self.data["blockers"] = [blocker for blocker in self.data["blockers"] if not (
                    blocker["reason"] == "list_group_scope_interpretation_unsupported"
                    and blocker.get("parent_source") and self.source_key(blocker["parent_source"]) == parent_key)]
                self.text_projections.append(project_metric_declaration(declaration))
                for item in self.data["syntax"]:
                    if self.source_key(item["source"]) == parent_key:
                        item["semantic_role"] = "metric_declaration"
            # Only actual parent declarations consumed by the record grammar
            # establish roles. An unmatched or source-less parent stays pending.
            parent_proofs = [*compact.get("scope", {}).get("labels", []),
                             *compact.get("scope", {}).get("evidence", []),
                             *(proof for fact in compact.get("facts", []) for proof in fact.get("row_evidence", []))]
            proven_sources = {self.source_key(proof["source"]) for proof in parent_proofs
                              if proof.get("source") and proof["source"].get("location") != "declared_parent_text"}
            self.data["blockers"] = [blocker for blocker in self.data["blockers"] if not (
                compact.get("facts") and blocker["reason"] == "list_group_scope_interpretation_unsupported"
                and blocker.get("parent_source") and self.source_key(blocker["parent_source"]) in proven_sources)]
            record_source = compact.get("record_source", source)
            for parent in reversed(parents or []) if not compact.get("record_source") else []:
                if QUALIFIER.fullmatch(parent.split(":", 1)[0].strip()):
                    continue
                matching = [item for item in self.data["syntax"][:-1] if item["text"] == parent]
                if matching:
                    record_source = matching[-1]["source"]
                    break
            self.ingest(compact, compact=True, record_source=record_source)
            self.compact_projection(compact, text, source)
            return
        compound_series = _compound_metric_series(text, source)
        if compound_series is not None:
            self.literal(text, source)
            self.data["syntax"][-1]["unresolved_business_prose"] = True
            self.data["blockers"].append(copy.deepcopy(compound_series))
            self.data.setdefault("pending_requirements", []).append(compound_series)
            return
        if not pairs and UNBOUND_NUMBERS.fullmatch(text):
            self.literal(text, source, "unbound_numeric")
            self.data.setdefault("candidate_issues", []).append({"category": "unadjudicated_extra_content",
                "reason": "unbound_numeric_text", "text": text, "source": copy.deepcopy(source),
                "evidence": "printed_numbers_without_a_declared_attribute_or_data_binding"})
            return
        if kind not in {"heading", "parent_label"}:
            entity = read_entity_requirements(text, source, scope=self.headings, parents=parents or [])
            if entity["matched"]:
                self.literal(text, source)
                return
        if kind not in {"heading", "parent_label"} and not (pairs and all(QUALIFIER.fullmatch(key) for key, _ in pairs)):
            label = pairs[0][0] if len(pairs) == 1 and not IDENTITY.fullmatch(pairs[0][0]) else None
            logical = read_prose_requirements(text, source, label=label, parents=parents or [], scope=self.headings)
            if logical["matched"]:
                if label and re.match(r"\s*" + re.escape(label) + r"\s*[:：]", text):
                    key, body, key_source, body_source = _pair_sources(text, source)[0]
                    self.literal(key, key_source, "label")
                    self.literal(body, body_source)
                    start, end = key_source["text_span"][1], body_source["text_span"][0]
                    self.text_projections.append({"atoms": [], "complete": True, "controls": [{
                        "text": text[start:end], "source": {**copy.deepcopy(source), "text_span": [start, end]},
                        "reason": "explicit_field_delimiter"}]})
                else:
                    self.literal(text, source)
                # Splitting this paragraph into literal sentences later must
                # not discard an asserted clause the full reader could not
                # interpret beside a supported modal statement.
                for blocker in logical["blockers"]:
                    if blocker["reason"] == "prose_clause_semantics_unsupported":
                        self.data["blockers"].append(copy.deepcopy(blocker))
                        self.data.setdefault("pending_requirements", []).append(copy.deepcopy(blocker))
                # Interpret once after legitimate source fragments have been
                # read continuously, so a native block boundary cannot drop
                # the subject, modal, condition or exception from B.
                return
        pair_sources = _pair_sources(text, source, pairs)
        record_axes = list_record_axes(pair_sources) if (syntax_evidence or {}).get('kind') in {'item', 'list_item'} else {}
        from .business_labels import contact_channel, contact_office
        channels = [contact_channel(p[0]) for p in pair_sources[1:]]
        contact = (pair_sources[0] if len(set(channels)) >= 2 and all(channels)
                   and (syntax_evidence or {}).get('kind') in {'item', 'list_item'}
                   and contact_office(pair_sources[0][0]) and pair_sources[0][1].strip() else None)
        # A named category such as "有限售条件股份" is itself checked in full,
        # and identifies its sibling fields. An actual conditional clause in
        # another field must still go through the prose reader.
        nominal_keys = {(axis['label'], axis['text']) for axis in record_axes.values()
                        if axis['role'] == 'category' and [m[0] for m in LOGICAL.finditer(axis['text'])] == ['条件']
                        and re.fullmatch(r'[\w、.（）() -]+', axis['text'])}
        opaque = [(key, value) for key, value in pairs if not (IDENTITY.fullmatch(key) or QUALIFIER.fullmatch(key))
                  and (re.search(r"[。！？!?]", key) or LOGICAL.search(value) and (key, value) not in nominal_keys)]
        if opaque:
            self.literal(text, source)
            self.block("business_clause_interpretation_unsupported", source, text=text, layers=["B"],
                       candidate_field_labels=[key for key, _ in opaque],
                       policy="unread_assertions_cannot_be_retrieval_labels_or_one_opaque_metric")
            self.data.setdefault("pending_requirements", []).append({"text": text, "source": copy.deepcopy(source),
                                                                     "reason": "business_clause_interpretation_unsupported"})
            return
        if not pairs:
            self.unresolved_unit_boundary(text, source, kind, list(parents or []))
            self.qualifiers = {}
            self.qualifier_levels = {}
            self.qualifier_evidence = {}
            self.series_context = None
        if pairs and not all(is_ordinary_scalar_field(key, value) for key, value in pairs) and (re.search(r"(?:19|20)\d{2}年[^;；]*[、][^;；]*[;；]", text)
                      or re.search(r"[:：]\s*(?:19|20)\d{2}\s*[:：]", text)):
            self.block("compact_multi_metric_requirement_unsupported", source, text=text)
        if pairs:
            # Identity is independent of formatting and never a numeric parent.
            list_rows = []
            if unbound_parents and all(value and not QUALIFIER.fullmatch(key)
                                       and (len(pairs) == 1 or not IDENTITY.fullmatch(key)) for key, value in pairs):
                list_rows = printed_list_ancestors(self.data['syntax'], len(self.data['syntax']) - 1)
            list_fields = []
            for key, value in pairs:
                if PRIMARY.fullmatch(key) and value:
                    self.identity_attribute(key, value)
            for key, value in pairs:
                if IDENTITY.fullmatch(key) and not PRIMARY.fullmatch(key):
                    self.identity_attribute(key, value)
            for parent in parents or []:
                for key, value in _pairs(parent):
                    if PRIMARY.fullmatch(key) and value and self.subject != value:
                        self.identity_attribute(key, value)
                    elif IDENTITY.fullmatch(key) and not PRIMARY.fullmatch(key):
                        self.identity_attribute(key, value)
                    if QUALIFIER.fullmatch(key):
                        self.declare_qualifier(_qualifier_key(key), value, source, record=bool(self.subject))
            # Qualifiers in a record apply to its independent sibling facts,
            # regardless of serialization order.
            for key, value, _key_source, value_source in pair_sources:
                if QUALIFIER.fullmatch(key):
                    self.declare_qualifier(_qualifier_key(key), value, value_source,
                                          record=bool(self.subject) or any(not QUALIFIER.fullmatch(k) for k, _ in pairs))
            for index, (key, value, key_source, value_source) in enumerate(pair_sources):
                header = read_measurement_label(key, key_source)
                if not value:
                    # An empty field is an actual printed label, not a
                    # key/value serialization. Keep its terminal delimiter in
                    # T; it cannot disappear merely because PAIR matched it.
                    offset = source.get("text_span", [0])[0]
                    start, end = key_source["text_span"][0], value_source["text_span"][0]
                    self.literal(text[start - offset:end - offset],
                                 {**copy.deepcopy(key_source), "text_span": [start, end]}, "label")
                elif not IDENTITY.fullmatch(key) and header["matched"]:
                    self.literal(header["label"], header["sources"]["label"], "label")
                    self.literal(header["unit"], header["sources"]["unit"], "unit")
                else:
                    self.literal(key, key_source, "label")
                unit_declaration = _printed_unit_declaration(value, value_source) if QUALIFIER.fullmatch(key) and _qualifier_key(key) == "unit" else None
                measurement = read_measurement_literal(value, value_source)
                if unit_declaration and unit_declaration["matched"]:
                    self.literal(unit_declaration["unit"], unit_declaration["sources"]["unit"], "value")
                    if unit_declaration["controls"]:
                        self.text_projections.append({"atoms": [], "controls": unit_declaration["controls"], "complete": True})
                elif not IDENTITY.fullmatch(key) and measurement["matched"] and measurement["unit"]:
                    self.literal(measurement["value"], measurement["sources"]["value"], "value")
                    self.literal(measurement["unit"], measurement["sources"]["unit"], "unit")
                elif value:
                    self.literal(value, value_source, "value")
                if len(pair_sources) > 1:
                    start = value_source['text_span'][1]
                    offset = source.get('text_span', [0])[0]
                    end = (pair_sources[index + 1][2]['text_span'][0] if index + 1 < len(pair_sources)
                           else offset + len(text))
                    gap = text[start - offset:end - offset]
                    if punctuation := re.fullmatch(r'\s*([,，.。])\s*', gap):
                        a, b = punctuation.span(1)
                        self.literal(punctuation[1], {**source, 'text_span': [start + a, start + b]}, 'punctuation')
                if QUALIFIER.fullmatch(key):
                    pass  # The source-bound declaration above already stored its complete token.
                elif value:
                    facets = copy.deepcopy(self.identity_facets)
                    if financial_context["matched"]:
                        facets["group"] = copy.deepcopy(financial_context["group_path"])
                    elif list_rows:
                        facets['list_parents'] = [r['text'] for r in list_rows]
                    fact = self.fact(key, value, value_source, attribute_source=key_source, identity_facets=facets,
                                     record_axis=record_axes.get(key), record_id=self.record_id_for(source) if contact else None,
                                     subject=(contact[0] if index else '') if contact else None,
                                     inherit_qualifiers=not contact)
                    if inline_identifiers:
                        fact.setdefault('raw_value', value)
                        fact.setdefault('value_source', value_source)
                    if contact and index:
                        fact['subject_source'] = copy.deepcopy(contact[2])
                    if list_rows:
                        fact['row_evidence'] = copy.deepcopy(list_rows)
                        list_fields.append(fact['id'])
                    if financial_context["matched"]:
                        if fact["role"] == "identity":
                            binding: dict[str, Any] = {"facts": [fact]}
                            bind_financial_group_facts(binding, financial_context)
                            self.data["blockers"].extend(binding.get("blockers", []))
                            self.data.setdefault("pending_requirements", []).extend(binding.get("pending_requirements", []))
                        else:
                            fact["row_evidence"] = copy.deepcopy(financial_context["row_evidence"])
                            fact["role_basis"] = {"financial_group_context": copy.deepcopy(financial_context)}
                elif kind != "parent_label":
                    # A colon alone is a scope label, not an empty fact.
                    pass
            if list_fields:
                self.data['syntax'][-1]['list_field_ids'] = list_fields
                for issue in unbound_parents:
                    matches = [r['source'] for r in list_rows if r['text'] == issue['parent']]
                    if len(matches) == 1:
                        issue['parent_source'] = copy.deepcopy(matches[0])
            return
        self.literal(text, source, "heading" if kind == "heading" else "literal")
        if kind == "heading" and len(self.headings) > 1:
            self.relation("heading_parent", self.headings[-2], self.headings[-1], source)
            self.data["relations"][-1]["required_scope"] = list(self.headings)
        # Prose is interpreted after legal source fragments are joined. Its
        # business disposition must not depend on a keyword or digit hit.
        if parents:
            # Numeric sibling properties never become parent properties.
            labels = [p for p in parents if not _pairs(p) or any(IDENTITY.fullmatch(k) for k, _ in _pairs(p))]
            if labels:
                self.relation("list_membership", labels[-1], {"text": text}, source)

    def table(self, cells: list[dict[str, Any]], source: dict[str, Any], *, reading=None, header_only=False) -> None:
        self.continuity_segment += 1
        previous = self.data['syntax'][-1] if self.data['syntax'] else None
        title = (previous if previous and previous['kind'] == 'heading' and self.headings[-1:] == [previous['text']]
                 and previous['source'].get('page') == source.get('page') else None)
        self.data['syntax'].append({'kind': 'table', 'text': '', 'source': copy.deepcopy(source),
                                    'scope': list(self.headings), 'parents': []})
        result = read_matrix(cells, source=source, context=tuple(self.qualifier_evidence.values()), heading=title,
                             candidate_row_units=self.candidate)
        projection = project_table_text(cells, result, source)
        if not header_only:
            comparison = result
            if self.candidate:
                from .matrix_evidence import participant_header
                from .table_readback import logical_cells

                if reading:
                    comparison = read_matrix(logical_cells(reading), source=source, context=reading["context"],
                                             candidate_row_units=True, printed_participants=True)
                elif any(participant_header(cell.get("text") or "") for cell in cells):
                    comparison = read_matrix(cells, source=source, context=tuple(self.qualifier_evidence.values()),
                                             heading=title, candidate_row_units=True, printed_participants=True)
            self.ingest(comparison)
        for atom in projection["atoms"]:
            atom.update(continuity_segment=self.continuity_segment, scope=list(self.headings))
        self.text_projections.append(projection)
        # The caption supplied to read_matrix belongs to this physical table.
        # A subsequent table or record needs its own printed declaration.
        self.clear_heading_state()
        self.record_start = len(self.data["business"])



def _signature_fields(units):
    """Keep dates and printed names following an explicit signature-page declaration local."""
    from .lexical_content import signer_name
    from .period_evidence import calendar_date

    fields, declaration = {}, None
    for item in units:
        text, source = item['text'].strip(), item['source']
        marker = re.fullmatch(r'[（(]本[页頁][无無]正文[，,][为為]《[^》]+》之(?P<signer>[^。；;\n]{1,44}?)[签簽](?:章|署|字)[页頁][）)]', text)
        if marker:
            offset = source.get('text_span', [0])[0] + len(item['text']) - len(item['text'].lstrip())
            declaration = {'text': marker['signer'], 'source': {**source,
                           'text_span': [offset + marker.start('signer'), offset + marker.end('signer')]}}
            fields.setdefault(_Graph.source_key(source), []).append(('signature_declaration', declaration, source, item['text']))
        elif declaration is not None:
            if source.get('page') != declaration['source'].get('page') or item['kind'] in {'heading', 'table', 'parent_label'}:
                declaration = None
                continue
            if item['kind'] in {'image', 'figure', 'picture', 'seal'}:
                continue
            def is_component(line):
                return calendar_date(line) or line.isascii() and line.isdigit() or signer_name(line)
            if all(is_component(line.strip()) for line in text.splitlines() if line.strip()) and text:
                fields.setdefault(_Graph.source_key(source), []).append(('signature_field', declaration, source, item['text']))
            else:
                declaration = None
    return fields


def _bind_printed_calendar_entries(graph):
    """Bind a dated event field when two consecutive entries exhibit the same source layout."""
    from itertools import groupby
    from .requirement_ast import _calendar_entry, read_content_ast

    def entries():
        for item in graph.data['syntax']:
            raw, origin = item.get('text', ''), item['source']
            if item.get('kind') not in {'text', 'item', 'list_item'} or not re.match(r'\s*\d{1,2}\s+[A-Za-z]', raw):
                yield None, None
                continue
            entry = _calendar_entry(read_content_ast(raw, origin))
            if entry is None:
                yield None, None
                continue
            yield (tuple(item.get('scope', [])), tuple(item.get('parents', []))), (item, entry)

    def physical(source):
        return tuple(str(source.get(key)) for key in ('path', 'block', 'lines', 'block_lines', 'page', 'cell'))

    occupied = {physical(fact['source']) for fact in graph.data['business']}
    for context, group in groupby(entries(), key=lambda pair: pair[0]):
        if context is None:
            continue
        run = [pair[1] for pair in group]
        if len({entry['day_month'] for _, entry in run}) < 2:
            continue
        for item, entry in run:
            origin, raw = item['source'], item['text']
            if physical(origin) in occupied or entry['separator_source']:
                continue
            dates = entry['date_sources']
            label = [dates[0]['text_span'][0], dates[1]['text_span'][1]]
            value = [entry['body'][0]['source']['text_span'][0], entry['body'][-1]['source']['text_span'][1]]
            offset = origin.get('text_span', [0])[0]
            key_source = {**origin, 'text_span': label}
            value_source = {**origin, 'text_span': value, 'attribute_source': key_source}
            peer = next(other for other, ev in run if ev['day_month'] != entry['day_month'])
            fact = graph.fact(raw[label[0]-offset:label[1]-offset], raw[value[0]-offset:value[1]-offset], value_source,
                              subject='', inherit_qualifiers=False, scope=item.get('scope', []), identity_facets={},
                              record_id=graph.record_id_for(origin), attribute_source=key_source)
            fact['calendar_entry_evidence'] = {'date_sources': dates, 'event_source': value_source,
                                             'adjacent_series_source': peer['source']}


def _finish(graph: _Graph) -> dict[str, Any]:
    # A complete neighboring record cannot satisfy the declared slots of a
    # partial split record. Record identity follows its own actual locator.
    for declaration in graph.data.get("compact_schemas", []):
        schema = declaration["schema"]
        records = {}
        for fact in graph.data["business"]:
            binding = fact.get("compact_column", {})
            if binding.get("schema_source") == schema["source"]:
                records.setdefault((fact["record_id"], fact["subject"]), []).append(fact)
        for members in records.values():
            missing = [c for c in schema["columns"] if c["id"] not in {f["compact_column"]["id"] for f in members}]
            if missing:
                graph.block("compact_declared_columns_missing", members[0]["source"],
                            layers=["B", "L"], columns=copy.deepcopy(missing), record_id=members[0]["record_id"])
    graph.bind_public_list_fields()
    _bind_printed_calendar_entries(graph)
    enumerations = plan_from_syntax(graph.data["syntax"])
    graph.data["blockers"].extend(copy.deepcopy(enumerations["blockers"]))
    graph.data.setdefault("pending_requirements", []).extend(copy.deepcopy(enumerations["pending_requirements"]))
    # A shared monetary declaration inside an explicitly mixed record limits
    # its amount fields. An isolated unusual explicit field/record unit is
    # retained verbatim; generic type expectations cannot correct it.
    amount_records = {fact["record_id"] for fact in graph.data["business"] if is_amount_role(fact["attribute"])}
    removed = set()
    for fact in graph.data["business"]:
        unit = fact["qualifiers"].get("unit")
        proof = fact.get("qualifier_provenance", {}).get("unit", {})
        if (fact["record_id"] in amount_records and unit and unit_kind(unit) == "money"
                and proof.get("level") == "record_explicit" and not unit_applicable(unit, [fact["attribute"]])):
            fact["qualifiers"].pop("unit")
            if fact.get("qualifier_provenance", {}).get("currency", {}).get("derived_from") == "unit":
                fact["qualifiers"].pop("currency", None)
                fact["qualifier_provenance"]["currency"].update(
                    application="shared_amount_role_does_not_qualify_this_non_amount_field", status="not_applied")
            proof["application"] = "shared_amount_role_does_not_qualify_this_non_amount_field"
            proof["status"] = "not_applied"
            removed.add(fact["id"])
    by_fact = {fact["id"]: fact for fact in graph.data["business"]}
    graph.data["relations"] = [edge for edge in graph.data["relations"] if not
                               (edge.get("fact_id") in removed and edge["type"] == "qualifier_scope" and edge["left"]["type"]
                                not in by_fact[edge["fact_id"]]["qualifiers"])]
    for edge in graph.data["relations"]:
        if edge.get("fact_id") in removed:
            edge["right"]["qualifiers"] = copy.deepcopy(by_fact[edge["fact_id"]]["qualifiers"])
    # A trailing record Unit can backfill a previously read fact. Derive its
    # explicitly named currency only after the unit's own applicability check.
    for fact in graph.data["business"]:
        if fact["role"] == "identity" or "currency" in fact["qualifiers"]:
            continue
        proof = fact.get("qualifier_provenance", {}).get("unit", {})
        unit = read_unit_token(fact["qualifiers"].get("unit", ""), proof.get("source", fact["source"]))
        if not unit["matched"] or not unit["currency"]:
            continue
        fact["qualifiers"]["currency"] = unit["currency"]
        fact.setdefault("qualifier_sources", {})["currency"] = copy.deepcopy(unit["sources"]["currency"])
        fact.setdefault("qualifier_provenance", {})["currency"] = {
            "text": unit["currency"], "source": unit["sources"]["currency"],
            "level": proof.get("level", "explicit_unit"), "derived_from": "unit"}
        edges = [edge for edge in graph.data["relations"] if edge.get("fact_id") == fact["id"]]
        for edge in edges:
            edge["right"]["qualifiers"]["currency"] = unit["currency"]
        if edges:
            graph.relation("qualifier_scope", {"type": "currency", "text": unit["currency"]},
                           copy.deepcopy(edges[0]["right"]), unit["sources"]["currency"])
            graph.data["relations"][-1].update(fact_id=fact["id"], binding_evidence={
                "statement_source": copy.deepcopy(fact.get("statement_source", fact["source"])),
                "qualifier_source": copy.deepcopy(unit["sources"]["currency"])})
    for index, edge in enumerate(graph.data["relations"]):
        edge["id"] = f"L:{index}"
    # Stable semantic requirements; never inferred from candidate availability.
    # Delimiter labels for qualifiers are relational syntax, while their actual
    # literals remain text. Note/condition/exception labels are visible
    # content, even when their values also provide semantic qualifiers.
    # A table's schema role labels are also syntax.
    empty_context_sources = {graph.source_key(item["source"]) for item in graph.data["syntax"]
                             if re.fullmatch(r"[^:：。.!?！？;；]+[:：]", item["text"].strip())}
    graph.data["text"] = [x for x in graph.data["text"] if not
                          (x["role"] == "label" and QUALIFIER.fullmatch(x["text"])
                           and _qualifier_key(x["text"]) in {"unit", "currency", "period", "scope"}
                           and graph.source_key(x["source"]) not in empty_context_sources)]
    projection = combine_text_projections([{"atoms": graph.data["text"], "complete": True}, *graph.text_projections])
    graph.data["text"] = projection["atoms"]
    graph.data["text_projection"] = {key: copy.deepcopy(projection.get(key, [])) for key in
                                     ("origins", "aliases", "controls", "complete", "source_cells", "source_fragments")}
    fragments = graph.data["text_projection"]["source_fragments"]
    for item in graph.data["syntax"]:
        fragment = {"source": copy.deepcopy(item["source"]), "text": item["text"]}
        if item.get("semantic_role") != "toc" and fragment not in fragments:
            fragments.append(fragment)
    for blocker in projection["blockers"]:
        same = next((old for old in graph.data["blockers"] if old.get("reason") == blocker.get("reason")
                     and old.get("source") == blocker.get("source")), None)
        if same:
            same["layers"] = sorted(set(same.get("layers", ["L", "B"])) | {"T"})
        else:
            graph.data["blockers"].append({**blocker, "layers": ["T"]})
    # Read consecutive fragments of the same prose sentence in their printed
    # order. Preserve an actual word boundary. Never join numeric or field
    # atoms, and never skip intervening material.
    from .cjk_narrative_requirements import join_following_explanations

    from .prose_requirements import paragraph_sentence_anchor

    record_titles = {graph.source_key(record["title_proof"]["title"]["source"])
                     for record in graph.inline_dated_records.values()}
    note_owners = {}
    syntax_units = graph.data["syntax"]
    for prior, note in zip(syntax_units, syntax_units[1:]):
        record = graph.inline_dated_records.get(graph.source_key(prior["source"]))
        if not record or note.get("parents") or note["kind"] != "text":
            continue
        if not refers_to_this_table(note["text"]):
            continue
        proof = record["title_proof"]
        owner = {"title": proof["title"]["text"], "title_source": proof["title"]["source"],
                 "table_source": prior["source"], "note_source": note["source"],
                 "method": "following_note_names_this_table_after_scoped_record_list"}
        note["scope"], note["table_note_owner"] = [owner["title"]], owner
        note_owners[graph.source_key(note["source"])] = owner
        context = graph.data.get("native_context", {}).get("by_block", {}).get(note["source"].get("block"))
        if context is not None:
            context["table_note_owner"] = owner
    signature_fields = _signature_fields(syntax_units)
    polar_sources = {graph.source_key(u['source']): u for u in graph.data['syntax']
                     if 'polar_question_source' in u or 'polar_answer_source' in u}
    explicit_records = {graph.source_key(u['source']): u['text'] for u in syntax_units
                        if u.get('explicit_column_record') or u.get('printed_axis_record')}
    from .lexical_content import bilingual_nominal_label

    repeated = {}
    for pos, u in enumerate(syntax_units):
        if u['kind'] == 'text' and not u.get('parents') and bilingual_nominal_label(u['text']):
            repeated.setdefault(u['text'], []).append(pos)
    labels = set()
    for name, positions in repeated.items():
        if any(any(u['kind'] == 'table' or u.get('explicit_column_record') for u in syntax_units[left+1:right])
               for left,right in zip(positions,positions[1:])):
            labels.update(graph.source_key(syntax_units[pos]['source']) for pos in positions)
    sentence_units = []
    from .record_ast import read_record_unit_declaration

    for item in graph.data["text"]:
        source_key = graph.source_key(item["source"])
        if source_key in labels:
            item = {**item, 'syntax_kind':'repeated_nominal_label'}
        elif source_key in graph.inline_dated_records or explicit_records.get(source_key) == item['text']:
            item = {**item, "syntax_kind": "record"}
        elif source_key in record_titles:
            item = {**item, "syntax_kind": "table_caption"}
        elif source_key in note_owners:
            item = {**item, "scope": [note_owners[source_key]["title"]]}
        elif item['role'] == 'literal' and read_record_unit_declaration(item['text'], item['source']):
            item = {**item, "syntax_kind": "unit_declaration"}
        elif source_key in signature_fields:
            for syntax_kind, declaration, field_source, literal in signature_fields[source_key]:
                start = field_source.get('text_span', [0])[0]
                lo, hi = item['source'].get('text_span', [start, start + len(literal)])
                if start <= lo <= hi <= start + len(literal) and literal[lo-start:hi-start].strip() == item['text'].strip():
                    item = {**item, "syntax_kind": syntax_kind, "signature_declaration": declaration}
                    break
        parts = [item['text']]
        sentence_spans = []
        polar = polar_sources.get(source_key)
        if polar and polar['text'] == item['text']:
            item = {**item, 'syntax_kind': 'printed_polar_field', 'polar_owner': polar.get('polar_owner'),
                    'polar_options': polar.get('polar_options', [])}
        if item['role'] == 'literal' and item.get('syntax_kind') not in {'image_caption', 'record', 'table_caption'}:
            sentence_spans = join_following_explanations(item['text'], _sentence_spans(item['text']), source=item['source'])
            parts = [item['text'][a:b] for a, b in sentence_spans]
        cursor = 0
        for i, text in enumerate(parts):
            if not text.strip():
                continue
            start = item["text"].find(text, cursor)
            cursor = start + len(text)
            source = copy.deepcopy(item["source"])
            if len(parts) > 1:
                offset = (source.get("text_span") or [0])[0]
                source["text_span"] = [offset + start, offset + cursor]
            neighbor = paragraph_sentence_anchor(item['text'], item['source'], start, cursor, sentence_spans) if len(parts) > 1 else None
            sentence_units.append({**item, "source": source, "text": text, "id": f"{item['id']}:sentence:{i}",
                                   **({'paragraph_neighbor': neighbor} if neighbor else {})})
    merged = []
    # A printed category/name with several fields beneath it names the record.
    # Its participles need not be finite verbs. Use the direct owner proved by
    # the child fields, so a neighbouring list or an ordinary sentence cannot qualify.
    record_labels = {(graph.source_key(row['source']), row['text']) for row in category_record_labels(graph.data['business'])}
    from .lexical_content import standalone_legal_name
    from .period_evidence import full_period_column

    barriers = {'heading', 'image', 'image_caption', 'picture', 'figure', 'table_caption', 'record', 'page_header', 'page_footer',
                'signature_declaration', 'signature_field', 'unit_declaration', 'printed_polar_field', 'repeated_nominal_label'}
    for item in sentence_units:
        if (item.get('syntax_kind') == 'parent_label'
                and (graph.source_key(item['source']), item['text']) in record_labels):
            item['printed_record_label'] = True

    def original_gap_is_whitespace(previous, item):
        left = previous.get('source_fragments', [previous['source']])[-1]
        right = item['source']
        if graph.source_key(left) != graph.source_key(right):
            for block in (previous, item):
                line = block['text'].strip()
                if (line[:1], line[-1:]) in {('(', ')'), ('（', '）')}:
                    line = line[1:-1]
                field = PAIR.fullmatch(line)
                if field and field[2].strip() and source_credit_label(field[1]):
                    return False
            return True
        a, b = left.get('text_span'), right.get('text_span')
        if not a or not b or a[1] > b[0]:
            return False
        for snapshot in fragments:
            origin, raw = snapshot['source'], snapshot['text']
            offset = origin.get('text_span', [0])[0]
            if (graph.source_key(origin) == graph.source_key(left)
                    and offset <= a[1] <= b[0] <= offset + len(raw)):
                return not raw[a[1] - offset:b[0] - offset].strip()
        return False

    for item in sentence_units:
        if (merged and merged[-1]["role"] == item["role"] == "literal"
                and merged[-1].get('syntax_kind') not in barriers and item.get('syntax_kind') not in barriers
                and merged[-1].get("list_item_source") == item.get("list_item_source")
                and merged[-1].get("continuity_segment") == item.get("continuity_segment")
                and merged[-1].get("scope") == item.get("scope")
                and not merged[-1]["source"].get("cell") and not item["source"].get("cell")
                and original_gap_is_whitespace(merged[-1], item)
                and not (standalone_legal_name(merged[-1]['text']) and full_period_column(item['text'].rstrip('。.')))
                and not (merged[-1]['source'].get('lines') != item['source'].get('lines') and (
                    re.match(r'^[⁰¹²³⁴⁵⁶⁷⁸⁹]+\s', item['text'])
                    or re.fullmatch(r'[（(](?:\d+|[一二三四五六七八九十]+)[)）]\s*[^，,。！？；;：:\n]{2,80}', merged[-1]['text'])
                    and re.match(r'(?:本?公司|[本该該]集[團团]|[报報]告期[內内])', item['text'])
                    or re.match(r'^[A-Z]', item['text'])
                    and re.search(r'\b(?:is|are|was|were|shall|must|will|can|requires?)\b', merged[-1]['text'], re.I)
                    and re.search(r'\b(?:is|are|was|were|shall|must|will|can|requires?)\b', item['text'], re.I)))
                # A separate title-case nominal and a following CJK name do
                # not prove sentence continuation. In particular the last
                # capitalized noun cannot acquire a new verbal object just
                # by concatenating independent cover metadata blocks.
                and not (re.fullmatch(r'(?:[A-Z][A-Za-z]+\s+)+[A-Z][A-Za-z]+', merged[-1]['text'].strip())
                         and re.match(r'[\u3400-\u9fff]', item['text']))
                and not re.search(r'''[。.!?！？;；:：]["”’」』）)\]]*[⁰¹²³⁴⁵⁶⁷⁸⁹]*$''', merged[-1]["text"])
                and not NUMERIC.fullmatch(merged[-1]["text"])
                and not NUMERIC.fullmatch(item["text"])):
            previous = merged[-1]
            separator = "" if re.search(r"[\u3400-\u9fff]$", previous["text"]) and re.match(r"[\u3400-\u9fff]", item["text"]) else " "
            previous["strict_text"] = previous.get("strict_text", previous["text"]) + "\n" + item.get("strict_text", item["text"])
            previous.setdefault("source_fragment_texts", [previous["text"]]).append(item.get("strict_text", item["text"]))
            previous["text"] += separator + item["text"]
            previous.setdefault("source_fragments", [previous["source"]]).append(item["source"])
        else:
            merged.append(item)
    graph.data["text"] = merged
    furniture_pages = {}
    for unit in graph.data['syntax']:
        if unit['kind'] in {'page_header', 'page_footer'} and unit['source'].get('page') is not None:
            furniture_pages.setdefault((unit['kind'], unit['text']), set()).add(unit['source']['page'])
    for item in merged:
        if item.get("enumeration_declaration") or item.get('printed_record_label'):
            continue
        if item["role"] != "literal" or item["source"].get("cell") or item.get("syntax_kind") in {
                "heading", "image", "image_caption", "picture", "figure", "table_caption", "record", "signature_field",
                "unit_declaration", "printed_polar_field", "repeated_nominal_label"}:
            continue
        source = copy.deepcopy(item["source"])
        enumeration = member_for_source(enumerations, source)
        originals = item.get("source_fragments", [source])
        texts = item.get("source_fragment_texts", [item["text"]])
        if len(originals) > 1:
            cursor, fragments = 0, []
            for original, text in zip(originals, texts, strict=True):
                start = item["text"].find(text, cursor)
                if start < 0:
                    graph.block("prose_fragment_source_alignment_unsupported", source, layers=["B"])
                    break
                fragments.append({"source": copy.deepcopy(original), "text": text, "joined_span": [start, start + len(text)]})
                cursor = start + len(text)
            else:
                source["joined_fragments"] = fragments
        bounds = item['source'].get('text_span')
        matching = [syntax for syntax in graph.data["syntax"] if graph.source_key(syntax["source"]) == graph.source_key(item["source"])
                    and (not syntax["source"].get("text_span") or bounds and
                         syntax['source']['text_span'][0] <= bounds[0] <= bounds[1] <= syntax['source']['text_span'][1])]
        syntax = min(matching, key=lambda own: own['source']['text_span'][1] - own['source']['text_span'][0]
                     if own['source'].get('text_span') else float('inf')) if matching else None
        if syntax and syntax.get("semantic_propositions_complete"):
            item["semantic_propositions_complete"] = True
            continue
        if syntax and syntax['kind'] in {'page_header', 'page_footer'} and syntax['text'] == item['text']:
            # Numbered running furniture has a local physical role. Keep the
            # entire literal; a claim or an amount in a footer still reaches
            # the ordinary reader.
            from .lexical_content import legal_name_label
            numbered = re.fullmatch(r'\s*\d{1,4}\s+(.+?)\s*', item['text'])
            if numbered and legal_name_label(re.sub(r'控股(?=(?:股份)?有限公司$)', '', numbered[1])):
                item['numbered_organization_footer'] = {'source': syntax['source'], 'text': syntax['text']}
                continue
            title = item['text'].strip()
            repeated = len(furniture_pages.get((syntax['kind'], syntax['text']), ())) >= 2
            english_report = re.fullmatch(r'(?:[A-Z][A-Za-z&.-]*\s+){0,8}(?:Annual|Quarterly|Interim|Financial)\s+(?:[A-Z][A-Za-z-]*\s+){0,5}Report\s+(?:19|20)\d{2}', title)
            if re.fullmatch(r'(?:19|20)\d{2}年\s*(?:半年度|年度|中期)[报報]告', title) or repeated and english_report:
                item['running_report_title'] = {'source': syntax['source'], 'text': syntax['text']}
                continue
        if item.get('syntax_kind') in {'page_header', 'page_footer'}:
            continue
        if syntax and (syntax.get("unresolved_prose_preamble") or syntax.get("unresolved_business_prose")):
            item["unresolved_business_prose"] = True
            continue
        parent_texts = syntax.get("parents", []) if syntax else []
        parents = []
        prior = graph.data["syntax"][:graph.data["syntax"].index(syntax)] if syntax else []
        for parent in parent_texts:
            found = next((entry for entry in syntax.get("parent_evidence", []) if entry["text"] == parent), None) if syntax else None
            if found is None:
                found = next((entry for entry in reversed(prior) if entry["text"] == parent), None)
            parents.append({"text": parent, "source": copy.deepcopy(found["source"])} if found else parent)
        pairs = _pair_sources(syntax["text"], syntax["source"]) if syntax else _pair_sources(item["text"], source)
        label, label_source = (pairs[0][0], pairs[0][2]) if len(pairs) == 1 and not (
            IDENTITY.fullmatch(pairs[0][0]) or QUALIFIER.fullmatch(pairs[0][0])) else (None, None)
        if syntax and syntax.get("kind") == "field_body":
            label, label_source = syntax["printed_label"], syntax["label_source"]
        item.update(prose_label=label, prose_label_source=copy.deepcopy(label_source), prose_parents=copy.deepcopy(parents))
        # A printed reference target cannot establish its own owner or add a
        # business vote. Unread residual prose retains the ordinary fail-closed
        # route instead of being declared navigation by keyword alone.
        reference_label, reference_label_source = label, label_source
        if reference_label is None:
            bounds = source.get("text_span")
            field = next((entry for entry in reversed(graph.data["syntax"])
                          if entry.get("kind") == "field_body" and bounds
                          and graph.source_key(entry["source"]) == graph.source_key(source)
                          and entry["source"].get("text_span")
                          and entry["source"]["text_span"][0] <= bounds[0] <= bounds[1] <= entry["source"]["text_span"][1]), None)
            if field:
                reference_label, reference_label_source = field["printed_label"], field["label_source"]
        reference_owner, reference_owner_evidence = None, []
        if reference_label and reference_label_source:
            reference_owner = {"identity": {"role": "printed_field", "attribute": reference_label},
                               "scope": list(item.get("scope", []))}
            reference_owner_evidence = [{"kind": "printed_field_label", "text": reference_label,
                                         "source": copy.deepcopy(reference_label_source)}]
        elif item.get("scope"):
            heading_proofs = []
            for position, heading in enumerate(item["scope"]):
                actual = next((entry for entry in reversed(prior)
                               if entry.get("kind") == "heading" and entry["text"] == heading
                               and entry.get("scope") == item["scope"][:position + 1]), None)
                if actual is None:
                    break
                heading_proofs.append({"kind": "heading_scope", "text": heading,
                                       "source": copy.deepcopy(actual["source"])})
            if len(heading_proofs) == len(item["scope"]):
                reference_owner = {"identity": {"role": "heading_scope"}, "scope": list(item["scope"])}
                reference_owner_evidence = heading_proofs
        references = read_explicit_references(item["text"], source, scope=item.get("scope", []),
            owner=reference_owner, owner_evidence=reference_owner_evidence)
        if references["references"] and not references["residual_spans"]:
            item.update(explicit_reference_only=True, reference_owner=reference_owner,
                        reference_owner_evidence=reference_owner_evidence, semantic_propositions_complete=True)
            graph.data["blockers"] = [blocker for blocker in graph.data["blockers"] if not (
                blocker["reason"] in {"unclassified_business_prose", "logical_prose_semantics_unsupported"}
                and any(blocker["source"] == original for original in originals))]
            continue
        narrative = _read_narrative(item["text"], source, scope=item.get("scope", []))
        family_claimed = (bool({"active_aspect_scope", "temporal_prose_scope", "quantity_comparison", "year_on_year_comparison",
                               "quoted_nominal_scope", "fronted_nominal_context", "document_composition", "page_reference_binding",
                               "discourse_scope", "purpose_scope", "controlled_infinitive_scope"}
                              & set(narrative.get("required_matcher_features", []))) or any(
            issue.get("reason", "").startswith("active_aspect_") or issue.get("reason") in {
                "narrative_enumeration_operator_scope_unresolved", "narrative_quantified_comparison_scope_unresolved"}
                or issue.get("reason") == "narrative_nominal_token_boundary_unresolved"
            for issue in narrative.get("blockers", [])))
        entity = read_entity_requirements(item["text"], source, parents=parent_texts, scope=item.get("scope", []))
        if entity["matched"]:
            advanced = set(narrative.get("required_matcher_features", [])) - {"finite_tense"} if entity["blockers"] else set()
            if family_claimed or narrative["logic"] and advanced:
                graph.narrative(_bind_field_body(narrative, label, label_source), source)
                item["semantic_propositions_complete"] = narrative["complete"]
                item["unresolved_business_prose"] = not narrative["complete"]
            else:
                if syntax and syntax.get("kind") == "field_body":
                    _bind_field_body(entity, label, label_source)
                graph.ingest(entity, record_source=source)
                item["entity_assertion"] = True
            graph.data["blockers"] = [blocker for blocker in graph.data["blockers"] if not (
                blocker["reason"] in {"unclassified_business_prose", "logical_prose_semantics_unsupported"}
                and any(blocker["source"] == original for original in originals))]
            continue
        logical = read_prose_requirements(item["text"], source, label=label, label_source=label_source,
                                         parents=parents, scope=item.get("scope", []))
        if (logical["facts"] and not logical["blockers"] and "noun_phrase_composition" in narrative.get("required_matcher_features", [])
                and not (set(narrative.get("required_matcher_features", [])) & {
                    "active_aspect_scope", "temporal_prose_scope", "year_on_year_comparison", "quoted_nominal_scope",
                    "fronted_nominal_context", "document_composition", "page_reference_binding", "prepositional_attachment",
                    "discourse_scope", "purpose_scope", "controlled_infinitive_scope"})):
            family_claimed = False
        advanced = set(narrative.get("required_matcher_features", [])) - {
            "finite_tense", "coordination_scope", "modal_operator", "negation_scope", "noun_phrase_composition", "quantity_comparison"}
        prefer_narrative = narrative["complete"] and (bool(advanced) or narrative.get("syntax_language") == "zh")
        if (not narrative['complete'] and re.search(r'\bthrough\b[^.;:]*\band\b', item['text'], re.I)
                and re.match(r"^[^,;:.]+,\s+[a-z]+(?:s|ed)\s+", item['text'])):
            # A comma before the predicate and a coordinated prepositional
            # complement cannot prove two direct objects of that predicate.
            family_claimed = True
        if family_claimed or not logical["facts"] or logical["blockers"] or re.search(r"\band\b", item["text"], re.I) or prefer_narrative:
            proposition = read_propositions(item["text"], source, scope=item.get("scope", []),
                subject=enumeration[1]["member_context"]["subject"] if enumeration else None)
            inherit_omitted_subject(proposition, enumeration)
            selected = (narrative if prefer_narrative or family_claimed else proposition if proposition["complete"] and (not logical["facts"] or logical["blockers"]
                        or len(proposition["facts"]) > len(logical["facts"]))
                        else narrative if narrative["logic"] and (not logical["facts"] or logical["blockers"])
                        else proposition if proposition["matched"] and (not logical["facts"] or logical["blockers"])
                        else narrative if not logical["facts"] else None)
            if selected:
                inherit_omitted_subject(selected, enumeration)
                if selected is not narrative:
                    _adopt_comparison_tree(selected, narrative)
                _bind_field_body(selected, label, label_source)
                if selected is narrative or selected.get("logic"):
                    graph.narrative(selected, source)
                else:
                    graph.ingest(selected, logical_prose=True, record_source=source)
                graph.data["required_matcher_features"] = sorted(set(graph.data.get("required_matcher_features", []))
                    | set(selected.get("required_matcher_features", [])))
                item["semantic_propositions_complete"] = bool(selected["complete"])
                item["unresolved_business_prose"] = not selected["complete"]
                reasons = {entry['reason'] for entry in selected.get('blockers', [])}
                attachment_reasons = {'cjk_causal_scope_evidence_unresolved', 'cjk_causal_attachment_declared_uncertain'}
                if reasons & attachment_reasons and reasons <= attachment_reasons | {'cjk_measurement_sequence_incomplete'}:
                    item['prose_location_supported'] = True
                if selected["complete"]:
                    _discharge_superseded_clause_pending(graph.data, item["text"], source)
                old_reasons = {"unclassified_business_prose", "logical_prose_semantics_unsupported",
                               *(entry["reason"] for entry in logical["blockers"])}
                graph.data["blockers"] = [blocker for blocker in graph.data["blockers"] if not (
                    blocker["reason"] in old_reasons
                    and any(blocker["source"] == original for original in originals))]
                continue
        if logical["matched"]:
            _adopt_comparison_tree(logical, narrative)
            _bind_field_body(logical, label, label_source)
            if logical.get("logic"):
                graph.narrative(logical, source)
            else:
                graph.ingest(logical, logical_prose=True, record_source=source)
            if narrative["complete"] and not logical["blockers"]:
                _discharge_superseded_clause_pending(graph.data, item["text"], source)
            field = next((fact.get("field_label_evidence") for fact in logical["facts"] if fact.get("field_label_evidence")), None)
            own_scope = item.get("scope", [])
            if field and own_scope and own_scope[-1] != field["text"]:
                scope = [*own_scope, field["text"]]
                if not any(edge["type"] == "heading_parent" and edge.get("required_scope") == scope for edge in graph.data["relations"]):
                    graph.relation("heading_parent", own_scope[-1], field["text"], source)
                    graph.data["relations"][-1].update(required_scope=scope, field_label_evidence=copy.deepcopy(field))
            graph.data["blockers"] = [blocker for blocker in graph.data["blockers"] if not (
                blocker["reason"] in {"unclassified_business_prose", "logical_prose_semantics_unsupported"}
                and any(blocker["source"] == original for original in originals))]
    prose_units = [{"id": item["id"], "kind": 'image_caption' if item.get('syntax_kind') == 'image_caption' else 'paragraph', "text": item["text"],
                    "source": copy.deepcopy(item["source"]), "scope": copy.deepcopy(item.get("scope", [])),
                    "label": item.get("prose_label"), "label_source": copy.deepcopy(item.get("prose_label_source")),
                    "paragraph_neighbor": item.get("paragraph_neighbor"), "reference_owner": copy.deepcopy(item.get("reference_owner")),
                    "polar_owner": item.get("polar_owner"), "polar_options": item.get("polar_options"),
                    "signer": item.get("signature_declaration") if item.get("syntax_kind") == "signature_field" else None,
                    "reference_owner_evidence": copy.deepcopy(item.get("reference_owner_evidence", [])),
                    "parents": copy.deepcopy(item.get("prose_parents", []))}
                   for item in merged if (item["role"] == "literal" or item['role'] == 'label'
                       and re.fullmatch(r'[變变][動动化]分析[:：]', item['text'])) and not item["source"].get("cell")
                   and not item.get("enumeration_declaration")
                   and not item.get("printed_record_label")
                   and not item.get('running_report_title') and not item.get('numbered_organization_footer')
                   and item.get("syntax_kind") not in {"record", "table_caption", "unit_declaration", "repeated_nominal_label"}
                   and not item.get("entity_assertion")
                   and (not item.get("unresolved_business_prose") or item.get('prose_location_supported'))]
    prose = read_prose_sequence(prose_units)
    graph.data["prose_endpoints"] = prose["endpoints"]
    graph.data["explicit_references"] = copy.deepcopy(prose.get("references", []))
    graph.data["reference_roles"] = copy.deepcopy(prose.get("semantic_roles", []))
    graph.data["reference_dispositions"] = copy.deepcopy(prose.get("source_dispositions", []))
    graph.data["required_matcher_features"] = sorted(set(graph.data.get("required_matcher_features", []))
        | set(prose.get("required_matcher_features", [])))
    graph.data.setdefault("pending_requirements", []).extend(copy.deepcopy(prose.get("pending_requirements", [])))
    graph.data["blockers"].extend({**copy.deepcopy(blocker), "layers": ["L"]} for blocker in prose["blockers"])
    for edge in prose["relations"]:
        graph.data["relations"].append({**edge, "id": f"L:{len(graph.data['relations'])}"})
    bind_interpreted_members(graph.data, enumerations)
    bind_financial_summaries(graph.data)
    bind_financial_notes(graph.data)
    # Identity values are independently tested; they are not their own subject.
    for item in graph.data["business"]:
        if item["role"] == "identity" and canonical(item["value"]) == canonical(item["subject"]):
            item["subject"] = ""
    # This transient ledger detects mutation/omission between compilation and
    # grading. It is bookkeeping, not independent semantic validation.
    graph.data["requirement_ledger"] = copy.deepcopy(graph.data["business"])
    paths = {tuple(item.get("scope", [])) for item in [*graph.data["syntax"], *graph.data["business"]]
             if item.get("scope")}
    context_labels = [{"text": item["text"], "scope": copy.deepcopy(item.get("scope", [])),
                       "source": copy.deepcopy(item["source"]), "role": "printed_context_label"}
                      for item in graph.data["syntax"] if not any(char.isdigit() for char in item["text"])
                      and not _pairs(item["text"]) and (item["kind"] == "parent_label" or item["text"].endswith((":", "：")))]
    for label, following in zip(graph.data['syntax'], graph.data['syntax'][1:]):
        raw = label['text']
        caption = re.fullmatch(r'\s*(?P<title>[^:：；;，,。.!?\n]{1,80}?(?:[报報]表|明[细細]|指[标標]|[项項]目|金[额額]))'
                               r'\s*[,，;；]\s*(?P<unit>.+)', raw) if label['kind'] == 'text' else None
        if (caption and following['kind'] in {'item', 'table', 'parent_label'}
                and label.get('scope') and label['scope'] == following.get('scope')
                and read_record_unit_declaration(caption['unit'], label['source'])):
            offset = label['source'].get('text_span', [0])[0]
            context_labels.append({'text': caption['title'], 'scope': list(label['scope']),
                                   'source': {**label['source'], 'text_span': [offset + x for x in caption.span('title')]},
                                   'role': 'printed_context_label'})
        if (label['kind'] == 'text' and re.fullmatch(
                r'\s*(?:\d{1,3}|[一二三四五六七八九十]+)\s*、\s*[\u3400-\u9fff]{1,18}(?:[简簡]介|[概槪][况況覽览]|[明清]細|明细|[资資]料|情[况況])\s*',
                label['text']) and following['kind'] in {'item','table','parent_label'} and label.get('scope')
                and label['scope'] == following.get('scope')):
            context_labels.append({'text': label['text'], 'scope': copy.deepcopy(label['scope']),
                                   'source': copy.deepcopy(label['source']), 'role': 'printed_context_label'})
    # An empty colon label is syntax, not a business fact or a numeral query.
    for item in graph.data["syntax"]:
        if (_pairs(item["text"]) and all(not value for _, value in _pairs(item["text"]))
                and not any(char.isdigit() for char in item["text"])):
            context_labels.append({"text": item["text"], "scope": copy.deepcopy(item.get("scope", [])),
                                   "source": copy.deepcopy(item["source"]), "role": "printed_context_label"})
    for item in graph.data["scope_context"]:
        if item.get("kind") != "heading" or not isinstance(item.get("text"), str):
            continue
        scopes = [syntax["scope"] for syntax in graph.data["syntax"]
                  if syntax["source"].get("path") == item.get("target_source", {}).get("path")
                  and syntax["source"].get("lines") == item.get("target_source", {}).get("lines")]
        for scope in scopes:
            context_labels.append({"text": item["text"], "scope": copy.deepcopy(scope),
                                   "source": copy.deepcopy(item.get("reference", {})), "role": "external_ancestor"})
    graph.data["scope_schema"] = {"paths": [list(path) for path in sorted(paths)], "context_labels": context_labels}
    return graph.data


def compile_markdown(markdown: str, *, sample_id: str = "synthetic",
                     selected_lines: list[tuple[int, int]] | None = None, path: str = "<markdown>",
                     public_list_fields: bool = False) -> dict[str, Any]:
    graph = _Graph(sample_id, candidate=public_list_fields)
    document = elements(markdown)
    graph.index_peer_columns((el.kind, el.text, el.parents, el.list_span, _source(path, el.lines), el.raw)
                             for el in document if selected_lines is None or any(a <= el.lines[0] <= el.lines[1] <= b for a, b in selected_lines))
    if public_list_fields:
        graph.index_public_list_fields((el.kind, el.text, el.parents, el.list_span, _source(path, el.lines))
                                       for el in document)
    syntax = [{"id": f"syntax:{index}", "kind": element.kind, "text": element.text,
               "reference": _source(path, element.lines), "cells": element.cells,
               "parents": list(element.parents), "list_span": element.list_span,
               "has_children": element.has_children, "heading_level": element.native_heading_level}
              for index, element in enumerate(document)
              if selected_lines is None or any(a <= element.lines[0] and element.lines[1] <= b for a, b in selected_lines)]
    toc_handled = graph.toc(read_toc(blocks=_toc_syntax_blocks(syntax), source={"path": path}))
    skipped_context: list[dict[str, Any]] = []
    for index, element in enumerate(document):
        source = _source(path, element.lines)
        if not _context_continues(element):
            skipped_context = [item for item in skipped_context if item["kind"] == "heading"]
        included = selected_lines is None or any(a <= element.lines[0] and element.lines[1] <= b for a, b in selected_lines)
        if not included:
            if element.kind == "heading" or any(QUALIFIER.fullmatch(k) for k, _ in _pairs(element.text)):
                skipped_context.append({"kind": "heading" if element.kind == "heading" else "qualifier",
                                        "text": element.text, "source": source})
            continue
        if skipped_context:
            dependencies = [item for item in skipped_context if item["kind"] != "heading"]
            graph.data["scope_context"].extend({"required": False, "target_source": source, **item}
                                              for item in skipped_context if item["kind"] == "heading")
            if dependencies:
                graph.block("input_scope_context", source, outside_selection=copy.deepcopy(dependencies))
            skipped_context.clear()
        if element.kind == "heading":
            level = element.native_heading_level or 1
            graph.enter_heading(element.text, level)
            graph.subject = ""
            graph.identity_facets = {}
            graph.record_start = len(graph.data["business"])
            graph.qualifiers = {}
            if f"syntax:{index}" not in toc_handled:
                graph.prose(element.text, source, "heading")
            else:
                graph.navigation_heading(element.text, source, level)
        elif f"syntax:{index}" in toc_handled:
            graph.data["syntax"].append({"kind": element.kind, "text": element.text,
                "source": {**source, "block": f"syntax:{index}"}, "scope": list(graph.headings), "semantic_role": "toc",
                "parents": list(element.parents),
                "syntax_evidence": {"kind": element.kind, "list_span": list(element.list_span) if element.list_span else None,
                                    "list_lines": list(element.lines), "list_stream": path}})
        elif element.cells:
            graph.table(element.cells, source)
        else:
            markdown_lead = (public_list_fields and element.kind == 'text'
                             and tight_markdown_lead(element.raw, element.text))
            graph.prose(element.text, source, "parent_label" if element.has_children else element.kind, list(element.parents),
                        syntax_evidence={"kind": element.kind, "list_span": list(element.list_span) if element.list_span else None,
                                         **({"markdown_lead_raw": element.raw} if markdown_lead else {}),
                                         "list_lines": list(element.lines), "list_stream": path})
    return _finish(graph)


def compile_expected(expected: dict[str, Any]) -> dict[str, Any]:
    """Project a source-bound requirement graph, before reading candidates."""
    from .requirement_graph import (
        compile_requirement_graph,
        evaluation_projection,
        validate_requirement_graph,
    )

    if expected.get("standard") == "canonical_expected_derived_view":
        model = copy.deepcopy(expected)
    elif "business" in expected and "relations" in expected:
        return copy.deepcopy(expected)
    else:
        model = compile_requirement_graph(expected)
    validate_requirement_graph(model)
    result = evaluation_projection(model)
    result["requirement_model"] = model
    return result


def read_candidate_markdown(markdown: str, *, sample_id: str = "synthetic", pipeline: str = "test") -> dict[str, Any]:
    result = compile_markdown(markdown, sample_id=sample_id, path="<candidate-markdown>", public_list_fields=True)
    result["pipeline"] = pipeline
    return result


_NATIVE_PAGE_BANDS = {"header": "page_header", "footer": "page_footer",
                      "page_header": "page_header", "page_footer": "page_footer"}
_POSSESSIVE_DOCUMENT_TITLE = re.compile(
    r"(?:[A-Z][A-Za-z-]* ){0,3}[A-Z][A-Za-z-]*(?:['’]s|s['’]) "
    r"(?:(?:Annual|Interim|Quarterly|Financial|Independent) )?"
    r"(?:Statement|Report|Review|Message|Letter|Address)"
)


def _native_page_label(kind: str, text: str) -> str | None:
    """A declared page band can contain a section label as well as prose or figures."""
    role = _NATIVE_PAGE_BANDS.get(kind)
    if role and _POSSESSIVE_DOCUMENT_TITLE.fullmatch(text.strip()):
        return role
    return None


def read_candidate(observation: dict[str, Any]) -> dict[str, Any]:
    """Read typed candidates from their independently observed native syntax."""
    graph = _Graph(observation["sample_id"], candidate=True)
    for page in observation.get("pages", []):
        declared_items = [(b.get("public_syntax_kind"), b.get("text", ""),
            b.get("public_list_parents", []), b.get("public_list_span"),
            {"path": b.get("native_path", b.get("id")), "page": page.get("page"),
             "lines": b.get("public_lines", []), "block": b.get("id")}) for b in page.get("blocks", [])]
        graph.index_public_list_fields(declared_items)
        graph.index_peer_columns([(*entry, block.get('public_raw', '')) for entry, block in zip(declared_items, page.get('blocks', []), strict=True)])
    toc_blocks = [{**block, "source": {"path": block.get("native_path", block.get("id")), "page": page.get("page"),
                                       "lines": block.get("public_lines", []), "block": block.get("id")}}
                  for page in observation.get("pages", []) for block in page.get("blocks", [])]
    toc_handled = graph.toc(read_toc(blocks=toc_blocks, source={"path": "#/candidate-toc"}, infer_index=True,
                                     native_containers=observation.get("native_containers", ())))
    page_numbers = [block["source"] for block in toc_blocks if block.get("kind") in {"number", "page_number"}
                    and re.fullmatch(r"\s*\d{1,5}\s*", block.get("text", ""))]
    if page_numbers:
        graph.data["native_page_number_sources"] = page_numbers
    contexts = read_contexts(observation)
    heading_by_block = {event["source"].get("block"): event for event in contexts["heading_events"]}
    native_blocks = {block.get("id"): (page, block) for page in observation.get("pages", []) for block in page.get("blocks", [])}
    native_paths = {block.get("native_path"): block.get("id") for _page, block in native_blocks.values() if block.get("native_path")}

    def record_parents(block):
        result, visited = [], set()
        parent = block.get("parent_id")
        while isinstance(parent, str) and parent not in visited:
            visited.add(parent)
            entry = native_blocks.get(parent) or native_blocks.get(native_paths.get(parent))
            if entry is None:
                break
            page, node = entry
            text = visible_text(node.get("text", ""), node.get("text_format", "plain"))
            pairs = _pairs(text)
            if pairs and all(IDENTITY.fullmatch(key) and value for key, value in pairs):
                result.append({"text": text, "source": {"path": node.get("native_path", node.get("id")),
                    "page": page.get("page"), "lines": node.get("public_lines", []), "block": node.get("id")}})
            parent = node.get("parent_id")
        return list(reversed(result))
    for issue in contexts["issues"]:
        if issue.get("category") == "software_unsupported":
            graph.block(issue["reason"], issue.get("source", {"path": "#/candidate-context"}))
        else:
            graph.data.setdefault("candidate_issues", []).append(copy.deepcopy(issue))
    graph.data["native_links"] = copy.deepcopy(observation.get("relations", []))
    lists = []
    for container in observation.get('native_containers', ()):
        owner = container.get('id')
        if container.get('label') != 'list' or not owner or not container.get('native_path'):
            continue
        members = [child for child in container.get('native_children', ()) if child in native_blocks
                   and native_blocks[child][1].get('parent_id') == owner]
        if len(set(members)) >= 2:
            lists.append({'source': {'path': container['native_path'], 'block': owner}, 'members': members})
    if lists:
        graph.data['native_list_containers'] = lists
    from .native_relations import explicit_table_continuation
    from .table_readback import plan_table_readback

    for link in graph.data['native_links']:
        if link.get('type') not in {'continues','footnote','caption','references'}:
            continue
        if proof := explicit_table_continuation(observation, link):
            graph.data.setdefault('physical_table_continuations', []).append(proof)
        else:
            graph.block('native_link_semantic_alignment_unsupported', {'path':'#/relations'}, link=link)
    table_readings = plan_table_readback(observation, contexts, graph.data.get("physical_table_continuations", ()))
    headers = {reading["proof"]["header"]["block"] for reading in table_readings.values()
               if reading["proof"]["header_only"]}
    if table_readings:
        graph.data["table_readback"] = [reading["proof"] for reading in table_readings.values()]
        for body, reading in table_readings.items():
            if outline := reading["proof"]["outline"]:
                contexts["by_block"][body]["table_outline"] = outline
    for page in observation.get("pages", []):
        for block in page.get("blocks", []):
            source = {"path": block.get("native_path", block.get("id")), "page": page.get("page"),
                      "lines": block.get("public_lines", []), "block": block.get("id")}
            if block.get("printed_list_marker"):
                source["native_text_path"] = block["printed_list_marker"]["text_path"]
                source["printed_list_marker"] = copy.deepcopy(block["printed_list_marker"])
            if block.get("read_error_category") == "engineering_failure":
                graph.block("candidate_reader_failure", source, detail=block.get("read_error"))
            if block.get("notes") or any(cell.get("inline_annotations") for cell in block.get("cells", [])):
                graph.block("native_note_binding_interpretation_unsupported", source)
            if block.get("id") in toc_handled:
                if block.get("kind") in {"heading", "section_header", "title", "doc_title", "paragraph_title"}:
                    text = visible_text(block.get('text', ''), block.get('text_format', 'plain'))
                    level = max(1, int(block.get('heading_level', block.get('level', 1)) or 1))
                    heading_source = source
                    raw = block.get('text', '')
                    if block.get('text_format') == 'markdown' and raw != text:
                        # Navigation atoms retain the physical Markdown. The heading
                        # label occupies its own slice after the ATX syntax.
                        marked = re.fullmatch(r'[ ]{0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*', raw)
                        if marked and marked[1] == text:
                            heading_source = {**source, 'text_span': list(marked.span(1))}
                    graph.enter_heading(text, level)
                    graph.navigation_heading(text, heading_source, level)
                graph.continuity_segment += 1
                continue
            local_context = contexts["by_block"].get(block.get('id'), {})
            if block.get("cells"):
                native_unit = local_context.get('header_unit')
                if native_unit:
                    from .record_ast import read_record_unit_declaration

                    origin = native_unit['source']
                    physical = {k: origin[k] for k in ('path', 'page', 'block')}
                    physical['lines'] = native_blocks[origin['block']][1].get('public_lines', [])
                    declared = read_record_unit_declaration(native_unit['text'], physical)
                    for key, token in declared['roles'].items():
                        if key in {'unit', 'currency'}:
                            graph.declare_qualifier(key, token['text'], token['source'], record=False)
                graph.table(block["cells"], source, reading=table_readings.get(block["id"]), header_only=block["id"] in headers)
            elif local_context.get('header_unit_table'):
                # This physical declaration already belongs to its table, even
                # when the native reading order places the unit after that table.
                graph.data['syntax'].append({'kind': 'text', 'text': block['text'], 'source': source,
                                             'scope': list(graph.headings), 'parents': []})
                graph.literal(block['text'], source)

            else:
                own_parents = record_parents(block)
                parent_labels = [entry["text"] for entry in own_parents]
                representation = block.get("text_format", "plain")
                text = block.get("text", "")
                kind = block.get("kind", "text")
                declared_heading = kind in {"heading", "section_header", "title", "doc_title", "paragraph_title"}
                if declared_heading:
                    from .native_relations import native_visible_text
                    heading_text = native_visible_text(block)
                    event = heading_by_block.get(block.get('id'), {})
                    if event.get('evidence', {}).get('status') == 'native_heading_text_conflict':
                        # The primary object identifies its role. A differing
                        # export cannot make that heading a numbered ancestor.
                        graph.enter_heading(heading_text, None)
                    else:
                        level = block.get("heading_level", block.get("level", 1)) or 1
                        graph.enter_heading(heading_text, max(1, int(level)))
                if representation == "markdown":
                    native_elements = elements(text)
                    if not declared_heading and any(e.kind == 'heading' for e in native_elements):
                        graph.data.setdefault('embedded_markdown_headings', []).append({
                            'source': copy.deepcopy(source), 'markdown': text})
                    graph.index_peer_columns((e.kind, e.text, e.parents, e.list_span, {**source, 'block_lines': list(e.lines)}, e.raw)
                                             for e in native_elements)
                    for element in native_elements:
                        element_source = {**source, "block_lines": list(element.lines)}
                        if element.cells:
                            graph.table(element.cells, element_source)
                        else:
                            if element.kind == "heading" and not declared_heading:
                                level = element.native_heading_level or 1
                                graph.enter_heading(element.text, level)
                            own_text = heading_text if declared_heading and len(native_elements) == 1 else element.text
                            role = "heading" if declared_heading else "parent_label" if element.has_children else element.kind
                            label = _native_page_label(kind, own_text) if len(native_elements) == 1 and role == "text" else None
                            markdown_lead = tight_markdown_lead(element.raw, own_text) if role == "text" else []
                            graph.prose(own_text, element_source, label or role,
                                        [*parent_labels, *list(element.parents)], own_parents,
                                        syntax_evidence={"kind": label or ("heading" if declared_heading else element.kind),
                                            **({"native_page_role": kind} if label else {}),
                                            **({"markdown_lead_raw": element.raw} if markdown_lead else {}),
                                            "list_span": list(element.list_span) if element.list_span else None,
                                            "list_lines": list(element.lines), "list_stream": source["path"]})
                else:
                    printed = heading_text if declared_heading else visible_text(text, representation)
                    label = _native_page_label(kind, printed)
                    authored = block.get('public_raw', '')
                    markdown_lead = tight_markdown_lead(authored, printed) if block.get('public_syntax_kind') == 'text' else []
                    graph.prose(printed, source,
                                "heading" if declared_heading
                                else "image_caption" if block.get("public_syntax_kind") == "image_caption"
                                else "parent_label" if block.get("public_has_children") else label or kind,
                                [*parent_labels, *block.get("public_list_parents", [])], own_parents,
                                syntax_evidence={"kind": block.get("public_syntax_kind", label or kind),
                                    **({"native_page_role": kind} if label else {}),
                                    **({"markdown_lead_raw": authored} if markdown_lead else {}),
                                    "list_span": copy.deepcopy(block.get("public_list_span")),
                                    "list_lines": copy.deepcopy(block.get("public_lines")),
                                    "list_stream": "delivered-markdown" if "public_syntax_kind" in block else source["path"]})
    used_card_sources = {f["source"].get("block") for f in graph.data["business"]}
    card_literals = {(unit["source"].get("block"), unit["text"]): unit["source"]
                     for unit in graph.data["syntax"] if unit["kind"] == "text"}
    for label, value, proof in printed_card_fields(contexts):
        if value["source"]["block"] in used_card_sources or label["source"]["block"] in used_card_sources:
            continue
        label_origin = card_literals.get((label["source"]["block"], label["text"]))
        value_origin = card_literals.get((value["source"]["block"], value["text"]))
        if not label_origin or not value_origin:
            continue
        label_source = {**label_origin, "text_span": [0, len(label["text"])]}
        value_source = {**value_origin, "text_span": [0, len(value["text"])]}
        scope = contexts["by_block"][label_source["block"]]["heading_path"]
        fact = graph.fact(label["text"], value["text"], value_source, subject="",
                          identity=False, inherit_qualifiers=False, scope=scope,
                          record_id=graph.open_record(value_source), attribute_source=label_source)
        fact.update(attribute_source=label_source, role_basis=proof,
                    row_evidence=[{"text": label["text"], "source": label_source, "role": "field_label"}])
    explicit_scopes = {}
    for block, record in contexts["by_block"].items():
        paths = record.get("explicit_heading_paths", [])
        if len(paths) == 1 and paths[0].get("status") == "bound" and record["status"] != "ambiguous":
            path = list(paths[0]["path"])
            if block in heading_by_block:
                path.append(heading_by_block[block]["text"])
            explicit_scopes[block] = path
        if owner := record.get("table_note_owner"):
            explicit_scopes[block] = [owner["title"]]
    for atom in [*graph.data["text"], *graph.data["syntax"],
                 *(atom for projection in graph.text_projections for atom in projection["atoms"])]:
        path = explicit_scopes.get(atom["source"].get("block"))
        if path is not None:
            atom["scope"] = list(path)
    for atom in graph.data["text"]:
        if (atom.get("syntax_kind") != "heading"
                and contexts["by_block"].get(atom["source"].get("block"), {}).get("table_caption_owner")):
            atom["syntax_kind"] = "table_caption"
    for edge in graph.data["relations"]:
        path = explicit_scopes.get(edge["source"].get("block"))
        if path is None:
            continue
        if edge["type"] == "heading_parent" and len(path) > 1:
            edge.update(left=path[-2], right=path[-1], required_scope=list(path))
        elif isinstance(edge.get("right"), dict) and "scope" in edge["right"]:
            own = list(path)
            group = edge["right"].get("identity_facets", {}).get("group")
            if isinstance(group, str) and group and (not own or own[-1] != group):
                own.append(group)
            edge["right"]["scope"] = own
    for fact in graph.data["business"]:
        path = explicit_scopes.get(fact["source"].get("block"))
        if path is not None:
            fact["scope"] = list(path)
        record = contexts["by_block"].get(fact["source"].get("block"))
        if not record:
            continue
        # The complete reader catalogue is saved once in scope_evidence.
        # Individual hits retain their actual record identity and bounds;
        # they do not duplicate the whole heading stream for every cell.
        context_record = {key: copy.deepcopy(record.get(key)) for key in
                          ("source", "position", "segment", "status", "conflicts", "boundary", "heading_path",
                           "heading_history_range", "flat_heading_path")}
        context_record["catalogue_block"] = fact["source"].get("block")
        fact["context_evidence"] = context_record
        paths = [record.get("heading_path", []), record.get("flat_heading_path", [])]
        # An independently linked table caption is a local topic declaration.
        captions = [item for item in record["context_evidence"] if item["role"] == "table_caption"]
        if len({item["text"] for item in captions}) == 1:
            paths.extend([path + [captions[0]["text"]] for path in paths if path and path[-1] != captions[0]["text"]])
            paths.append([captions[0]["text"]])
        fact["scope_alternatives"] = [path for path in paths if path]
        for edge in graph.data["relations"]:
            if edge.get("fact_id") == fact["id"]:
                edge["scope_alternatives"] = copy.deepcopy(fact["scope_alternatives"])
                edge["context_evidence"] = copy.deepcopy(context_record)
    graph.data["native_context"] = contexts
    for heading in contexts["heading_events"]:
        block = heading["source"].get("block")
        if any(edge["type"] == "heading_parent" and edge["source"].get("block") == block for edge in graph.data["relations"]):
            continue
        graph.data["relations"].append({"id": f"L:{len(graph.data['relations'])}", "type": "heading_position",
                                        "left": None, "right": heading["text"], "source": copy.deepcopy(heading["source"]),
                                        "context_evidence": copy.deepcopy(contexts["by_block"].get(block, {})),
                                        "role_basis": "actual_heading_position_parentage_must_be_verified_separately"})
    result = _finish(graph)
    result.update(pipeline=observation.get("pipeline"), status=observation.get("status"),
                  timing=observation.get("timing", {}), resources=observation.get("resources", {}))
    return result
