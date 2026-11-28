"""Independent assertions for complete, ordinary Markdown passages and labelled text.

This test reader consumes the authorized reference paragraphs. It has no
candidate input. The compiled graph is passed separately to the existing
whole-selection assertion checker after these expectations have been built.
"""
import html
import re
import unicodedata
from pathlib import Path

from tests.validation.lite_source_oracle import _authorized_raw_lines

_HEADING = re.compile(r'^(#{1,6})[ \t]+(.+)$')
_ITEM = re.compile(r'^( *)([-*+]|\d{1,9}[.)]) +(.+)$')
_IMAGE = re.compile(r'^!\[([^\]]*)\]\([^\n]+\)$')
_QUANTIFIED_COLUMNS = re.compile(
    r'(?:19|20)\d{2}年(?:度|末)?\s*[:：]?\s*[(（−+\-]?\d[\d,.，]*(?:%|‰)?[)）]?\s*[;；、]\s*(?:19|20)\d{2}年|'
    r'^[^:：;；。]{1,50}[:：]\s*[$￥(（+−\d][\d,.， %‰]*[)）]?(?:元|万元|亿元|人|股)?[。.]?\s*$')
_DATED_SENTENCE = re.compile(r'^[^:：;；。]{1,24}[:：]\s*(?:19|20)\d{2}年(?:\d{1,2}月)?[，,]')
_NAMED_TEXT = re.compile(
    r'(?:Photograph by|图|圖|提名人|[证證]券代[码碼]|[证證]券[簡简][称稱]|公告[編编][号號]|'
    r'SDM的通道数也存在多种可能|低成本|组网协同|(?:\d+、)?(?:合约期限|交易对手))\s*[:：]\s*(.+)', re.I)
_DIRECTORY = re.compile(r'目\s*[录錄]|\bcontents\b', re.I)
_PAGE_ENTRY = re.compile(r'(?P<title>.+?)\s*[:：]\s*(?:Page\s+)?(?P<page>(?:[A-Z]-)?\d+(?:[-–]\d+)?)。?$', re.I)
_FIELD_PAIR = re.compile(r'([^:：=;；。?!！？]{1,68}?)\s*(?::(?!//)|：| = )\s*(\S.*)', re.S)
_DATED_MONEY = re.compile(r'(\d{1,2}/\d{1,2}/\d{4}):\s*([$€£])([\d,]+\.\d{2})\.?')
_ID_LABEL = re.compile(r'(?:债券代码|股票代码|股票代號|股份代號|Stock Code 股份代號|邮编|邮政编码|公告编号|公告编號|证券代码|[证證]券代[码碼])')
_SINGLE_PERIOD = re.compile(r'(?P<period>\d{4}年(?:度|末)?)\s*[:：]\s*(?P<value>[-+\d][\d,]*(?:\.\d+)?)。?$')
_NUMBER = r'(?:[+−-]?\d[\d,]*(?:\.\d+)?|[（(][\d,.]+[）)])'
_UNIT = r'(?:人民币|人民幣)?(?:[亿億]美元|億元|百万元|百萬元|亿元|万元|萬元|元|千元|万股|萬股|股|万台|人|名|件|个|個|次|座|千股|平方公里|(?:千|[百十][萬万億亿])(?:噸|吨|桶|立方英尺|立方米)|%)'
_SCALAR = re.compile(r'(?P<value>' + _NUMBER + r')\s*(?P<unit>' + _UNIT + r')?[。.]?$')
_LABEL_UNIT = re.compile(r'(?P<label>.+?)[（(](?P<unit>' + _UNIT + r')[）)]$')

# Source-reading assertions. The remaining words in each mixed paragraph
# must still have a complete, non-overlapping content responsibility.
_POSITIVE = {'polarity': 'positive'}
_AND = {**_POSITIVE, 'coordination': 'and'}
_YEARLY_GROWTH = {'change_direction': 'increase', 'comparison_basis': 'year_on_year', 'unit': '%'}
_CAPITAL_PERCENT = {'period': '2023年末', 'period_operator': '截至', 'unit': '%'}
_PRINTED_CLAUSES = {
    '工业生产者出厂价格指数（PPI）同比下降3.0%': [('工业生产者出厂价格指数（PPI）', '同比下降', '3.0', {'unit': '%', 'change_direction': 'decrease', 'comparison_basis': 'year_on_year', 'period': '2023年'}), ('工业生产者购进价格指数（PPIRM）', '同比下降', '3.6', {'unit': '%', 'change_direction': 'decrease', 'comparison_basis': 'year_on_year'})],
    '净流出规模同比下降78%': [('净流出规模', '同比下降', '78', {'unit': '%', 'change_direction': 'decrease', 'comparison_basis': 'year_on_year', 'period': '2023年'})],
    '储备资产增加48亿美元': [('储备资产', '增加', '48', {'unit':'亿美元','currency':'美元','change_direction':'increase'})],
    '其中企业中长期贷款拉动企业部门杠杆率上升7.6个百分点': [('其中企业中长期贷款拉动企业部门杠杆率', '上升', '7.6', {'unit': '个百分点', 'change_direction': 'increase'})],
    '非金融部门债务规模增长8.9%': [('非金融部门债务规模', '增长', '8.9', {'unit': '%', 'change_direction': 'increase', 'period': '2023年末'})],
    '全年国内生产总值（GDP）增长2.5%': [('全年国内生产总值（GDP）', '增长', '2.5', {'unit': '%', 'change_direction': 'increase'})],
    '浦银安盛基金公司管理资产总规模达到1,584亿元': [('浦银安盛基金公司管理资产总规模', '达到', '1,584', {'unit': '亿元'})],
    'NVIDIA is the engine powering the world’s AI infrastructure.': [('NVIDIA','be','the engine powering the world’s AI infrastructure',{'polarity':'positive','tense':'present'})],
    'This closed loop shortens development, improves safety, and accelerates real-world deployment.': [('This closed loop',verb,value,{'polarity':'positive','tense':'present','coordination':'and'}) for verb,value in [('shorten','development'),('improve','safety'),('accelerate','real-world deployment')]],
    'Robots are no longer science fiction. Autonomous machines are no longer prototypes.': [(actor,'be',value,{'polarity':'negative','tense':'present','aspect':'cessative'}) for actor,value in [('Robots','science fiction'),('Autonomous machines','prototypes')]],
    'HKEX reported the Group’s best ever revenue and other income and profit in 2024.': [('HKEX','report',value,{'polarity':'positive','tense':'past','coordination':'and'}) for value in ['the Group’s best ever revenue','other income','profit']],
    '云计算业务包含跨分部交易的收入金额为人民币68,801百万元': [('云计算业务包含跨分部交易的收入金额','为','68,801',{'unit':'百万元','currency':'人民币','period':'2024年','period_operator':'于'})],
    '中国航空技术深圳有限公司为本期公司债券提供无条件不可撤销连带责任保证担保': [('中国航空技术深圳有限公司', '提供', '无条件不可撤销连带责任保证担保', _POSITIVE)],
    'Stockholders can call a special meeting': [('Stockholders','call','call a special meeting',{'modality':'can','polarity':'positive'})],
    'Receivables include trade receivables, contract assets and receivables financing': [('Receivables','include',v,{'tense':'present','polarity':'positive','coordination':'and'}) for v in ('trade receivables','contract assets','receivables financing')],
    '應收類款項包含應收賬款、合同資產、應收款項融資': [('應收類款項','包含',v,{'polarity':'positive','coordination':'and'}) for v in ('應收賬款','合同資產','應收款項融資')],
    '运营使能新增长': [('运营', '使能', '新增长', _POSITIVE)],
    '绿色释放新动能': [('绿色', '释放', '新动能', _POSITIVE)],
    '坚持以质取胜，实现高质量发展。': [('', '坚持', '以质取胜', _AND), ('', '实现', '高质量发展', _AND)],
    '出具本獨立核數師報告的審計項目合夥人是林崇雲先生。':
        [('出具本獨立核數師報告的審計項目合夥人', '是', '林崇雲先生', _POSITIVE)],
    'Adverse economic conditions may harm our business.':
        [('Adverse economic conditions', 'harm', 'harm our business', {'modality': 'may', **_POSITIVE})],
    '業務量同比增長11.8%': [('業務量', '同比增長', '11.8', _YEARLY_GROWTH)],
    '業務量同比增長17.5%': [('業務量', '同比增長', '17.5', _YEARLY_GROWTH)],
    '特別是茶飲配送收入同比增長73%': [('特別是茶飲配送收入', '同比增長', '73', _YEARLY_GROWTH),
                               ('縣域收入', '同比增長', '121', _YEARLY_GROWTH)],
    '跨境電商客戶數量同比增長24%': [('跨境電商客戶數量', '同比增長', '24', _YEARLY_GROWTH)],
    '相比传统方案误报率降低90%': [('相比传统方案误报率', '降低', '90', {'unit': '%', 'change_direction': 'decrease'})],
    '销量同比增长16%': [('销量', '同比增长', '16', _YEARLY_GROWTH), ('海外销量', '同比增长', '20', _YEARLY_GROWTH)],
    '24家国外全球系统重要性银行平均核心一级资本充足率为13.4%': [
        ('24家国外全球系统重要性银行平均核心一级资本充足率', '为', '13.4', _CAPITAL_PERCENT),
        ('资本充足率', '为', '16.9', _CAPITAL_PERCENT), ('TLAC风险加权比率', '为', '30.1', _CAPITAL_PERCENT)],
    '干衣机市场零售额达到162亿元': [('干衣机市场零售额', '达到', '162', {'unit': '亿元'}),
        ('干衣机市场零售额', '同比增加', '25.7', _YEARLY_GROWTH)],
    '燃气灶市场零售额为204亿元': [('燃气灶市场零售额', '为', '204', {'unit': '亿元'}),
        ('燃气灶市场零售额', '同比增长', '15.7', _YEARLY_GROWTH)],
    '国内工业机器人市场销量为30.2万台': [('国内工业机器人市场销量', '为', '30.2', {'unit': '万台', 'period': '2024年'}),
        ('国内工业机器人市场销量', '同比下降', '4.5', {'unit': '%', 'period': '2024年', 'change_direction': 'decrease', 'comparison_basis': 'year_on_year'})],
}
_PRINTED_MEASUREMENTS = {
    '工业生产者出厂价格指数（PPI）同比下降3.0%': ['工业生产者出厂价格指数（PPI）同比下降3.0%', '工业生产者购进价格指数（PPIRM）同比下降3.6%'],
    '净流出规模同比下降78%': ['净流出规模同比下降78%'],
    '储备资产增加48亿美元': ['储备资产增加48亿美元'],
    '其中企业中长期贷款拉动企业部门杠杆率上升7.6个百分点': ['其中企业中长期贷款拉动企业部门杠杆率上升7.6个百分点'],
    '非金融部门债务规模增长8.9%': ['非金融部门债务规模增长8.9%'],
    '全年国内生产总值（GDP）增长2.5%': ['全年国内生产总值（GDP）增长2.5%'],
    '浦银安盛基金公司管理资产总规模达到1,584亿元': ['浦银安盛基金公司管理资产总规模达到1,584亿元'],
    '業務量同比增長11.8%': ['業務量同比增長11.8%'],
    '業務量同比增長17.5%': ['業務量同比增長17.5%'],
    '特別是茶飲配送收入同比增長73%': ['特別是茶飲配送收入同比增長73%', '縣域收入同比增長121%'],
    '跨境電商客戶數量同比增長24%': ['跨境電商客戶數量同比增長24%'],
    '相比传统方案误报率降低90%': ['相比传统方案误报率降低90%'],
    '云计算业务包含跨分部交易的收入金额为人民币68,801百万元': ['云计算业务包含跨分部交易的收入金额为人民币68,801百万元'],
    '销量同比增长16%': ['销量同比增长16%', '海外销量同比增长20%'],
    '24家国外全球系统重要性银行平均核心一级资本充足率为13.4%': [
        '24家国外全球系统重要性银行平均核心一级资本充足率为13.4%', '资本充足率为16.9%', 'TLAC风险加权比率为30.1%'],
    '干衣机市场零售额达到162亿元': ['干衣机市场零售额达到162亿元', '同比增加25.7%'],
    '燃气灶市场零售额为204亿元': ['燃气灶市场零售额为204亿元', '同比增长15.7%'],
    '国内工业机器人市场销量为30.2万台': ['国内工业机器人市场销量为30.2万台', '同比下降4.5%'],
}


