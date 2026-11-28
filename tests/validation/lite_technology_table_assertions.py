"""Source-only witnesses for two selected technical articles and their list-form tables."""

METRO = 'huaweitech-metro-p016-019'
OUTLOOK = 'iea-outlook-computing-rating-table-p062-070'

metro = """
501|H2|从默默无闻到全国冠军，5G助力轨道交通数字化
503|P|华为ICT销售与服务部高级咨询专家，营销专家 何涛
505|C|何涛
507|C|文章配图
509|P|武汉地铁5G智慧城轨项目~行业及运营商~帮助行业客户落地5G公网专用项目
511|P|2023年10月17日~工业和信息化部~第六届“绽放杯”~上海~5G扬帆风正劲，数实融合新引擎
513|P|全国45728个参赛项目~全国冠军~商务模式可行~技术方案能有效落地
515|P|作为运营商的中国移动~如何说服轨道交通行业客户~未来运营商拓展5G ToB业务
517|H3|全国冠军的“求索”之路
519|P|初期行业需求~网络联接~生产系统~整个产业的认可
521|P|中国移动~战略耐心~链式发展~三点经验
523|P|经验之一~图1~PRB资源使用率仅为20%左右~每公里造价高达百万~人工拷贝~一网多用
525|C|图1：轨道交通5G公网专用的价值
527|P|商业模式的顺畅无阻~针对性解决方案~行业和运营商共同认可
529|P|经验之二~建立行业拓展生态~利益关系~合作共赢
531|P|技术与商业的双轮驱动~南京地铁首个试点5G的切片技术~网络安全~以租代建ABC商业模式~按年付费
533|P|三年来~十四个关键问题~武汉地铁~荣获冠军
535|P|经验之三~人工智能、大数据和融合通讯~重塑联接、重构平台和构建智慧~图2
537|C|图2：智慧城轨的蓝图架构
539|H4|表1：5G网络可为地铁提供专网能力置换
541|I|地铁自建网络：WIFI（目标网迁移）
542|I|CCTV部分承载~CCTV业务12Mbps上行保障
543|I|PIS业务~业务牵移16Mbps下行保障
544|I|地铁自建网络：TETRA 800（目标网迁移）
545|I|窄带集群~宽带视频通讯4Mbps上下行保障
546|I|地铁自建网络：LTE1800利旧（增加链接）
547|I|TCMS 500Kbps~TCMS带宽到5Mbps上行保障
548|I|CBTC红蓝网~原表留空
549|I|列车集群通讯~5G融合通讯
551|P|实时在线26Mbps~错峰使用80Mbps~非实时业务200Mbps~10年合同期~99.9%~LTE-M
553|P|团结行业生态资源~形成合力才能推动历史发展
555|P|第六届“绽放杯”~新业态、新模式~产业界共同认可
557|H3|好风凭借力，规划正当时
559|P|2023年初~武汉地铁19号线~5G替代800M~上海地铁计划在2024年~23条线路~广州~南宁、无锡、天津和苏州
561|P|商业模式、网络方案、增值创新
563|P|第一，商业模式~正线和车辆段~提供专网业务的成本
565|I|车辆段，折返段~C（Construction cost）
566|I|已经投入建设的5G公网部署成本~B（Basic sharing cost）
567|I|上行RB资源占用率~如果要提供RB资源给地铁使用~不超过此基线
568|I|在安全基线下~上行RB资源占用率百分比~X
569|I|10到15年~切片服务、网络优化、网络维护~A（Annual Fee）
570|I|错峰使用时长~T
572|P|按带宽使用的成本公式为：C+B×X+A~按时间使用的成本公式为：C+B×T÷24+A
574|P|如果地铁按需使用~成本相当~夜间资源~无人巡检机器人~无人化和远程化
576|P|地铁的车地业务~专网能力的置换~表1
578|C|图3：地铁三类回传业务的错峰情况
580|P|第二，网络方案~SLA~随时在线~武汉地铁~可靠性、可用性、系统的安全性以及数据的冗余设计
582|P|业务潮汐效应~中国移动~五域切片~业务分析、存量评估优化、切片定制开通
584|P|实时、准实时、非实时~图3~实时业务~基础带宽保障
586|C|图4：轨道交通5G公网专用方案组网架构
588|P|时域、空域~波谷时段~准实时业务~夜间~非实时业务~降低使用成本
590|P|图4~无线、承载、核心网三域~SLA保障~每个小区~一站一策
592|P|第三，增值创新~UTDOA~人员和车辆定位~30公里~每线投资约200万元左右~UWB
594|C|图5：轨道交通当前定位需求及方案
596|P|5G公网专用模式已成为行业标准~民航机场、高铁车站、医疗园区
598|P|5G网络~更多领域~各行业的数字化转型和发展
"""

