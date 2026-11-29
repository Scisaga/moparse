"""Finite spellings of the same printed metric role, never entity repair.

These complete aliases are exact role declarations. The shared final engine
separately checks bounded label differences against independent context.
Values, subjects and source text retain their actual spelling.
"""

import re
import unicodedata

from .entity_requirements import canonical_entity_role

ROLE_SPELLINGS = (
    ("金額", "金额"),
    ("佔營業收入比", "占营业收入比"),
    ("佔營業成本比", "占营业成本比"),
    ("佔總收入比", "占总收入比"),
    ("金額同比變動", "金额同比变动"),
    ("銷售量", "销售量"),
    ("變化率", "变化率"),
)
_CANONICAL = {spelling: group[0] for group in ROLE_SPELLINGS for spelling in group}
_AMOUNT_ROLE = re.compile(r"^(?:Revenue|Profit|Amount|Balance|Salary|(?:营业|營業|销售|銷售)?收入|營收|营收|(?:净|淨|营业|營業)?(?:利潤|利润)|金額|金额|餘額|余额|薪酬)$", re.I)
DOCUMENT_NUMBER_LABEL = (r"(?:公告|文件|文档|文件参考|公文|通知|合同|协议)[编編][号號]|"
                         r"(?:notice|document|contract) (?:number|no\.?|id)")


def contact_channel(label):
    """Recognize a printed contact field without treating an identifier as a quantity."""
    label = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])', '', label.strip())
    for channel, pattern in (('phone', r'(?:联系|聯絡)?(?:电话|電話)|手机|手機|tel\.?|phone|telephone|mobile'),
                             ('fax', r'传真|傳真|fax'), ('email', r'电子信箱|電子信箱|邮箱|郵箱|e-?mail')):
        if re.fullmatch(pattern, label, re.I):
            return channel
    return None


def contact_office(label):
    return bool(re.fullmatch(r'[\u3400-\u9fff]{0,18}(?:秘[书書]|代表|主任|主管|(?:负责|負責)人|[联聯][络絡系繫]人)'
                             r'|(?:[A-Za-z]+\s+){0,5}(?:secretary|representative|director|manager|coordinator|liaison)',
                             label.strip(), re.I))


def role_label(label: str) -> str:
    if channel := contact_channel(label):
        return channel
    if re.search(r"抵[銷销]", label) and label.endswith("比例"):
        stage = re.search(r"(?:抵[銷销]|收入)([前後后])", label)
        if stage and ("合併經營收入" in label or "合并经营收入" in label or re.fullmatch(r"抵[銷销][前後后]比例", label)):
            return f"抵銷{stage[1].replace('后', '後')}佔合併經營收入比例"
    return _CANONICAL.get(label, canonical_entity_role(label))


def is_amount_role(label: str) -> bool:
    return bool(_AMOUNT_ROLE.fullmatch(label))

_NOTE_SUFFIX = re.compile(r"(.+?)\s*[(（]\s*(?:附注|附註|notes?\b)\s*(\d+(?:[a-z])?)\s*[)）]\s*$", re.I)


def metric_note_parts(item):
    """Compare a printed note on a metric with the same note in a separate field."""
    attribute = item.get("attribute", "")
    qualifiers = item.get("qualifiers", {})
    # A printed empty note column has no note to attach to a metric. Its
    # label and blank field remain in the candidate layout and literal text.
    if qualifiers.get("note") == "":
        qualifiers = {k: v for k, v in qualifiers.items() if k != "note"}
    if not isinstance(attribute, str) or "(" not in attribute and "（" not in attribute:
        return attribute, qualifiers
    match = _NOTE_SUFFIX.fullmatch(unicodedata.normalize("NFKC", attribute))
    if not match or qualifiers.get("note", match[2]) != match[2]:
        return attribute, qualifiers
    return match[1], {**qualifiers, "note": match[2]}
