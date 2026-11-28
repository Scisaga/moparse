"""Independent line, role, and business assertions for two selected passages."""

BIS = 'bis-economic-review-p022-025'
ISSUER = 'tencent-issuer-summary-p024-026'

REVIEW_ASSERTIONS = {
    BIS: ('complex-bis-economic-2024', list(range(22, 26)),
          [(448, 458), (460, 460), (462, 470), (472, 480), (482, 482), (484, 500), (502, 516)], """
448|P|economic and financial conditions~key pressure points~near- and long-term policy challenges
450|H3|The year in retrospect
452|H4|On course for a smooth landing
454|P|United States and Japan~India, Mexico and Brazil~3.2% for 2023~3.5% in 2022~3.0%~trajectory appears intact
456|P|Two factors help explain this surprising resilience.
458|P|labour market remained unusually buoyant~despite sharp monetary policy tightening~services-led recovery~support to household income~domestic demand
460|P|smooth and non-disruptive~risk spreads compressed~robust household and corporate balance sheets~fixed-rate loans~loan maturities delayed the impact~sheltering consumption
462|H5|Graph 1. Evolution of realised and forecasted output growth¹
464|P|In per cent
466|C|Evolution of realised and forecasted output growth
468|P|starting point of the arrow~June 2023~realised GDP growth in 2023~June 2023~latest forecast (as of May 2024)
470|P|IMF~Consensus Economics~BIS
472|H5|Graph 2. Several factors sustained economic resilience¹
474|C|Several factors sustained economic resilience
476|P|technical annex~NFC = non-financial corporation~start (end) of an arrow represents 2010 (2023)
478|P|OECD~LSEG Datastream~S&P Capital IQ~national data~BIS
480|P|EMEs were resilient~early 2000s~greater exchange rate flexibility~stronger policy frameworks~greater market tolerance~reduction in currency mismatch~domestic-currency bond markets
482|P|Not all jurisdictions~fiscal spending~Brazil and Mexico~barely positive growth~weaker in central Europe~domestic real estate woes~manufacturing and infrastructure
484|H4|Sustained disinflation opened the door to a monetary policy pivot
486|P|peak it reached in 2022~a little above target~Argentina and Türkiye~Thailand and China~may have acted
488|P|headline decreased more~below 3% in AEs and below 4% in EMEs~2022 peaks~food and energy
490|P|goods than in services~Benign supply chain conditions~more persistent component~doubled since 2021~other goods shrank
492|H5|Graph 3. Inflation receded towards central bank targets
494|P|Year on year, in per cent
496|C|Inflation receded towards central bank targets
498|P|cross-country comparability~may not correspond~Peak since 2021~relative to the target~tolerance ranges~1990–2019
500|P|LSEG Datastream~national data~BIS
502|H5|Graph 4. Inflation abated as commodities retreated and spending rotation reversed
504|C|Inflation abated as commodities retreated and spending rotation reversed
506|P|Core inflation does not add up~services (red bar) and goods (blue bar)~headline inflation~1993–2019
508|P|OECD~LSEG Datastream~Macrobond~national data~BIS
510|H5|Graph 5. Both supply and demand contributed to disinflation¹
512|C|Both supply and demand contributed to disinflation
514|P|highest to lowest cyclical sensitivity~transport, housing and utilities~health, alcoholic beverages and tobacco, and communications
516|P|Firat and Hao (2023)~Federal Reserve Bank of Cleveland~Federal Reserve Bank of New York~Federal Reserve Bank of St Louis~OECD~Bloomberg~LSEG Datastream~BIS
"""),
    ISSUER: ('complex-tencent-2025-bond-programme', [24, 25, 26], [(367, 387), (389, 414), (416, 438)], """
367|H1|SUMMARY OF THE ISSUER
369|P|does not contain all the information~entire Offering Circular~Risk Factors~before making an investment decision
371|H2|OUR MISSION AND VISION
373|P|Value for Users, Tech for Good~Integrity, Proactivity, Collaboration and Creativity~expect AI to become a growth multiplier
375|H2|OUR BUSINESS OVERVIEW
377|P|communications and social networks~FinTech and business services~for users~for enterprises and merchants~online and offline scenarios
379|P|Weixin and WeChat had a combined MAU of 1,411 million~QQ had a mobile device MAU of 532 million~30 June 2025
381|P|Enterprises, merchants, advertisers and content providers~Weixin Pay, Mini Programs, Video Accounts and Mini Shops~engagement and usage frequency
383|P|TME~online music paying users~second quarter of 2025~long-form video industry by paying users~China Literature
385|P|We believe~globally by revenue in 2024~14 evergreen games
387|P|user base and advanced technology~foundation models~generative AI-empowered tools for advertisers~ROI
389|P|widely used payment platform~licensed financial institutions~risk management
391|P|over 2 million customers~more than 55 markets and regions~IaaS, PaaS and SaaS~HunYuan~internal and external use cases
393|P|For detailed overview of our business~“Business”
395|H2|OUR STRENGTHS
397|P|following strengths contribute to our success~differentiate us from our competitors
399|I|Digital Ecosystem~Communication and Social Needs
400|I|Improving ROI~Ad Tech, User Engagement and Transaction Ecosystem
401|I|Global Game Platform~Expanding Evergreen Games Portfolio~Growing Overseas Presence
402|I|Monetisation Potential~Self-owned IPs
403|I|Expanding FinTech Platform~Prudent Risk Management
404|I|High Quality Revenue Growth Model~Sustainable Value Creation
405|I|Solid Balance Sheet~Prudent Capital Management
406|I|Stable Management Team~Proven Execution Track Record
408|H2|OUR STRATEGIES
410|P|Our key strategy is to
412|I|Better User Engagement~Strengthening Transaction Capabilities
413|I|Upgrade AI Capabilities~Existing Businesses~Capture New Opportunities
414|I|Technology Expertise~Operational Know-How~Expand Game and Cloud Business Internationally
416|H2|OUR CORPORATE STRUCTURE
418|P|principal corporate and share ownership structure~30 June 2025
420|C|Principal corporate and share ownership structure as at 30 June 2025
422|P|Note:
424|P|(1) MIH Internet Holdings B.V.~controlled by Naspers Limited~non wholly-owned subsidiary, Prosus N.V.
426|P|(2) Advance Data Services Limited~709,859,700 shares directly~95,000,000 shares indirectly~Ma Huateng Global Foundation~wholly-owned by Mr Ma Huateng
428|P|(3) Intermediate Holding Companies~holding interests in various WFOEs~other investments of the Group
430|P|(4) The shareholders are Mr Ma Huateng, Mr Zhang Zhidong, Mr Xu Chenye and Mr Chen Yidan
432|P|(5) The shareholders are Mr Ma Huateng, Mr Zhang Zhidong, Mr Xu Chenye and Mr Chen Yidan
434|H2|GENERAL INFORMATION
436|P|British Virgin Islands on 23 November 1999~353466~Cayman Islands on 27 February 2004~131312~16 June 2004~00700~43 constituents~10 June 2008~518054~KY1-1111
438|P|www.tencent.com~does not constitute part of this Offering Circular
"""),
}

REVIEW_SOURCE_OVERRIDES = {
    (BIS, 456): {'representation': 'typed', 'binding_qualifiers': {'tense': 'present'}, 'typed_facts': [
        ('Two factors', 'help', 'explain this surprising resilience', {'polarity': 'positive', 'tense': 'present'})]},
}

REVIEW_REQUIRED_RELATIONS = {
    (BIS, 456): [{'type': 'narrative_quantity_scope', 'left': {'operator': 'eq', 'value': '2', 'unit': 'count'},
                  'right': {'subject': 'Two factors', 'attribute': 'help'}}],
}
