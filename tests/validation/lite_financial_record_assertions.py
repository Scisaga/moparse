"""Independently transcribed selected rows and report obligations. No scorer inputs."""
HUAWEI = 'huawei-financial-summary-p007'
QUARTERS = 'hkex-quarterly-results-p074'
AUDIT = 'hkex-audit-committee-p109-111'
REVIEW_SOURCE_OVERRIDES = {}

huawei = ['158|H2|五年财务概要']
for line, metric, figures in (
    (160, '销售收入', '118,162 862,072 704,174 642,338 636,807 891,368'),
    (167, '营业利润', '10,878 79,361 104,401 42,216 121,412 72,501'),
    (174, '营业利润率', '9.2% 9.2% 14.8% 6.6% 19.1% 8.1%'),
    (181, '净利润', '8,577 62,574 86,950 35,562 113,718 64,649'),
    (188, '经营活动现金流', '12,119 88,417 69,807 17,797 59,670 35,218'),
    (195, '现金与短期投资', '51,021 372,232 475,317 373,452 416,334 357,366'),
    (202, '运营资本', '43,749 319,178 421,662 344,938 376,923 299,062'),
    (209, '总资产', '176,837 1,290,149 1,263,597 1,063,804 982,971 876,854'),
    (216, '总借款', '36,305 264,871 308,414 197,144 175,100 141,811'),
    (223, '所有者权益', '74,649 544,619 507,568 437,076 414,652 330,408'),
    (230, '资产负债率', '57.8% 57.8% 59.8% 58.9% 57.8% 62.3%'),
):
    huawei.append(f'{line}|I|{metric}')
    for offset, (year, value) in enumerate(zip((2024, 2024, 2023, 2022, 2021, 2020), figures.split(), strict=True), 1):
        currency = '美元' if offset == 1 else '人民币'
        ratio = value.endswith('%')
        column = f'，{currency}列' if ratio and offset <= 2 else '' if ratio else f'，{currency}百万元'
        huawei.append(f'{line+offset}|I|{year}年{column}：{value}')
        REVIEW_SOURCE_OVERRIDES[HUAWEI, line+offset] = {
            'parents': [metric],
            'record_values': (metric, [(f'{year}年', value, '%' if ratio else currency + '百万元',
                                        currency if ratio and offset <= 2 else None)]),
        }
huawei += ['238|P|财务数据摘自本集团按照国际财务报告准则编制的合并财务报表~2024年期末汇率~1美元兑7.2957元人民币',
           '240|C|销售收入、营业利润、经营活动现金流']

