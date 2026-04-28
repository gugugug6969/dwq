"""
台股衍生性商品戰情室
Deploy: Streamlit Cloud  |  streamlit run app.py
"""

import asyncio
import re
from datetime import datetime, timedelta

import nest_asyncio
import pandas as pd
import requests
import streamlit as st
import yfinance as yf
from bs4 import BeautifulSoup

nest_asyncio.apply()

# ─────────────────────────────────────────────────────────
# 0. 頁面設定（必須第一行）
# ─────────────────────────────────────────────────────────
st.set_page_config(
    page_title="台股衍生品戰情室",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
html, body, [class*="css"] {
    font-family: 'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', sans-serif;
}
#MainMenu, header, footer { visibility: hidden; }

.title-bar {
    display: flex; align-items: center; gap: 12px;
    padding: 0.5rem 0 1.5rem;
    border-bottom: 2px solid #4361ee;
    margin-bottom: 1.5rem;
}
.title-main { font-size: 1.6rem; font-weight: 700; color: #1a1a2e; }
.title-sub  { font-size: 0.85rem; color: #6c757d; margin-top: 2px; }

.sec-label {
    font-size: 0.78rem; font-weight: 600; letter-spacing: 0.08em;
    text-transform: uppercase; padding: 4px 10px;
    border-radius: 4px; color: #fff; display: inline-block;
    margin-bottom: 0.6rem;
}
.la { background: #4361ee; }
.lb { background: #7b2d8b; }
.lc { background: #0f766e; }
.ld { background: #b45309; }

.kpi-card {
    background: #ffffff; border: 1px solid #e9ecef;
    border-radius: 10px; padding: 1rem 1.25rem;
    box-shadow: 0 1px 4px rgba(0,0,0,0.06);
}
.kpi-label { font-size: 0.75rem; color: #868e96; margin-bottom: 4px; }
.kpi-val   { font-size: 1.55rem; font-weight: 700; color: #1a1a2e; }
.kpi-sub   { font-size: 0.82rem; margin-top: 2px; }
.kup { color: #c92a2a; } .kdn { color: #2f9e44; } .knu { color: #868e96; }

.warn {
    background: #fff9db; border: 1px solid #f59f00;
    border-radius: 8px; padding: 0.7rem 1rem;
    font-size: 0.85rem; color: #7d5a00;
}
.info-tip {
    font-size: 0.78rem; color: #868e96; margin-top: 4px;
}
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────
# 1. MAPPING TABLE
# ─────────────────────────────────────────────────────────
STOCK_MAPPING = {
    "2317": {"name": "鴻海",   "yf": "2317.TW", "fut": "DHF", "opt": "DHO"},
    "2330": {"name": "台積電", "yf": "2330.TW", "fut": "CDF", "opt": "CDO"},
    "2454": {"name": "聯發科", "yf": "2454.TW", "fut": "KGF", "opt": "KGO"},
    "2412": {"name": "中華電", "yf": "2412.TW", "fut": "CHF", "opt": "CHO"},
    "2882": {"name": "國泰金", "yf": "2882.TW", "fut": "GTF", "opt": "GTO"},
    "2881": {"name": "富邦金", "yf": "2881.TW", "fut": "FBF", "opt": "FBO"},
    "2886": {"name": "兆豐金", "yf": "2886.TW", "fut": "ZHF", "opt": "ZHO"},
    "2308": {"name": "台達電", "yf": "2308.TW", "fut": "TAF", "opt": "TAO"},
    "2303": {"name": "聯電",   "yf": "2303.TW", "fut": "UMF", "opt": "UMO"},
    "6505": {"name": "台塑化", "yf": "6505.TW", "fut": "PCF", "opt": "PCO"},
    "2002": {"name": "中鋼",   "yf": "2002.TW", "fut": "CSF", "opt": "CSO"},
    "2603": {"name": "長榮",   "yf": "2603.TW", "fut": "CZF", "opt": "CZO"},
    "2615": {"name": "萬海",   "yf": "2615.TW", "fut": "WHF", "opt": "WHO"},
    "3711": {"name": "日月光", "yf": "3711.TW", "fut": "ASF", "opt": "ASO"},
    "2891": {"name": "中信金", "yf": "2891.TW", "fut": "CTF", "opt": "CTO"},
    "5880": {"name": "合庫金", "yf": "5880.TW", "fut": "HKF", "opt": "HKO"},
    "2884": {"name": "玉山金", "yf": "2884.TW", "fut": "ESF", "opt": "ESO"},
    "1301": {"name": "台塑",   "yf": "1301.TW", "fut": "FPF", "opt": "FPO"},
    "1303": {"name": "南亞",   "yf": "1303.TW", "fut": "NAF", "opt": "NAO"},
    "2207": {"name": "和泰車", "yf": "2207.TW", "fut": "HTF", "opt": "HTO"},
}

HDRS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9",
    "Referer": "https://www.taifex.com.tw/",
}

# ─────────────────────────────────────────────────────────
# 2. 資料抓取
# ─────────────────────────────────────────────────────────

def last_trading_day() -> str:
    """回傳最近交易日，格式 YYYY/MM/DD"""
    d = datetime.today()
    while d.weekday() >= 5:          # 週末往前推
        d -= timedelta(days=1)
    return d.strftime("%Y/%m/%d")


@st.cache_data(ttl=300, show_spinner=False)
def fetch_spot(yf_code: str) -> dict | None:
    try:
        tk = yf.Ticker(yf_code)
        df = tk.history(period="5d")
        if df.empty or len(df) < 2:
            return None
        c_now  = round(float(df["Close"].iloc[-1]), 2)
        c_prev = round(float(df["Close"].iloc[-2]), 2)
        pct    = round((c_now - c_prev) / c_prev * 100, 2)
        vol    = int(df["Volume"].iloc[-1])
        return {"price": c_now, "prev": c_prev, "pct": pct, "vol": vol}
    except Exception as e:
        return None


@st.cache_data(ttl=300, show_spinner=False)
def fetch_futures(fut_code: str) -> pd.DataFrame:
    COLS = ["合約", "月份", "成交價", "成交量", "未平倉量"]
    empty = pd.DataFrame(columns=COLS)
    try:
        qdate = last_trading_day()
        payload = {
            "queryType": "2", "marketCode": "0",
            "commodity_id": fut_code, "queryDate": qdate,
            "firstItemRank": "1", "lastItemRank": "100", "dateaddcnt": "",
        }
        r = requests.post(
            "https://www.taifex.com.tw/cht/3/futDailyMarketReport",
            data=payload, headers=HDRS, timeout=20
        )
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "lxml")

        records = []
        for tbl in soup.find_all("table"):
            rows = tbl.find_all("tr")
            if len(rows) < 3:
                continue
            ths = [c.get_text(strip=True) for c in rows[0].find_all(["th","td"])]
            if not any(k in " ".join(ths) for k in ["成交量","未平倉"]):
                continue
            for row in rows[1:]:
                tds = [c.get_text(strip=True) for c in row.find_all("td")]
                if len(tds) >= 6:
                    records.append(tds)
            if records:
                break

        if not records:
            return empty

        # 動態對應欄位索引（台期所欄位順序可能微調）
        # 典型順序: 商品名稱|到期月份|開盤|最高|最低|成交價|漲跌|漲跌%|成交量|結算價|未平倉|..
        rows_out = []
        for tds in records:
            def safe(i, default="0"):
                return tds[i].replace(",", "").replace("-", "0") if i < len(tds) else default
            # 嘗試抓成交量（通常第9欄，index=8）
            vol = float(safe(8)) if len(tds) > 8 else 0
            if vol == 0:
                continue
            price = float(safe(5)) if len(tds) > 5 else 0
            oi    = float(safe(10)) if len(tds) > 10 else 0
            month = tds[1] if len(tds) > 1 else ""
            rows_out.append({
                "合約": fut_code,
                "月份": month,
                "成交價": price,
                "成交量": int(vol),
                "未平倉量": int(oi),
            })

        df = pd.DataFrame(rows_out)
        if df.empty:
            return empty
        months = sorted(df["月份"].unique())
        df = df[df["月份"].isin(months[:2])].reset_index(drop=True)
        return df

    except Exception as e:
        return empty


@st.cache_data(ttl=300, show_spinner=False)
def fetch_options(opt_code: str) -> pd.DataFrame:
    COLS = ["月份", "履約價", "買賣權", "成交價", "買價", "賣價", "成交量"]
    empty = pd.DataFrame(columns=COLS)
    try:
        qdate = last_trading_day()
        payload = {
            "queryType": "2", "marketCode": "0",
            "commodity_id": opt_code, "queryDate": qdate,
            "firstItemRank": "1", "lastItemRank": "500", "dateaddcnt": "",
        }
        r = requests.post(
            "https://www.taifex.com.tw/cht/3/optDailyMarketReport",
            data=payload, headers=HDRS, timeout=20
        )
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "lxml")

        records = []
        for tbl in soup.find_all("table"):
            rows = tbl.find_all("tr")
            if len(rows) < 3:
                continue
            ths = [c.get_text(strip=True) for c in rows[0].find_all(["th","td"])]
            if not any(k in " ".join(ths) for k in ["履約價","買賣權"]):
                continue
            for row in rows[1:]:
                tds = [c.get_text(strip=True) for c in row.find_all("td")]
                if tds:
                    records.append(tds)
            if records:
                break

        if not records:
            return empty

        rows_out = []
        for tds in records:
            def safe(i, default=""):
                return tds[i].replace(",", "") if i < len(tds) else default
            # 典型欄位: 商品|月份|履約價|買賣權|開|高|低|成交|漲跌|量|買價|賣價|..
            month  = safe(1)
            strike_str = safe(2)
            cp     = safe(3)
            last   = safe(7)
            vol_s  = safe(9)
            bid    = safe(10)
            ask    = safe(11)
            try:
                strike = float(strike_str) if strike_str else 0
                vol    = float(vol_s.replace("-","0")) if vol_s else 0
            except:
                strike, vol = 0, 0
            if not strike or vol == 0:
                continue
            rows_out.append({
                "月份": month, "履約價": strike, "買賣權": cp,
                "成交價": last, "買價": bid, "賣價": ask, "成交量": int(vol),
            })

        return pd.DataFrame(rows_out) if rows_out else empty

    except Exception as e:
        return empty


@st.cache_data(ttl=300, show_spinner=False)
def fetch_warrants(stock_code: str) -> pd.DataFrame:
    COLS = ["權證代號","權證名稱","認購認售","履約價","到期日","剩餘天數",
            "現股價","收盤價","行使比例","價內外(%)","實質槓桿"]
    empty = pd.DataFrame(columns=COLS)
    try:
        url = (
            f"https://www.twse.com.tw/rwd/zh/warrant/CBA"
            f"?stockNo={stock_code}&warrantType=A&response=json"
        )
        r = requests.get(url, headers=HDRS, timeout=20)
        data = r.json()
        if data.get("stat") != "OK" or not data.get("data"):
            return empty

        fields = data.get("fields", [])
        rows   = data.get("data", [])
        df = pd.DataFrame(rows, columns=fields)

        # 欄位對應（TWSE 欄位名稱依查詢時可能略有不同）
        rename = {}
        for col in df.columns:
            if "認購" in col or "買賣" in col: rename[col] = "認購認售"
            elif "代號" in col:                rename[col] = "權證代號"
            elif "名稱" in col:                rename[col] = "權證名稱"
            elif "履約價格" in col or "履約價" in col: rename[col] = "履約價"
            elif "最後交易" in col or "到期" in col:   rename[col] = "到期日"
            elif "行使比例" in col:            rename[col] = "行使比例"
            elif "標的" in col and "收盤" in col:      rename[col] = "現股價"
            elif "權證收盤" in col or ("收盤" in col and "標的" not in col): rename[col] = "收盤價"
        df = df.rename(columns=rename)

        for col in ["履約價","現股價","收盤價","行使比例"]:
            if col in df.columns:
                df[col] = pd.to_numeric(
                    df[col].astype(str).str.replace(",","").str.strip(),
                    errors="coerce"
                ).fillna(0.0)

        today = datetime.today().date()
        def calc_days(d):
            for fmt in ["%Y/%m/%d", "%Y%m%d"]:
                try:
                    return (datetime.strptime(str(d).strip(), fmt).date() - today).days
                except: pass
            return -1
        df["剩餘天數"] = df["到期日"].apply(calc_days) if "到期日" in df.columns else -1

        def moneyness(row):
            try:
                spot   = float(row.get("現股價", 0))
                strike = float(row.get("履約價", 0))
                ratio  = float(row.get("行使比例", 1)) or 1
                if spot <= 0: return 0.0
                adj = strike / ratio
                is_call = "購" in str(row.get("認購認售",""))
                return round(((spot - adj) / spot * 100) if is_call else ((adj - spot) / spot * 100), 2)
            except: return 0.0

        def eff_lev(row):
            try:
                spot  = float(row.get("現股價", 0))
                wp    = float(row.get("收盤價", 0))
                ratio = float(row.get("行使比例", 1)) or 1
                m     = float(row.get("價內外(%)", 0))
                if wp <= 0 or spot <= 0: return 0.0
                delta = 0.85 if m > 10 else 0.6 if m > 0 else 0.4 if m > -10 else 0.2
                return round(spot * ratio * delta / wp, 2)
            except: return 0.0

        df["價內外(%)"] = df.apply(moneyness, axis=1)
        df["實質槓桿"]  = df.apply(eff_lev, axis=1)

        for col in COLS:
            if col not in df.columns:
                df[col] = ""
        return df[COLS]

    except Exception as e:
        return empty


# ─────────────────────────────────────────────────────────
# 3. 過濾
# ─────────────────────────────────────────────────────────

def filter_futures(df: pd.DataFrame, spot: float) -> pd.DataFrame:
    if df.empty: return df
    df = df[df["成交量"] > 0].copy()
    if df.empty: return df
    months = sorted(df["月份"].unique())
    df = df[df["月份"].isin(months[:2])].copy()
    df["基差"] = df["成交價"].apply(lambda p: round(float(p) - spot, 2) if float(p) > 0 else 0)
    return df.reset_index(drop=True)


def filter_options(df: pd.DataFrame, spot: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty or spot <= 0:
        return pd.DataFrame(), pd.DataFrame()
    df = df[df["成交量"] > 0].copy()
    if df.empty:
        return pd.DataFrame(), pd.DataFrame()
    months = sorted(df["月份"].unique())
    df = df[df["月份"] == months[0]].copy()
    strikes = sorted(df["履約價"].unique())
    if not strikes:
        return pd.DataFrame(), pd.DataFrame()
    ci = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot))
    keep = set(strikes[max(0,ci-3): ci+4])
    df = df[df["履約價"].isin(keep)]
    calls = df[df["買賣權"].str.contains("C|認購|Call", case=False, na=False)].sort_values("履約價")
    puts  = df[df["買賣權"].str.contains("P|認售|Put",  case=False, na=False)].sort_values("履約價")
    return calls.reset_index(drop=True), puts.reset_index(drop=True)


def filter_warrants(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty: return df
    df = df.copy()
    df["剩餘天數"] = pd.to_numeric(df["剩餘天數"], errors="coerce").fillna(-1)
    df["價內外(%)"] = pd.to_numeric(df["價內外(%)"], errors="coerce").fillna(999)
    df["實質槓桿"]  = pd.to_numeric(df["實質槓桿"],  errors="coerce").fillna(0)
    df = df[df["剩餘天數"] >= 30]
    df = df[(df["價內外(%)"].abs() <= 15)]
    if df.empty: return df
    return df.sort_values("實質槓桿", ascending=False).head(10).reset_index(drop=True)


# ─────────────────────────────────────────────────────────
# 4. UI
# ─────────────────────────────────────────────────────────

st.markdown("""
<div class="title-bar">
  <div>
    <div class="title-main">📊 台股衍生性商品戰情室</div>
    <div class="title-sub">即時抓取現貨・個股期貨・選擇權・權證｜資料源：yfinance / 台期所 / 證交所</div>
  </div>
</div>
""", unsafe_allow_html=True)

# ── 搜尋列 ──
c1, c2, c3 = st.columns([2, 1, 5])
with c1:
    code = st.text_input("", value="2330", placeholder="股票代碼，例：2330",
                         label_visibility="collapsed")
with c2:
    go = st.button("🔍 查詢", use_container_width=True, type="primary")

with st.expander("📋 支援股票清單"):
    supported_df = pd.DataFrame(
        [{"代碼": k, "名稱": v["name"], "期貨": v["fut"], "選擇權": v["opt"]}
         for k, v in STOCK_MAPPING.items()]
    )
    st.dataframe(supported_df, use_container_width=True, hide_index=True)

st.divider()

# ── 查詢主流程 ──
if go or code:
    code = code.strip()
    if code not in STOCK_MAPPING:
        st.error(f"❌ 代碼 {code} 不在支援清單，請展開上方清單確認。")
        st.stop()

    info = STOCK_MAPPING[code]
    st.markdown(f"### 🎯 {info['name']}（{code}）｜期貨：`{info['fut']}`　選擇權：`{info['opt']}`")

    with st.spinner("⏳ 同步抓取四大資料源，約需 5–15 秒…"):
        spot_data = fetch_spot(info["yf"])
        fut_df    = fetch_futures(info["fut"])
        opt_df    = fetch_options(info["opt"])
        war_df    = fetch_warrants(code)

    spot_price = spot_data["price"] if spot_data else 0.0

    # ══════════════════════════════
    # 區塊 A：現貨
    # ══════════════════════════════
    st.markdown('<span class="sec-label la">區塊 A　現貨 Spot</span>', unsafe_allow_html=True)

    if spot_data:
        chg = round(spot_price - spot_data["prev"], 2)
        pct = spot_data["pct"]
        cls = "kup" if pct > 0 else "kdn" if pct < 0 else "knu"
        sign = "▲" if pct > 0 else "▼" if pct < 0 else "━"
        a1, a2, a3, a4 = st.columns(4)
        for col, label, val, sub, scls in [
            (a1, "最新收盤價",  f"{spot_price:,.2f}", f"{sign} {abs(pct):.2f}%", cls),
            (a2, "前日收盤",    f"{spot_data['prev']:,.2f}", "", "knu"),
            (a3, "漲跌金額",    f"{'+' if chg>=0 else ''}{chg:.2f}", "", cls),
            (a4, "單日成交量",  f"{spot_data['vol']:,}", "（股）", "knu"),
        ]:
            with col:
                st.markdown(f"""
                <div class="kpi-card">
                  <div class="kpi-label">{label}</div>
                  <div class="kpi-val">{val}</div>
                  <div class="kpi-sub {scls}">{sub}</div>
                </div>""", unsafe_allow_html=True)
    else:
        st.markdown('<div class="warn">⚠️ 現貨資料抓取失敗（假日、市場休市或 yfinance 服務異常）。</div>',
                    unsafe_allow_html=True)

    st.divider()

    # ══════════════════════════════
    # 區塊 B：個股期貨
    # ══════════════════════════════
    st.markdown('<span class="sec-label lb">區塊 B　個股期貨 Futures</span>', unsafe_allow_html=True)
    st.caption(f"過濾：近月 & 次月 ｜ 成交量 > 0 ｜ 基差 = 期貨成交價 − 現貨 {spot_price}")

    if not fut_df.empty:
        filtered_fut = filter_futures(fut_df, spot_price)
        if filtered_fut.empty:
            st.markdown('<div class="warn">⚠️ 過濾後無符合條件的期貨合約。</div>', unsafe_allow_html=True)
        else:
            show_cols = [c for c in ["合約","月份","成交價","基差","成交量","未平倉量"] if c in filtered_fut.columns]
            st.dataframe(
                filtered_fut[show_cols].style.format({
                    "成交價": "{:.2f}", "基差": "{:+.2f}",
                    "成交量": "{:,}", "未平倉量": "{:,}"
                }),
                use_container_width=True, hide_index=True
            )
    else:
        st.markdown(
            f'<div class="warn">⚠️ 期貨資料未取得。可能原因：今日非交易日、台期所查詢逾時，'
            f'或 {info["fut"]} 代碼需更新。'
            f'<br><span class="info-tip">手動查詢：'
            f'<a href="https://www.taifex.com.tw/cht/3/futDailyMarketReport" target="_blank">'
            f'台期所日報表</a></span></div>',
            unsafe_allow_html=True
        )

    st.divider()

    # ══════════════════════════════
    # 區塊 C：個股選擇權
    # ══════════════════════════════
    st.markdown('<span class="sec-label lc">區塊 C　個股選擇權 Options</span>', unsafe_allow_html=True)
    st.caption(f"過濾：近月合約 ｜ 價平 ±3 檔履約價 ｜ 成交量 > 0（現貨基準：{spot_price}）")

    if not opt_df.empty:
        calls, puts = filter_options(opt_df, spot_price)
        if calls.empty and puts.empty:
            st.markdown('<div class="warn">⚠️ 過濾後無符合條件的選擇權（個股選流動性極低，屬正常現象）。</div>',
                        unsafe_allow_html=True)
        else:
            oc, op = st.columns(2)
            opt_show = ["月份","履約價","成交價","買價","賣價","成交量"]
            with oc:
                st.markdown("**🟦 Call（認購）**")
                if not calls.empty:
                    st.dataframe(calls[[c for c in opt_show if c in calls.columns]],
                                 use_container_width=True, hide_index=True)
                else:
                    st.markdown('<div class="warn">無成交資料</div>', unsafe_allow_html=True)
            with op:
                st.markdown("**🟥 Put（認售）**")
                if not puts.empty:
                    st.dataframe(puts[[c for c in opt_show if c in puts.columns]],
                                 use_container_width=True, hide_index=True)
                else:
                    st.markdown('<div class="warn">無成交資料</div>', unsafe_allow_html=True)
    else:
        st.markdown(
            '<div class="warn">⚠️ 選擇權資料未取得。個股選擇權流動性通常極低。'
            '<br><span class="info-tip">手動查詢：'
            '<a href="https://www.taifex.com.tw/cht/3/optDailyMarketReport" target="_blank">'
            '台期所選擇權日報表</a></span></div>',
            unsafe_allow_html=True
        )

    st.divider()

    # ══════════════════════════════
    # 區塊 D：精選權證
    # ══════════════════════════════
    st.markdown('<span class="sec-label ld">區塊 D　精選權證 Warrants</span>', unsafe_allow_html=True)
    st.caption("過濾：剩餘天數 ≥ 30 ｜ 價內外 ≤ ±15% ｜ 實質槓桿由大至小，前 10 檔")

    if not war_df.empty:
        filtered_war = filter_warrants(war_df)
        if filtered_war.empty:
            st.markdown('<div class="warn">⚠️ 過濾後無符合條件的權證（全數深度價外／價內，或全部即將到期）。</div>',
                        unsafe_allow_html=True)
        else:
            show_war = ["權證代號","權證名稱","認購認售","履約價","到期日",
                        "剩餘天數","現股價","收盤價","價內外(%)","實質槓桿"]
            show_war = [c for c in show_war if c in filtered_war.columns]
            styled = (
                filtered_war[show_war].style
                .format({
                    "實質槓桿":   "{:.2f}x",
                    "價內外(%)":  "{:+.2f}%",
                    "履約價":     "{:.2f}",
                    "現股價":     "{:.2f}",
                    "收盤價":     "{:.2f}",
                })
                .background_gradient(subset=["實質槓桿"], cmap="YlOrRd")
            )
            st.dataframe(styled, use_container_width=True, hide_index=True)

            # 統計小卡
            s1, s2, s3 = st.columns(3)
            n_call = filtered_war["認購認售"].str.contains("購|Call", case=False, na=False).sum()
            s1.metric("篩選後總數", len(filtered_war))
            s2.metric("認購 / 認售", f"{n_call} / {len(filtered_war)-n_call}")
            s3.metric("平均實質槓桿", f"{filtered_war['實質槓桿'].mean():.2f}x")
    else:
        st.markdown(
            '<div class="warn">⚠️ 權證資料未取得（可能該標的無掛牌權證，或查詢異常）。'
            '<br><span class="info-tip">手動查詢：'
            '<a href="https://www.twse.com.tw/rwd/zh/warrant/CBA" target="_blank">'
            '證交所權證查詢</a></span></div>',
            unsafe_allow_html=True
        )

    st.divider()
    st.caption(
        f"⏱ 查詢時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}　"
        "現貨：yfinance（約 15 分鐘延遲）　"
        "期貨 / 選擇權：台灣期貨交易所　"
        "權證：台灣證券交易所"
    )

else:
    st.info("👆 請輸入股票代碼後點擊查詢。")
