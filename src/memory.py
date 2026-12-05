"""
memory.py - 하네스 기억 (네이티브 DuckDB data/harness.duckdb 백엔드 + 시드 어댑터)

출처 검증, 숫자 정의(number_defs), 용어 사전(glossary), 고유명사 별칭(CANONICAL_ALIASES)을
단일 DuckDB(data/harness.duckdb)에서 읽고 쓴다.
"""
import os
import pathlib
from typing import Any, Dict, List, Optional, Tuple

import duckdb

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_PATH = os.environ.get("HARNESS_DUCKDB_PATH", str(ROOT / "data" / "harness.duckdb"))

# 고유명사 별칭 — 원본이 규칙, 다른 표기는 메모리다.
CANONICAL_ALIASES: Dict[str, Tuple[List[str], str, str]] = {
    "Anthropic": (
        ["앤스로픽", "앤트로픽", "앤쓰로픽"],
        "AI 기업. Claude를 만드는 회사. 표기는 기사마다 다르지만, 같은 회사다.",
        "앤스로픽 != 앤트로픽이 아니다. 같은 회사, 다른 표기다. 송고할 때는 하나로 통일한다.",
    ),
    "Claude": (
        ["클로드"],
        "Anthropic의 AI 모델. 사람 이름이 아니다.",
        "클로드 = 사람이 아니다. 모델이다.",
    ),
    "SpaceX": (
        ["스페이스X", "스페이스엑스", "스페이스 X"],
        "우주 기업. 로켓·위성을 만드는 회사.",
        "스페이스X = 회사다. 우주선이 아니다.",
    ),
    "OpenAI": (
        ["오픈AI", "오픈에이아이"],
        "AI 기업. ChatGPT를 만드는 회사.",
        "오픈AI = 회사다. AI 자체가 아니다.",
    ),
    "Nvidia": (
        ["엔비디아"],
        "반도체 기업. GPU를 만드는 회사.",
        "엔비디아 = 회사다. GPU 자체가 아니다.",
    ),
    "Green Shoe": (
        ["그린슈", "초과배정"],
        "초과배정 옵션. 공모 물량보다 더 파는 장치.",
        "그린슈 = 신발이 아니다. 금융 용어다.",
    ),
    "NASDAQ": (
        ["나스닥"],
        "미국 증권거래소. 기술 기업이 많이 상장돼 있다.",
        "나스닥 거래소 != 나스닥100 지수다.",
    ),
    "Kakao": (
        ["카카오", "카카오컨소시엄", "카카오 컨소시엄"],
        "카카오. 마켓플레이스를 만든 컨소시엄의 주관사.",
        "카카오 = 카카오엔터프라이즈가 아니다. 컨소시엄은 여러 회사가 같이 만든 거다.",
    ),
    "NIA": (
        ["한국지능정보사회진흥원", "지능정보사회진흥원"],
        "한국지능정보사회진흥원. 과기정통부 산하 기관. AI 에이전트 인프라·생태계 조성 사업을 같이 한다.",
        "NIA = 과기정통부가 아니다. 산하 기관이다.",
    ),
    "MSIT": (
        ["과기정통부", "과학기술정보통신부"],
        "과학기술정보통신부. 에이전틱 AI 생태계 조성 사업을 주관하는 부처.",
        "과기정통부 = NIA가 아니다. 부처와 산하 기관은 다르다.",
    ),
}