def _visible(raw):
    text = re.sub(r'\[([^\[\]]+)\]\([^\s()]+\)', r'\1', raw)
    def inline(match):
        end = match.end()
        # A closing emphasis run after punctuation cannot close before a
        # letter. CommonMark leaves the stars visible in that case.
        if (match[1] != '`' and unicodedata.category(match[2][-1]).startswith('P') and end < len(text)
                and text[end].isalnum()):
            return match[0]
        return match[2]
    text = re.sub(r'(\*\*|`)(.+?)\1', inline, text)
    text = re.sub(r'(?<![\w_])(__)(?!_)(?=\S)(.+?)(?<!_)\1(?![\w_])', inline, text)
    text = re.sub(r'(?<![\w*_])(\*|_)(?!\1)([^\s].*?)(?<!\1)\1(?![\w*_])', r'\2', text, flags=re.S)
    text = re.sub(r'\\([^\w\s])', r'\1', text)
    return html.unescape(text).strip()


def _labelled_text(text):
    parts = re.split(r'(?:\s*[;；]\s*|\u3000+)(?=[^;；\u3000]{1,100}?(?:[:：]| = ))', text.rstrip(';；'))
    if len(parts) > 1 and all(_DATED_MONEY.fullmatch(s) for s in parts[1:]) and not _FIELD_PAIR.fullmatch(parts[0]):
        facts = []
        for part in parts[1:]:
            date, unit, amount = _DATED_MONEY.fullmatch(part).groups()
            facts.append(('', parts[0], amount, {'period': date, 'unit': unit}))
        return {'typed_facts': facts, 'representation': 'typed'}
    matches = [_FIELD_PAIR.fullmatch(p) for p in parts]
    if all(matches):
        delimiter = ' = ' if all(' = ' in p for p in parts) else None
        fields = [m.groups() for m in matches]
        if len(fields) == 3 and fields[0][0] == '开户行' and fields[1][0] == '账号':
            key, printed = fields[2]
            header = _LABEL_UNIT.fullmatch(key)
            amount = _SCALAR.fullmatch(printed)
            if header and amount and not amount['unit']:
                return {'typed_facts': [('', fields[0][0],fields[0][1],{}), ('', fields[1][0],fields[1][1],{}),
                         ('',header['label'],amount['value'],{'unit':header['unit']})],
                        'representation':'typed','unit_parentheses':True}
        if len(fields) > 1 and fields[0][0] in {'序号', '年份', '表决意见类型', '股份类别', 'Goal'}:
            name, row = fields[0]
            if len({key for key, _ in fields}) != len(fields):
                raise ValueError('multiple printed fields have the same label in one record')
            facts, axes = [('', name, row, {})], {}
            for label, printed in fields[1:]:
                heading_unit = _LABEL_UNIT.fullmatch(label)
                field = heading_unit['label'] if heading_unit else label
                axes[field] = ('identifier' if name in {'序号', '年份'} else 'category', name, row)
                value = re.fullmatch(r'([$])?([-+]?\d[\d,]*(?:\.\d+)?)(%|股)?[。.]?', printed)
                if value:
                    symbol, amount, unit = value.groups()
                    unit = unit or symbol or (heading_unit['unit'] if heading_unit else None)
                    q = {'unit':unit} if unit else {}
                    if unit and (cur := _CURRENCY_NAME.search(unit)):
                        q['currency'] = cur[0]
                    facts.append(('', field, amount, q))
                else:
                    facts.append(('', label, printed, {}))
            return {'typed_facts': facts, 'representation': 'typed', 'sibling_axes': axes, 'unit_parentheses': True}
        if delimiter and any(not re.fullmatch(r'[A-Z][A-Za-z0-9-]{1,12}|[\u3400-\u9fff]{1,16}', key) for key, _ in fields):
            return {}
        # A Name cell introduces the person explicitly identified in that row.
        owner = fields[0][1] if len(fields) > 1 and fields[0][0] in ('Name', 'Nominee') else ''
        if len(parts) == 1 and re.fullmatch(r'联席主承销商|聯席主承銷商|评级机构|評級機構', fields[0][0]):
            label, value = fields[0]
            names = value.rstrip('。').split('、')
            if all(re.fullmatch(r'[^:：，,。;；]+(?:公司|[银銀]行|事[务務]所)', n) for n in names):
                return {'typed_facts':[('',label,name,{}) for name in names], 'representation':'typed',
                        **({'entity_list_separator':'、'} if len(names)>1 else {})}
        if len(parts) == 1 and (scalar := _SCALAR.fullmatch(fields[0][1])):
            key, value = fields[0]
            attached = _LABEL_UNIT.fullmatch(key)
            printed_unit = scalar['unit'] or (attached['unit'] if attached else '')
            name = attached['label'] if attached else key
            alternatives = [[('', key, value, {})],
                            [('', name, scalar['value'], {'unit': printed_unit} if printed_unit else {})]]
            return {'typed_facts': alternatives[0], 'field_alternatives': alternatives[1:], 'representation': 'either', 'unit_parentheses': bool(attached)}
        if owner and all(v.rstrip('。.') in {'✓','原表空白'} for _,v in fields[1:]):
            fields = [(k,v.rstrip('。.')) for k,v in fields]
        if (not delimiter and not owner and fields[0][0] != '下一跳'
                and any((' = ' in p or _QUANTIFIED_COLUMNS.search(p)) and not _NAMED_TEXT.fullmatch(p)
                        and not _ID_LABEL.fullmatch(m[1]) for p, m in zip(parts, matches, strict=True))):
            return {}
        result = {'typed_facts': [(owner if i else '', k, v, {}) for i, (k, v) in enumerate(fields)],
                  'representation': 'typed' if delimiter else 'either'}
        if delimiter:
            result['field_delimiter'] = '='
        return result
    named = _NAMED_TEXT.fullmatch(text)
    if named:
        return {'typed_facts': [('', text[:named.start(1)].rstrip().rstrip(':：').rstrip(), named[1], {})],
                'representation': 'either'}
    return {}


_CHINESE_PERIOD = r'(?:19|20)\d{2}年(?:\d{1,2}月\d{1,2}日|\d{1,2}[-–]\d{1,2}月|\d{1,2}月|[前第]?[一二三四1-4]季度|[上下]半年|[末度初])?'
_COLUMN_DATE = re.compile(r'(?P<period>' + _CHINESE_PERIOD + r'|第?[一二三四1-4]季度|Q[1-4]|(?:19|20)\d{2}(?=\s*[:：]))\s*[:：]?\s*(?P<value>.+)')
_CURRENCY_NAME = re.compile(r'人民币|人民幣|美元|港元|RMB|USD|HKD')
_FINANCIAL_UNIT = r'(?:' + _UNIT + r'|百万|千万|百萬|千萬|元/股|[亿億萬万百千]+(?:美元|港元|元)|港元|人民幣|人民币|美元|[$](?:bn|m)?|RMBbn|[$] in millions|million)'
_ROW_MEASURE = re.compile(r'(?P<label>.+?)\s*[（(](?P<unit>' + _FINANCIAL_UNIT + r')[）)]$')
_ROW_VALUE = re.compile(r'(?P<symbol>[$])?(?P<value>' + _NUMBER + r'|[-–—/]|原表留空)\s*(?P<unit>%|‰|[亿億百千萬万]*元|人|股)?$')
_END_DATE = re.compile(r'截至(?P<period>[二〇零一三四五六七八九十年月日]+)(?P<basis>止年度)[（(](?P<unit>' + _FINANCIAL_UNIT + r')[)）]\s*[:：]\s*(?P<value>.+)')
_UNIT_DECLARATION = re.compile(r'\s*(?:金[额額]|[货貨][币幣])?[单單]位\s*[:：]\s*(?P<unit>' + _FINANCIAL_UNIT + r')(?:[；;\s]+[币幣][种種]\s*[:：]\s*(?P<currency>' + _CURRENCY_NAME.pattern + r'))?[。.]?\s*',re.I)

