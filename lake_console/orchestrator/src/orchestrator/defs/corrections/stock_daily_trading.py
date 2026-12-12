"""仅用于股票日线。公告区间按生效日开始，恢复交易或终止上市当日排除。"""

from datetime import date
from typing import NamedTuple

VERSION = "2026-12-12.1"


class ListingSuspension(NamedTuple):
    code: str
    start: date
    until: date
    exit_reason: str
    start_notice: str
    end_notice: str


SUSPENSIONS = (
    ListingSuspension(  # 聚友网络
        "000693.SZ",
        date.fromisoformat("2007-05-23"),
        date.fromisoformat("2014-01-10"),
        "恢复上市",
        "https://www.szse.cn/disclosure/notice/general/t20070521_499821.html",
        "https://static.cninfo.com.cn/finalpage/2014-01-10/63471125.PDF#page=1",
    ),
    ListingSuspension(  # 长航油运
        "600087.SH",
        date.fromisoformat("2013-05-14"),
        date.fromisoformat("2014-04-21"),
        "进入退市整理期",
        "https://www.sse.com.cn/disclosure/credibility/supervision/dynamic/c/c_20160524_4118100.shtml",
        "https://static.cninfo.com.cn/finalpage/2014-05-20/64044138.PDF#page=1",
    ),
    ListingSuspension(  # 山东金泰
        "600385.SH",
        date.fromisoformat("2013-05-14"),
        date.fromisoformat("2014-08-06"),
        "恢复上市",
        "https://static.cninfo.com.cn/finalpage/2013-10-30/63212541.PDF#page=6",
        "https://www.sse.com.cn/aboutus/publication/factbook/documents/c/10170567/files/cafa59ab90014dd98a4b3de148a75a5d.pdf#page=124",
    ),
    ListingSuspension(  # 二重重装
        "601268.SH",
        date.fromisoformat("2014-05-26"),
        date.fromisoformat("2015-05-21"),
        "终止上市",
        "https://www.sse.com.cn/disclosure/bond/corporate/issue/corporatebulletin/c/2560621979219550.pdf#page=80",
        "https://www.sse.com.cn/disclosure/announcement/general/c/c_20150910_3979289.shtml",
    ),
    ListingSuspension(  # 国恒铁路
        "000594.SZ",
        date.fromisoformat("2014-07-17"),
        date.fromisoformat("2015-05-29"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2014-07-16/1200056400.PDF#page=1",
        "https://static.cninfo.com.cn/finalpage/2015-05-23/1201050498.PDF#page=1",
    ),
    ListingSuspension(  # 新都酒店
        "000033.SZ",
        date.fromisoformat("2015-05-21"),
        date.fromisoformat("2017-05-24"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2015-09-30/1201655076.PDF#page=1",
        "https://static.cninfo.com.cn/finalpage/2017-06-30/1203664234.PDF#page=1",
    ),
    ListingSuspension(  # 博元投资
        "600656.SH",
        date.fromisoformat("2015-05-28"),
        date.fromisoformat("2016-03-29"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2016-04-29/1202274622.PDF#page=2",
        "https://static.cninfo.com.cn/finalpage/2016-04-29/1202274622.PDF#page=2",
    ),
    ListingSuspension(  # 欣泰电气
        "300372.SZ",
        date.fromisoformat("2016-09-06"),
        date.fromisoformat("2017-07-17"),
        "进入退市整理期",
        "https://www.szse.cn/disclosure/notice/general/t20170623_502081.html",
        "https://www.szse.cn/disclosure/notice/general/t20170623_502081.html",
    ),
    ListingSuspension(  # 昆明机床
        "600806.SH",
        date.fromisoformat("2017-05-23"),
        date.fromisoformat("2018-05-30"),
        "进入退市整理期",
        "https://big5.sse.com.cn/site/cht/www.sse.com.cn/aboutus/mediacenter/hotandd/c/c_20180522_4559300.shtml?COLLCC=1161496394",
        "https://www.sse.com.cn/disclosure/announcement/listing/c/c_20180522_4559446.shtml",
    ),
    ListingSuspension(  # 吉恩镍业
        "600432.SH",
        date.fromisoformat("2017-05-26"),
        date.fromisoformat("2018-05-30"),
        "进入退市整理期",
        "https://epaper.cs.com.cn/zgzqb/html/2018-04/28/nw.D110000zgzqb_20180428_1-A37.htm?div=-1",
        "https://www.sse.com.cn/disclosure/announcement/listing/c/c_20180522_4559445.shtml",
    ),
    ListingSuspension(  # 烯碳新材
        "000511.SZ",
        date.fromisoformat("2017-07-06"),
        date.fromisoformat("2018-06-05"),
        "进入退市整理期",
        "https://www.szse.cn/aboutus/trends/news/t20180608_539235.html",
        "https://static.cninfo.com.cn/finalpage/2018-07-18/1205184453.PDF#page=1",
    ),
    ListingSuspension(  # 众和股份
        "002070.SZ",
        date.fromisoformat("2018-05-15"),
        date.fromisoformat("2019-05-27"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2019-01-30/1205811419.PDF",
        "https://static.cninfo.com.cn/finalpage/2019-07-09/1206432917.PDF#page=1",
    ),
    ListingSuspension(  # 海润光伏
        "600401.SH",
        date.fromisoformat("2018-05-29"),
        date.fromisoformat("2019-05-27"),
        "进入退市整理期",
        "https://www.sse.com.cn/disclosure/announcement/listing/stock/c/c_20190517_72734474.shtml",
        "https://static.cninfo.com.cn/finalpage/2019-07-04/1206425285.PDF#page=1",
    ),
    ListingSuspension(  # 上海普天
        "600680.SH",
        date.fromisoformat("2018-05-29"),
        date.fromisoformat("2019-05-23"),
        "终止上市",
        "https://www.sse.com.cn/disclosure/bond/announcement/company/c/3263935229109488.pdf",
        "https://www.sse.com.cn/services/information/delisting/c/4871404.pdf#page=1",
    ),
    ListingSuspension(  # 华泽钴镍
        "000693.SZ",
        date.fromisoformat("2018-07-13"),
        date.fromisoformat("2019-05-27"),
        "进入退市整理期",
        "https://epaper.cs.com.cn/zgzqb/html/2019-05/18/nw.D110000zgzqb_20190518_3-B083.htm",
        "https://static.cninfo.com.cn/finalpage/2019-07-04/1206424825.PDF#page=1",
    ),
    ListingSuspension(  # 长生生物
        "002680.SZ",
        date.fromisoformat("2019-03-15"),
        date.fromisoformat("2019-10-16"),
        "进入退市整理期",
        "https://www.szse.cn/disclosure/notice/t20190313_565485.html",
        "https://www.szse.cn/disclosure/notice/company/t20191008_571144.html",
    ),
    ListingSuspension(  # 凯迪生态
        "000939.SZ",
        date.fromisoformat("2019-05-13"),
        date.fromisoformat("2020-11-05"),
        "进入退市整理期",
        "https://disc.static.szse.cn/download/disc/disk01/finalpage/2019-05-13/76619a1d-4064-45c7-bf36-cdb74ffa7942.PDF",
        "https://www.szse.cn/disclosure/notice/t20201028_582723.html",
    ),
    ListingSuspension(  # 金亚科技
        "300028.SZ",
        date.fromisoformat("2019-05-13"),
        date.fromisoformat("2020-06-18"),
        "进入退市整理期",
        "https://www.szse.cn/certificate/secondb/GEMdynamice/t20190510_567085.html",
        "https://static.cninfo.com.cn/finalpage/2020-07-31/1208114310.PDF#page=1",
    ),
    ListingSuspension(  # 乐视网
        "300104.SZ",
        date.fromisoformat("2019-05-13"),
        date.fromisoformat("2020-06-05"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2020-06-03/1207894755.PDF",
        "https://static.cninfo.com.cn/finalpage/2020-06-03/1207894755.PDF#page=1",
    ),
    ListingSuspension(  # 千山药机
        "300216.SZ",
        date.fromisoformat("2019-05-13"),
        date.fromisoformat("2020-08-05"),
        "进入退市整理期",
        "https://www.szse.cn/disclosure/notice/t20200714_579593.html",
        "https://static.cninfo.com.cn/finalpage/2020-08-12/1208153145.PDF#page=1",
    ),
    ListingSuspension(  # 德奥通航
        "002260.SZ",
        date.fromisoformat("2019-05-15"),
        date.fromisoformat("2022-05-05"),
        "进入退市整理期",
        "https://disc.static.szse.cn/download/disc/disk01/finalpage/2019-05-13/59971502-83c4-4bdb-b5ba-e0a616a3b1cf.PDF",
        "https://disc.static.szse.cn/disc/disk03/finalpage/2022-04-26/70cc42d7-56c8-47df-b222-9fe3e9a63fe0.PDF#page=1",
    ),
    ListingSuspension(  # 龙力生物
        "002604.SZ",
        date.fromisoformat("2019-05-15"),
        date.fromisoformat("2020-06-01"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2019-11-07/1207070349.PDF",
        "https://static.cninfo.com.cn/finalpage/2020-07-13/1208022462.PDF#page=2",
    ),
    ListingSuspension(  # 保千里
        "600074.SH",
        date.fromisoformat("2019-05-24"),
        date.fromisoformat("2020-04-10"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2020-03-13/1207368949.PDF",
        "https://epaper.cs.com.cn/zgzqb/html/2020-05/19/nw.D110000zgzqb_20200519_6-B074.htm",
    ),
    ListingSuspension(  # 天翔环境
        "300362.SZ",
        date.fromisoformat("2020-05-13"),
        date.fromisoformat("2021-07-19"),
        "进入退市整理期",
        "https://static.cninfo.com.cn/finalpage/2021-04-30/1209872323.PDF",
        "https://static.cninfo.com.cn/finalpage/2021-07-16/1210501643.PDF#page=1",
    ),
    ListingSuspension(  # 欧浦智网
        "002711.SZ",
        date.fromisoformat("2020-05-15"),
        date.fromisoformat("2021-06-02"),
        "进入退市整理期",
        "https://epaper.cs.com.cn/zgzqb/html/2020-11/04/nw.D110000zgzqb_20201104_5-B012.htm",
        "https://disc.static.szse.cn/disc/disk02/finalpage/2021-07-14/56e4f1c7-ab66-4324-9f5b-26ac01743d7b.PDF#page=1",
    ),
    ListingSuspension(  # 信威集团
        "600485.SH",
        date.fromisoformat("2020-05-15"),
        date.fromisoformat("2021-06-01"),
        "终止上市",
        "https://www.sse.com.cn/disclosure/announcement/listing/stock/c/c_20210525_81710479.shtml",
        "https://static.sse.com.cn/disclosure/bond/announcement/company/c/new/2026-07-06/136418_20260706_WDZW.pdf#page=9",
    ),
    ListingSuspension(  # 航天通信
        "600677.SH",
        date.fromisoformat("2020-05-29"),
        date.fromisoformat("2021-03-18"),
        "终止上市",
        "https://www.sse.com.cn/services/information/delisting/c/600677_20210417_12.pdf",
        "https://www.sse.com.cn/services/information/delisting/c/600677_20210326_1.pdf#page=1",
    ),
    ListingSuspension(  # 工大高新
        "600701.SH",
        date.fromisoformat("2020-05-29"),
        date.fromisoformat("2021-03-15"),
        "进入退市整理期",
        "https://www.sse.com.cn/disclosure/announcement/listing/stock/c/c_20210305_80770476.shtml",
        "https://static.cninfo.com.cn/finalpage/2021-04-06/1209637119.PDF#page=1",
    ),
    ListingSuspension(  # 斯太尔
        "000760.SZ",
        date.fromisoformat("2020-07-06"),
        date.fromisoformat("2021-06-10"),
        "进入退市整理期",
        "https://disc.static.szse.cn/disc/disk02/finalpage/2020-10-29/5392fd47-ad27-49df-9fa4-58ef122474de.PDF",
        "https://static.cninfo.com.cn/finalpage/2021-06-03/1210152219.PDF#page=1",
    ),
    ListingSuspension(  # 暴风集团
        "300431.SZ",
        date.fromisoformat("2020-07-08"),
        date.fromisoformat("2020-09-21"),
        "进入退市整理期",
        "https://www.szse.cn/disclosure/notice/t20200828_581149.html",
        "https://disc.static.szse.cn/download/disc/disk02/finalpage/2020-08-28/19ec6239-0c55-4780-8bc1-10aca2515f62.PDF#page=2",
    ),
    ListingSuspension(  # 北讯集团
        "002359.SZ",
        date.fromisoformat("2020-07-09"),
        date.fromisoformat("2021-06-10"),
        "进入退市整理期",
        "https://epaper.cs.com.cn/zgzqb/html/2020-08/04/nw.D110000zgzqb_20200804_4-B033.htm",
        "https://static.cninfo.com.cn/finalpage/2021-06-25/1210328740.PDF#page=1",
    ),
    ListingSuspension(  # 康得新
        "002450.SZ",
        date.fromisoformat("2020-07-10"),
        date.fromisoformat("2021-04-14"),
        "进入退市整理期",
        "https://www.szse.cn/www/disclosure/supervision/measure/decision/t20210527_586162.html",
        "https://www.szse.cn/disclosure/notice/company/t20210406_585443.html",
    ),
    ListingSuspension(  # 鹏起科技
        "600614.SH",
        date.fromisoformat("2020-07-17"),
        date.fromisoformat("2021-06-02"),
        "进入退市整理期",
        "https://www.sse.com.cn/disclosure/announcement/listing/stock/c/c_20210525_81710481.shtml",
        "https://static.cninfo.com.cn/finalpage/2021-07-10/1210454698.PDF#page=1",
    ),
    ListingSuspension(  # 富控互动
        "600634.SH",
        date.fromisoformat("2020-12-09"),
        date.fromisoformat("2021-06-02"),
        "进入退市整理期",
        "https://www.sse.com.cn/disclosure/announcement/listing/stock/c/c_20210525_81710480.shtml",
        "https://static.cninfo.com.cn/finalpage/2021-07-10/1210454700.PDF#page=1",
    ),
)


class TradingException(NamedTuple):
    code: str
    start: date
    until: date
    timing: str | None
    reason: str
    notice: str


TRADING_EXCEPTIONS = (
    TradingException(
        "000979.SZ",
        date(2018, 8, 28),
        date(2018, 8, 29),
        "10:37-",
        "盘中临停，时段来自 Tushare suspend_d 的历史更正",
        "https://www.szse.cn/aboutus/trends/news/t20181108_557449.html",
    ),
    TradingException(
        "603003.SH",
        date(2025, 6, 10),
        date(2025, 6, 11),
        None,
        "进入退市整理期，当日同时有 S 和 R",
        "https://static.cninfo.com.cn/finalpage/2025-06-10/1223826542.PDF#page=2",
    ),
)