outlook = """
1008|H3|2.3 Outlook for electricity consumption from data centres
1010|P|bottom-up methodology~Lawrence Berkeley National Laboratory~IT equipment shipments~demand and supply constraints~IDC, 2024a
1012|H4|2.3.1 Outlook in the Base Case
1014|H5|Key drivers
1016|P|Base Case~AI adoption~deepening digitalisation
1018|I|more than 60% by 2030~a third~extended lifetime~accelerated servers~below 10%
1019|I|eight accelerators~10 kilowatt (kW)~two accelerators is below 2 kW~around 100 GW today to around 225 GW in 2030~almost five times~1.8 times
1020|I|below 20% from 2024 to 2030~1.41 to 1.29~around 90 TWh~30% reduction
1021|I|accelerated servers may be reaching their limit~conventional servers~idle power consumption~both conventional and accelerated servers
1023|H4|Figure 2.10. Breakdown of the factors driving electricity demand growth in data centres in the Base Case, 2024-2030
1025|C|Figure 2.10
1027|P|increases in the stock and wattage of servers
1029|H5|Global results
1031|P|around 945 TWh by 2030~just under 3%~415 TWh for 2024~1.5%~15% per year~four times faster
1033|P|accelerated servers~30% annually~conventional server electricity consumption growth is slower at 9%~almost half~20%~10% and 20%
1035|H4|Figure 2.11. Global data centre electricity consumption in the Base Case, 2020-2030
1037|C|Figure 2.11
1039|P|Around 70%~between 2025 and 2030~accelerated servers
1041|H5|Regional results
1043|P|United States, China and Europe~Southeast Asia~more than double by 2030~Singapore and southern Malaysia
1045|P|nearly 80%~240 TWh (up 130%)~175 TWh (up 170%)~45 TWh (up 70%)~15 TWh (up 80%)
1047|P|Africa~less than 1 kWh~less than 2 kWh~South Africa~15 times~25 kWh~United States~540 kWh in 2024~over 1 200 kWh~10%
1049|P|China~70 kWh in 2024~less than 100 kWh~200 kWh~Japan (270 kWh)~Europe (165 kWh)~India~15 kWh
1051|H4|Figure 2.12. Data centre electricity consumption and data centre electricity consumption per capita by region in the Base Case, 2020-2030
1053|C|Figure 2.12
1055|P|United States and China combined~80%~growth
1057|H5|The growth of data centre consumption in the Base Case within the broader context
1059|P|less than 10%~2024 and 2030~Base Case~concentrate in specific locations~grid
1061|H4|Figure 2.13. Increase in electricity demand by sector in the Base Case, 2024-2030
1063|C|Figure 2.13
1065|P|Data centres contribute more~than heavy industry or space and water heating
1067|H4|2.3.2 Outlook in the sensitivity cases
1069|P|2035~exploratory scenarios~uncertainties~scale of AI adoption~efficiency
1071|H5|Lift-Off Case
1073|P|stronger AI adoption~higher demand for accelerated servers~scalable production capacity~shortages of high-performance chips
1075|P|location flexibility~low latency requirements~grid availability~onsite generation~grid serving as backup~natural gas
1077|P|2035~45% higher than in the Base Case~1 700 TWh~4.4%
1079|H4|Figure 2.14. Global data centre electricity consumption by sensitivity case, 2020-2035
1081|C|Figure 2.14
1083|P|highly uncertain~efficiency improvements, AI uptake and potential energy sector bottlenecks
1085|H5|High Efficiency Case
1087|P|same trajectory as in the Base Case~colocation and service provider facilities~PUE~1.13 by 2035 compared with 1.21
1089|P|energy demand per task~right-sized~inference costs~GPT-4.5~query complexity~integrated circuits~GPUs
1091|P|same service demand~more than 15%~970 TWh by 2035~2.6%
1093|H5|Headwinds Case
1095|P|slower uptake~pullback in investment~delays~plateauing beyond 2030~around 700 TWh~less than 2% in 2035
1097|H4|Spotlight: The future of computing
1099|P|past 20 years~1% in 2005 to 1.5% in 2024
1101|P|approaching limits to semiconductor miniaturisation~2030 and beyond
1103|P|hardware, software and cross-cutting approaches~Table 2.1~deployment in 2030~energy savings potential~do not consider rebound effects
1105|H5|Hardware
1107|I|Low-power processors~minimise power consumption~ARM-based CPUs~Intel Atom
1108|I|AI accelerators~Nvidia GPU, Google TPU~NPU, Apple Neural Engine
1109|I|Task-optimised hybrid processors~chiplets~AMD Epyc
1110|I|Photonic integrated circuits~photons~electrons~reducing energy waste
1111|I|Energy-efficient memory and storage~low-power DDR5~NVMe
1112|I|Memory proximity~data transfer distances~high-bandwidth memory integrated with GPUs
1113|I|Innovative cooling technologies~liquid cooling systems~direct-to-chip, immersion
1115|H5|Software
1117|I|Energy-efficient algorithms~require less energy
1118|I|Task-specific models~smaller and more specialised~large, general-purpose models
1119|I|Model and code optimisation~architectures, code and software~resource and energy use
1121|H5|Cross-cutting
1123|I|Co-design of software/hardware~energy efficiency and performance
1124|I|Edge computing~closer to end-users~energy-efficient on-device processors~distributed devices
1125|I|Virtualisation~multiple virtual machines on a single physical server~utilisation rates
1126|I|Intelligent energy management~task management~cooling and computational resource allocation
1127|I|Quantum computing~IBM Quantum~Google Willow~Microsoft Majorana 1~Amazon Ocelot
1128|I|Neuromorphic computing~brain’s neural architecture~IBM TrueNorth and Intel Loihi 2
1130|H4|Table 2.1. Current and potential 2030 energy savings in data centres from key technologies and approaches
"""