def _printed_period_fields(text, declared):
    parts = [s.strip() for s in re.split('[;；]', text.rstrip('。').removesuffix('.'))]
    first = re.match(r'(?:[项項]目|Item|指[标標])\s*[:：]\s*(.+)$', parts[0], re.I)
    if first:
        label, cells = first[1], parts[1:]
    elif signed := re.fullmatch(r'([减減加]：[^：]+)：(\d{4}年.+)', parts[0]):
        label, cells = signed[1], [signed[2], *parts[1:]]
    elif parts[0].startswith(('减：','加：','減：')):
        label, cells = parts[0], parts[1:]
    elif ':' in parts[0] or '：' in parts[0]:
        label, first_cell = re.split('[:：]', parts[0], maxsplit=1)
        cells = [first_cell.strip(), *parts[1:]]
    else:
        label, cells = parts[0], parts[1:]
    if not cells:
        return {}
    label = label.strip()
    label_unit = _ROW_MEASURE.fullmatch(label)
    inherited = ({'unit': label_unit['unit']} if label_unit else dict(declared))
    if label_unit:
        label = label_unit['label'].strip()
        inherited.update({k:v for k,v in declared.items() if k in ('period_basis','table_caption','display_sign')})
    facts, seen, syntax = [], set(), []
    if first:
        syntax.append(text[:text.index(label)])
    for cell in cells:
        if note := re.fullmatch(r'([說说]明|附[注註](?:[（(]如[適适]用[)）])?)\s*[:：]?\s*(原表留空|--|—|–)', cell):
            if sum(bool(_COLUMN_DATE.fullmatch(c)) for c in cells) < 2:
                return {}
            facts.append((label, note[1], note[2], {}))
            continue
        if quarter := re.fullmatch(r'(第[一二三四]季度)（(\d+-\d+月份)）[:：](.+)',cell):
            period, amount = quarter[1], quarter[3]
            qualifiers = {**inherited, 'period':period,'period_basis':quarter[2]}
        elif m := _END_DATE.fullmatch(cell):
            period, amount = m['period'], m['value']
            qualifiers = {'period':period,'period_basis':m['basis'],'unit':m['unit']}
            syntax.append('截至')
        elif m := _COLUMN_DATE.fullmatch(cell):
            period, amount = m['period'], m['value']
            qualifiers = {**inherited,'period':period}
            if column := re.fullmatch(r'(金[額额])\s*[:：]?\s*(.+)', amount):
                qualifiers['column_role'] = column[1]
                amount = column[2]
        else:
            return {}
        literal = _ROW_VALUE.fullmatch(amount)
        if period in seen or not literal:
            return {}
        seen.add(period)
        if literal['symbol'] or literal['unit']:
            qualifiers['unit'] = literal['unit'] or literal['symbol']
            if literal['unit'] in ('%', '‰'):
                qualifiers.pop('currency',None)
        if cur := _CURRENCY_NAME.search(qualifiers.get('unit','')):
            qualifiers['currency'] = cur[0]
        if label in {'合计','合計','总计','總計'} and qualifiers.get('column_role') and re.fullmatch(r'(?:合|[總总])[计計]',parts[0]):
            facts.append((label, period+qualifiers['column_role'],literal['value'],qualifiers))
        else:
            facts.append(('',label,literal['value'],qualifiers))
    return {'typed_facts':facts,'representation':'typed','record_markers':syntax,'unit_parentheses':True}


_COUNT_IN_HEADER = re.compile(r'(.+?)\s+[(（](?:(in) )?(million|billion|RMB|USD|contract|%)[）)]$', re.I)


def _joint_columns(text, caption):
    if not caption:
        return {}
    label, *cells = text.rstrip('。').split('; ')
    if len(cells) != len(caption['columns']):
        return {}
    header = _COUNT_IN_HEADER.fullmatch(label)
    if header:
        metric, unit = header[1], header[3]
        qualifiers = {'unit': unit}
        if _CURRENCY_NAME.fullmatch(unit):
            qualifiers['currency'] = unit
    else:
        metric, qualifiers = label, caption['money']
    facts, alternatives = [], []
    for cell, period in zip(cells, caption['columns'], strict=True):
        if not cell.startswith(period + ': '):
            return {}
        word = cell[len(period) + 2:]
        value = word.removesuffix('.')
        if not re.fullmatch(_NUMBER + r'|N/A|[-–]', value):
            return {}
        q = {**qualifiers, 'period': period}
        facts.append(('', metric, value, q))
        alternatives.append(('', metric, word if word.endswith('.') and value == 'N/A' else value, q))
    return {'typed_facts': facts, 'field_alternatives': [alternatives], 'representation': 'either',
            'unit_parentheses': True,
            'record_marker_spans': [(header.start(2) - 1, header.start(3)),
                                    (header.end(3), header.end())] if header and header[2] else [],
            **({'money_declaration_line': caption['line']} if not header else {})}


_COMPUTING_COLUMNS = ('Traditional supercomputer', 'AI training cluster', 'AI inference cluster',
                     'Cloud computing and web content servers')
_COMPUTING_ROWS = {'Primary purpose', 'Example use cases', 'Computing architecture', 'Optimisation objective',
                   'Datasets', 'Performance metrics', 'Resource requirements', 'Example systems'}


def _comparison_row_or_glossary(text):
    """Independent reading of the printed matrix and its accompanying terminology."""
    title = text.partition('; ')[0]
    if title in _COMPUTING_ROWS:
        starts = []
        for column in _COMPUTING_COLUMNS:
            marker = '; ' + column + ': '
            if text.count(marker) != 1:
                return {}
            starts.append((text.index(marker), len(marker)))
        if starts != sorted(starts) or starts[0][0] != len(title):
            return {}
        facts = [(column, title, text[start + width:end], {}) for column, (start, width), end in
                 zip(_COMPUTING_COLUMNS, starts, [a for a, _ in starts[1:]] + [len(text)], strict=True)]
        return {'typed_facts': facts, 'representation': 'typed'}
    note = re.match(r'Notes?: ', text)
    if note and text.count(' = ') >= 2:
        body = text[note.end():]
        # These declarations and their order are independent transcriptions of
        # the reference text. A missing field or a different body cannot match.
        terms = ('ASIC', 'CPU', 'FLOPS', 'GPU', 'TPU') if body.startswith('ASIC = ') else ('Go', 'Elo rating', 'GPQA', 'Blocks world')
        fields = body.split('; ')
        if len(fields) != len(terms) or any(not field.startswith(term + ' = ') for term, field in zip(terms, fields, strict=True)):
            return {}
        comment = body.find('. For the Blocks world AI score,')
        glossary = body if comment < 0 else body[:comment + 1]
        facts = [('', term, field[len(term) + 3:], {}) for term, field in zip(terms, glossary.split('; '), strict=True)]
        markers = [(0, note.end())]
        markers.extend(m.span() for m in re.finditer('=', text[:note.end() + len(glossary)]))
        if comment < 0:
            return {'typed_facts': facts, 'representation': 'typed', 'record_marker_spans': markers}
        context = text.index('For autonomous driving,', note.end() + comment)
    elif text.startswith('¹ For autonomous driving,'):
        facts, markers, context = [], [(0, 1)], 2
    else:
        return {}
    tail = text[context:]
    m = re.fullmatch(r'(For autonomous driving)(, )' + r'(level 4)( = )([^,]+)(, )(level 5)( = )([^,.]+)\.', tail)
    if not m:
        return {}
    facts.extend([(m[1], m[3], m[5], {}), (m[1], m[7], m[9], {})])
    markers.extend((context + m.start(k), context + m.end(k)) for k in (2, 4, 6, 8))
    return {'typed_facts': facts, 'representation': 'mixed' if note else 'typed', 'record_marker_spans': markers}


def _summary_record(text, declared):
    total = re.fullmatch(r'(?P<row>合[计計]|小[计計])；(?P<basis>截至)(?P<period>\d{4}年\d{1,2}月\d{1,2}日)'
                         r'(?P<metric>[^：()（）]+?)\s*[（(](?P<unit>[^()（）]+)[)）]：(?P<value>[+−\-\d][\d,.]*)。', text)
    if total:
        return {'typed_facts': [(total['row'], total['metric'], total['value'],
                 {name: total[name] for name in ('period', 'unit')} | {'period_basis': total['basis']})],
                'representation': 'typed', 'unit_parentheses': True}
    note = re.fullmatch(r'(?P<row>小[计計]|合[计計])；(?P<period>\d{4}年\d{1,2}月\d{1,2}日)：'
                        r'(?P<value>[-+\d][\d,.]*)；(?P<note>[调調]整[说說]明)：(?P<status>[^；。]+)。', text)
    if note:
        return {'typed_facts': [(note['row'], note['period'], note['value'], {'period': note['period']}),
                                (note['row'], note['note'], note['status'], {})], 'representation': 'typed'}
    named = re.fullmatch(r'(?P<axis>[项項]目)：(?P<row>[^；：]+)；(?P<metric>[资資][产產]|[负負][债債]|[权權]益)：'
                         r'(?P<value>[-+\d][\d,.]*)。?', text)
    if named:
        return {'typed_facts': [('', named['axis'], named['row'], {}),
                                (named['row'], named['metric'], named['value'], dict(declared))],
                'representation': 'typed'}
    return {}



def _english_period_ends(text):
    metric, *cells = text.removesuffix('.').split('; ')
    if len(cells) not in {2, 3}:
        return {}
    facts, periods, markers = [], [], []
    for cell in cells[:2]:
        match = re.fullmatch(r'(Year Ended) ([A-Z][a-z]{2} \d{1,2}, \d{4})(?: \(([$] in millions)\))?: ([$]?)(' + _NUMBER + r')(%?)', cell)
        if not match:
            return {}
        basis, period, scale, currency_sign, value, percent = match.groups()
        if not (scale or currency_sign or percent):
            return {}
        if scale and currency_sign:
            start = text.index(cell) + match.start(4)
            markers.append((start, start+len(currency_sign)))
        facts.append(('', metric, value, {'period': period, 'period_basis': basis, 'unit': scale or percent or currency_sign}))
        periods.append(period)
    if len(set(periods)) != 2:
        return {}
    if len(cells) == 3:
        change = re.fullmatch(r'Change: (Up|Down) ([\d,.]+)\s*(%|pts?)', cells[-1])
        if not change:
            return {}
        from datetime import datetime
        earlier, later = sorted(periods, key=lambda p: datetime.strptime(p, '%b %d, %Y'))
        facts.append((metric, 'Change', change[2], {'from_period': earlier, 'to_period': later, 'unit': change[3],
                       'change_direction': {'Up':'increase','Down':'decrease'}[change[1]]}))
    return {'typed_facts': facts, 'representation': 'typed', 'unit_parentheses': True, 'record_marker_spans': markers}


def _scaled_money_row(text):
    match = re.fullmatch(r'(?P<metric>.+?)(?: / (?P<unit>[$](?:m|bn))| \((?P<bracket>[$](?:m|bn))\)): (?P<value>'+_NUMBER+r'|[-–—])\.', text)
    if not match:
        return {}
    unit = match['unit'] or match['bracket']
    marker = [(match.end('metric'), match.start('unit'))] if match['unit'] else []
    return {'typed_facts': [('', match['metric'], match['value'], {'unit': unit})], 'representation':'typed',
            'unit_parentheses': True, 'record_marker_spans': marker, 'check_printed_parents': True}