SEED_SOURCES = [
    ("MS_FRONTIER_20260702", "Microsoft Frontier Company", "Microsoft", "https://blogs.microsoft.com/blog/2026/07/02/microsoft-frontier-company-ai-engineering-that-amplifies-and-protects-your-intelligence/", "2026-07-02", "PRIMARY", "CHECK", "UNVERIFIED", "25억 달러·6,000명 = 발표액/발표 인원. 집행 완료 아님", "SAMSUNG_SDS_RESI"),
    ("AWS_FDE_20260630", "AWS invests $1B to embed AI forward deployed engineers", "Amazon", "https://www.aboutamazon.com/news/aws/aws-1-billion-forward-deployed-ai-engineers", "2026-06-30", "PRIMARY", "CHECK", "UNVERIFIED", "10억 달러 = 발표 투자액. 집행 완료 아님", "SAMSUNG_SDS_RESI"),
    ("MCKINSEY_STATE_AI_2026", "The state of AI in 2026: On the road to ROI", "McKinsey", "https://www.mckinsey.com/capabilities/quantumblack/our-insights/the-state-of-ai", "2026-08-25", "SURVEY", "CHECK", "UNVERIFIED", "32%/37%/6% = 응답률. 전체 기업 % 아님", "SAMSUNG_SDS_RESI"),
    ("ALIX_EU_SI_20261124", "Transition before disruption", "AlixPartners", "https://www.alixpartners.com/insights/102o8ey/transition-before-disruption-how-system-integrators-can-capitalize-on-ai/", "2026-11-24", "SECONDARY", "CHECK", "UNVERIFIED", "30~40% 감소·20~30% 할인 = 전망/사례. 확정 아님", "SAMSUNG_SDS_RESI"),
    ("GARTNER_AGENTIC_20250625", "Gartner predicts over 40% of agentic AI projects will be canceled by end of 2027", "Gartner", "https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027", "2025-06-25", "FORECAST", "CHECK", "UNVERIFIED", "40% = 취소 전망. 확정 취소 아님", "SAMSUNG_SDS_RESI"),
    ("KOSA_ROADMAP_20261123", "KOSA AI 사업 대가산정 로드맵", "KOSA", "https://www.sw.or.kr/site/sw/ex/board/View.do?bcIdx=67052&cbIdx=379", "2026-11-23", "PRIMARY", "CHECK", "UNVERIFIED", "대가산정 로드맵 발표", "SAMSUNG_SDS_RESI"),
    ("SAMSUNG_SDS_RESI_20261204", "re:SI – AI 시대, SI는 어디까지 책임져야 하는가", "Samsung SDS", "https://www.samsungsds.com/kr/insights/", "2026-12-04", "VENDOR", "VENDOR_CLAIM", "UNVERIFIED", "업체 백서. 중립 분석 아님. 저자 = 전략마케팅팀", "SAMSUNG_SDS_RESI"),
    ("SAMSUNG_SDS_REAL_SUMMIT_20260908", "리얼 서밋 2026 다차원 AI 풀스택", "Samsung SDS", "https://www.samsungsds.com/kr/news/sds20260908.html", "2026-09-08", "PRESS_RELEASE", "VENDOR_CLAIM", "UNVERIFIED", "FDE 200여 명 확대 = 발표. 완료 아님", "SAMSUNG_SDS_RESI"),
    ("PERIGEE_BLUE1S_20261203", "재사용·차세대 로켓 중추 메탄엔진 연소시험 국내 첫 성공", "동아사이언스", "", "2026-12-03", "SECONDARY", "CHECK", "UNVERIFIED", "국내 최초/유일하게 = 페리지 주장", "PERIGEE_BLUE1S"),
    ("OPENAI_ARR_2026", "오픈AI 연환산 매출 500억달러 보도", "정보원 미확인", "", "", "SECONDARY", "CHECK", "UNVERIFIED", "500억달러 = 연환산. 실제 1년 매출 아님", "OPENAI_ARR"),
    ("KT_OPENROUTER_GEMMA", "KT 오픈라우터 젬마 점유율 보도", "정보원 미확인", "", "", "SECONDARY", "CHECK", "UNVERIFIED", "16~20% = 해당 모델 내 점유율", "KT_GEMMA"),
    ("PREPRINT_ARXIV", "arXiv", "arXiv / Cornell University", "https://arxiv.org/", "", "PREPRINT_SERVER", "CHECK", "UNVERIFIED", "NIH 인정 프리프린트 서버. 동료심사 전 원고", ""),
    ("PREPRINT_BIORXIV", "bioRxiv", "Cold Spring Harbor Laboratory", "https://www.biorxiv.org/", "", "PREPRINT_SERVER", "CHECK", "UNVERIFIED", "NIH 인정 프리프린트 서버. 생명과학. 동료심사 전", ""),
    ("PREPRINT_MEDRXIV", "medRxiv", "Cold Spring Harbor Laboratory / BMJ / Yale", "https://www.medrxiv.org/", "", "PREPRINT_SERVER", "CHECK", "UNVERIFIED", "NIH 인정 프리프린트 서버. 의학·보건. 임상 적용 근거로 쓰면 안 된다", ""),
    ("PREPRINT_RESEARCH_SQUARE", "Research Square", "Research Square Company", "https://www.researchsquare.com/", "", "PREPRINT_SERVER", "CHECK", "UNVERIFIED", "NIH 인정 프리프린트 서버. 동료심사 전", ""),
    ("YONHAP_INFOMAX_ANTHROPIC_NDX_20261204", "앤트로픽, 나스닥100 지수에 편입", "연합인포맥스", "", "2026-12-04", "SECONDARY", "CHECK", "UNVERIFIED", "나스닥 발표를 인용한 2차 보도. 패스트 엔트리 = 규칙에 따른 앞당김", "ANTHROPIC_NDX"),
    ("HANKYUNG_HDD_REVIVAL_20261204", "SSD에 밀렸던 HDD의 부활", "한국경제", "", "2026-12-04", "SECONDARY", "CHECK", "UNVERIFIED", "닛케이 인용 + 모르도르 전망 인용. 전망과 확정 구분 필요", "HDD_BALLOON"),
    ("NIKKEI_HDD_20261204", "HDD 관련 니혼게이자이신문 보도", "니혼게이자이신문", "", "2026-12-04", "SECONDARY", "CHECK", "UNVERIFIED", "한국경제가 인용한 원보도. 원문 대조 필요", "HDD_BALLOON"),
    ("MORDOR_HDD_FORECAST", "세계 HDD 시장 전망", "모르도르인텔리전스", "", "", "FORECAST", "CHECK", "UNVERIFIED", "2032년 756억달러 = 전망", "HDD_BALLOON"),
    ("COTTAGE_AI_ORG_DESIGN", "AI 도입은 조직 설계의 문제다", "cottageindustry.ai", "", "", "PRIMARY", "CHECK", "UNVERIFIED", "원글. 긱뉴스 요약 + HN 댓글 포함. 원글과 댓글 구분", "AI_ORG_DESIGN"),
    ("FOUR04_PROTON_AI", "Proton CEO AI 활용 논란 보도", "404 Media", "", "", "SECONDARY", "CHECK", "UNVERIFIED", "Proton 내부 갈등 보도. CEO 발언은 보도 인용", "AI_ORG_DESIGN"),
    ("HN_COMMENTS_AI_ORG", "Hacker News 댓글들", "Hacker News", "", "", "SECONDARY", "CHECK", "UNVERIFIED", "댓글은 경험담·의견. 검증된 사실 아님. 세션 108개 등은 개인 경험담", "AI_ORG_DESIGN"),
    ("ZDNET_AWS_REINVENT_20261203", "AWS AI 에이전트 시대 숨은 영웅은 데이터 인프라", "ZDNet Korea", "", "2026-12-03", "SECONDARY", "CHECK", "UNVERIFIED", "AWS 부사장 기조연설을 인용한 2차 보도. 발표 내용이지 독립 검증이 아니다", "AWS_DATA_INFRA"),
    ("AWS_REINVENT_2026_KEYNOTE", "AWS 리인벤트 2026 데이터·AI 기조연설", "AWS", "", "2026-12-02", "VENDOR", "VENDOR_CLAIM", "UNVERIFIED", "AWS 자사 행사 발표. 자사 제품·전략 홍보 포함. 중립 분석 아님", "AWS_DATA_INFRA"),
    ("DEALSITE_PICKLE_20261204", "한 달 만에 클로드 따라잡은 피클…1000억 시리즈A 추진", "딜사이트", "", "2026-12-04", "SECONDARY", "CHECK", "UNVERIFIED", "VC 업계 취재 기반. 프리밸류·토큰 비용은 거론된다·알려졌다 수준. 확정 숫자 아님", "PICKLE_SERIESA"),
    ("CHOSUN_RITTER_20261205", "앤스로픽 같은 높은 몸값 기업들, 평균적으로 시장 수익률 못 따라갔다", "조선일보 WEEKLY BIZ", "", "2026-12-05", "SECONDARY", "CHECK", "UNVERIFIED", "리터 교수 인터뷰 인용 2차 보도. 수치(44.8%, PSR)는 원논문 대조 필요", "RITTER_PSR"),
    ("SHINAILBO_AGENT_MARKET_20261204", "과기부, 에이전틱 AI 생태계 시동…AI 에이전트 마켓플레이스·여행 특화 AI 출시", "신아일보", "", "2026-12-04", "SECONDARY", "CHECK", "UNVERIFIED", "과기정통부 발표 인용 2차 보도. 발표와 성과를 구분해야 한다", "AGENT_MARKET"),
]

