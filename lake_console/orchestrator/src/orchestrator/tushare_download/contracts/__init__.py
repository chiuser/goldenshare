"""Local, verified source contracts are registered during approved dataset onboarding.

No existing dataset is migrated or declared verified by the component's tests.
"""

from .cctv_news import CCTV_NEWS_CONTRACT
from .daily_info import DAILY_INFO_CONTRACT, DAILY_INFO_HISTORY_CONTRACT
from .dc_board_review import DC_INDEX_REVIEW_CONTRACT, DC_MEMBER_REVIEW_CONTRACT
from .etf_share_size import ETF_SHARE_SIZE_CONTRACT
from .index_daily_basic import INDEX_DAILY_BASIC_CONTRACT
from .index_monthly import INDEX_MONTHLY_CONTRACT
from .index_weekly import INDEX_WEEKLY_CONTRACT
from .index_weight import INDEX_WEIGHT_CONTRACT
from .limit_list_d import LIMIT_LIST_D_CONTRACT
from .limit_list_ths import LIMIT_LIST_THS_CONTRACT
from .major_news import MAJOR_NEWS_CONTRACT
from .margin import MARGIN_CONTRACT
from .margin_detail import MARGIN_DETAIL_CONTRACT, MARGIN_DETAIL_HISTORY_CONTRACT
from .moneyflow_ths import MONEYFLOW_THS_CONTRACT
from .news import NEWS_CONTRACT
from .stk_factor_pro import STK_FACTOR_PRO_CONTRACT
from .stk_limit import STK_LIMIT_CONTRACT
from .sz_daily_info import SZ_DAILY_INFO_CONTRACT, SZ_DAILY_INFO_HISTORY_CONTRACT
from .ths_daily import THS_DAILY_CONTRACT
from .ths_index import THS_INDEX_CONTRACT
from .ths_member import THS_MEMBER_CONTRACT
from .top10_floatholders import TOP10_FLOAT_HOLDERS_CONTRACT

CONTRACTS = (
    STK_LIMIT_CONTRACT,
    THS_DAILY_CONTRACT,
    THS_INDEX_CONTRACT,
    THS_MEMBER_CONTRACT,
    LIMIT_LIST_D_CONTRACT,
    LIMIT_LIST_THS_CONTRACT,
    CCTV_NEWS_CONTRACT,
    MAJOR_NEWS_CONTRACT,
    NEWS_CONTRACT,
    ETF_SHARE_SIZE_CONTRACT,
    STK_FACTOR_PRO_CONTRACT, MONEYFLOW_THS_CONTRACT,
    INDEX_WEEKLY_CONTRACT, INDEX_MONTHLY_CONTRACT,
    DC_INDEX_REVIEW_CONTRACT, DC_MEMBER_REVIEW_CONTRACT,
    TOP10_FLOAT_HOLDERS_CONTRACT,
    INDEX_DAILY_BASIC_CONTRACT,
    INDEX_WEIGHT_CONTRACT,
    MARGIN_CONTRACT,
    DAILY_INFO_CONTRACT,
    DAILY_INFO_HISTORY_CONTRACT,
    SZ_DAILY_INFO_CONTRACT,
    SZ_DAILY_INFO_HISTORY_CONTRACT,
    MARGIN_DETAIL_CONTRACT,
    MARGIN_DETAIL_HISTORY_CONTRACT,
)