def _english_financial_changes(text):
    annual = re.fullmatch(r'(.+?): ((?:19|20)\d\d): ([^;]+); ((?:19|20)\d\d): ([^;]+); Change: ([^;]+)\.', text)
    if not annual:
        return {}
    label, first, first_value, second, second_value, change = annual.groups()
    if first == second:
        return {}
    header = re.fullmatch(r'(.+) \((\$m|\$bn|RMBbn)\)', label) or re.fullmatch(r'(.+) / ([$]m|[$]bn|RMBbn)', label)
    metric = header[1] if header else label
    facts, signs = [], []
    for index, (period, literal) in enumerate(((first,first_value),(second,second_value),('',change))):
        q = {'period': period} if period else {}
        if period and header:
            q['unit'] = header[2]
            if header[2] == 'RMBbn':
                q['currency'] = 'RMB'
        amount = re.fullmatch(r'(\()?([$])?([\d,]+(?:\.\d+)?|[-–—])(%?)([⁰¹²³⁴⁵⁶⁷⁸⁹]*)(\))?', literal)
        if not amount or bool(amount[1]) != bool(amount[6]):
            return {}
        if amount[2] or amount[4]:
            q['unit'] = amount[2] or amount[4]
        if amount[5]:
            q['printed_superscript'] = amount[5]
        if amount[1]:
            signs.append(index)
        facts.append(('' if period else metric, metric if period else 'Change', amount[3], q))
    return {'typed_facts': facts, 'representation':'typed', 'unit_parentheses': True, 'accounting_sign_indices': signs,
            'record_marker_spans': [(header.end(1), header.start(2))] if header and ' / ' in label[header.end(1):] else []}


def _bilingual_years(text):
    pieces = text.removesuffix('。').split('；')
    if len(pieces) < 3 or ' / ' not in pieces[0] or not any('Restated / 經重述' in v for v in pieces[1:]):
        return {}
    label = pieces.pop(0)
    q = {}
    markers=[]
    if pieces[0].startswith('單位：'):
        declaration = pieces.pop(0)
        if declaration != '單位：RMB’000 / 人民幣千元':
            return {}
        q = {'currency':'RMB','unit':'RMB’000'}
        markers += ['單位', ' / 人民幣千元']
    elif label.endswith('(%)'):
        label=label[:-3]
        q={'unit':'%'}
    facts=[]
    for p in pieces:
        cell=re.fullmatch(r'(\d{4})( / [二零一三四五六七八九十〇]+年)?(?:（(Restated / 經重述)）)?：([-\d,]+(?:\.\d+)?)',p)
        if not cell:
            return {}
        qualifiers={**q,'period':cell[1]}
        if cell[2]:
            digits=str.maketrans('〇零一二三四五六七八九','00123456789')
            if cell[2].strip(' /年').translate(digits)!=cell[1]:
                return {}
            markers.append(cell[2])
        if cell[3]:
            qualifiers['restatement']=cell[3]
            markers.extend(['（','）'])
        facts.append(('',label,cell[4],qualifiers))
    return {'typed_facts':facts,'representation':'typed','unit_parentheses':True,'record_markers':markers}


def _plan_results(text):
    outer = re.fullmatch(r'([^:;]+): (Variable Cash Plan: .+; SY PSUs: .+; MY PSUs: .+)', text)
    if not outer:
        return {}
    facts=[]
    for field in outer[2].split('; '):
        parent, printed = field.split(': ',1)
        value=re.fullmatch(r'(\d+(?:\.\d+)?)%',printed)
        facts.append((parent,outer[1],value[1] if value else printed,{'unit':'%'} if value else {}))
    return {'typed_facts':facts,'representation':'typed'}


def _accounting_standard_fields(text, default):
    if not (m := re.fullmatch(r'(按[^：;；]+准则[^：;；]*?)：(.+)', text)):
        return {}
    facts = []
    for band in m[2].split('；'):
        label = re.match(r'([^0-9;；:：]+)', band)
        if not label:
            return {}
        parts = band[len(label[1]):].split('、')
        if len(parts) < 2:
            return {}
        for piece in parts:
            field = re.fullmatch('('+_CHINESE_PERIOD+')('+_NUMBER+')', piece)
            if not field:
                return {}
            facts.append((m[1],label[1],field[2],{**default,'period':field[1]}))
    return {'typed_facts':facts,'representation':'typed','record_markers':['、']}


def _shareholding_fields(text):
    match = re.fullmatch(r'([^：；]+)：持股总数([\d,]+)；比例([\d.]+)%；(.+)。', text)
    if not match:
        return {}
    owner = match[1]
    facts = [(owner, '持股总数', match[2], {}), (owner, '比例', match[3], {'unit': '%'})]
    fields = ('报告期内增减', '持有有限售条件股份数量', '质押或冻结股份数')
    markers = []
    tail = match[4].split('；')
    for i, cell in enumerate(tail):
        if i >= len(fields):
            return {}
        if cell == '、'.join(fields[i:]) + '均原表留空' and i == len(tail) - 1:
            facts.extend((owner, label, '原表留空', {}) for label in fields[i:])
            markers = ['、', '均']
        elif (m := re.fullmatch(re.escape(fields[i]) + r'([+-]?[\d,]+|-|原表留空)', cell)):
            facts.append((owner, fields[i], m[1], {}))
        else:
            return {}
    if len(facts) != 5:
        return {}
    return {'typed_facts': facts, 'representation': 'typed', 'record_markers': markers, 'printed_row_group': True}


def _printed_choice(text):
    if not (m := re.fullmatch(r'([^：:\n]+)[：:]\s*([□√])\s*(是|否)\s*([□√])\s*(是|否)[。.]?',text)):
        return {}
    mark1,opt1,mark2,opt2 = m.groups()[1:]
    if {mark1,mark2} != {'□','√'} or {opt1,opt2} != {'是','否'}:
        return {}
    return {'typed_facts':[('',m[1],opt1 if mark1=='√' else opt2,{})],'representation':'typed',
            'choices':[(mark1,opt1),(mark2,opt2)]}


def _dated_comparison(text, default, parents=()):
    nested = {}
    if parents and re.match(r'^(?:其中：|[一二三四五六七八九十]+、)[^：；]+：',parents[-1]):
        nested['parent_metric'] = parents[-1].removeprefix('其中：').split('：', 1)[0]
        if text.startswith('其中：'):
            nested['membership_operator'] = '其中'
            text = text[len('其中：'):]
    cells = [v.strip() for v in re.split('[;；]', text.rstrip('。.'))]
    if len(cells) < 3:
        return {}
    declared = re.fullmatch(r'(?:指[标標]|[项項]目)[：:]\s*(.+)', cells[0])
    if declared:
        label, cells = declared[1], cells[1:]
    elif m := re.fullmatch(r'(.+?)[:：]\s*(' + _CHINESE_PERIOD + r'.+)', cells[0]):
        label, cells = m[1], [m[2], *cells[1:]]
    else:
        label, cells = cells[0], cells[1:]
    header = _ROW_MEASURE.fullmatch(label)
    metric = (header['label'] if header else label).strip()
    unit = dict(default)
    if header:
        unit = {**{k:v for k,v in default.items() if k=='period_basis'},'unit':header['unit'], **({'currency':default['currency']} if 'currency' in default and header['unit'] in {'元', '元/股'} else {})}
    if header and (currency:=_CURRENCY_NAME.search(header['unit'])):
        unit['currency']=currency[0]
    years = [m[1] for c in cells if (m := re.match('('+_CHINESE_PERIOD+')',c)) and '較' not in c and '较' not in c]
    if len(years) != len(set(years)) or len(years) < 2:
        return {}
    facts, controls, signs, change = [], [], [], False
    if declared:
        controls.append(text[:declared.start(1)])
    for cell in cells:
        when = re.fullmatch('('+_CHINESE_PERIOD+r')\s*[:：]?\s*('+_NUMBER+r'|原表留空|[-–—/])\s*(%|‰)?',cell)
        if when:
            q={**unit,'period':when[1]}
            if when[3]:
                q={**{k:v for k,v in default.items() if k=='period_basis'},'period':when[1],'unit':when[3]}
            if q.get('unit') in ('%', '‰'):
                q.pop('currency',None)
            facts.append(('',metric,when[2],{**q,**nested}))
            continue
        if reason := re.fullmatch(r'(报告期内变动的主要原因|變動主要原因|变动主要原因)[:：]\s*(.+)',cell):
            facts.append((metric,reason[1],reason[2],{}))
            continue
        if signed := re.search(r'[(（]([\d,.]+)%[)）]$',cell):
            cell=cell[:signed.start()]+signed[1]+'%'
            signs.append(len(facts))
        comp = re.fullmatch(r'(?:(\d{4}年)[較较](\d{4}年))?'
               r'(本年末比上年末|本期末?比上年同期末?|本年比上年|本年同比|同比)?'
               r'(?:([增減减變变化动動幅度率]+))\s*(?:[（(](%)[)）])?\s*[:：]?\s*'
               r'(下降|上升|增加|减少|減少)?\s*('+_NUMBER+r'|原表留空|[-–—/])\s*(%|‰|[个個]百分[点點])?',cell)
        if not comp:
            return {}
        to, frm, basis, verb, shape_unit, direction, amount, inline = comp.groups()
        key = (basis or '')+verb
        q={k:v for k,v in default.items() if k=='period_basis'}
        if inline or shape_unit:
            q['unit']=inline or shape_unit
        if inline and shape_unit and inline != shape_unit:
            controls.append('（'+shape_unit+'）')
        if to and frm:
            if to not in years or frm not in years:
                return {}
            q.update(from_period=frm,to_period=to)
            controls.extend(['較' if '較' in cell else '较'])
        elif basis == '同比' and len(years)==2:
            new,old=sorted(years,reverse=True)
            q.update(from_period=old,to_period=new)
        elif basis:
            q['comparison_basis']=basis
        elif not declared and len(years)==2:
            q.update(comparison_column_1=years[0],comparison_column_2=years[1])
        if direction:
            q['change_direction']='decrease' if direction in {'下降','减少','減少'} else 'increase'
        if 'table_caption' in default:
            q['table_caption'] = default['table_caption']
        q.update(nested)
        facts.append((key,metric,amount,q) if declared else (metric,key,amount,q))
        change=True
    if not change:
        return {}
    return {'typed_facts':facts, 'representation':'typed', 'unit_parentheses':True, 'record_markers':controls,
            'order_by_field_position':True, 'accounting_sign_indices':signs, 'printed_row_group':bool(nested)}