SEED_TERMS = [
    ("나스닥100", "STOCK", "나스닥에 상장된 비금융 대형주 100개로 만든 주가지수. 미국 기술주 대표 지수.", "앤트로픽이 나스닥100에 편입된다", "나스닥 전체 지수가 아니다. 100개만 뽑은 지수다.", "NASDAQ_NDX"),
    ("편입", "STOCK", "지수 구성 종목에 새로 들어가는 것. 지수를 따라 투자하는 자금이 그 종목을 사게 된다.", "앤트로픽이 나스닥100에 편입된다", "상장이 아니다. 앤트로픽은 이미 상장돼 있다.", ""),
    ("연례 지수 재편", "STOCK", "1년에 한 번, 지수 구성 종목을 정기적으로 갈아엎는 작업.", "12월 연례 재편에서 앤트로픽 편입", "앤트로픽만을 위한 특별 조치가 아니다.", ""),
    ("패스트 엔트리", "STOCK", "신규 상장 기업이 자격을 충족하면, 정기 재편을 기다리지 않고 지수에 빨리 넣어주는 조항.", "패스트 엔트리 조항에 따라 편입 절차를 앞당겼다", "심사 면제가 아니다. 순서만 당긴 것이다.", ""),
    ("지수 산출 방법론", "STOCK", "지수를 어떻게 만들고, 누구를 넣고 뺄지를 정해둔 규칙집.", "나스닥100 지수 산출 방법론에 규정된 패스트 엔트리", "회사 마음대로 바꾸는 게 아니다.", ""),
    ("개장 전", "STOCK", "미국 증시가 열리는 시간 전에. 그 시점부터 새 규칙이 적용된다.", "21일 개장 전부터 적용된다", "21일 장이 끝난 뒤가 아니다.", ""),
    ("장 마감 후", "STOCK", "미국 증시가 닫힌 뒤. 그날 장이 끝난 뒤에 발표한다는 뜻.", "11일 장 마감 후 전체 결과 발표", "11일 장중에 발표한다는 뜻이 아니다.", ""),
    ("신규 상장 기업", "STOCK", "최근에 증권거래소에 처음 상장한 기업.", "편입 자격을 충족한 신규 상장 기업", "상장한 지 오래된 기업이 아니다.", ""),
    ("상장", "STOCK", "기업 주식을 증권거래소에서 거래할 수 있게 등록하는 것.", "앤트로픽(NAS:ANT) — 이미 상장돼 있음", "편입과 다르다. 상장 = 거래소에 올라감. 편입 = 지수에 들어감.", ""),
    ("나스닥", "STOCK", "미국 증권거래소. 기술 기업이 많이 상장돼 있다.", "나스닥(NAS:NDAQ)이 밝혔다", "나스닥100 지수와 나스닥 거래소는 다르다.", ""),
    ("풍선 효과", "ECON", "한쪽을 누르면 다른 쪽이 부푸는 현상. 병목을 한 곳에서 막으면, 압력이 다른 곳으로 옮겨간다.", "AI가 메모리를 누르자, 수요가 HDD로 옮겨갔다", "인과가 아니다. 전이가 실제로 일어났는지 확인해야 한다.", ""),
    ("병목 현상", "TECH", "전체 흐름이 가장 좁은 구간 때문에 막히는 현상. 그 구간이 전체 속도를 정한다.", "AI 데이터센터의 병목이 메모리에서 저장으로 옮겨갔다", "병목이 사라졌다는 뜻이 아니다. 병목 위치가 옮겨간 것이다.", ""),
    ("HDD", "TECH", "하드디스크드라이브. 원판을 회전시켜 자기 방식으로 저장한다. SSD보다 느리지만, 용량당 비용이 싸다.", "AI 데이터센터가 HDD 수요를 되살렸다", "HDD가 SSD를 이겼다는 뜻이 아니다. 용도 분담이다.", ""),
    ("SSD", "TECH", "솔리드스테이트드라이브. 반도체로 저장한다. HDD보다 빠르고 충격에 강하지만, 용량당 비용이 비싸다.", "SSD에 밀려 HDD가 침체했다", "SSD가 모든 저장소를 대체한 게 아니다.", ""),
    ("HAMR", "TECH", "열 보조 자기 기록. 레이저로 원판을 순간 가열하면서 기록해, 같은 면적에 더 많이 저장하는 기술.", "HAMR로 HDD 용량을 두 배 이상으로 늘린다", "상용화 = 완성 아님. 2027년 탑재는 전망이지 확정이 아니다.", ""),
    ("자기층", "TECH", "HDD 원판 표면에 데이터를 자기 신호로 보존하는 층.", "레조낙이 자기층을 입히는 기술을 보유", "소재 기술이지, 완제품 기술이 아니다.", ""),
    ("유리 기판", "TECH", "HDD 원판의 바탕판. HAMR처럼 고온 공정이 필요해지면 알루미늄보다 내열성이 높은 유리가 필요해진다.", "HAMR용 제품은 700도까지 가열되기도 해서 유리 기판 수요가 늘었다", "유리가 좋아서가 아니라, 온도를 견뎌야 해서다.", ""),
    ("자기 헤드", "TECH", "원판에 데이터를 기록하고 읽어내는 부품.", "TDK 자기 헤드 점유율 15~20%", "점유율 = 시장 지배력이 아니다.", ""),
    ("과점", "ECON", "소수 기업이 시장 대부분을 차지한 상태.", "완제품 시장을 WD·시게이트·도시바가 과점", "독점이 아니다. 3곳이 나눠 가진 상태다.", ""),
    ("내재화", "ECON", "외부에서 사던 소재·부품을 안에서 직접 만드는 것.", "HDD 업체들이 소재·부품 내재화에 나섰다", "자립 = 비용 절감이 아니다.", ""),
    ("순환 투자", "ECON", "한 분야 투자가 다른 분야 수요를 만들고, 그 수요가 다시 투자로 돌아오는 고리.", "AI 투자 → 데이터센터 → HDD 수요 → 소재 투자", "선순환으로 단정하면 안 된다. 고리가 끊기면 역순환이 된다.", ""),
    ("TB", "TECH", "테라바이트. 저장 용량 단위. 1TB = 약 1,000GB.", "100TB 이상 HDD가 나올 전망", "용량 = 성능이 아니다.", ""),
    ("DevEx", "TECH", "개발자 경험. 개발자가 일하기 편한 환경·도구·절차를 말함.", "클라우드 전환에서 플랫폼·DevEx가 생겨났다", "개발자 만족도 설문이 아니다.", ""),
    ("DevOps", "TECH", "개발과 운영을 나누지 않고, 개발팀 안에 운영 책임까지 두는 방식.", "DevOps는 개발과 운영의 유인을 가깝게 맞췄다", "도구 이름이 아니다. 책임 배분 방식이다.", ""),
    ("SRE", "TECH", "사이트 신뢰성 엔지니어링. 서비스가 안 끊기고 돌아가게 책임지는 역할. Google이 개척했다.", "SRE는 배포한 서비스 전체를 소유하고 운영했다", "운영팀의 새 이름이 아니다.", ""),
    ("IaaS", "TECH", "서비스형 인프라. 서버·저장소 같은 인프라를 서비스처럼 빌려 쓰는 것. AWS의 S3·EC2가 대표.", "IaaS 덕분에 개발팀이 자기 구성 요소를 직접 소유할 수 있게 됐다", "클라우드 = IaaS가 아니다. IaaS는 클라우드의 한 층이다.", ""),
    ("Strangler Fig", "TECH", "교살자 무화과 패턴. 큰 시스템을 한 번에 바꾸지 않고, 일부씩 떼어내서 하나씩 교체하는 방식.", "시스템 일부를 분리하고 인터페이스를 정한 뒤 내부를 이전하고, 다음 대상을 반복한다", "점진적 = 느리다가 아니다.", ""),
    ("프로그램 전개", "TECH", "새로운 운영 모델이 실제로 작동하는지, 작은 범위에서 시험하고 검증한 뒤 확산하는 방식.", "Strangler Fig가 시스템을 교체한다면, 프로그램 전개는 운영 모델을 검증한다", "파일럿 = 프로그램 전개가 아니다.", ""),
    ("토큰 사용량", "TECH", "AI를 얼마나 많이 썼는지를 재는 양. 보상 기준으로 쓰면 안 되는 양.", "Meta는 토큰 사용량 순위표 정책을 철회했다", "많이 썼다 = 잘 썼다가 아니다.", ""),
    ("개념 증명", "TECH", "PoC. 작은 범위에서 '이게 되나'를 확인하는 실험.", "개념 증명에 참여할 의지가 있는 초기 수용자부터 시작", "PoC 성공 = 전체 도입 성공이 아니다.", ""),
    ("초기 수용자", "ECON", "새 방식을 남보다 먼저 써보는 사람들.", "초기 수용자부터 시작해서 효과를 검증", "전체를 대표하지 않는다.", ""),
    ("무어의 법칙", "TECH", "반도체 성능이 주기적으로 좋아진다는 경험칙.", "1990~2000년대 기업이 무어의 법칙에 대응했듯", "물리 법칙이 아니다. 경험칙 + 비유다.", ""),
    ("켄타우로스", "TECH", "사람이 AI를 도구로 쓰는 형태. 반대는 역켄타우로스.", "켄타우로스와 역켄타우로스의 논쟁", "어느 쪽이 옳다는 정답이 아니다.", ""),
    ("코드 리뷰", "TECH", "다른 사람이 쓴 코드를 읽고 문제·품질을 확인하는 과정.", "AI 코드 생성으로 코드 리뷰가 급증하면 검토자가 과부하", "리뷰 = 잔소리가 아니다. 책임이 걸린 관문이다.", ""),
    ("데이터 인프라", "TECH", "데이터를 저장·조회·분석·전달하는 기반. DB, 데이터 분석, 컨텍스트를 포함한다.", "성과를 내는 에이전트는 적절한 데이터 인프라를 기반으로 구축된 에이전트", "데이터 인프라 = DB 하나가 아니다. DB + 분석 + 컨텍스트까지가 한 묶음이다.", "ZDNET_AWS_REINVENT_20261203"),
    ("에이전틱 AI", "TECH", "목표를 받고 스스로 계획하고 도구를 써서 일을 수행하는 AI.", "에이전틱 AI 생태계 시동", "에이전트 = 챗봇이 아니다. 일을 수행하는 주체다.", "SHINAILBO_AGENT_MARKET_20261204"),
    ("기계 속도", "TECH", "사람이 일하는 속도가 아니라, 기계가 일하는 속도.", "AI 에이전트는 사람이 수행하던 업무를 기계 속도로 처리한다", "빨라졌다 = 좋아졌다가 아니다. 부하도 같이 커진다.", "ZDNET_AWS_REINVENT_20261203"),
    ("PoC", "TECH", "기술 검증. 작은 범위에서 '이게 되나'를 확인하는 단계. 상용화가 아니다.", "에이전틱 페이의 기술 검증(PoC)과 사업화", "PoC = 상용화 아님. PoC 성공 = 운영 성공이 아니다.", "DEALSITE_PICKLE_20261204"),
    ("AWS 트랜스폼", "TECH", "AWS의 기존 시스템 현대화 서비스.", "AWS 트랜스폼의 성과를 소개", "제품명이지, 방법론이 아니다.", "ZDNET_AWS_REINVENT_20261203"),
    ("AWS 리인벤트", "TECH", "AWS가 매년 여는 기술 행사.", "AWS 리인벤트 2026 데이터·AI 기조연설", "행사 발표 = 제품 출시가 아니다. 발표와 출시를 구분해야 한다.", "ZDNET_AWS_REINVENT_20261203"),
    ("컨텍스트", "TECH", "AI가 일을 할 때 참고해야 하는 배경 정보.", "DB와 데이터 분석, 컨텍스트 세 가지 영역", "컨텍스트 = 프롬프트가 아니다. 데이터 + 규칙 + 이력을 포함한 배경이다.", "ZDNET_AWS_REINVENT_20261203"),
    ("탄력적 자원 운용", "TECH", "필요할 때 자원을 늘리고, 안 필요할 때 줄이는 방식.", "확장성과 탄력적인 자원 운용은 DB의 기본 조건이 됐다", "탄력적 = 무한하다는 뜻이 아니다.", "ZDNET_AWS_REINVENT_20261203"),
    ("단일 서버", "TECH", "한 대의 서버를 중심으로 설계된 방식.", "과거 DB는 단일 서버를 중심으로 설계됐다", "옛날 방식 = 틀린 방식이 아니다.", "ZDNET_AWS_REINVENT_20261203"),
    ("실행형 AI 비서", "TECH", "질문에 답만 하는 게 아니라, 전화를 걸고 예약·주문을 대신 처리하는 AI.", "피클은 사용자를 대신해 전화를 걸고 예약·주문을 처리하는 실행형 AI 비서다", "챗봇이 아니다. 답하는 게 아니라 실행하는 것이다.", "DEALSITE_PICKLE_20261204"),
    ("시리즈A", "ECON", "스타트업이 시드 투자 다음에 받는 본격적인 투자 단계.", "피클이 1000억원 규모의 시리즈A 투자 유치에 나섰다", "시리즈A = 상장 아님.", "DEALSITE_PICKLE_20261204"),
    ("프리밸류", "ECON", "투자 전 기업가치.", "프리밸류는 약 1억6000만달러 수준으로 거론된다", "거론된다 = 확정됐다가 아니다. 협상 중인 숫자다.", "DEALSITE_PICKLE_20261204"),
    ("MAU", "ECON", "월간활성이용자. 한 달에 한 번 이상 쓴 사람 수.", "피클의 11월 MAU는 57만6559명", "MAU = 매일 쓰는 사람이 아니다.", "DEALSITE_PICKLE_20261204"),
    ("토큰 비용", "TECH", "AI를 쓸 때마다 드는 비용. LLM을 여러 차례 호출할수록 커진다.", "이용자가 늘수록 토큰 비용이 가파르게 불어난다", "토큰 비용 = 고정비가 아니다.", "DEALSITE_PICKLE_20261204"),
    ("에이전틱 페이", "TECH", "AI 비서가 결제까지 대신하는 구조.", "BC카드는 피클과 에이전틱 페이의 PoC와 사업화를 위한 업무협약을 맺었다", "협약 = 출시 아님. 검증 단계다.", "DEALSITE_PICKLE_20261204"),
    ("계정 권한 위임", "TECH", "이용자가 자기 계정 권한을 AI에게 맡겨 외부 서비스를 자동 제어하게 하는 방식.", "공식 제휴 없이 이용자 계정 권한을 위임받아 외부 서비스를 자동 제어", "위임 = 제휴 아님. 플랫폼이 막으면 멈춘다.", "DEALSITE_PICKLE_20261204"),
    ("AI 대리 접근", "TECH", "AI가 사람을 대신해 서비스에 접속하는 것.", "이동통신 3사와 네이버도 AI 대리 접근을 막고 있다", "막는다 = 금지법이 있다는 뜻이 아니다. 플랫폼 정책·접근 제한이다.", "DEALSITE_PICKLE_20261204"),
    ("B2C", "ECON", "기업이 소비자에게 직접 파는 사업.", "소프트웨어 기반의 B2C 서비스", "B2C = 기업 고객이 아니다.", "DEALSITE_PICKLE_20261204"),
    ("피클", "TECH", "실행형 AI 비서 서비스를 만드는 회사.", "피클이 1000억원 시리즈A를 추진한다", "피클 = 음식이 아니다. 문맥이 회사다.", "DEALSITE_PICKLE_20261204"),
    ("클로드", "TECH", "Anthropic의 AI 모델 이름.", "11월 신규 설치 건수는 클로드와 비슷한 수준이다", "클로드 = 사람이 아니다. 모델이다.", "DEALSITE_PICKLE_20261204"),
    ("그린라이트", "TECH", "AWS의 에이전트 돌발 행동 방지 기능.", "AWS가 공개한 그린라이트", "그린라이트 = 신호등이 아니다. AWS 기능명이다.", "ZDNET_AWS_REINVENT_20261203"),
    ("트랜스폼", "TECH", "AWS의 시스템 현대화 서비스.", "AWS 트랜스폼의 성과", "트랜스폼 = 일반 명사가 아니다. AWS 서비스명이다.", "ZDNET_AWS_REINVENT_20261203"),
    ("에이닷", "TECH", "SKT AI 서비스.", "챗GPT·클로드·SKT 에이닷에 이어 국내 AI 앱 4위", "에이닷 = 사람이 아니다. 서비스다.", "DEALSITE_PICKLE_20261204"),
    ("그록", "TECH", "xAI의 AI 모델.", "퍼플렉시티와 그록을 앞섰다", "그록 = 사람이 아니다. 모델이다.", "DEALSITE_PICKLE_20261204"),
    ("BC카드", "ECON", "카드사. 피클과 에이전틱 페이 PoC·사업화 협약.", "BC카드는 피클과 에이전틱 페이의 PoC와 사업화를 위한 업무협약을 맺었다", "협약 = 출시 아님. 검증 단계다.", "DEALSITE_PICKLE_20261204"),
    ("홀리데이로보틱스", "TECH", "휴머노이드 로봇 기업.", "올해 국내 시리즈A 최대 규모는 홀리데이로보틱스의 1550억원", "하드웨어 기업 비교군. 피클과 사업이 다르다.", "DEALSITE_PICKLE_20261204"),
    ("퍼플렉시티", "TECH", "AI 검색 서비스 회사.", "퍼플렉시티와 그록을 앞섰다", "퍼플렉시티 = 형용사가 아니다. 회사다.", "DEALSITE_PICKLE_20261204"),
    ("PSR", "STOCK", "주가매출비율. 시가총액을 직전 12개월 매출로 나눈 값.", "PSR이 40배를 넘는 주식은 3년 뒤 평균 44.8% 손실을 봤다", "PER이 아니다. 이익이 아니라 매출로 나눈다.", "CHOSUN_RITTER_20261205"),
    ("IPO", "STOCK", "기업공개. 기업이 주식을 처음 공개시장에 파는 것.", "앤스로픽이 IPO로 1195억달러를 끌어모았다", "상장 = IPO와 같은 말이지만, 편입과는 다르다.", "CHOSUN_RITTER_20261205"),
    ("그린슈", "STOCK", "초과배정 옵션.", "그린슈 물량까지 포함해 1195억달러", "그린슈 = 덤이 아니다. 공모 규모에 들어가는 물량이다.", "CHOSUN_RITTER_20261205"),
    ("초과배정", "STOCK", "그린슈. 공모 물량보다 더 배정하는 것.", "초과배정 물량과 별도 사모 배정까지 포함", "초과배정 = 사모 배정과 다르다. 따로 센다.", "CHOSUN_RITTER_20261205"),
    ("사모 배정", "STOCK", "공개 공모가 아니라 특정 투자자에게 따로 파는 것.", "별도 사모 배정까지 포함해 1195억달러", "사모 배정은 공모 규모 포함 여부를 확인해야 한다.", "CHOSUN_RITTER_20261205"),
    ("공모가", "STOCK", "IPO에서 처음 파는 가격.", "공모가 대비 첫날 종가 상승률 17.1%", "공모가 ≠ 첫날 종가.", "CHOSUN_RITTER_20261205"),
    ("첫날 종가", "STOCK", "상장 첫날 장이 끝났을 때 가격.", "PSR이 40배를 넘는 주식을 첫날 종가에 산 투자자", "첫날 종가 ≠ 공모가.", "CHOSUN_RITTER_20261205"),
    ("공매도", "STOCK", "빌린 주식을 팔았다가 나중에 싸게 사서 갚는 투자.", "스페이스X 주식을 소규모로 공매도하고 있다", "공매도 = 회사가 망한다는 뜻이 아니다.", "CHOSUN_RITTER_20261205"),
    ("순주식발행", "STOCK", "새로 발행한 주식에서 자사주 매입분을 뺀 값.", "순주식발행 금액은 최근 몇 년보다 많다", "발행액 ≠ 순발행액. 자사주 매입을 빼야 한다.", "CHOSUN_RITTER_20261205"),
    ("자사주 매입", "STOCK", "회사가 자기 주식을 사들이는 것.", "알파벳·메타가 자사주 매입을 멈추고 주식을 발행하는 쪽으로 돌아섰다", "매입 중단 = 매도가 아니다.", "CHOSUN_RITTER_20261205"),
    ("앤스로픽", "TECH", "Anthropic의 별칭. 원본은 Anthropic이다.", "앤스로픽이 1195억달러를 끌어모았다", "별칭을 따로 용어로 외우면 안 된다. 송고할 때는 하나로 통일한다.", "CHOSUN_RITTER_20261205"),
    ("MCP", "TECH", "모델 컨텍스트 프로토콜. AI 에이전트가 외부 도구·데이터와 연결되는 규격.", "MCP 형태로 제공돼 외부 플랫폼과 연계할 수 있다", "MCP = 모델이 아니다. 연결 규격이다.", "SHINAILBO_AGENT_MARKET_20261204"),
    ("스킬", "TECH", "AI 에이전트가 쓸 수 있는 작은 기능 단위.", "MCP, 스킬 등을 한곳에서 등록·유통한다", "스킬 = 앱이 아니다. 에이전트 안의 기능 단위다.", "SHINAILBO_AGENT_MARKET_20261204"),
    ("AI 빌더", "TECH", "AI 에이전트를 만드는 도구.", "공급자는 AI 빌더를 통해 서비스를 손쉽게 개발·시험한다", "빌더 = 마켓플레이스가 아니다.", "SHINAILBO_AGENT_MARKET_20261204"),
    ("AI 에이전트 마켓플레이스", "TECH", "AI 에이전트를 등록·유통·검색하는 곳.", "AI 에이전트 마켓플레이스와 여행 특화 AI 에이전트를 출시한다", "마켓플레이스 = 앱스토어가 아니다. 에이전트와 스킬, MCP를 같이 판다.", "SHINAILBO_AGENT_MARKET_20261204"),
    ("여행 특화 AI 에이전트", "TECH", "여행에 특화된 AI 에이전트. 놀유니버스와 공동 개발.", "항공편·숙소·관광지 탐색과 일정 수립, 예약·결제 페이지 연결까지 지원한다", "예약·결제 페이지 연결 = 결제까지 한다는 뜻이 아니다.", "SHINAILBO_AGENT_MARKET_20261204"),
    ("에이전트", "TECH", "AI 에이전트. 사람의 일을 대신하는 AI.", "AI 에이전트가 여행 계획과 예약을 지원한다", "챗봇이 아니라 도구를 실행하는 주체다.", "SHINAILBO_AGENT_MARKET_20261204"),
]