quarters = ['2241|H2|Financial Review', '2243|H3|Analysis of Results by Quarter', '2245|H4|Quarterly Results']
for line, metric, amounts in (
    (2247, 'Trading fees and trading tariffs', '1,579 1,711 1,689 2,210 7,189'),
    (2248, 'Clearing and settlement fees', '1,021 1,104 1,058 1,534 4,717'),
    (2249, 'Stock Exchange listing fees', '365 360 358 401 1,484'),
    (2250, 'Depository, custody and nominee services fees', '184 358 346 258 1,146'),
    (2251, 'Market data fees', '265 267 274 280 1,086'),
    (2252, 'Other revenue and sundry income', '436 420 427 475 1,758'),
    (2253, 'Net investment income', '1,342 1,179 1,207 1,199 4,927'),
    (2254, 'Donation income of HKEX Foundation', '9 21 13 24 67'),
    (2255, 'Revenue and other income', '5,201 5,420 5,372 6,381 22,374'),
    (2256, 'Less: Transaction-related expenses', '(85) (81) (81) (85) (332)'),
    (2257, 'Revenue and other income less transaction-related expenses', '5,116 5,339 5,291 6,296 22,042'),
    (2258, 'Operating expenses / Staff costs and related expenses', '(1,008) (929) (923) (1,026) (3,886)'),
    (2259, 'Operating expenses / IT and computer maintenance expenses', '(205) (216) (215) (246) (882)'),
    (2260, 'Operating expenses / Premises expenses', '(30) (37) (35) (36) (138)'),
    (2261, 'Operating expenses / Product marketing and promotion expenses', '(27) (26) (25) (48) (126)'),
    (2262, 'Operating expenses / Professional fees', '(45) (1) (63) (90) (199)'),
    (2263, 'Operating expenses / HKEX Foundation charitable donations', '(6) (68) (7) (5) (86)'),
    (2264, 'Operating expenses / Other operating expenses', '(90) (106) (97) (151) (444)'),
    (2265, 'Operating expenses / Subtotal', '(1,411) (1,383) (1,365) (1,602) (5,761)'),
    (2266, 'EBITDA (non-HKFRS measure)', '3,705 3,956 3,926 4,694 16,281'),
    (2267, 'Depreciation and amortisation', '(345) (353) (346) (358) (1,402)'),
    (2268, 'Operating profit', '3,360 3,603 3,580 4,336 14,879'),
    (2269, 'Finance costs', '(30) (29) (27) (28) (114)'),
    (2270, 'Share of profits of joint ventures', '26 22 24 16 88'),
    (2271, 'Profit before taxation', '3,356 3,596 3,577 4,324 14,853'),
    (2272, 'Taxation', '(355) (411) (409) (523) (1,698)'),
    (2273, 'Profit for the period/year', '3,001 3,185 3,168 3,801 13,155'),
    (2274, 'Profit attributable to non-controlling interests', '(31) (30) (23) (21) (105)'),
    (2275, 'Profit attributable to shareholders', '2,970 3,155 3,145 3,780 13,050'),
    (2277, 'Revenue and other income', '5,558 5,017 5,084 4,857 20,516'),
    (2278, 'Profit attributable to shareholders', '3,408 2,904 2,953 2,597 11,862'),
):
    year = 2023 if line in (2277, 2278) else 2024
    fields = [(f'{period} {year}', value, '$m', None)
              for period, value in zip(('Q1', 'Q2', 'Q3', 'Q4', 'Total'), amounts.split(), strict=True)]
    checks = [metric + ' / $m', *(f'{period}: {value}' for period, value, _, _ in fields)]
    quarters.append(f'{line}|I|' + '~'.join(checks))
    REVIEW_SOURCE_OVERRIDES[QUARTERS, line] = {
        'record_values': (metric, fields),
        'shared_unit_separator': ' / ',
        'representation': 'either',
        'typed_facts': [('', metric, value, {'unit': '$m', 'period': period}) for period, value, _, _ in fields],
    }