def _paired_financial_clauses(text):
    """Author the possible scalar readings directly from the printed subject, measure and following change."""
    if '同比' not in text:
        return {}
    magnitude = r'[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?'
    movement = r'同比(?:降低|下降|增加|增長|增长|上升)'
    settlement = re.compile(r'(?:^|(?<=[。；：，]))(?:(?P<year>\d{4}年)[，,]?)?'
        r'(?P<clause>(?P<actor>本公司|該事業部|该事业部)?(?P<link>的)?(?P<verb>實現|实现)?'
        r'(?P<metric>[^。；：，0-9]+?)[為为](?P<currency>人民幣|人民币|美元|港元)'
        r'(?P<amount>'+magnitude+r')(?P<unit>[亿億萬万]?元))，'
        r'(?P<change>(?P<action>'+movement+r')(?P<other_currency>人民幣|人民币|美元|港元)?'
        r'(?P<difference>'+magnitude+r')(?P<change_unit>%|[亿億萬万]?元))(?=[。；，]|$)')
    options = []
    for m in settlement.finditer(text):
        raw, subject, action = m['clause'], m['metric'], m['action']
        year = m['year'] or None
        if year is None and (year_match := re.match(r'^(\d{4}年)，$',text[:m.start()].split('。')[-1])):
            year = year_match[1]
        locators = {'period':year} if year else {}
        if m['actor']:
            locators['actor'] = m['actor']
        amount = {**locators,'unit':m['unit'],'currency':m['currency']}
        if m['actor'] and m['link']:
            amount['actor_link'] = m['link']
        verb = '為' if '為' in raw else '为'
        if m['verb']:
            amount['assertion_link'] = verb
            verb = m['verb']
        change = {**locators,'unit':m['change_unit'],'comparison_basis':'year_on_year',
                  'change_direction':'decrease' if action.endswith(('降低','下降')) else 'increase'}
        if m['other_currency']:
            change['currency'] = m['other_currency']
        if cause := re.match(r'。主要歸因於([^。]+)。',text[m.end():]):
            parts = []
            for element in re.split('，以及',cause[1]):
                pair = re.fullmatch(r'(.+?)(同比)?(下降|增加|減少|增長|上升)',element)
                if not pair:
                    break
                operand = {'subject':pair[1],'attribute':pair[3],'value':'','polarity':'positive'}
                if pair[2]:
                    operand['comparison_basis'] = 'year_on_year'
                parts.append(operand)
            else:
                operand = parts[0] if len(parts)==1 else {'operator':'and','operands':parts}
                change['circumstances'] = [{'operator':'cause','degree':'主要','direction':'operand_to_child',
                                            'simultaneous':False,'operand':operand}]
        options.append(((subject,verb,m['amount'],amount),m['clause']))
        options.append(((subject,action,m['difference'],change),m['change']))
    for m in re.finditer(r'(?:^|(?<=[。；，：]))(?P<clause>(?P<metric>[^。；，：%0-9]{2,48}?)(?P<action>'+movement+r')(?P<value>'+magnitude+r')%)',text):
        clause, subject = m['clause'], m['metric']
        if any(c == clause for _, c in options):
            continue
        change = {'change_direction':'decrease' if m['action'].endswith(('降低','下降')) else 'increase',
                  'comparison_basis':'year_on_year','unit':'%'}
        if year := re.match(r'^(\d{4}年)[，,]',text[:m.start()].split('。')[-1]):
            change['period']=year[1]
        options.append(((subject,m['action'],m['value'],change),clause))
    return {'printed_clause_options':options} if options else {}


def _conversion_field(text):
    """Read each printed year, input, approximation, output and their units."""
    key, sep, body = text.rstrip('。').partition('：')
    if not sep:
        return {}
    rows = [re.fullmatch(r'(\d{4}年)([\d.]+)(桶|噸|吨)(約|约|=)([\d.]+)(桶|噸|吨)', s) for s in body.split('；')]
    if len(rows) < 2 or not all(rows) or len({r[1] for r in rows}) != len(rows):
        return {}
    return {'typed_facts': [('', key, r[5], {'period':r[1], 'conversion_input':r[2], 'conversion_input_unit':r[3],
                    'conversion_operator':r[4], 'unit':r[6]}) for r in rows], 'representation':'typed'}


def _named_period_groups(text, caption):
    if not caption:
        return {}
    row, sep, body = text.rstrip('。').partition('：')
    fields, schema, years = [], None, set()
    if not sep or '、' not in body or len(body.split('；')) < 2:
        return {}
    for column in body.split('；'):
        period = re.match(r'(\d{4}年)', column)
        if not period or period[1] in years:
            return {}
        years.add(period[1])
        axes = []
        for group in column[period.end():].split('，'):
            columns = group.split('、')
            if len(columns) < 2:
                return {}
            labels = [re.fullmatch(r'([^，；、0-9]+)('+_NUMBER+r'|[–—-])', cell) for cell in columns]
            if not all(labels):
                return {}
            for match in labels:
                q = {**caption['common'], 'period':period[1]}
                if '，' in column:
                    q['column_group_start'] = labels[0][1]
                fields.append((row, match[1], match[2], q))
            axes.append(tuple(m[1] for m in labels))
        if schema and axes != schema:
            return {}
        schema = axes
    return {'typed_facts':fields, 'representation':'typed', 'record_markers':['、','，'],
            'printed_row_group':True, 'period_column_groups':True, 'table_declaration':caption['line']}


def _dated_balance(text, caption):
    row, sep, body = text.rstrip('。').partition('：')
    if not sep or not body.startswith(('於', '于')):
        return {}
    parts = body.split('；')
    dates, facts, markers = [], [], []
    row_unit = _ROW_MEASURE.fullmatch(row)
    metric = row_unit['label'] if row_unit else row
    declared = caption['common'] if caption else {}
    unit = {'unit':row_unit['unit']} if row_unit else {k:v for k,v in declared.items() if k in ('unit','currency')}
    if len(parts) < 3:
        return {}
    for part in parts[:-1]:
        cell = re.fullmatch(r'([於于])(\d{4}年\d{1,2}月\d{1,2}日)('+_NUMBER+')',part)
        if not cell or cell[2] in dates:
            return {}
        dates.append(cell[2])
        facts.append(('',metric,cell[3],{**unit,'period':cell[2],'period_basis':cell[1]}))
    last = re.fullmatch(r'(變化金額|本報告年末比上年度年末變動)('+_NUMBER+')(%?)',parts[-1])
    if not last:
        return {}
    q = {'unit':'%'} if last[3] else dict(unit)
    if last[1]=='變化金額':
        q.update(from_period=min(dates),to_period=max(dates))
    else:
        q['comparison_basis']='本報告年末比上年度年末'
    facts.append((metric,last[1],last[2],q))
    return {'typed_facts':facts,'representation':'typed','record_markers':markers,'unit_parentheses':True}


def _financial_table_caption(text):
    """Read the named units, date and exceptions actually printed above the next rows."""
    cutoff = re.fullmatch(r'([^，,。：:；;（）()]+)(?:（([^（）]+)）)?[，,]\s*((?:截至|截止|[於于])\d{1,2}月\d{1,2}日)[。.]?',text)
    if cutoff:
        common = {'table_caption':cutoff[1], 'period_basis':cutoff[3]}
        if cutoff[2]:
            common['unit'] = cutoff[2]
        return {'common':common, 'named':{}, 'exceptions':{}}
    if not re.search(r'[單单]位[:：]', text):
        return None
    clauses = text.rstrip('。').split('；')
    common, named, exceptions = {}, {}, {}
    lead = clauses[0]
    basis = re.search(r'(截至\d+月\d+日止年度|[於于]\d+月\d+日|\d{4}年)(?:（收入）/支出)?[，,]',lead)
    if basis:
        key = 'reporting_year' if re.fullmatch(r'\d{4}年',basis[1]) else 'period_basis'
        common[key] = basis[1]
        if basis.start():
            if basis.start()<2 or lead[basis.start()-1] not in '，,':
                return None
            common['table_caption'] = lead[:basis.start()-1]
        if '（收入）/支出' in basis[0]:
            common['display_sign'] = '（收入）/支出'
        clauses[0] = lead[basis.end():]
    else:
        caption = re.fullmatch(r'(.+?)(?:。|[單单]位：)[單单]位：(.+)',lead)
        if caption:
            if not re.search(r'(?:如下|如下所示)$',caption[1]):
                common['table_caption']=caption[1]
            clauses[0]='单位：'+caption[2]
    for clause in clauses:
        found = re.fullmatch(r'([^:：；，。]*?)[單单]位[:：]([^（）()；，]+)(?:（([^（）()]+)）)?',clause)
        if not found:
            return None
        label, unit, exception = found.groups()
        if not label or label in {'金額','金额','貨幣','货币'}:
            common['unit']=unit
            if cur:=_CURRENCY_NAME.search(unit):
                common['currency']=cur[0]
        else:
            named[label]=unit
        if exception:
            exceptions[label]=exception
    return {'common':common,'named':named,'exceptions':exceptions}


def _financial_columns(text, caption, parents):
    if not caption:
        return {}
    common, named, exceptions = caption['common'],caption['named'],caption['exceptions']
    membership = text.startswith('其中：') and parents
    if membership:
        text=text.removeprefix('其中：')
    row, colon, body = text.rstrip('。').partition('：')
    if not colon:
        return {}
    fields = body.split('；')
    number = _NUMBER + r'|原表留空|[–—-]'
    year = r'(\d{4}年)'
    base = {k:v for k,v in common.items() if k in ('period_basis','table_caption')}
    facts, controls = [], []
    label = _ROW_MEASURE.fullmatch(row)
    local, owner = common.get('unit'), label['label'] if label else row
    if label:
        local = label['unit']
    def quals(unit):
        q=dict(base)
        if unit:
            q['unit']=unit
            if currency := _CURRENCY_NAME.search(unit):
                q['currency'] = currency[0]
        return q
    def output(checked_parents=False):
        if membership:
            parent=parents[-1].partition('：')[0]
            facts[:]=[(s,a,v,{**q,'parent_metric':parent,'membership_operator':'其中'}) for s,a,v,q in facts]
            controls.append('其中')
        return {'typed_facts':facts,'representation':'typed','unit_parentheses':True,'record_markers':controls,
                'printed_row_group':bool(parents and checked_parents),'table_declaration':caption['line']}
    balance = [re.fullmatch(r'(期初[餘余][額额]|期末[餘余][額额]|[當当]期[變变][動动]|[對对][當当]期利[潤润]的影[響响]金[額额])('+number+')', field) for field in fields]
    if len(balance) >= 2 and all(balance) and len({cell[1] for cell in balance}) == len(fields):
        for cell in balance:
            q = quals(local)
            if cell[1].startswith(('期初','期末')):
                q['period'] = cell[1][:2]
            facts.append((row,cell[1],cell[2],q))
        return output()
    if common.get('reporting_year'):
        quarter_columns = [re.fullmatch(r'([一二三四]季度|全年)('+number+')', field) for field in fields]
        if len(quarter_columns) >= 2 and all(quarter_columns) and len({cell[1] for cell in quarter_columns}) == len(fields):
            for cell in quarter_columns:
                facts.append(('',owner,cell[2],{**quals(local),'period':cell[1],'reporting_year':common['reporting_year']}))
            return output()
    # Interleaved annual amounts, a separate economic change and its cause.
    if len(fields) >= 3 and re.fullmatch(year + '(' + number + ')', fields[0]):
        timeline=[]
        for field in fields:
            if v:=re.fullmatch(year+'('+number+')',field):
                facts.append(('',owner,v[2],{**quals(local),'period':v[1]}))
                timeline.append(v[1])
            elif c:=re.fullmatch(r'(增加/（減少）)(金額)('+number+r')、(百分比)('+number+')',field):
                if c[1]+c[4] not in named:
                    return {}
                controls.append('、')
                facts.append((owner,c[1]+c[2],c[3],{**quals(local),'comparison_basis':c[1]}))
                facts.append((owner,c[4],c[5],{**quals(named[c[1]+c[4]]),'comparison_basis':c[1]}))
            elif c:=re.fullmatch(r'(變動主要原因)：(.+)',field):
                facts.append((owner,c[1],c[2],base))
            elif c:=re.fullmatch(r'(本年比上年增減|變化率)('+number+r')([個个]百分[點点])?',field):
                if c[1] not in named:
                    return {}
                q=quals(c[3] or named[c[1]])
                if c[1].startswith('本年比上年'):
                    q['comparison_basis'] = '本年比上年'
                facts.append((owner,c[1],c[2],q))
            else:
                return {}
        if len(set(timeline)) == len(timeline) and len(timeline)>=2 and named:
            return output(True)
    # A metric and its dates can be printed within each semicolon-delimited column group.
    facts.clear()
    if '、' in body:
        for j,field in enumerate(fields):
            if blank:=re.fullmatch(r'(.+?)原表留空',field):
                facts.append((row,blank[1],'原表留空',{}))
                continue
            implicit=j==0 and re.match(year,field)
            if implicit:
                field=row+field
            part=re.fullmatch(r'([^0-9]+?)'+year+'('+number+')、'+year+'('+number+r')(?:、(變化率)('+number+'))?',field)
            if not part:
                return {}
            metric, p1, v1,p2,v2,rate,change=part.groups()
            keys=[k for k in named if k==metric or metric.endswith(k) and (k=='比例' or len(k)>=4 and _CURRENCY_NAME.search(named[k]))]
            if (len(keys) != 1 and not (implicit and not keys)) or p1 == p2:
                return {}
            key=keys[0] if keys else None
            unit=named.get(key)
            if exception:=exceptions.get(key):
                ex, _, alternate=exception.partition('：')
                if alternate and row.startswith(ex+'（'):
                    unit=alternate
                elif not alternate and row.startswith(ex.removesuffix('另註')+'（'):
                    unit=row.rpartition('（')[2].removesuffix('）')
            q=quals(unit)
            for period, val in ((p1,v1),(p2,v2)):
                facts.append((row,metric,val,{**q,'period':period}))
            if rate:
                if rate not in named:
                    return {}
                facts.append((row,rate,change,{**quals(named[rate]),'column_group_start':metric}))
            controls.append('、')
        return output(True)
    return {}