REVIEW_SOURCE_OVERRIDES = {}
for start, network, services in [
        (541, 'WIFI（目标网迁移）', [('CCTV部分承载', 'CCTV业务12Mbps上行保障'), ('PIS业务', '业务牵移16Mbps下行保障')]),
        (544, 'TETRA 800（目标网迁移）', [('窄带集群', '宽带视频通讯4Mbps上下行保障')]),
        (546, 'LTE1800利旧（增加链接）', [('TCMS 500Kbps', 'TCMS带宽到5Mbps上行保障'), ('CBTC红蓝网', '原表留空'),
                                   ('列车集群通讯', '5G融合通讯')])]:
    name = '地铁自建网络：' + network
    REVIEW_SOURCE_OVERRIDES[METRO, start] = {'representation': 'either', 'typed_facts': [('', '地铁自建网络', network, {})]}
    for line, (service, replacement) in enumerate(services, start + 1):
        REVIEW_SOURCE_OVERRIDES[METRO, line] = {
            'parents': [name], 'field_parent_lines': [(start, name)], 'representation': 'typed',
            'typed_facts': [('', '地铁业务', service, {}), ('', '5G网络承载', replacement + '。', {})],
        }
for line, name, symbol in [
        (565, '为确保全线覆盖新增加车辆段，折返段等无人员区域的覆盖成本', 'C（Construction cost）'),
        (566, '已经投入建设的5G公网部署成本', 'B（Basic sharing cost）'),
        (568, '在安全基线下，地铁使用的上行RB资源占用率百分比', 'X'),
        (569, '10到15年切片服务、网络优化、网络维护等保障服务', 'A（Annual Fee）'),
        (570, '错峰使用时长', 'T')]:
    REVIEW_SOURCE_OVERRIDES[METRO, line] = {'representation': 'either', 'typed_facts': [('', name, symbol, {})]}