audit = """
3352|H2|Audit Committee Report
3354|H3|The Audit Committee
3356|P|delegated by the Board~independent oversight~adequacy of the external and internal audits~sufficient resources~Group Internal Audit~external auditor~legal counsel~regulatory compliance and management~financial, operational and compliance controls~terms of reference
3358|P|five INEDs~None of the members~within two years~four meetings in 2024~Corporate Governance Report
3360|H4|Summary of Work in 2024/2025
3362|I|Reviewed~quarterly, half-yearly, and annual financial reports~integrity, transparency and consistency
3363|I|Reviewed and endorsed~proposed adoption of new accounting standards
3364|I|external auditor and management~audit approach and methodology~Key Audit Matters
3365|I|Approved revisions~Group Internal Audit Charter
3366|I|Approved the internal audit plan for 2025~quarterly review
3367|I|significant issues raised by GIA and the external auditor~management’s response~follow-up remedial actions and improvement plans
3368|I|Approved amendments~Anti-Bribery and Anti-Corruption Policy~Whistleblowing Policy
3369|I|quarterly reports and updates~legal and regulatory compliance~whistleblowing disclosures
3370|I|adequacy and effectiveness~internal control systems~accounting, financial reporting, and internal audit functions
3371|I|quarterly update~LME and LME Clear
3372|I|continuing connected transactions~related disclosures
3373|I|Reviewed and monitored~external auditor~appointment, independence, remuneration, tenure~rotation of the engagement partner~non-audit services
3374|I|effectiveness of the external audit process
3375|I|Approved the 2024 external audit engagement letters and fees
3376|I|Reviewed the AC’s terms of reference
3377|I|assessment results and action plans~new Global Internal Audit Standards
3379|H3|Review of Financial Results
3381|P|reviewed the 2024 Consolidated Financial Statements~external auditor~discussions with management~applicable accounting standards~31 December 2024~approved by the Board
3383|H3|Review of Key Audit Matters
3385|P|external auditor and management~2024 Consolidated Financial Statements
3387|I|Key Audit Matters: Goodwill Impairment Assessment
3388|I|Assessment by the AC~sensitivity analysis on key assumptions~no impairment~Cash Generating Units within the Commodities operating segment~page 136
3389|I|Key Audit Matters: Control Environment Supporting Key Information Technology Systems
3390|I|Assessment by the AC~key IT systems and controls~fee revenue~design and operating effectiveness~accuracy and completeness of revenue recognition~page 137
3392|H3|Review of Internal Control Systems
3394|P|adequacy and effectiveness~information security, outsourcing, legal, compliance~detect material fraud~GIA~external consultants~regular reports from management
3396|P|Risk Committee~management confirmation~31 December 2024~adequate and effective~COSO~Integrated Framework 2013~31000~Corporate Governance Code
3398|H3|Review of Accounting, Financial Reporting and Internal Audit Functions
3400|P|resources, staff qualifications and experience, training programmes and budget~accounting, financial reporting and internal audit functions
3402|H3|Review of Continuing Connected Transactions
3404|P|During 2024~continuing connected transactions~Rule 14A.55~conditions of the waiver granted by the SFC
3406|P|(i)~ordinary and usual course of business~normal commercial terms~no more favourable~independent third parties
3408|P|(ii)~other than Buy-in Transactions~rules and regulations~do not govern those transactions in full~standard terms and conditions
3410|P|(iii)~in respect of Buy-in Transactions~HKSCC~all buy-in brokers~mutually agreed commission rates payable by HKSCC
3412|P|(iv)~relevant agreements~fair and reasonable~interests of Shareholders as a whole
3414|P|external auditor~Rule 14A.56~unqualified report~24 February 2025
3416|H3|Independence of External Auditor
3418|P|PricewaterhouseCoopers~objectivity~refrain from engaging in non-assurance services~except for limited tax-related services or specifically approved items~approved by the AC~pre-approved, not pre-approved and prohibited~five-year rotation~since 2022
3420|P|received confirmation from and discussed with PwC~independence and objectivity
3422|P|statutory audit scope and non-audit services~approved its fees~coordinated and presented by PwC Hong Kong
3424|H4|External Auditor’s Services and Fees
3426|I|Audit services / $m~2024: 20~2023: 20
3427|I|Non-audit services / Tax advisory and compliance / $m~2024: 2~2023: 2
3428|I|Non-audit services / Other services / $m~2024: 1~2023: 2
3429|I|Total / $m~2024: 23~2023: 24
3431|H3|Re-appointment of External Auditor
3433|P|satisfied with PwC’s work~independence, objectivity, qualifications, expertise, resources~re-appointment of PwC~2025~Shareholders’ approval at the 2025 AGM
3435|P|highest standard of corporate governance~tender process~periodic basis
3437|P|In 2024~Board endorsed~year ending 31 December 2026~including HKEX’s current auditor
3439|P|Nicholas Charles ALLEN
3441|P|Chairman of the Audit Committee
3443|P|Hong Kong, 24 February 2025
"""
for parent, child, name in (
        (3387, 3388, 'Goodwill Impairment Assessment'),
        (3389, 3390, 'Control Environment Supporting Key Information Technology Systems')):
    REVIEW_SOURCE_OVERRIDES[AUDIT, parent] = {
        'representation': 'typed', 'typed_facts': [('', 'Key Audit Matters', name, {})]}
    REVIEW_SOURCE_OVERRIDES[AUDIT, child] = {'parents': ['Key Audit Matters: ' + name],
                                            'printed_field_parent': (parent, 'Key Audit Matters', name)}
for line, label, current, previous in (
        (3426, 'Audit services', '20', '20'),
        (3427, 'Non-audit services / Tax advisory and compliance', '2', '2'),
        (3428, 'Non-audit services / Other services', '1', '2'),
        (3429, 'Total', '23', '24')):
    fields = [('2024', current, '$m', None), ('2023', previous, '$m', None)]
    REVIEW_SOURCE_OVERRIDES[AUDIT, line] = {
        'record_values': (label, fields), 'representation': 'either', 'shared_unit_separator': ' / ',
        'typed_facts': [('', label, value, {'period': period, 'unit': '$m'}) for period, value, _, _ in fields],
    }

REVIEW_ASSERTIONS = {
    HUAWEI: ('complex-huawei-2024-annual', [7], [(158, 240)], '\n'.join(huawei)),
    QUARTERS: ('complex-hkex-2024-annual', [74], [(2241, 2278)], '\n'.join(quarters)),
    AUDIT: ('complex-hkex-2024-annual', [109, 110, 111], [(3352, 3381), (3383, 3406), (3408, 3443)], audit),
}