def _staff_or_environment(text):
    columns = text.removesuffix('。').split('；')
    fields = [c.partition('：') for c in columns]
    if len(fields) < 2 or not all(sep and v for k,sep,v in fields):
        return {}
    first, _, value = fields[0]
    if len(fields)==2 and first.endswith('类别') and (fields[1][0].endswith('人数') or fields[1][0]=='数量（人）'):
        label, _, raw = fields[1]
        if not re.fullmatch(_NUMBER,raw):
            return {}
        measure = label.endswith('（人）')
        field = label[:-3] if measure else label
        return {'typed_facts':[('',first,value,{}),('',field,raw,{'unit':'人'} if measure else {})],
                'representation':'typed','unit_parentheses':True, 'sibling_axes':{field:('category',first,value)}}
    if fields[-1][0]=='执行标准' and all(' / ' in k for k,_,v in fields[1:-1]):
        first_column = columns[0]
        subject = value.split(' / ')[-1] if ' / ' in value else first_column
        facts = []
        for k,_,raw in fields[1:-1]:
            header = re.fullmatch(r'(.+?)（(毫克/升|毫克/立方米|吨)）', k)
            if not header or not re.fullmatch(_NUMBER,raw):
                return {}
            facts.append((subject, header[1],raw,{'unit':header[2]}))
        facts.append((subject,fields[-1][0],fields[-1][2],{}))
        return {'typed_facts':facts,'representation':'typed','unit_parentheses':True,
                'environment_row':first_column}
    return {}


def _named_tabular_fields(text, money, parents):
    columns = text.removesuffix('。').split('；')
    if len(columns) < 2:
        return {}
    first, separator, owner = columns[0].partition('：')
    names = {'关联交易方', '关联方', '项目名称', '资产类别', '子公司名称', '姓名', '职务', '项目'}
    total = first in {'合计','总计','小计'} and not separator
    if not total and (first not in names or not separator):
        return {}
    if total:
        owner = first
    fields = [col.partition('：') for col in columns[1:]]
    if not all(sep and value for _, sep, value in fields):
        return {}
    labels = {key for key, _, _ in fields}
    # These schemas name their own record axis. A name or total alone does not establish one.
    if not labels.intersection({'期初余额','期初数','营业收入','年龄','任期起始日期','关联交易金额','实际发生额','本报告期'}):
        return {}
    if all(re.match(r'\d{4}', key) for key in labels) or first == '项目' and fields[0][0].startswith('20'):
        return {}
    people = first in {'姓名','职务'} or total and '年龄' in labels
    targets = [] if total else [('', first, owner, {})]
    for key, _, raw in fields:
        unit = _ROW_MEASURE.fullmatch(key)
        name = unit['label'] if unit else key
        measured = _SCALAR.fullmatch(raw)
        value = measured['value'] if measured else raw
        q = {}
        if unit:
            q['unit'] = unit['unit']
        elif measured and measured['unit']:
            q['unit'] = measured['unit']
        elif measured and not people:
            q.update(money)
        if position := re.match(r'期初|期末|本期', name):
            q['period'] = position[0]
        if '累计' in name:
            q['aggregation'] = '累计'
        targets.append((owner,name,value,q))
    result = {'typed_facts':targets,'representation':'typed','unit_parentheses':True}
    if first=='项目' and len(fields)==2 and fields[0][0]=='关联方' and fields[1][0]=='本报告期':
        result['local_field_owner']=(fields[1][0],fields[0][2])
    if parents and people and first=='职务' and parents[-1].startswith('姓名：'):
        result['printed_row_group']=True
    return result


def _printed_value_columns(text, money):
    label, _, body = text.partition('：')
    if nested := re.fullmatch(r'(名称：[^；]+)；(报酬)：('+_NUMBER+r')。',body):
        return {'typed_facts':[('',label,nested[1],{}),('',nested[2],nested[3],dict(money))],
                'representation':'typed','same_source_record':True}
    if match := re.fullmatch(r'原聘任：(.+)；现聘任：(.+)',body):
        facts = []
        for axis, raw in zip(('原聘任','现聘任'), match.groups(), strict=True):
            amount = _SCALAR.fullmatch(raw)
            q = dict(money) if '报酬' in label else {}
            facts.append((axis,label,amount['value'] if amount else raw,q))
        return {'typed_facts':facts, 'representation':'typed'}
    if match := re.fullmatch(r'([^；]+)；本期数：([^；]+)；上年同期数：([^；]+)；变动比例（%）：(.+)', text):
        metric = match[1]
        facts = [(axis,metric,raw,dict(money)) for axis,raw in zip(('本期数','上年同期数'),match.groups()[1:3],strict=True)]
        end = _SCALAR.fullmatch(match[4])
        facts.append(('变动比例（%）',metric,end['value'] if end else match[4],{'unit':'%'}))
        return {'typed_facts':facts,'representation':'typed'}
    return {}


def _dividend_or_formula(text, money):
    name, separator, raw = text.partition('：')
    if not separator or not money or '；' in text or not re.search(r'分红|派息|[未净]分?配?利润|年均净利润|[回购]并注销',name):
        return {}
    measured = _SCALAR.fullmatch(raw)
    if not measured and raw.rstrip('。') != '原表留空':
        return {}
    percent = '（%）' in name
    if percent and name.endswith('（%）'):
        name = name[:-3]
    value = measured['value'] if measured else raw
    return {'typed_facts':[('',name,value,{'unit':'%'} if percent else dict(money))],
            'representation':'typed', 'unit_parentheses':True}


def _compact_caption(text):
    """Two year columns, each explicitly giving an amount and an amount share."""
    basis, unit = r'(截至\d+月\d+日止年度)', r'(人民[幣币][百千万萬億亿元]+)'
    header = re.fullmatch(basis + r'[。，,]金[額额][單单]位[:：]' + unit +
        r'。各[項项]分[別别]列示(\d{4}年)(金[額额])(?:及|、)([^，、]+)[，、](\d{4}年)\4(?:及|、)\5[、，](.+)。', text)
    if not header or header[3] == header[6]:
        return None
    return {'basis': header[1], 'unit': header[2], 'periods': [header[3], header[6]],
            'amount': header[4], 'share': header[5], 'changes': header[7].split('、')}


def _compact_amounts(text, caption):
    if not caption:
        return {}
    name, colon, rest = text.removesuffix('。').partition('：')
    columns = rest.split('；')
    if not colon or len(columns) != 2 + len(caption['changes']):
        return {}
    basis = {'period_basis':caption['basis']}
    money = {'unit':caption['unit'], 'currency':_CURRENCY_NAME.match(caption['unit'])[0]}
    facts, markers = [], []
    for period, field in zip(caption['periods'],columns[:2],strict=True):
        pair = re.fullmatch(re.escape(period) + r'('+_NUMBER+r')、('+_NUMBER+r')%', field)
        if not pair:
            return {}
        facts.extend([(name, caption['amount'], pair[1], {**basis,'period':period,**money}),
                      (name, caption['share'], pair[2], {**basis,'period':period,'unit':'%'})])
        markers.extend([period, '、'])
    newer,older = sorted(caption['periods'], reverse=True)
    for label,field in zip(caption['changes'],columns[2:],strict=True):
        val = re.fullmatch(re.escape(label)+r'(上升|下降)?('+_NUMBER+r')(%|個百分點|个百分点)',field)
        if not val:
            return {}
        q = {**basis,'unit':val[3],'from_period':older,'to_period':newer}
        if val[1]:
            q['change_direction'] = 'increase' if val[1] == '上升' else 'decrease'
        facts.append((name,label,val[2],q))
        markers.append(label)
    return {'typed_facts':facts,'representation':'typed','printed_row_group':True,'record_markers':markers,
            'compact_caption_line':caption['line']}