SEED_NUMBER_DEFS = [
    ("TECH_HAMR_TEMP", "TECH", r"400도|가열.*400|HAMR.*400", "HAMR 기록 시 가열 온도", "도", "디스크 표면", "기록 시점", "400도는 순간 가열 온도. 계속 400도가 아니다"),
    ("TECH_HAMR_MFG_TEMP", "TECH", r"700도|제조.*700|가열.*700", "HAMR용 기록매체 제조 시 가열 온도", "도", "제조 공정", "제조 시점", "700도는 제조 공정 온도. 사용 온도가 아니다"),
    ("TECH_HDD_CAPACITY", "TECH", r"100TB|100테라|TB.*용량", "HDD 용량 전망", "TB", "HDD 1대 기준", "2030년대 전망", "용량 = 성능이 아니다. 속도와는 별개. 전망이지 확정이 아니다"),
    ("TECH_HAMR_CAPACITY_MULT", "TECH", r"두 배|3~4배|배.*용량|용량.*배", "HAMR 용량 배율", "배", "기존 제품 용량 분모", "전망", "두 배 = HAMR 기술의 목표 배율. 전 제품 평균이 아니다"),
    ("TECH_HDD_CAPACITY_TB2", "TECH", r"테라바이트|TB", "HDD 용량", "TB", "HDD 1대 기준", "기사 시점", "용량 = 성능이 아니다"),
    ("ECON_PICKLE_SERIESA_1000", "ECON", r"1000억.*시리즈A|시리즈A.*1000억", "피클 시리즈A 투자 유치 규모", "원", "시리즈A 라운드 총액", "협상 중", "추진 중이지, 완료가 아니다. 1000억을 받았다는 뜻이 아니다"),
    ("ECON_PICKLE_SEED_60", "ECON", r"60억.*시드|시드.*60억", "피클 시드 투자액", "원", "2025-06 시드 라운드", "2025-06", "시드 = 첫 투자. 시리즈A와 다르다"),
    ("ECON_PICKLE_PREVALUE_2200", "ECON", r"2200억|1억6000만달러|프리밸류.*2200", "피클 프리밸류", "원", "투자 전 기업가치", "협상 중 거론", "거론된다 = 확정 아님. 협상 중인 숫자다"),
    ("ECON_HOLIDAY_1550", "ECON", r"1550억|홀리데이.*1550", "홀리데이로보틱스 시리즈A 규모", "원", "2026년 국내 시리즈A 최대 규모 비교", "2026년", "하드웨어 기업 비교군. 피클과 사업이 다르다"),
    ("ECON_PICKLE_MAU_57", "ECON", r"57만|MAU.*57|576559", "피클 11월 MAU", "명", "11월 월간활성이용자", "2026-11", "MAU = 한 달에 한 번이라도 쓴 사람. 매일 쓰는 사람이 아니다"),
    ("ECON_PICKLE_MAU_3", "ECON", r"3만4226|34226|전월.*3만", "피클 10월 MAU", "명", "10월 월간활성이용자", "2026-10", "전월 비교 기준"),
    ("ECON_PICKLE_GROWTH_168", "ECON", r"16\.8배|16배.*늘", "피클 MAU 증가 배율", "배", "10월 MAU 분모", "10월→11월", "한 달 증가율. 계속 16.8배로 늘어난다는 뜻이 아니다"),
    ("ECON_PICKLE_INSTALL_54", "ECON", r"54만8327|548327|신규 설치.*54만", "피클 11월 신규 설치", "건", "11월 신규 설치 건수", "2026-11", "설치 = 이용자가 아니다. 깔았다가 안 쓸 수도 있다"),
    ("ECON_CLAUDE_INSTALL_55", "ECON", r"55만6811|556811|클로드.*55만", "클로드 11월 신규 설치", "건", "11월 신규 설치 건수", "2026-11", "비교군. 피클과 비슷한 수준이라는 뜻"),
    ("ECON_PICKLE_PREVALUE_USD", "ECON", r"1억6000만달러|1600만달러", "피클 프리밸류 (달러 표기)", "달러", "투자 전 기업가치", "협상 중 거론", "거론된다 = 확정 아님. 2200억원과 같은 숫자, 단위만 다름"),
    ("ECON_PICKLE_SEED_TO_A", "ECON", r"1년 반|1년.*반", "시드→시리즈A 간격", "년", "2025-06 시드→2026-12 시리즈A", "1년 반", "간격이지, 성장률이 아니다"),
    ("TECH_ANTHROPIC_DELAY_6W", "TECH", r"6주.*연기|연기.*6주|사전학습.*6주", "앤트로픽 사전학습 연기 기간", "주", "차세대 모델 사전학습 시작", "2025-11-30 발표", "연기 = 중단 아님. 시작을 늦춘 것. 6주는 최소 기간"),
    ("TECH_ANTHROPIC_WAIT_14D", "TECH", r"14일.*대기|대기.*14일", "앤트로픽 후속 모델 투입 전 대기 기간", "일", "최첨단 모델→후속 모델 투입 전", "발표 시점", "14일은 대기 기간. 검증 없이 바로 투입하지 않겠다는 뜻"),
    ("TECH_GOOGLE_4MODELS_7W", "TECH", r"7주.*4종|4종.*7주|7주 사이", "구글 7주 사이 공개 모델 수", "종", "제미나이 4 아르곤~네온", "9월 말→11월", "4종 = 공개 모델 수. 내부 모델 수 아님"),
    ("TECH_GOOGLE_3MODELS_9D", "TECH", r"9일.*3종|3종.*9일|9일 사이", "구글 9일 사이 공개 모델 수", "종", "11월 공개 모델", "11월", "3종 = 공개 모델 수. 9일 만에 3종을 새로 만들었다는 뜻이 아니다"),
    ("TECH_GOOGLE_NEXT_2_3M", "TECH", r"2~3개월|2-3개월", "구글 다음 모델 등장 예상 기간", "개월", "향후 모델 등장", "예고 시점", "예고다. 확정이 아니다"),
    ("TECH_NEON_PRICE_25", "TECH", r"25%.*저렴|가격.*25%|토큰당.*25%", "네온 토큰당 가격", "%", "카본 토큰당 정상 가격 분모", "출시 시점", "25% 저렴 = 카본 대비. 절대 가격이 아니다"),
    ("TECH_NEON_RANK_3", "TECH", r"3위|네온.*3위|평가.*3위", "네온 지능 평가 순위", "위", "아티피셜 애널리시스 평가", "출시 당시", "한 기관 평가. 절대 지능 아니다"),
    ("TECH_ABACUS_3M_AHEAD", "TECH", r"3개월.*앞설|앞설.*3개월", "구글 선행 가능성 전망", "개월", "오픈AI·앤트로픽 대비", "전망", "CEO 전망. 확정이 아니다. '가능성도 있다'는 표현이다"),
    ("TECH_NETFLIX_DURATION", "TECH", r"2008.*2016|Netflix.*2008|2016.*이전", "Netflix 클라우드 이전 기간", "년", "2008→2016", "2008~2016", "8년 = 이전 기간. 한 번에 옮긴 게 아니다. 점진적 이전이다"),
]