REVIEW_SOURCE_OVERRIDES[METRO, 572] = {
    'representation': 'typed', 'field_separator': '，', 'typed_facts': [
        ('', '因此，5G公网专用按带宽使用的成本公式为', 'C+B×X+A', {}),
        ('', '按时间使用的成本公式为', 'C+B×T÷24+A', {}),
    ],
}

# The three positions in each row mean current adoption, adoption in 2030 and savings potential.
labels = ('Current adoption', 'Expected adoption in 2030', 'Scale of energy savings potential')
for start, name, ratings in [
        (1132, 'Hardware / Low-power processors', (2, 3, 4)),
        (1136, 'Hardware / AI accelerators', (3, 4, 2)),
        (1140, 'Hardware / Task-optimised hybrid processors', (2, 3, 2)),
        (1144, 'Hardware / Photonic integrated circuits', (1, 2, 3)),
        (1148, 'Hardware / Energy-efficient memory and storage', (3, 4, 2)),
        (1152, 'Hardware / Memory proximity', (2, 3, 2)),
        (1156, 'Hardware / Innovative cooling technologies', (2, 4, 2)),
        (1160, 'Software / Energy-efficient algorithms', (2, 4, 4)),
        (1164, 'Software / Task-specific models', (2, 4, 4)),
        (1168, 'Software / Model and code optimisation', (2, 3, 3)),
        (1172, 'Cross-cutting / Codesign of software/hardware', (2, 3, 2)),
        (1176, 'Cross-cutting / Edge computing', (2, 3, 3)),
        (1180, 'Cross-cutting / Virtualisation', (4, 4, 2)),
        (1184, 'Cross-cutting / Intelligent energy management', (3, 4, 2)),
        (1188, 'Cross-cutting / Quantum computing', (1, 1, 3)),
        (1192, 'Cross-cutting / Neuromorphic computing', (1, 2, 4))]:
    outlook += f'{start}|I|{name}\n'
    for offset, (label, rating) in enumerate(zip(labels, ratings, strict=True), 1):
        dots = '●' * rating
        outlook += f'{start + offset}|I|{label}: {dots}\n'
        REVIEW_SOURCE_OVERRIDES[OUTLOOK, start + offset] = {
            'parents': [name], 'field_parent_lines': [(start, name)],
            'representation': 'typed', 'typed_facts': [('', label, dots, {})],
        }
outlook += '1197|P|Note: A greater number of dots indicates a higher scale.'

REVIEW_ASSERTIONS = {
    METRO: ('complex-huaweitech-2024-096', [16, 17, 18, 19],
            [(501, 521), (521, 537), (539, 580), (582, 598)], metro),
    OUTLOOK: ('complex-iea-energy-ai-2025', list(range(62, 71)), [
        (1008, 1019), (1020, 1020), (1021, 1031), (1033, 1033), (1035, 1045), (1047, 1047),
        (1049, 1059), (1061, 1073), (1075, 1075), (1077, 1087), (1089, 1089), (1091, 1101),
        (1103, 1123), (1124, 1197)], outlook),
}