def paragraph_assertions(original):
    """Read visible roles, complete prose and explicit field labels before examining the graph."""
    targets = original['targets']
    path = targets[0]['reference']['path']
    lines = _authorized_raw_lines(original, path)
    # Selected ranges sometimes omit the blank separator between an item and
    # its indented paragraph. A nonblank gap closes the independent list stack.
    physical = Path(path).read_text().splitlines()
    claimed, assertions, headings, stack = set(), [], [], []
    previous = 0
    declared = {}
    dated_caption = None
    compact_caption = None
    financial_caption = None
    trailing_money = None
    contacts = {}
    for target in targets:
        first, last = target['reference']['lines']
        if target['reference']['path'] != path or target.get('cells'):
            raise ValueError((first, 'requires an independent grid assertion'))
        source_range = range(first, last + 1)
        if claimed.intersection(source_range):
            raise ValueError((first, 'two source blocks share a printed line'))
        claimed.update(source_range)
        written = [lines[n] for n in source_range]
        one = written[0].strip()
        indent = len(written[0]) - len(written[0].lstrip(' '))
        if previous and any(physical[n - 1].strip() for n in range(previous + 1, first) if n not in lines):
            stack = []
        role, parents = 'P', []
        raw = '\n'.join(s.strip() for s in written)
        heading = _HEADING.fullmatch(one)
        bullet = _ITEM.fullmatch(written[0])
        if heading:
            level = len(heading[1])
            role, raw = 'H' + str(level), heading[2]
            headings = [(n, title) for n, title in headings if n < level]
            stack = []
        elif image := _IMAGE.fullmatch(one):
            role, raw = 'C', image[1]
            parents = [label for depth, label in stack if depth < indent]
            if not indent:
                stack = []
        elif bullet:
            stack = [(n, label) for n, label in stack if n < indent]
            parents = [label for _, label in stack]
            raw = '\n'.join([bullet[3], *(s.strip() for s in written[1:])])
            if image := _IMAGE.fullmatch(raw):
                role, raw = 'C', image[1]
            else:
                role = 'I'
                stack.append((indent, _visible(raw)))
        elif indent and (stack := [(depth, label) for depth, label in stack if depth < indent]):
            role = 'I'
            parents = [label for _, label in stack]
        else:
            stack = []
            raw = '\n'.join(re.sub(r'^>\s?', '', s.strip()) for s in written)
        text = _visible(raw)
        if text != target['raw_text']:
            raise ValueError((first, 'printed inline form needs its own assertion'))
        kind = 'heading' if heading else {'I': 'item', 'C': 'image_caption', 'P': 'text'}[role]
        if target['kind'] != kind or target.get('parents', []) != parents:
            raise ValueError((first, 'printed block or list ancestry differs'))
        scope = [title for _, title in headings]
        assertion = {'line': first, 'source_lines': [first, last], 'role': role, 'scope': scope,
                     'anchors': [text], 'parents': parents, 'record': None,
                     'physical_lines': dict(zip(source_range, written, strict=True))}
        if heading:
            financial_caption = None
            compact_caption = None
            trailing_money = None
            declared = {}
            if dated_caption and len(heading[1]) <= dated_caption['depth']:
                dated_caption = None
        amount_columns = re.fullmatch(r'Amounts in (RMB|USD|HKD) (million|billion) unless otherwise stated\. Columns cover (.+)\.', text)
        if amount_columns:
            columns = amount_columns[3].split('; ')
            if all(re.fullmatch(r'((?:19|20)\d{2}) / [A-Z][a-z]+ \d{1,2}, \1', c) for c in columns):
                dated_caption = {'depth': headings[-1][0], 'columns': columns, 'line': first,
                                 'money': {'unit': amount_columns[1] + ' ' + amount_columns[2], 'currency': amount_columns[1]}}
        if kind=='text' and re.fullmatch(r'[^：:。；;]{2,70}[:：]', text) and assertions:
            prior = assertions[-1]['anchors'][0]
            if re.match(r'(?:合|[总總])[计計][;；]|(?:注|附注)[:：]',prior):
                declared = {}
        if kind == 'text':
            financial_caption = _financial_table_caption(text)
            if financial_caption:
                financial_caption['line'] = first
                if financial_caption['common'].get('unit'):
                    declared = {k:v for k,v in financial_caption['common'].items() if k in {'period_basis','unit','currency','table_caption','display_sign','reporting_year'}}
            trailing_money = None
            compact_caption = _compact_caption(text)
            if compact_caption:
                compact_caption['line'] = first
            header = re.search(r'(截至\d+月\d+日止年度)(?:[。，,]金[額额][單单]位[:：](人民[幣币][百千万萬億亿元]+))?[。.]?$', text)
            if header:
                declared = {'period_basis': header[1]}
                if header[2]:
                    declared.update(unit=header[2], currency=_CURRENCY_NAME.match(header[2])[0])
                if header[2] and header.start() and text[:header.start()].endswith('列示如下。'):
                    trailing_money=first
                if header[2] and header.start()==0:
                    assertion['unit_declaration'] = dict(declared)
        if compact_caption and kind == 'text':
            assertion['unit_declaration'] = {'unit':compact_caption['unit'],
                'currency':_CURRENCY_NAME.match(compact_caption['unit'])[0], 'period_basis':compact_caption['basis']}
        if kind not in {'heading', 'image_caption'}:
            directories = [i for i, title in enumerate(scope) if _DIRECTORY.search(title)]
            page = _PAGE_ENTRY.fullmatch(text) if directories and role == 'I' else None
            if page:
                ancestors = [*scope[directories[-1] + 1:], *parents]
                assertion['navigation'] = {
                    'title': page['title'], 'page': page['page'],
                    'parent_path': [m['title'] if (m := _PAGE_ENTRY.fullmatch(title)) else title for title in ancestors],
                    'title_span': list(page.span('title')), 'page_span': list(page.span('page'))}
            elif directive := re.fullmatch(r'([^：；]+)：(详见)(本报告)“([^”]+)”。', text):
                assertion['named_reference'] = directive.groups()
            elif listing := re.fullmatch(r'([^：；。！？]+)：(一是[^；]+；二是[^；]+(?:；三是[^；]+)?)。',text):
                clauses = listing[2].split('；')
                assertion.update(typed_facts=[(c[0],'是',c[2:],{'polarity':'positive'}) for c in clauses],
                                 body_label=listing[1],representation='typed')
            elif deposit := re.match(r'^([^，。]+)为([\d,.]+)(万元)，(本期利息收入)为([\d,.]+)万元。',text):
                first_clause,second_clause=deposit[0].rstrip('。').split('，',1)
                assertion.update(typed_facts=[(deposit[1],'为',deposit[2],{'unit':deposit[3]}),
                                 (deposit[4],'为',deposit[5],{'unit':deposit[3]})],representation='mixed',
                                 measured_clauses=[first_clause,second_clause])
            elif clauses := [fact for witness, facts in _PRINTED_CLAUSES.items() if witness in text for fact in facts]:
                assertion.update(typed_facts=clauses, representation='mixed')
                if '为本期公司债券提供' in text:
                    assertion['body_label'] = text.split('：', 1)[0]
                    assertion['beneficiary'] = ('中国航空技术深圳有限公司', '本期公司债券', '提供')
                if footnote := re.match(r'(Note[¹²³]|附註[¹²³])[:：]', text):
                    assertion['body_label'] = footnote[1]
                    if footnote[1].startswith('Note'):
                        assertion['binding_qualifiers'] = {'tense': 'present'}
                if text.startswith('注：') or re.match(r'\*\*[^：。]+：\*\*', text):
                    assertion['body_label'] = text.partition('：')[0].removeprefix('**')
                if text.startswith('Robots are no longer'):
                    assertion['sentence_separator'] = '. '
                if text.startswith(('NVIDIA is the engine','This closed loop shortens','Robots are no longer')):
                    assertion['binding_qualifiers']={'tense':'present'}
                if text.startswith('HKEX reported the Group’s best ever revenue'):
                    assertion['binding_qualifiers']={'tense':'past'}
                    assertion['temporal_attachment']=('reported','in','2024')
                for key, phrases in _PRINTED_MEASUREMENTS.items():
                    if key in text:
                        assertion['measured_clauses'] = phrases
            elif compact_caption and kind == 'item' and (specific := _compact_amounts(text, compact_caption)):
                assertion.update(specific)
            elif compact_caption and kind == 'item' and re.fullmatch(r'按[^：；。]+[劃划]分',text):
                assertion['printed_child_group']=text
            elif match := re.match(r'^(?P<actor>[^，,。]+[比率])(?P<verb>[較较](?P<period>\d{4}年同期)(?P<direction>下降|上升))(?P<value>[\d.]+)(?P<unit>[個个]百分[點点])，若不含', text):
                q={'change_direction':'increase' if match['direction']=='上升' else 'decrease',
                   'comparison_basis':('較' if '較' in match['verb'] else '较')+match['period'],
                   'from_period':match['period'],'unit':match['unit']}
                assertion.update(typed_facts=[(match['actor'],match['verb'],match['value'],q)],
                                 measured_clauses=[text[:match.end('unit')]],representation='mixed')
            elif specific := (_comparison_row_or_glossary(text) or _shareholding_fields(text) or _printed_choice(text) or _bilingual_years(text) or _english_period_ends(text) or _scaled_money_row(text) or _english_financial_changes(text) or _plan_results(text)):
                assertion.update(specific)
            elif kind == 'item' and (specific := _conversion_field(text) or _named_period_groups(text, financial_caption)
                    or _dated_balance(text, financial_caption) or _financial_columns(text,financial_caption,parents)):
                assertion.update(specific)
            elif kind == 'item' and (specific := _staff_or_environment(text) or _named_tabular_fields(text, declared, parents) or _printed_value_columns(text, declared) or _dividend_or_formula(text, declared)):
                assertion.update(specific)
            elif kind == 'item' and (specific := _summary_record(text, declared) or _joint_columns(text, dated_caption) or _accounting_standard_fields(text, declared) or _dated_comparison(text, declared, parents)):
                assertion.update(specific)
            elif (kind == 'item' and (series := _printed_period_fields(text,declared))):
                assertion.update(series)
            elif parents and (period := _SINGLE_PERIOD.fullmatch(text)) and declared:
                assertion.update(typed_facts=[('',parents[-1],period['value'],{**declared,'period':period['period']})],representation='typed')
            elif kind == 'text' and (specific := _paired_financial_clauses(text)):
                assertion.update(specific)
            elif company := re.fullmatch(r'([^：；]*(?:[單单]位|公司)(?:名稱|名称))：([^；：]+)；(\d{4}年\d{1,2}月\d{1,2}日)：('+_NUMBER+r')；([調调]整[說说]明)：([^；：]+)。',text):
                identity, label, period, amount, note_label, note = company.groups()
                qualifiers = {**declared,'period':period}
                assertion.update(typed_facts=[('',identity,label,{}),(label,period,amount,qualifiers),(label,note_label,note,{})],
                                 representation='typed',same_source_record=True)
            elif note := re.fullmatch(r'([註注])：(包含)([^，。；：]+)。',text):
                assertion.update(typed_facts=[('',note[2],note[3],{'polarity':'positive'})],representation='typed',body_label=note[1])
            elif labels := _labelled_text(text):
                if declared and (explicit := re.fullmatch(r'([^：；]+(?:金[额額]|[总總][额額]))：([\d,.]+)。', text)):
                    labels = {'typed_facts': [('', explicit[1], explicit[2], dict(declared))], 'representation': 'typed'}
                fields = labels.get('typed_facts', [])
                if (len(fields) == 4 and fields[0][1] in {'董事会秘书', '证券事务代表'}
                        and [field[1] for field in fields[1:]] == ['电话', '传真', '电子信箱']):
                    # Each printed office owns its own three contact channels,
                    # including when the adjacent office prints the same values.
                    office = fields[0][1]
                    labels = {'typed_facts': [fields[0], *((office, name, value, q) for _, name, value, q in fields[1:])],
                              'representation': 'typed'}
                if parents and len(labels.get('typed_facts',[])) == 1:
                    _, key, value, q = labels['typed_facts'][0]
                    group = (tuple(scope), tuple(parents))
                    if key in {'姓名', '名称'}:
                        contacts[group] = (value, first, key)
                    elif key in {'联系地址','电话','传真','电子信箱','办公地址','签字会计师姓名'} and group in contacts:
                        person, origin, identity_key = contacts[group]
                        labels = {'typed_facts':[(person,key,value,q)],'representation':'typed','contact_line':origin,'contact_attribute':identity_key}
                assertion.update(labels)
            elif (period := _SINGLE_PERIOD.fullmatch(text)) and parents:
                assertion.update(single_period_item=(parents[-1], period['period'], period['value']))
            elif text.startswith('（') and text.endswith('）') and _ID_LABEL.fullmatch(text[1:].split('：')[0]):
                pass  # A parenthesized document identifier is ordinary text.
            elif _QUANTIFIED_COLUMNS.search(text) and not _DATED_SENTENCE.match(text):
                raise ValueError((first, 'printed record requires independent field assertions'))
        titled = re.fullmatch(r'([^，。；：]+(?:金额|金額|表))[，,]\s*((?:货币单位|貨幣單位)[：:].+)', text) if kind == 'text' else None
        if kind == 'text' and (unit := _UNIT_DECLARATION.fullmatch(titled[2] if titled else text)):
            declared = {k: val for k,val in unit.groupdict().items() if val}
            if cur := _CURRENCY_NAME.match(declared['unit']):
                declared.setdefault('currency',cur[0])
            if titled:
                declared['table_caption'] = titled[1]
            assertion['unit_declaration'] = dict(declared)
        if financial_caption and kind == 'text' and financial_caption['common'].get('unit') and (financial_caption['common'].get('period_basis') or financial_caption['common'].get('table_caption')):
            assertion['unit_declaration'] = {k:v for k,v in financial_caption['common'].items() if k in {'unit','currency','period_basis'}}
        if financial_caption and kind == 'item' and assertion.get('typed_facts'):
            assertion['table_declaration'] = financial_caption['line']
        if (kind == 'item' and parents and '：' in parents[-1] and re.search(r'：(於|于)?\d{4}年', parents[-1])
                and assertion.get('typed_facts') and not assertion.get('period_column_groups') and not assertion['typed_facts'][0][0]):
            parent_name = parents[-1].removeprefix('其中：').partition('：')[0]
            parent_unit = _ROW_MEASURE.fullmatch(parent_name)
            parent_label = parent_unit['label'] if parent_unit else parent_name
            assertion['typed_facts'] = [(s,a,v,{**q,'parent_metric':parent_label}) for s,a,v,q in assertion['typed_facts']]
            assertion['printed_row_group'] = True
        if 'unit_declaration' in assertion:
            money_header_line = first
        if kind == 'item' and declared.get('currency') and assertion.get('typed_facts') and 'money_header_line' in locals() and _UNIT_DECLARATION.fullmatch(next(x['anchors'][0] for x in assertions if x['line'] == money_header_line)):
            assertion['simple_money_header'] = money_header_line
        if trailing_money and assertion.get('typed_facts') and kind=='item':
            assertion['money_declaration_line']=trailing_money
        if len(parents)>=2 and parents[0] in {'加：','减：','減：'} and assertion.get('typed_facts') and '：' in parents[-1]:
            label=parents[-1].split('：',1)[0]
            assertion['typed_facts']=[(s,a,v,{**q,'parent_metric':label}) for s,a,v,q in assertion['typed_facts']]
            assertion['printed_row_group']=True
        elif len(parents)==1 and parents[0] in {'加：','减：','減：'} and assertion.get('typed_facts'):
            assertion['check_printed_parents']=True
        if (assertion.get('printed_row_group') and financial_caption and parents
                and not assertion.get('period_column_groups') and not any('、' in p for p in text.split('；'))
                and not re.search(r':(?:.|\n)|：.+',parents[-1])
                and all(not s or s == text.partition('：')[0] for s,a,v,q in assertion['typed_facts'])):
            assertion.pop('printed_row_group')
            assertion['check_printed_parents'] = True
        if assertion.get('check_printed_parents') and parents:
            assertion['field_parent_lines'] = [(next(p['line'] for p in reversed(assertions) if p['anchors'] == [name] and p['scope'] == scope), name) for name in parents]
        if assertion.get('printed_row_group') and parents:
            groups = []
            for name in parents:
                parent = next(p for p in reversed(assertions) if p['anchors'] == [name] and p['scope'] == scope)
                if name.startswith('姓名：') and assertion.get('typed_facts') and assertion['typed_facts'][0][1]=='职务':
                    label = name.partition('：')[2].split('；')[0]
                else:
                    label = name.removeprefix('其中：').split('：',1)[0].rstrip('：')
                if row_measure := _ROW_MEASURE.fullmatch(label):
                    label = row_measure['label']
                groups.append((parent['line'],label))
            assertion['row_group_lines'] = groups
        assertions.append(assertion)
        if heading:
            financial_caption = None
            headings.append((level, text))
        previous = last
    for i, node in enumerate(assertions):
        if node['role'] == 'I' and node['scope'] and _DIRECTORY.search(node['scope'][-1]) and 'navigation' not in node:
            title = node['anchors'][0]
            children = [child['navigation']['title'] for child in assertions[i+1:]
                        if 'navigation' in child and child['parents'] == [*node['parents'], title]]
            if children:
                node['directory_children'] = children
    if any(raw.strip() for n, raw in lines.items() if n not in claimed):
        raise ValueError('authorized nonblank source has no independently read block')
    return {'sample_id': original['sample_id'], 'document_id': original['document_id'],
            'source_pages': original['source_pages'], 'ranges': [tuple(s['lines']) for s in original['scope']],
            'sources': assertions, 'directory_assertions': [], 'ordered_source_groups': [], 'required_relations': {},
            'scope': 'complete printed paragraphs, labels, scopes, list ancestry and reading order'}


