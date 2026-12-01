from datetime import datetime, time, timedelta
import json
import pandas as pd
import pytz
import streamlit as st
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh
import yfinance as yf

# ページのレイアウト設定（ワイド画面）
st.set_page_config(
    page_title="クロス円 通貨強弱モニター", page_icon="💴", layout="wide"
)

# ★ 1分（60,000ミリ秒）ごとにページを自動更新する
st_autorefresh(interval=60 * 1000, key="currency_autorefresh")

# タイトルと表示時間足セレクタ
col_title, col_tf, col_btn = st.columns([6, 3, 1.5])
with col_title:
    st.markdown("##### 💴 クロス円ベース リアルタイム通貨強弱モニター")
with col_tf:
    timeframe_options = {
        "1分足": "1min",
        "5分足": "5min",
        "15分足": "15min",
        "30分足": "30min",
        "60分足": "60min",
    }
    selected_tf_label = st.radio(
        "表示足",
        options=list(timeframe_options.keys()),
        index=1,  # 初期値は5分足
        horizontal=True,
        label_visibility="collapsed",
    )
    resample_rule = timeframe_options[selected_tf_label]

with col_btn:
    if st.button("🔄 キャッシュ更新", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

# 1. クロス円ペアの定義（主要ペア ＋ 高金利通貨）
cross_jpy_pairs = {
    "USD": "USDJPY=X",
    "EUR": "EURJPY=X",
    "GBP": "GBPJPY=X",
    "AUD": "AUDJPY=X",
    "NZD": "NZDJPY=X",
    "CAD": "CADJPY=X",
    "CHF": "CHFJPY=X",
    "TRY": "TRYJPY=X",
    "MXN": "MXNJPY=X",
    "ZAR": "ZARJPY=X",
}

all_tickers = list(cross_jpy_pairs.values())


# サマータイムを自動判定して基準時間を返す関数
def get_base_time(date_dt):
    year = date_dt.year
    d3 = datetime(year, 3, 1)
    sun_3 = 14 - (d3.weekday() + 1) % 7
    start_dst = datetime(year, 3, sun_3)

    d11 = datetime(year, 11, 1)
    sun_11 = 1 + (6 - d11.weekday()) % 7
    end_dst = datetime(year, 11, sun_11)

    if start_dst <= date_dt.replace(tzinfo=None) < end_dst:
        return time(4, 55)  # 夏時間
    else:
        return time(5, 55)  # 冬時間


@st.cache_data(ttl=55)
def fetch_1m_data():
    jst = pytz.timezone("Asia/Tokyo")
    fetched_at = datetime.now(jst).strftime("%H:%M")  # 秒まで出したい場合は "%H:%M:%S"

    raw = yf.download(
        all_tickers,
        period="2d",
        interval="1m",
        progress=False,
        auto_adjust=False,
        threads=True,
    )
    if raw.empty:
        return pd.DataFrame(), fetched_at

    if isinstance(raw.columns, pd.MultiIndex):
        close_df = raw["Close"].copy()
    else:
        close_df = raw.copy()

    return close_df, fetched_at


def resample_ohlc_close(df_1m, rule):
    if df_1m.empty:
        return df_1m
    if rule == "1min":
        return df_1m.copy()
    resampled = df_1m.resample(rule, label="left", closed="left").last()
    return resampled.dropna(how="all")


def calculate_currency_strength(df_1m, rule):
    if df_1m.empty:
        raise ValueError("1分足データを取得できませんでした。")

    jst = pytz.timezone("Asia/Tokyo")
    if df_1m.index.tz is None:
        df_1m.index = df_1m.index.tz_localize("UTC").tz_convert(jst)
    else:
        df_1m.index = df_1m.index.tz_convert(jst)

    df_1m = df_1m.sort_index()
    df_resampled = resample_ohlc_close(df_1m, rule)

    now_jst = datetime.now(jst)
    target_time = get_base_time(now_jst)

    today_open_time = now_jst.replace(
        hour=target_time.hour, minute=target_time.minute, second=0, microsecond=0
    )
    if now_jst < today_open_time:
        today_open_time -= timedelta(days=1)

    df_filtered = df_resampled[df_resampled.index >= today_open_time]

    if len(df_filtered) < 2:
        latest_date = df_resampled.index[-1].date()
        df_filtered = df_resampled[df_resampled.index.date == latest_date]

    strength_df = pd.DataFrame(index=df_filtered.index)

    for curr, ticker in cross_jpy_pairs.items():
        if ticker in df_filtered.columns:
            s = df_filtered[ticker].ffill().dropna()
            if not s.empty:
                base_price = s.iloc[0]
                if base_price > 0:
                    aligned = df_filtered[ticker].ffill()
                    strength_df[curr] = ((aligned - base_price) / base_price) * 100
                else:
                    strength_df[curr] = 0.0
            else:
                strength_df[curr] = 0.0

    strength_df["JPY"] = 0.0
    strength_df = strength_df.dropna(how="all")

    return strength_df, target_time.strftime("%H:%M")


# メイン処理
try:
    with st.spinner(f"1分足データを取得・{selected_tf_label}で計算中..."):
        df_1m, last_fetched_time = fetch_1m_data()
        strength_df, base_time_str = calculate_currency_strength(df_1m, resample_rule)

    timestamps = [t.strftime("%H:%M") for t in strength_df.index]

    tickvals = []
    ticktext = []
    for i, t in enumerate(strength_df.index):
        time_str = t.strftime("%H:%M")
        tickvals.append(time_str)
        if resample_rule in ("30min", "60min"):
            if time_str.endswith(":00") or (
                resample_rule == "30min" and time_str.endswith(":30")
            ):
                ticktext.append(time_str)
            else:
                ticktext.append("")
        else:
            if time_str.endswith(":00"):
                ticktext.append(time_str)
            else:
                ticktext.append("")

    currencies = ["USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF"]
    high_yield_currencies = ["TRY", "MXN", "ZAR"]

    series_data = {}
    for curr in list(cross_jpy_pairs.keys()) + ["JPY"]:
        if curr in strength_df.columns:
            series_data[curr] = [
                round(float(val), 2) if pd.notna(val) else 0.0
                for val in strength_df[curr].tolist()
            ]
        else:
            series_data[curr] = [0.0] * len(timestamps)

    html_template = """
    <!DOCTYPE html>
    <html>
    <head>
        <script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
        <style>
            body {
                margin: 0;
                padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                background-color: transparent;
                color: #333;
                overflow: hidden;
            }
            .container {
                display: flex;
                width: 100%;
                height: 520px;
                box-sizing: border-box;
            }
            #chart {
                flex: 1;
                height: 100%;
            }
            .right-panel {
                width: 135px;
                display: flex;
                flex-direction: column;
                margin-left: 10px;
                box-sizing: border-box;
                height: 520px;
            }
            #ranking-panel {
                flex: 1.3;
                padding: 8px;
                background: #f8f9fa;
                border: 1px solid #e9ecef;
                border-radius: 6px;
                display: flex;
                flex-direction: column;
                overflow-y: auto;
                margin-bottom: 5px;
            }
            #high-yield-panel {
                flex: 0.7;
                padding: 8px;
                background: #fff;
                border: 1px solid #e9ecef;
                border-radius: 6px;
                display: flex;
                flex-direction: column;
                overflow-y: auto;
                margin-bottom: 5px;
            }
            .section-title {
                font-size: 10px;
                font-weight: bold;
                color: #555;
                margin-bottom: 3px;
                border-bottom: 1px solid #eee;
                padding-bottom: 2px;
            }
            .time-label {
                font-size: 10px;
                color: #6c757d;
                margin-bottom: 4px;
                border-bottom: 1px solid #dee2e6;
                padding-bottom: 2px;
            }
            .rank-item {
                display: flex;
                justify-content: space-between;
                align-items: center;
                font-size: 11px;
                margin-bottom: 3px;
                font-family: monospace;
                padding: 2px 4px;
                border-radius: 4px;
                cursor: pointer;
                transition: background-color 0.2s;
            }
            .rank-item:hover {
                background-color: #e9ecef;
            }
            .currency-label {
                display: flex;
                align-items: center;
            }
            .color-dot {
                width: 7px;
                height: 7px;
                border-radius: 50%;
                margin-right: 4px;
                display: inline-block;
            }
            .rank-item strong {
                font-family: sans-serif;
            }
            .dimmed {
                opacity: 0.35;
                background-color: #eee !important;
            }
            .pos { color: #28a745; }
            .neg { color: #dc3545; }
            .zero { color: #6c757d; }

            .update-btn-container {
                height: 36px;
            }
            .update-btn {
                width: 100%;
                height: 100%;
                background-color: #ffffff;
                border: 1px solid #ced4da;
                border-radius: 6px;
                font-size: 11px;
                font-weight: bold;
                color: #333;
                cursor: pointer;
                transition: background-color 0.2s, border-color 0.2s;
            }
            .update-btn:hover {
                background-color: #e9ecef;
                border-color: #adb5bd;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div id="chart"></div>

            <div class="right-panel">
                <div id="ranking-panel">
                    <div id="time-display" class="time-label">⏱️ __LAST_FETCHED_TIME__</div>
                    <div id="ranking-list"></div>
                </div>
                <div id="high-yield-panel">
                    <div class="section-title">✨ 高金利通貨</div>
                    <div id="high-yield-list"></div>
                </div>
                <div class="update-btn-container">
                    <button class="update-btn" onclick="window.parent.location.reload()">🔄 画面再読込</button>
                </div>
            </div>
        </div>

        <script>
            const timestamps = __TIMESTAMPS__;
            const seriesData = __SERIES_DATA__;
            const currencies = __CURRENCIES__;
            const highYieldCurrencies = __HIGH_YIELD_CURRENCIES__;
            const tickVals = __TICK_VALS__;
            const tickTexts = __TICK_TEXTS__;
            const lastFetchedTime = __LAST_FETCHED_TIME_JSON__;

            const colors = {
                'USD': '#1f77b4',
                'EUR': '#ff7f0e',
                'GBP': '#2ca02c',
                'JPY': '#9467bd',
                'AUD': '#8c564b',
                'NZD': '#e377c2',
                'CAD': '#7f7f7f',
                'CHF': '#bcbd22',
                'TRY': '#d62728',
                'MXN': '#8c564b',
                'ZAR': '#e377c2'
            };

            const visibilityState = {};
            currencies.forEach(curr => visibilityState[curr] = true);

            const traces = currencies.map(curr => ({
                x: timestamps,
                y: seriesData[curr],
                mode: 'lines',
                name: curr,
                line: {
                    color: colors[curr] || '#000',
                    width: curr === 'JPY' ? 3 : 1.2,
                    dash: curr === 'JPY' ? 'dash' : 'solid'
                },
                hoverinfo: 'none'
            }));

            const layout = {
                title: {
                    text: 'クロス円通貨強弱 (__TF_LABEL__ / Base JST __BASE_TIME__)',
                    y: 0.95,
                    x: 0.05
                },
                margin: { l: 50, r: 10, t: 50, b: 50 },
                xaxis: {
                    title: { text: '時間 (JST)', standoff: 15 },
                    tickmode: 'array',
                    tickvals: tickVals,
                    ticktext: tickTexts,
                    showspikes: true,
                    spikemode: 'across',
                    spikesnap: 'cursor',
                    spikedash: 'dot',
                    spikethickness: 1,
                    spikecolor: '#888'
                },
                yaxis: {
                    title: { text: '騰落率 (%)', standoff: 15 }
                },
                hovermode: 'x',
                showlegend: false,
                template: 'plotly_white'
            };

            Plotly.newPlot('chart', traces, layout, {responsive: true, displayModeBar: false});

            function updateRanking(index, isHovering = false) {
                if (!timestamps || timestamps.length === 0) return;
                const idx = (index !== undefined && index !== null) ? index : timestamps.length - 1;
                const displayTime = isHovering ? timestamps[idx] : lastFetchedTime;
                document.getElementById('time-display').innerText = '⏱️ ' + displayTime;

                const list = currencies.map(curr => ({
                    name: curr,
                    val: seriesData[curr] && seriesData[curr][idx] !== undefined ? seriesData[curr][idx] : 0.0,
                    visible: visibilityState[curr]
                }));

                list.sort((a, b) => b.val - a.val);

                const container = document.getElementById('ranking-list');
                container.innerHTML = "";

                list.forEach(item => {
                    const valStr = (item.val >= 0 ? '+' : '') + item.val.toFixed(2) + '%';
                    const colorClass = item.val > 0 ? 'pos' : (item.val < 0 ? 'neg' : 'zero');
                    const dimClass = item.visible ? '' : 'dimmed';
                    const dotColor = colors[item.name] || '#000';

                    const div = document.createElement('div');
                    div.className = "rank-item " + dimClass;
                    div.innerHTML = `
                        <span class="currency-label">
                            <span class="color-dot" style="background-color: ` + dotColor + `;"></span>
                            <strong>` + item.name + `</strong>
                        </span>
                        <span class="` + colorClass + `">` + valStr + `</span>
                    `;

                    div.onclick = function() {
                        visibilityState[item.name] = !visibilityState[item.name];
                        const traceIdx = currencies.indexOf(item.name);
                        const update = {
                            visible: visibilityState[item.name] ? true : 'legendonly'
                        };
                        Plotly.restyle('chart', update, [traceIdx]);
                        updateRanking(idx, isHovering);
                    };

                    container.appendChild(div);
                });

                const hyContainer = document.getElementById('high-yield-list');
                hyContainer.innerHTML = "";

                highYieldCurrencies.forEach(curr => {
                    const val = seriesData[curr] && seriesData[curr][idx] !== undefined ? seriesData[curr][idx] : 0.0;
                    const valStr = (val >= 0 ? '+' : '') + val.toFixed(2) + '%';
                    const colorClass = val > 0 ? 'pos' : (val < 0 ? 'neg' : 'zero');
                    const dotColor = colors[curr] || '#000';

                    const div = document.createElement('div');
                    div.className = "rank-item";
                    div.innerHTML = `
                        <span class="currency-label">
                            <span class="color-dot" style="background-color: ` + dotColor + `;"></span>
                            <strong>` + curr + `</strong>
                        </span>
                        <span class="` + colorClass + `">` + valStr + `</span>
                    `;
                    hyContainer.appendChild(div);
                });
            }

            updateRanking(undefined, false);

            const chartDiv = document.getElementById('chart');

            chartDiv.on('plotly_hover', function(data){
                if (data.points && data.points.length > 0) {
                    const pointIdx = data.points[0].pointIndex;
                    updateRanking(pointIdx, true);
                }
            });

            chartDiv.on('plotly_unhover', function(){
                updateRanking(undefined, false);
            });
        </script>
    </body>
    </html>
    """

    html_code = (
        html_template.replace("__TIMESTAMPS__", json.dumps(timestamps))
        .replace("__SERIES_DATA__", json.dumps(series_data))
        .replace("__CURRENCIES__", json.dumps(currencies))
        .replace("__HIGH_YIELD_CURRENCIES__", json.dumps(high_yield_currencies))
        .replace("__TICK_VALS__", json.dumps(tickvals))
        .replace("__TICK_TEXTS__", json.dumps(ticktext))
        .replace("__BASE_TIME__", base_time_str)
        .replace("__TF_LABEL__", selected_tf_label)
        .replace("__LAST_FETCHED_TIME__", last_fetched_time)
        .replace("__LAST_FETCHED_TIME_JSON__", json.dumps(last_fetched_time))
    )

    components.html(html_code, height=540)

except Exception as e:
    st.error(f"エラーが発生しました: {e}")