def _connect(read_only: bool = False):
    pathlib.Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(DB_PATH, read_only=read_only), "duckdb"


def init() -> str:
    con, backend = _connect()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS reference_sources (
                source_key VARCHAR PRIMARY KEY,
                name VARCHAR, publisher VARCHAR, url VARCHAR,
                published_date VARCHAR, kind VARCHAR, reliability VARCHAR,
                last_checked VARCHAR, last_verdict VARCHAR, last_note VARCHAR, used_in VARCHAR
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS number_defs (
                def_key VARCHAR PRIMARY KEY,
                domain VARCHAR, pattern VARCHAR, definition VARCHAR,
                unit VARCHAR, denominator VARCHAR, timebase VARCHAR, pitfall VARCHAR,
                source_key VARCHAR, updated_by VARCHAR, updated_at VARCHAR
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS number_cards (
                card_id INTEGER PRIMARY KEY,
                article_key VARCHAR, number_text VARCHAR, def_key VARCHAR,
                domain VARCHAR, gate VARCHAR, "window" VARCHAR, created_at VARCHAR
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS glossary (
                term VARCHAR PRIMARY KEY,
                domain VARCHAR, definition VARCHAR, example VARCHAR,
                pitfall VARCHAR, source_key VARCHAR, updated_by VARCHAR, updated_at VARCHAR
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS article_runs (
                run_id INTEGER PRIMARY KEY,
                article_key VARCHAR, title VARCHAR, joint_matched INTEGER,
                number_gate VARCHAR, planner_branch VARCHAR, human_decision VARCHAR,
                created_at VARCHAR, note VARCHAR
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS term_aliases (
                alias VARCHAR PRIMARY KEY,
                canonical VARCHAR, domain VARCHAR DEFAULT 'article', enabled BOOLEAN DEFAULT TRUE
            )
        """)
    finally:
        con.close()
    return backend


def resolve_alias(word: str) -> Optional[Dict[str, Any]]:
    for canon, (aliases, meaning, pitfall) in CANONICAL_ALIASES.items():
        if word == canon:
            return {"canonical": canon, "is_canonical": True, "meaning": meaning, "pitfall": pitfall, "aliases": aliases}
        if word in aliases:
            return {"canonical": canon, "is_canonical": False, "meaning": meaning, "pitfall": pitfall, "aliases": aliases}
    return None


def canonical_of(word: str) -> str:
    r = resolve_alias(word)
    return r["canonical"] if r else word


def upsert_source(source_key, name="", publisher="", url="", published_date="", kind="", reliability="", last_verdict="", last_note="", used_in="", last_checked=""):
    con, _ = _connect()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO reference_sources
            (source_key, name, publisher, url, published_date, kind, reliability, last_checked, last_verdict, last_note, used_in)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [source_key, name, publisher, url, published_date, kind, reliability, last_checked, last_verdict, last_note, used_in],
        )
    finally:
        con.close()


def get_source(source_key: str) -> Optional[Dict[str, Any]]:
    con, _ = _connect(read_only=True)
    try:
        row = con.execute(
            "SELECT source_key,name,publisher,url,published_date,kind,reliability,last_checked,last_verdict,last_note,used_in FROM reference_sources WHERE source_key=?",
            [source_key],
        ).fetchone()
    finally:
        con.close()
    if not row:
        return None
    keys = ["source_key", "name", "publisher", "url", "published_date", "kind", "reliability", "last_checked", "last_verdict", "last_note", "used_in"]
    return dict(zip(keys, row))


def list_sources(kind: Optional[str] = None) -> List[tuple]:
    con, _ = _connect(read_only=True)
    try:
        if kind:
            rows = con.execute(
                "SELECT source_key,name,publisher,kind,reliability,last_verdict,last_note FROM reference_sources WHERE kind=? ORDER BY source_key",
                [kind],
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT source_key,name,publisher,kind,reliability,last_verdict,last_note FROM reference_sources ORDER BY source_key"
            ).fetchall()
    finally:
        con.close()
    return rows


def check_source(source_key: str) -> Tuple[str, str, str, str]:
    s = get_source(source_key)
    if s is None:
        return ("UNVERIFIED", "DB에 없음. 1차 소스를 직접 열어서 확인해야 한다. 추측 금지.", "", "")
    return (s["last_verdict"] or "UNVERIFIED", s["last_note"] or "", s["kind"] or "", s["reliability"] or "")


def upsert_number_def(def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key="", updated_by="human", updated_at=""):
    con, _ = _connect()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO number_defs
            (def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key, updated_by, updated_at],
        )
    finally:
        con.close()


def load_number_defs(domain: Optional[str] = None) -> List[tuple]:
    con, _ = _connect(read_only=True)
    try:
        if domain:
            rows = con.execute(
                "SELECT pattern,definition,unit,denominator,timebase,pitfall FROM number_defs WHERE domain=? ORDER BY LENGTH(pattern) DESC",
                [domain],
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT pattern,definition,unit,denominator,timebase,pitfall FROM number_defs ORDER BY LENGTH(pattern) DESC"
            ).fetchall()
    finally:
        con.close()
    return rows


def save_number_card(article_key, number_text, def_key, domain, gate, window, created_at=""):
    con, _ = _connect()
    try:
        next_id = con.execute("SELECT COALESCE(MAX(card_id), 0) + 1 FROM number_cards").fetchone()[0]
        con.execute(
            'INSERT INTO number_cards (card_id,article_key,number_text,def_key,domain,gate,"window",created_at) VALUES (?,?,?,?,?,?,?,?)',
            [next_id, article_key, number_text, def_key, domain, gate, window, created_at],
        )
    finally:
        con.close()


def save_run(article_key, title, joint_matched, number_gate, planner_branch, human_decision, note="", created_at=""):
    con, _ = _connect()
    try:
        next_id = con.execute("SELECT COALESCE(MAX(run_id), 0) + 1 FROM article_runs").fetchone()[0]
        con.execute(
            "INSERT INTO article_runs (run_id,article_key,title,joint_matched,number_gate,planner_branch,human_decision,created_at,note) VALUES (?,?,?,?,?,?,?,?,?)",
            [next_id, article_key, title, 1 if joint_matched else 0, number_gate, planner_branch, human_decision, created_at, note],
        )
    finally:
        con.close()


def upsert_term(term, domain, definition, example="", pitfall="", source_key="", updated_by="human", updated_at=""):
    con, _ = _connect()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO glossary
            (term, domain, definition, example, pitfall, source_key, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [term, domain, definition, example, pitfall, source_key, updated_by, updated_at],
        )
    finally:
        con.close()


def get_term(term: str) -> Optional[Dict[str, Any]]:
    con, _ = _connect(read_only=True)
    try:
        row = con.execute(
            "SELECT term,domain,definition,example,pitfall,source_key FROM glossary WHERE term=?",
            [term],
        ).fetchone()
    finally:
        con.close()
    if not row:
        return None
    return dict(zip(["term", "domain", "definition", "example", "pitfall", "source_key"], row))


def list_terms(domain: Optional[str] = None) -> List[tuple]:
    con, _ = _connect(read_only=True)
    try:
        if domain:
            rows = con.execute(
                "SELECT term,domain,definition,pitfall FROM glossary WHERE domain=? ORDER BY term",
                [domain],
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT term,domain,definition,pitfall FROM glossary ORDER BY domain, term"
            ).fetchall()
    finally:
        con.close()
    return rows


def ensure_seeded() -> Dict[str, int]:
    """모든 시드 출처·용어·숫자정의·별칭을 네이티브 DuckDB(data/harness.duckdb)에 적재한다."""
    init()
    con, _ = _connect()
    try:
        con.execute("BEGIN TRANSACTION")
        for s in SEED_SOURCES:
            con.execute(
                """
                INSERT OR REPLACE INTO reference_sources
                (source_key, name, publisher, url, published_date, kind, reliability, last_checked, last_verdict, last_note, used_in)
                VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?)
                """,
                list(s),
            )
        for d in SEED_NUMBER_DEFS:
            con.execute(
                """
                INSERT OR REPLACE INTO number_defs
                (def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'SEED_MEMORY', 'human', '2026-12-05')
                """,
                list(d),
            )
        for t in SEED_TERMS:
            con.execute(
                """
                INSERT OR REPLACE INTO glossary
                (term, domain, definition, example, pitfall, source_key, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'human', '2026-12-05')
                """,
                list(t),
            )
        for canon, (aliases, _, _) in CANONICAL_ALIASES.items():
            for al in aliases:
                if al and al != canon:
                    con.execute(
                        "INSERT OR REPLACE INTO term_aliases (alias, canonical, domain, enabled) VALUES (?, ?, 'article', TRUE)",
                        [al, canon],
                    )
        con.execute("COMMIT")

        counts = {
            "reference_sources": con.execute("SELECT COUNT(*) FROM reference_sources").fetchone()[0],
            "number_defs": con.execute("SELECT COUNT(*) FROM number_defs").fetchone()[0],
            "glossary": con.execute("SELECT COUNT(*) FROM glossary").fetchone()[0],
            "term_aliases": con.execute("SELECT COUNT(*) FROM term_aliases").fetchone()[0],
        }
    except Exception:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        con.close()
    return counts


if __name__ == "__main__":
    print("backend:", init())
    print("seeded counts:", ensure_seeded())