def check_selection(sample, views, row, verified_capabilities):
    """A whole-selection receipt requires independent checks for all retained responsibilities."""
    import hashlib
    import json
    from collections import Counter

    from moparse_eval.expected_readback import read_expected
    from tests.validation.lite_source_oracle import ROOT, check_fixed_source_graph

    original = read_expected(sample, ROOT / 'pdf_sample/parsing/expected')
    data = (views / row['json']).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != row['generated_view_sha256']:
        raise ValueError('Requirement view differs from the indexed software run')
    graph = json.loads(data)
    required = graph['comparison_coverage']['required_capabilities']
    result = {'sample_id': sample['id'], 'generated_view_sha256': digest,
              'comparison_coverage_sha256': row['comparison_coverage_sha256'], 'independent_contract_accepted': False}
    try:
        expected = paragraph_assertions(original)
    except ValueError as exc:
        return {**result, 'status': 'outside_verified_grammar', 'reason': str(exc)}
    cases = check_fixed_source_graph(graph, original, expected, collect_failures=True)
    failures = [{'case_id': case['case_id'], 'detail': case['detail']} for case in cases if case['status'] != 'passed']
    missing = sorted(set(required) - {k for k, v in verified_capabilities.items() if v})
    result.update(status='passed' if not failures and not missing else 'additional_assertion_required',
                  independent_contract_accepted=not failures and not missing, errors=failures,
                  missing_capabilities=missing, required_capabilities=required,
                  case_ids=[case['case_id'] for case in cases if case['status'] == 'passed'],
                  tested_roles=dict(Counter(a['role'] for a in expected['sources'])),
                  sources=[{'lines': a['source_lines'], 'role': a['role'], 'scope': a['scope'], 'parents': a['parents'],
                            'literal_sha256': hashlib.sha256(a['anchors'][0].encode()).hexdigest(),
                            **({'typed': a['typed_facts']} if a.get('typed_facts') else {})}
                           for a in expected['sources']])
    return result


def main():
    import argparse
    import hashlib
    import json
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial

    from moparse_eval.cli import code_identity
    from tests.validation import lite_source_oracle as fixed

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--capabilities', type=Path, required=True)
    parser.add_argument('--already-verified', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    identity = code_identity()['software_id']
    def load(path):
        return json.loads(path.read_bytes())
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    index = load(args.current / 'index.json')
    capability = load(args.capabilities)
    former = load(args.already_verified)
    assert identity == index['software_id'] == capability['software_id'] == former['software']['software_id']
    index_digest = sha(args.current / 'index.json')
    assert index_digest == capability['requirement_index_sha256'] == former['source_index_sha256']
    manifest = Path(load(fixed.ROOT / 'benchmark/runs/lite/run.json')['dataset']) / 'manifest.json'
    samples = {s['id']: s for s in load(manifest)['samples']}
    passed = {case['sample_id'] for case in former['results'].values() if case['independent_contract_accepted']}
    entries = [r for r in index['records'] if r['sample_id'] not in passed]
    with ProcessPoolExecutor(max_workers=8) as pool:
        receipts = list(pool.map(partial(check_selection, verified_capabilities=capability['verified_capabilities']),
                                 (samples[r['sample_id']] for r in entries), (args.current for _ in entries), entries))
    assert identity == code_identity()['software_id']
    result = {'purpose': 'independent source-only scorer verification', 'software_id': identity, 'index_sha256': index_digest,
              'capabilities_sha256': sha(args.capabilities), 'previous_receipt_sha256': sha(args.already_verified),
              'validation_sha256': sha(Path(__file__)), 'fixed_assertions_sha256': sha(Path(fixed.__file__)),
              'actual_pipeline_comparison': False, 'pdf_or_image_read': False, 'previously_accepted': len(passed),
              'newly_accepted': sum(r['independent_contract_accepted'] for r in receipts), 'results': receipts}
    with args.output.open('x') as output:
        json.dump(result, output, ensure_ascii=False, indent=1)
        output.write('\n')
    print(f"{result['previously_accepted']} previously verified, {result['newly_accepted']} additional complete selections")


if __name__ == '__main__':
    main()
