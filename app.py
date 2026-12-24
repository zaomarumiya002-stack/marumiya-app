import os
os.environ["STREAMLIT_THEME_BASE"] = "light"
os.environ["STREAMLIT_THEME_PRIMARY_COLOR"] = "#2563EB"
os.environ["STREAMLIT_THEME_BACKGROUND_COLOR"] = "#F8FAFC"
os.environ["STREAMLIT_THEME_SECONDARY_BACKGROUND_COLOR"] = "#F1F5F9"
os.environ["STREAMLIT_THEME_TEXT_COLOR"] = "#0F172A"

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import uuid
import re
from datetime import datetime, timedelta, date, timezone
JST = timezone(timedelta(hours=+9))
def jst_today():
    return datetime.now(JST).date()
import gspread
from google.oauth2.service_account import Credentials
import numpy as np
import threading
import time as _time
import json
import hashlib
import unicodedata

# ─────────────────────────────────────────────
# 共通関数
# ─────────────────────────────────────────────
def bump_data_ver():
    """データが更新されたときだけ計算キャッシュを新しくする。"""
    st.session_state["_data_ver"] = st.session_state.get("_data_ver", 0) + 1
    st.session_state.pop("_raw_prev", None)
    for _cname in ("_ND_MEMO", "_PUI_CACHE", "_TORI_SORTED", "_LBL_CTX", "_LBL_ALERT"):
        _cobj = globals().get(_cname)
        if _cobj is not None:
            _cobj.clear()

def rerun_app():
    """@st.fragment 内からでも画面全体（他エリア・サイドバー含む）を更新する。"""
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()

def rerun_here():
    """今いるエリア(fragment)だけを再実行する。できない場合は画面全体。"""
    try:
        st.rerun(scope="fragment")
    except (TypeError, st.errors.StreamlitAPIException):
        st.rerun()

def _as_bool(v):
    return str(v).strip().upper() == "TRUE"

def add_today_vline(fig, x, color="#10B981", text="今日", dash="dash"):
    fig.add_shape(type="line", x0=x, x1=x, y0=0, y1=1, yref="paper",
                  line=dict(dash=dash, color=color, width=1.5))
    fig.add_annotation(x=x, y=1, yref="paper", yshift=10, text=text,
                        showarrow=False, font=dict(color=color, size=11))

def new_id():
    """8桁ID。画面に読み込まれている全シートの既存IDと重複しないことを確認して発行する。"""
    used = set()
    for _k in ("orders", "manufactures", "packaging_logs", "special_schedule", "label_rules"):
        _d = st.session_state.get(f"{_k}_df")
        if isinstance(_d, pd.DataFrame) and "ID" in _d.columns:
            used.update(_d["ID"].astype(str).tolist())
    while True:
        i = uuid.uuid4().hex[:8].upper()
        if i not in used: return i

def _content_sig(df):
    return _sig(df.fillna("").astype(str).agg("|".join, axis=1).tolist()) if df is not None and not df.empty else "empty"

def _sig(ids):
    return hashlib.md5("|".join(map(str, ids)).encode("utf-8")).hexdigest()[:8]

def to_int(v):
    try:
        if isinstance(v, pd.Series): v = v.sum()
        if pd.isna(v) or str(v).strip() == "": return 0
        return int(float(v))
    except: return 0

def format_date_jp(d):
    if d is None: return ""
    try:
        if pd.isna(d) or d == "": return ""
    except: pass
    try:
        if isinstance(d, str): d = pd.to_datetime(d.split(" ")[0])
        return f"{d.strftime('%Y/%m/%d')} ({['月','火','水','木','金','土','日'][d.weekday()]})"
    except: return str(d).split(" ")[0]

def safe_dt_date(s):
    try:
        if isinstance(s, pd.Series):
            converted = pd.to_datetime(s, errors='coerce', utc=False)
            try:
                if converted.dt.tz is not None:
                    converted = converted.dt.tz_localize(None)
            except Exception:
                pass
            return converted.dt.normalize().dt.date
        else:
            converted = pd.to_datetime(s, errors='coerce', utc=False)
            if pd.isna(converted):
                return None
            return converted.normalize().date()
    except Exception:
        if hasattr(s, '__len__'):
            return pd.Series([None] * len(s))
        return None

_ND_MEMO = {}
def _nd_to_date(series):
    try:
        _v = series.values; _key = (_v.__array_interface__["data"][0], len(_v), str(_v.dtype), id(series.index))
    except Exception:
        _key = None
    if _key is not None and _key in _ND_MEMO: return _ND_MEMO[_key]
    _res = _nd_to_date_calc(series)
    if _key is not None:
        if len(_ND_MEMO) > 200: _ND_MEMO.clear()
        _ND_MEMO[_key] = _res
    return _res

def _nd_to_date_calc(series):
    try:
        s = pd.to_datetime(series, errors='coerce', utc=False)
        try:
            if s.dt.tz is not None:
                s = s.dt.tz_localize(None)
        except Exception:
            pass
        return s.dt.normalize().dt.date
    except Exception:
        return pd.Series([None] * len(series))

def is_special_order(r): return "特注" in str(r) or "チャーター便" in str(r)
def make_csv_bytes(df): return df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")

def make_excel_bytes(df, sheet_name="Sheet1"):
    try:
        import io
        from openpyxl.styles import Font, PatternFill, Alignment
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name=sheet_name[:31])
            ws = writer.sheets[sheet_name[:31]]
            header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
            header_font = Font(color="FFFFFF", bold=True)
            for col_idx, col_name in enumerate(df.columns, start=1):
                cell = ws.cell(row=1, column=col_idx)
                cell.fill = header_fill; cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
                try:
                    max_len = max([len(str(col_name))] + [len(str(v)) for v in df[col_name].astype(str).tolist()[:200]])
                except Exception:
                    max_len = 12
                ws.column_dimensions[cell.column_letter].width = min(40, max(10, max_len + 2))
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
        return buf.getvalue()
    except Exception:
        return None

@st.cache_data(show_spinner=False, max_entries=32, ttl=600)
def _excel_bytes_cached(df, sheet_name):
    return make_excel_bytes(df, sheet_name=sheet_name)

def excel_or_csv_download(df, base_filename, sheet_name="Sheet1", key=None, use_container_width=False, label_excel="📥 Excel出力（見やすい形式）", type_="secondary"):
    _big = len(df) > 3000
    _xlsx = None
    if not _big:
        try: _xlsx = _excel_bytes_cached(df, sheet_name)
        except Exception: _xlsx = make_excel_bytes(df, sheet_name=sheet_name)
    if _xlsx is not None:
        st.download_button(label_excel, data=_xlsx, file_name=f"{base_filename}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=key, use_container_width=use_container_width, type=type_)
    else:
        st.download_button("📥 CSV出力", data=make_csv_bytes(df), file_name=f"{base_filename}.csv", mime="text/csv", key=key, use_container_width=use_container_width, type=type_)
        if not _big: st.caption("ℹ️ Excel出力には`openpyxl`パッケージが必要です（requirements.txtに`openpyxl`を追加すると見やすいExcel形式で出力されます）。")

def _kbox(key=None, border=False):
    try:
        return st.container(border=border, key=key)
    except TypeError:
        return st.container(border=border)

def render_tabs(key, tabs):
    """選択中のタブだけを実行する高速タブバー。tabs=[(id, label), ...]"""
    sk = f"_rtab_{key}"
    ids = [t[0] for t in tabs]
    if st.session_state.get(sk) not in ids:
        st.session_state[sk] = ids[0]
    cur = st.session_state[sk]
    def _set(tid):
        st.session_state[sk] = tid
    with _kbox(key=f"tabs_{key}"):
        st.markdown('<div class="fast-tabs-anchor"></div>', unsafe_allow_html=True)
        cols = st.columns(len(tabs))
        for col, (tid, lbl) in zip(cols, tabs):
            col.button(
                lbl,
                key=f"_tb_{key}_{tid}",
                type=("primary" if cur == tid else "secondary"),
                use_container_width=True,
                on_click=_set,
                args=(tid,),
            )
    return st.session_state[sk]

# ─────────────────────────────────────────────
# ページ設定 & CSS
# ─────────────────────────────────────────────
st.set_page_config(page_title="丸実屋 統合管理", page_icon="🏭", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700;900&display=swap');
html, body, [data-testid="stAppViewContainer"] { font-family: 'Noto Sans JP', sans-serif !important; font-size: 15px !important; background: #F8FAFC !important; }
p, span, label, div { color: #0F172A !important; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#1E293B 0%,#0F172A 100%) !important; border-right: none !important; }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] span, [data-testid="stSidebar"] label, [data-testid="stSidebar"] div { color: #CBD5E1 !important; }
[data-testid="stSidebar"] .stButton > button { height: 46px !important; font-size: 14px !important; border-radius: 8px !important; font-weight: 600 !important; background: rgba(255,255,255,0.07) !important; color: #E2E8F0 !important; border: 1px solid rgba(255,255,255,0.1) !important; transition: all .2s !important; }
[data-testid="stSidebar"] .stButton > button:hover { background: rgba(37,99,235,0.4) !important; border-color: #3B82F6 !important; color: #fff !important; }
[data-testid="stSidebar"] .stButton > button[kind="primary"] { background: #2563EB !important; color: #fff !important; border-color: #1D4ED8 !important; }
.page-header { padding: 14px 24px; border-radius: 12px; margin-bottom: 16px; background: linear-gradient(135deg,#1E3A8A 0%,#3B82F6 100%); }
.page-header h1 { color: white !important; margin: 0 !important; font-size: 19px !important; font-weight: 800 !important; }
[data-testid="stPills"] button { padding: 16px 30px !important; font-size: 20px !important; font-weight: 900 !important; border-radius: 12px !important; border: 2px solid #CBD5E1 !important; margin: 6px !important; min-height: 60px !important; line-height: 1.4 !important; transition: all .15s !important; }
[data-testid="stPills"] button[aria-selected="true"] { background: #2563EB !important; color: #fff !important; box-shadow: 0 4px 14px rgba(37,99,235,0.4) !important; border-color: #1D4ED8 !important; }
.info-card { background: white; border-radius: 12px; padding: 16px 20px; box-shadow: 0 1px 6px rgba(0,0,0,0.07); border-left: 5px solid #2563EB; margin-bottom: 10px; }
.info-card.green { border-left-color: #059669; } .info-card.red { border-left-color: #DC2626; } .info-card.yellow { border-left-color: #D97706; }
.sched-table { width:100%; border-collapse:collapse; background:white; font-size:14px; border-radius:10px; overflow:hidden; }
.sched-table th { background:#1E293B; color:white; padding:10px 12px; text-align:left; } .sched-table td { padding:9px 12px; border-bottom:1px solid #F1F5F9; vertical-align:top; }
.badge { display:inline-block; padding:2px 8px; border-radius:20px; font-size:11px; font-weight:700; }
.badge-special { background:#7C3AED; color:white !important; } .badge-charter { background:#0891B2; color:white !important; }
.shortage-red { color:#DC2626 !important; font-weight:900 !important; }
.drill-panel { background:#F0F7FF; border-radius:12px; padding:18px 20px; border:2px solid #BFDBFE; margin-top:12px; }
.task-card { background:white; border-radius:10px; padding:14px 16px; box-shadow:0 2px 8px rgba(0,0,0,0.08); border-left:5px solid #2563EB; margin-bottom:10px; }
.task-card.critical { border-left-color:#DC2626; background:#FFF5F5; } .task-card.warning { border-left-color:#D97706; background:#FFFBEB; } .task-card.ok { border-left-color:#059669; background:#F0FDF4; }
.section-title { font-size:15px; font-weight:800; color:#1E293B; border-left:4px solid #2563EB; padding-left:10px; margin:18px 0 10px; }

/* 高速タブバー */
[class*="st-key-tabs_"] [data-testid="stHorizontalBlock"],
div:has(> div > .fast-tabs-anchor) + div[data-testid="stHorizontalBlock"] {
    border-bottom: 2px solid #CBD5E1;
    gap: 6px !important;
    padding-bottom: 2px;
    margin-bottom: 14px;
}
[class*="st-key-tabs_"] button {
    height: auto !important;
    min-height: 40px !important;
    padding: 7px 10px !important;
    border-radius: 8px 8px 0 0 !important;
    font-size: 13.5px !important;
    font-weight: 700 !important;
    border: 1px solid transparent !important;
    box-shadow: none !important;
}
[class*="st-key-tabs_"] button p {
    font-size: 13.5px !important;
    white-space: nowrap !important;
}
[class*="st-key-tabs_"] button[kind="primary"] {
    background-color: #EFF6FF !important;
    border-color: #BFDBFE #BFDBFE #2563EB #BFDBFE !important;
    border-bottom: 3px solid #2563EB !important;
}
[class*="st-key-tabs_"] button[kind="primary"] p,
[class*="st-key-tabs_"] button[kind="primary"] span {
    color: #1D4ED8 !important;
    font-weight: 800 !important;
}
[class*="st-key-tabs_"] button[kind="secondary"] {
    background-color: #F1F5F9 !important;
    border-bottom: 2px solid transparent !important;
}
[class*="st-key-tabs_"] button[kind="secondary"]:hover {
    background-color: #E2E8F0 !important;
}

/* カレンダー（月間スケジュール）視認性改善・今日の大枠強調 */
.st-key-cal_grid_box [class*="st-key-cal_day_today_"],
.st-key-cal_grid_box [data-testid="stVerticalBlockBorderWrapper"]:has(.cal-today-marker) {
    border: 3px solid #2563EB !important;
    background-color: #EFF6FF !important;
    border-radius: 10px !important;
    box-shadow: 0 3px 12px rgba(37, 99, 235, 0.20) !important;
}
div.cal-today-hdr, div.cal-today-hdr span {
    color: #FFFFFF !important;
}
.st-key-cal_grid_box button {
    height: auto !important;
    min-height: 0 !important;
    padding: 5px 7px !important;
    margin-bottom: 4px !important;
    border-radius: 6px !important;
    justify-content: flex-start !important;
    text-align: left !important;
    line-height: 1.3 !important;
}
.st-key-cal_grid_box button p {
    font-size: 11.5px !important;
    line-height: 1.35 !important;
    white-space: normal !important;
    word-break: break-word !important;
    text-align: left !important;
    margin: 0 !important;
}
.st-key-cal_grid_box button[kind="primary"] {
    background-color: #FEF2F2 !important;
    border: 1px solid #FECACA !important;
    border-left: 4px solid #DC2626 !important;
}
.st-key-cal_grid_box button[kind="primary"]:hover {
    background-color: #FEE2E2 !important;
    border-color: #F87171 !important;
}
.st-key-cal_grid_box button[kind="primary"] p,
.st-key-cal_grid_box button[kind="primary"] span {
    color: #991B1B !important;
    font-weight: 600 !important;
}
.st-key-cal_grid_box button[kind="secondary"] {
    background-color: #F8FAFC !important;
    border: 1px solid #E2E8F0 !important;
    border-left: 4px solid #10B981 !important;
}
.st-key-cal_grid_box button[kind="secondary"]:hover {
    background-color: #F1F5F9 !important;
}
.st-key-cal_grid_box button[kind="secondary"] p,
.st-key-cal_grid_box button[kind="secondary"] span {
    color: #64748B !important;
}
.st-key-cal_grid_box [class*="st-key-cal_more_"] button {
    background-color: #EFF6FF !important;
    border: 1px dashed #3B82F6 !important;
    border-left: 1px dashed #3B82F6 !important;
    justify-content: center !important;
    text-align: center !important;
    padding: 4px 6px !important;
}
.st-key-cal_grid_box [class*="st-key-cal_more_"] button:hover {
    background-color: #DBEAFE !important;
}
.st-key-cal_grid_box [class*="st-key-cal_more_"] button p,
.st-key-cal_grid_box [class*="st-key-cal_more_"] button span {
    color: #1D4ED8 !important;
    font-weight: 800 !important;
    text-align: center !important;
    font-size: 11.5px !important;
}
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# ログイン処理
# ─────────────────────────────────────────────
import secrets as _sec
AUTH_KEEP_MIN = 30

@st.cache_resource
def _auth_tokens():
    return {}

def _auth_ok(tok):
    d = _auth_tokens(); t = d.get(tok)
    if t is None: return False
    if _time.time() - t > AUTH_KEEP_MIN * 60:
        d.pop(tok, None); return False
    d[tok] = _time.time(); return True

if "password_correct" not in st.session_state: st.session_state.password_correct = False
_qt = st.query_params.get("t")
if not st.session_state.password_correct and _qt and _auth_ok(_qt):
    st.session_state.password_correct = True; st.session_state["_auth_tok"] = _qt
if st.session_state.password_correct and st.session_state.get("_auth_tok"):
    _auth_tokens()[st.session_state["_auth_tok"]] = _time.time()
if not st.session_state.password_correct:
    st.markdown("<div style='text-align:center;margin-top:60px;'><span style='font-size:72px;'>🏭</span><h2 style='color:#1E3A8A;'>丸実屋　受発注管理</h2></div>", unsafe_allow_html=True)
    _, c, _ = st.columns([1, 2, 1])
    with c:
        pwd = st.text_input("パスワードを入力", type="password")
        if st.button("ログイン", use_container_width=True, type="primary"):
            if pwd == st.secrets["app_password"]:
                _d = _auth_tokens(); _now = _time.time()
                for _k in [k for k, v in _d.items() if _now - v > AUTH_KEEP_MIN * 60]: _d.pop(_k, None)
                _tk = _sec.token_urlsafe(24); _d[_tk] = _now
                st.session_state.password_correct = True; st.session_state["_auth_tok"] = _tk
                st.query_params["t"] = _tk
                st.rerun()
            else: st.error("❌ パスワードが違います")
    st.stop()

# ─────────────────────────────────────────────
# Google SpreadSheet連携
# ─────────────────────────────────────────────
@st.cache_resource
def get_client(): 
    creds = Credentials.from_service_account_info(st.secrets["gcp_service_account"], scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"])
    gc = gspread.authorize(creds)
    try: gc.set_timeout((10, 30))
    except Exception: pass
    return gc

@st.cache_resource
def get_spreadsheet():
    return get_client().open_by_url(st.secrets["spreadsheet_url"])

@st.cache_resource
def get_write_lock():
    return threading.Lock()

@st.cache_resource
def _ws_registry():
    return {}

try:
    sheet = get_spreadsheet()
except Exception as e:
    st.markdown("<div style='text-align:center;margin-top:40px;'><span style='font-size:64px;'>🚨</span><h2 style='color:#DC2626;'>データの読み込みに失敗しました。</h2></div>", unsafe_allow_html=True)
    st.error(f"Googleスプレッドシートへの接続でエラーが発生しました：\n\n{type(e).__name__}: {e}")
    st.markdown("""
**考えられる原因（上のエラー内容と合わせてご確認ください）**
- 🔑 Streamlit Cloudの Settings → Secrets に `gcp_service_account` と `spreadsheet_url` が正しく設定されているか
- 📄 対象のGoogleスプレッドシートが、サービスアカウントのメールアドレス（`gcp_service_account`内の`client_email`）と共有（編集権限）されているか
- 🔐 サービスアカウントの認証情報（JSONキー）がGoogle Cloud Console側で失効・削除されていないか
- 🌐 スプレッドシートのURLが変更・削除されていないか、またはGoogle Sheets APIの利用が無効化されていないか
""")
    st.stop()

def get_ws(name, refresh=False):
    reg = _ws_registry()
    if refresh or name not in reg:
        if refresh or _time.time() - reg.get("__listed_at__", 0) > 60:
            for w in sheet.worksheets(): reg[w.title] = w
            reg["__listed_at__"] = _time.time()
        if name not in reg: raise gspread.WorksheetNotFound(name)
    return reg[name]

def get_or_create_ws(name, rows="500", cols="25"):
    try:
        return get_ws(name)
    except gspread.WorksheetNotFound:
        try: ws = sheet.add_worksheet(title=name, rows=rows, cols=cols)
        except Exception: ws = get_ws(name, refresh=True)
        _ws_registry()[name] = ws
        return ws

def _reset_connection():
    try:
        get_spreadsheet.clear(); get_client.clear(); _ws_registry().clear()
        globals()["sheet"] = get_spreadsheet()
    except Exception:
        pass

SHEET_COLS = {
        "orders":       ["ID","納品予定日","顧客名","大カテゴリ","製品名","ケース数","運送会社","備考","荷姿チェック","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5","発送備考","不良廃棄フラグ","日付未定フラグ","登録日時","ロット","ラベル発行済"],
        "manufactures": ["ID","製造予定日","大カテゴリ","製品名","ケース数","リパックフラグ","備考","登録日時"],
        "master":       ["大カテゴリ","製品名","初期在庫数",
                         "使用資材名","製造登録区分","入数","甲消費数","製造リードタイム日",
                         "時間あたり生産量","歩留まり率","リードタイム時間","安全在庫数","段取りグループ",
                         "段取りタイプ","ラインID","最小製造ロット",
                         "調合比率","成形比率","包装比率","レトルト比率",
                         "最少人員_調合","最少人員_成形","最少人員_包装","最少人員_レトルト","キーマン必要",
                         "特注フラグ","チャーターフラグ","ラベル要フラグ","ラベル種別メモ"],
        "customers":        ["顧客名","ふりがな","帳合先","支店名","ラベル要フラグ"],
        "packaging_master": ["資材名","品番","規格","仕入先","保管場所","単位","初期在庫","発注点","発注リードタイム","管理区分","区分","単価"],
        "packaging_logs":   ["ID","登録日","資材名","処理区分","数量","理由","備考","関連製品名","理論在庫","登録日時"],
        "shipping_master":  ["運送会社名"],
        "special_schedule": ["ID","受注ID","製品名","顧客名","納品予定日","出荷予定日","備考","更新日時"],
        "label_rules":      ["ID","顧客名","製品名","ラベル要否","備考"],
        "order_purchases":  ["発注ID","発注日","資材名","発注時在庫","発注数","発注単価","仕入先",
                             "納入予定日","実際納入日","実際納入数","ステータス","備考","登録日時"],
}

_LOAD_WARNINGS = st.session_state.setdefault("_load_warnings", {})

@st.cache_data(ttl=90, show_spinner=False)
def _fetch_all_raw():
    last_err = None
    for attempt in range(4):
        try:
            reg = _ws_registry()
            if any(n not in reg for n in SHEET_COLS):
                titles = {w.title: w for w in sheet.worksheets()}; reg.update(titles)
                for name, tc in SHEET_COLS.items():
                    if name not in titles:
                        ws = sheet.add_worksheet(title=name, rows="1000", cols="30")
                        ws.update(values=[tc,["ヤマト運輸"],["佐川急便"],["自社配送"]] if name=="shipping_master" else [tc], range_name="A1")
                        reg[name] = ws
            names = list(SHEET_COLS.keys())
            res = sheet.values_batch_get(ranges=[f"'{n}'" for n in names])
            vrs = res.get("valueRanges", [])
            out = {}
            for n, vr in zip(names, vrs):
                rows = vr.get("values", []) or []
                width = max((len(r) for r in rows), default=0)
                out[n] = [list(r) + [""] * (width - len(r)) for r in rows]
            if len(out) != len(names): raise RuntimeError("シートの一括取得結果が不完全です")
            return out
        except Exception as e:
            last_err = e
            try: _ws_registry().clear()
            except Exception: pass
            if attempt >= 1: _reset_connection()
            if attempt < 3: _time.sleep(2 * (2 ** attempt))
    raise last_err

def load_data(name):
    raw = _fetch_all_raw()
    return _parse_sheet(name, raw.get(name, []))

def _parse_sheet(name, data):
    tc = SHEET_COLS.get(name, [])
    if not tc: return pd.DataFrame()
    try:
        if len(data) <= 1: return pd.DataFrame(columns=tc)
        df = pd.DataFrame(data[1:], columns=data[0])
        df.columns = df.columns.str.strip().str.replace(' ','').str.replace('　','')
        extra_cols = [c for c in df.columns if c not in tc]
        ordered_cols = tc + extra_cols
        df = df.loc[:, ~df.columns.duplicated()].reindex(columns=ordered_cols, fill_value="")
        for c in ["ケース数","初期在庫数","初期在庫","発注点","数量","理論在庫",
                  "入数","甲消費数","最小製造ロット","最少人員_調合","最少人員_成形",
                  "最少人員_包装","最少人員_レトルト","調合比率","成形比率","包装比率","レトルト比率",
                  "時間あたり生産量","歩留まり率","リードタイム時間","安全在庫数","発注リードタイム","製造リードタイム日"]:
            if c in df.columns: df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0)
            
        if "入数" in df.columns: df["入数"] = df["入数"].apply(lambda x: 10 if x <= 0 else x)
        if "甲消費数" in df.columns: df["甲消費数"] = df["甲消費数"].apply(lambda x: 4 if x <= 0 else x)
        if "時間あたり生産量" in df.columns: df["時間あたり生産量"] = df["時間あたり生産量"].apply(lambda x: 10 if x <= 0 else x)
        if "歩留まり率" in df.columns: df["歩留まり率"] = df["歩留まり率"].apply(lambda x: 95 if x <= 0 else x)
        if "最小製造ロット" in df.columns: df["最小製造ロット"] = df["最小製造ロット"].apply(lambda x: 1 if x <= 0 else x)
            
        for c in ["納品予定日","製造予定日","登録日","登録日時","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5","出荷予定日","更新日時"]:
            if c in df.columns:
                _parsed = pd.to_datetime(df[c], errors='coerce', utc=False)
                try:
                    if _parsed.dt.tz is not None: _parsed = _parsed.dt.tz_localize(None)
                except Exception: pass
                df[c] = _parsed
        for c in ["荷姿チェック","不良廃棄フラグ","リパックフラグ","日付未定フラグ","特注フラグ","チャーターフラグ","ラベル発行済","ラベル要フラグ"]:
            if c in df.columns: df[c] = df[c].astype(str).str.upper() == "TRUE"
            
        if "製造登録区分" not in df.columns: df["製造登録区分"] = df.get("資材消費単位", "ケース")
        if name == "packaging_master":
            df["区分"] = df["区分"].astype(str).str.strip().replace({"": "資材", "nan": "資材"})
            df["単価"] = pd.to_numeric(df["単価"].astype(str).str.replace(r"[,，¥￥円\s]", "", regex=True), errors="coerce").fillna(0).astype(float)
            
        return df[ordered_cols]
    except Exception as e:
        _LOAD_WARNINGS[name] = f"{type(e).__name__}: {e}"
        return pd.DataFrame(columns=tc)
        AUDIT_COLS = ["日時", "操作", "シート", "ID", "内容"]

def _audit_ws(create=True):
    reg = _ws_registry()
    if "audit_log" in reg: return reg["audit_log"]
    try:
        reg["audit_log"] = sheet.worksheet("audit_log")
    except Exception:
        if not create: return None
        ws = sheet.add_worksheet(title="audit_log", rows="2000", cols="6")
        ws.update(values=[AUDIT_COLS], range_name="A1")
        reg["audit_log"] = ws
    return reg["audit_log"]

def audit_log(op, name, rows):
    try:
        if not rows: return
        ws = _audit_ws(create=True); _lk = get_write_lock()
        now = datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S")
        vals = [[now, op, name, str(r.get("ID", "")), json.dumps(r, ensure_ascii=False, default=str)] for r in rows]
        def _w():
            try:
                with _lk: ws.append_rows(vals, value_input_option="RAW")
            except Exception: pass
        threading.Thread(target=_w, daemon=True).start()
    except Exception:
        pass

def _read_audit():
    try:
        ws = _audit_ws(create=False)
        if ws is None: return []
        data = ws.get_all_values()
        out = []
        for r in data[1:]:
            r = list(r) + [""] * (5 - len(r))
            try: content = json.loads(r[4]) if r[4] else {}
            except Exception: content = {}
            out.append({"日時": r[0], "操作": r[1], "シート": r[2], "ID": r[3], "内容": content})
        return out
    except Exception:
        return []

def _save_fail(msg):
    st.error(msg)
    st.session_state["_save_failed_msg"] = msg
    return False

_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
def _canon_cell(x):
    x = "" if x is None else str(x).strip()
    if x in ("nan", "None", "NaT", "NaN"): return ""
    if x.lower() in ("true", "false"): return x.upper()
    if _NUM_RE.match(x):
        try: return f"{float(x):.10g}"
        except Exception: return x
    m = re.match(r"^(\d{4}-\d{2}-\d{2})( 00:00:00)?$", x)
    if m: return m.group(1)
    return x

def _to_sheet_strings(df):
    ds = df.copy()
    for col in ds.columns:
        if pd.api.types.is_datetime64_any_dtype(ds[col]):
            ds[col] = ds[col].dt.strftime('%Y-%m-%d %H:%M:%S').fillna('')
        elif pd.api.types.is_bool_dtype(ds[col]):
            ds[col] = ds[col].astype(str).str.upper()
        elif pd.api.types.is_numeric_dtype(ds[col]):
            ds[col] = ds[col].fillna(0).astype(str)
        else:
            ds[col] = ds[col].fillna('').astype(str)
    return ds.replace(["nan", "None", "NaT", "NaN"], "")

def _sheet_changed_since_load(name, remote_data):
    base = st.session_state.get(f"{name}_df")
    if not isinstance(base, pd.DataFrame): return False
    _had = name in _LOAD_WARNINGS
    rem = _parse_sheet(name, remote_data)
    if not _had: _LOAD_WARNINGS.pop(name, None)
    cols = [c for c in rem.columns if c in base.columns]
    if not cols or len(rem) != len(base): return bool(cols) and len(rem) != len(base)
    a = _to_sheet_strings(rem[cols]).reset_index(drop=True).to_numpy().ravel()
    b = _to_sheet_strings(base[cols]).reset_index(drop=True).to_numpy().ravel()
    return any(_canon_cell(x) != _canon_cell(y) for x, y in zip(a, b))

def _try_patch_save(name, df, ws, remote_data):
    base = st.session_state.get(f"{name}_df")
    if not isinstance(base, pd.DataFrame) or "ID" not in df.columns or "ID" not in base.columns: return None
    if len(remote_data) < 2 or "ID" not in remote_data[0]: return None
    rh = remote_data[0]
    _new_cols = [c for c in df.columns if c not in rh]
    if _new_cols:
        if any(c not in ("ロット", "ラベル発行済") for c in _new_cols): return None
        from gspread.utils import rowcol_to_a1 as _a1
        need = len(rh) + len(_new_cols)
        if getattr(ws, "col_count", need) < need: ws.add_cols(need - ws.col_count)
        ws.update(values=[_new_cols], range_name=_a1(1, len(rh) + 1))
        rh = list(rh) + _new_cols
    new_s = _to_sheet_strings(df).reset_index(drop=True); base_s = _to_sheet_strings(base).reset_index(drop=True)
    nid = new_s["ID"].astype(str).str.strip(); bid = base_s["ID"].astype(str).str.strip()
    nv = nid[nid != ""]; bv = bid[bid != ""]
    if nv.duplicated().any() or bv.duplicated().any(): return None
    ncols = [c for c in df.columns if c in base_s.columns]
    new_rows = {i: new_s.loc[k, :].to_dict() for k, i in nid.items() if i != ""}
    base_rows = {i: base_s.loc[k, :].to_dict() for k, i in bid.items() if i != ""}
    id_pos = rh.index("ID")
    remote_pos = {}
    for n_, r in enumerate(remote_data[1:], start=2):
        if len(r) > id_pos and str(r[id_pos]).strip(): remote_pos.setdefault(str(r[id_pos]).strip(), n_)
    cell_updates, added, deleted = [], [], []
    for i, row in new_rows.items():
        if i in base_rows:
            if i not in remote_pos: continue
            for c in ncols:
                if _canon_cell(row.get(c)) != _canon_cell(base_rows[i].get(c)):
                    cell_updates.append((remote_pos[i], rh.index(c) + 1, row.get(c, "")))
        else:
            if i not in remote_pos: added.append(row)
    for i in base_rows:
        if i not in new_rows and i in remote_pos: deleted.append(i)
    n_remote = len(remote_pos)
    if len(deleted) >= 10 and len(deleted) > 0.2 * max(1, n_remote):
        return (False, f"🛡️ 安全装置：この保存では {name} の {len(deleted)} 件（全体の {len(deleted)*100//max(1,n_remote)}%）が一度に消えてしまうため、保存を中止しました。画面が古い可能性があります。『スプレッドシートを再読込』してからやり直してください。")
    removed_rows = [dict(zip(rh, remote_data[remote_pos[i] - 1] + [""] * (len(rh) - len(remote_data[remote_pos[i] - 1])))) for i in deleted]

    from gspread.utils import rowcol_to_a1
    if cell_updates:
        ws.batch_update([{"range": rowcol_to_a1(r, c), "values": [[v]]} for r, c, v in cell_updates], value_input_option="USER_ENTERED")
    if added:
        ws.append_rows([[a.get(c, "") for c in rh] for a in added], value_input_option="USER_ENTERED", insert_data_option="INSERT_ROWS")
    if deleted:
        rows_desc = sorted((remote_pos[i] for i in deleted), reverse=True)
        reqs = [{"deleteDimension": {"range": {"sheetId": ws.id, "dimension": "ROWS", "startIndex": r - 1, "endIndex": r}}} for r in rows_desc]
        ws.spreadsheet.batch_update({"requests": reqs})
    after = ws.get_all_values()
    ahid = after[0].index("ID") if after and "ID" in after[0] else None
    after_ids = {str(r[ahid]).strip() for r in after[1:] if ahid is not None and len(r) > ahid and str(r[ahid]).strip()}
    expect = (set(remote_pos.keys()) - set(deleted)) | {str(a.get("ID", "")).strip() for a in added}
    lost = sorted(expect - after_ids)
    repaired = 0
    if lost:
        snap = {str(r[id_pos]).strip(): r for r in remote_data[1:] if len(r) > id_pos}
        _rest = [(snap[i] + [""] * (len(rh) - len(snap[i]))) for i in lost if i in snap]
        if _rest:
            ws.append_rows(_rest, value_input_option="USER_ENTERED", insert_data_option="INSERT_ROWS"); repaired = len(_rest)
            after = ws.get_all_values()
        audit_log("自動復元", name, [dict(zip(rh, s)) for s in _rest])
    return (True, {"updated": len(cell_updates), "added": len(added), "deleted": len(deleted), "removed_rows": removed_rows, "repaired": repaired, "after": after})

def _overwrite_verified(ws, values, old=None):
    from gspread.utils import rowcol_to_a1
    if old is None: old = ws.get_all_values()
    old_rows = len(old); old_cols = max((len(r) for r in old), default=0)
    n_rows = len(values); n_cols = max(len(r) for r in values)
    _cc = getattr(ws, "col_count", None)
    if isinstance(_cc, int) and _cc < n_cols: ws.add_cols(n_cols - _cc)
    ws.update(values=values, range_name="A1")
    try:
        if old_rows > n_rows: ws.batch_clear([f"{rowcol_to_a1(n_rows + 1, 1)}:{rowcol_to_a1(old_rows, max(old_cols, n_cols))}"])
        if old_cols > n_cols: ws.batch_clear([f"{rowcol_to_a1(1, n_cols + 1)}:{rowcol_to_a1(n_rows, old_cols)}"])
    except Exception:
        pass
    back = ws.get_all_values()
    def _c(rows, r, c): return _canon_cell(rows[r][c]) if r < len(rows) and c < len(rows[r]) else ""
    tr = max(len(back), n_rows); tc = max(n_cols, max((len(r) for r in back), default=0))
    ok = all(_c(values, r, c) == _c(back, r, c) for r in range(tr) for c in range(tc))
    return ok, back

def save_sync(name, df):
    if df is None or (isinstance(df, pd.DataFrame) and df.empty):
        return _save_fail(f"⚠️ {name} のデータが空のため、消失を防ぐために保存を中止しました。")
    if name in _LOAD_WARNINGS:
        return _save_fail(f"⚠️ {name} の読み込みに問題があったため、データ保護のため保存を中止しました。『スプレッドシートを再読込』を押してからやり直してください。（{_LOAD_WARNINGS[name]}）")

    try:
        ds = df.copy()
        for col in ds.columns:
            if pd.api.types.is_datetime64_any_dtype(ds[col]):
                ds[col] = ds[col].dt.strftime('%Y-%m-%d %H:%M:%S').fillna('')
            elif pd.api.types.is_bool_dtype(ds[col]):
                ds[col] = ds[col].astype(str).str.upper()
            elif pd.api.types.is_numeric_dtype(ds[col]):
                ds[col] = ds[col].fillna(0).astype(str)
            else:
                ds[col] = ds[col].fillna('').astype(str)
        ds = ds.replace(["nan", "None", "NaT", "NaN"], "")

        with get_write_lock():
            ws = get_ws(name)
            _remote_data = None
            for _try in range(4):
                try:
                    _remote_data = ws.get_all_values(); break
                except Exception:
                    if _try >= 1: _reset_connection(); ws = get_ws(name)
                    if _try < 3: _time.sleep(2 * (2 ** _try))
            if _remote_data is None:
                return _save_fail("⚠️ 保存前のシート確認に失敗しました。データ保護のため保存を中止しました。少し待ってからもう一度お試しください。")

            _pr = _try_patch_save(name, df, ws, _remote_data)
            if _pr is not None:
                if _pr[0] is False:
                    return _save_fail(_pr[1])
                _info = _pr[1]
                _fetch_all_raw.clear()
                _newdf = _parse_sheet(name, _info["after"])
                st.session_state[f"{name}_df"] = _newdf
                if "ID" in _newdf.columns: st.session_state[f"{name}_known_ids"] = set(_newdf["ID"].astype(str).tolist())
                if _info["removed_rows"]: audit_log("削除", name, _info["removed_rows"])
                if _info["repaired"]:
                    st.warning(f"⚠️ 保存後の確認で {_info['repaired']} 件の行が一時的に見当たらなくなったため、自動で復元しました。")
                bump_data_ver()
                return True

            if "ID" not in ds.columns and _sheet_changed_since_load(name, _remote_data):
                return _save_fail(f"⚠️ {name} のシートが、この画面を開いた後に別の場所（スプレッドシート上の直接編集・他の人の更新）で変更されています。このまま保存すると消えてしまうため中止しました。サイドバーの『🔄 スプレッドシートを再読込』で最新を読み込み、もう一度変更してください。")
            _protected_new = 0
            if "ID" in ds.columns and len(_remote_data) > 1 and "ID" in _remote_data[0]:
                _rh = _remote_data[0]
                _id_pos = _rh.index("ID")
                _known_ids = st.session_state.get(f"{name}_known_ids", set())
                _local_ids = set(ds["ID"].tolist())
                _remote_rows = {r[_id_pos]: r for r in _remote_data[1:] if len(r) > _id_pos}
                _new_ids = [i for i in _remote_rows.keys() if i and i not in _known_ids and i not in _local_ids]
                if _new_ids:
                    _extra = pd.DataFrame([_remote_rows[i] + [""] * (len(_rh) - len(_remote_rows[i])) for i in _new_ids], columns=_rh)
                    _extra = _extra.reindex(columns=ds.columns.tolist(), fill_value="")
                    ds = pd.concat([ds, _extra], ignore_index=True)
                    _protected_new = len(_new_ids)

            _removed = []
            if "ID" in ds.columns and len(_remote_data) > 1 and "ID" in _remote_data[0]:
                _rh2 = _remote_data[0]; _ip = _rh2.index("ID")
                _keep_ids = set(ds["ID"].astype(str).tolist())
                _removed = [dict(zip(_rh2, r)) for r in _remote_data[1:] if len(r) > _ip and r[_ip] and r[_ip] not in _keep_ids]
                _n_remote = len(_remote_data) - 1
                if len(_removed) >= 10 and len(_removed) > 0.2 * _n_remote:
                    return _save_fail(f"🛡️ 安全装置：この保存では {name} の {len(_removed)} 件（全体の {len(_removed)*100//max(1,_n_remote)}%）が一度に消えてしまうため、保存を中止しました。画面が古い可能性があります。『スプレッドシートを再読込』してからやり直してください。")

            update_values = [ds.columns.tolist()] + ds.values.tolist()
            _ok, _back = _overwrite_verified(ws, update_values, _remote_data)
            if not _ok:
                return _save_fail(f"⚠️ {name} を書き込んだ後の確認で、シートの内容が保存内容と一致しませんでした。保存されていない可能性があります。もう一度保存してください。")

            _fetch_all_raw.clear()
            st.session_state[f"{name}_df"] = _parse_sheet(name, _back)
            if "ID" in ds.columns: st.session_state[f"{name}_known_ids"] = set(ds["ID"].tolist())
        if _removed: audit_log("削除", name, _removed)
        if _protected_new > 0:
            st.info(f"ℹ️ 他の方が追加した {_protected_new} 件のデータが見つかったため、保護して一緒に保存しました。")
        st.success(f"✅ {name} を正常に保存しました。")
        bump_data_ver()
        return True
    except Exception as e:
        _save_fail(f"🚨 保存処理中にエラーが発生しました（保存されていません）: {str(e)}")
        st.write("発生箇所のDF情報:")
        st.write(df.dtypes)
        return False

def _row_exists(ws, rid):
    try:
        header = ws.row_values(1)
        if "ID" in header:
            return str(rid) in ws.col_values(header.index("ID") + 1)
    except Exception:
        pass
    return False

def _reg_label(nr):
    r = nr.iloc[0].to_dict(); parts = []
    for c in ("納品予定日", "製造予定日"):
        if c in r and pd.notna(r[c]) and str(r[c]).strip() not in ("", "NaT"): parts.append(pd.Timestamp(r[c]).strftime("%m/%d"))
    for c in ("顧客名", "製品名", "ケース数", "資材名", "数量"):
        if c in r and str(r[c]).strip() not in ("", "nan", "None"): parts.append(str(r[c]))
    return " ".join(parts) or "（内容なし）"

def retry_failed_reg(i):
    r = st.session_state["_failed_regs"][i]; name, nr = r["name"], r["nr"]
    rid = str(nr["ID"].iloc[0]) if "ID" in nr.columns else None
    try:
        if rid and _row_exists(get_ws(name), rid):
            ok = True; reload_all(force=True)
        else:
            ok = bool(app_sync(name, nr, fatal=False))
    except Exception:
        ok = False
    if ok: st.session_state["_failed_regs"].pop(i)
    return ok

def app_sync(name, nr, fatal=True):
    if nr.empty: return False
    rid = str(nr["ID"].iloc[0]) if "ID" in nr.columns else None
    last_err = None; written = False; rowdict = None
    for attempt in range(4):
        try:
            with get_write_lock():
                ws = get_ws(name)
                if attempt > 0 and rid and _row_exists(ws, rid):
                    written = True; break
                header = ws.row_values(1)
                if not header:
                    header = nr.columns.tolist(); ws.append_row(header)
                rc = nr.copy()
                for col in header:
                    if col not in rc.columns: rc[col] = ""
                rc = rc[header]
                for col in rc.columns:
                    if pd.api.types.is_datetime64_any_dtype(rc[col]): rc[col] = rc[col].dt.strftime('%Y-%m-%d %H:%M:%S').fillna('')
                    elif pd.api.types.is_bool_dtype(rc[col]): rc[col] = rc[col].astype(str).str.upper()
                    else: rc[col] = rc[col].fillna('').astype(str)
                _vals = rc.fillna("").values[0].tolist()
                rowdict = dict(zip(header, _vals))
                try:
                    resp = ws.append_row(_vals, insert_data_option="INSERT_ROWS")
                except TypeError:
                    resp = ws.append_row(_vals)
                _ok_rows = None
                try: _ok_rows = (resp or {}).get("updates", {}).get("updatedRows")
                except Exception: pass
                if _ok_rows is not None and int(_ok_rows) < 1:
                    raise RuntimeError("書き込み結果が確認できませんでした")
                written = True; break
        except Exception as e:
            last_err = e
            try: get_ws(name, refresh=True)
            except Exception: pass
            if attempt >= 1: _reset_connection()
            if attempt < 3: _time.sleep(2 * (2 ** attempt))
    if not written and not fatal:
        return False
    if not written:
        st.session_state.setdefault("_failed_regs", []).append({"name": name, "nr": nr.copy(), "t": datetime.now(JST).strftime("%m/%d %H:%M:%S"), "label": _reg_label(nr)})
        st.session_state["_app_err"] = f"🚨 【登録できませんでした】{name} への保存に失敗しました（通信エラーの可能性）。**登録されていません**ので、もう一度登録してください。（{type(last_err).__name__}: {last_err}）"
        rerun_app()
    if rowdict is None:
        rowdict = {k: ("" if pd.isna(v) else str(v)) for k, v in nr.iloc[0].to_dict().items()}
    try:
        _fetch_all_raw.clear()
        _cur = st.session_state[f"{name}_df"]
        _row = nr.copy()
        for _c in _cur.columns:
            if _c in _row.columns: continue
            if pd.api.types.is_bool_dtype(_cur[_c]): _row[_c] = False
            elif pd.api.types.is_object_dtype(_cur[_c]) or pd.api.types.is_string_dtype(_cur[_c]): _row[_c] = ""
        st.session_state[f"{name}_df"] = pd.concat([_cur, _row], ignore_index=True)
        if "ID" in nr.columns:
            st.session_state.setdefault(f"{name}_known_ids", set()).update(nr["ID"].astype(str).tolist())
    except Exception:
        st.session_state.pop(f"{name}_df", None)
    bump_data_ver()
    audit_log("登録", name, [rowdict])
    return True

def cascade_rename(old, new):
    ok = True
    for sh_name, col in (("orders", "製品名"), ("manufactures", "製品名"), ("packaging_logs", "関連製品名"), ("special_schedule", "製品名"), ("label_rules", "製品名")):
        d = st.session_state.get(f"{sh_name}_df")
        if isinstance(d, pd.DataFrame) and not d.empty and col in d.columns and (d[col] == old).any():
            d2 = d.copy(); d2.loc[d2[col] == old, col] = new
            ok = bool(save_sync(sh_name, d2)) and ok
    return ok

_ALL_SHEETS = ["orders","manufactures","master","customers","packaging_master","packaging_logs","shipping_master","special_schedule","order_purchases","label_rules"]

def reload_all(force=False):
    try:
        if force: st.cache_data.clear()
        raw = _fetch_all_raw()
    except Exception:
        st.session_state["_loaded_ts"] = _time.time() - 120
        st.session_state["_reload_failed"] = True
        return False
    prev = st.session_state.get("_raw_prev") or {}
    changed = [_s for _s in _ALL_SHEETS
               if f"{_s}_df" not in st.session_state or _s not in prev or _s in _LOAD_WARNINGS or prev[_s] != raw.get(_s, [])]
    for _s in changed:
        _LOAD_WARNINGS.pop(_s, None)
        _d = _parse_sheet(_s, raw.get(_s, []))
        st.session_state[f"{_s}_df"] = _d
        st.session_state[f"{_s}_known_ids"] = set(_d["ID"].astype(str).tolist()) if isinstance(_d, pd.DataFrame) and "ID" in _d.columns else set()
    st.session_state["_loaded_at"] = datetime.now(JST).strftime("%H:%M:%S")
    st.session_state["_loaded_ts"] = _time.time()
    if changed: bump_data_ver()
    st.session_state["_raw_prev"] = raw
    return True

if "_loaded_ts" in st.session_state and _time.time() - st.session_state["_loaded_ts"] > 180:
    reload_all()
if any(f"{_s}_df" not in st.session_state for _s in _ALL_SHEETS):
    try:
        _fetch_all_raw()
    except Exception as _e:
        st.error(f"🚨 スプレッドシートの読み込みに失敗しました（通信エラーの可能性）。データは消えていません。少し待ってから再読込してください。\n\n{type(_e).__name__}: {_e}")
        if st.button("🔄 再読込", type="primary"):
            st.cache_data.clear(); st.rerun()
        st.stop()
    st.session_state["_loaded_at"] = datetime.now(JST).strftime("%H:%M:%S")
    st.session_state["_loaded_ts"] = _time.time()
for _s in _ALL_SHEETS:
    if f"{_s}_df" not in st.session_state:
        st.session_state[f"{_s}_df"] = load_data(_s)
        _loaded_df = st.session_state[f"{_s}_df"]
        st.session_state[f"{_s}_known_ids"] = set(_loaded_df["ID"].astype(str).tolist()) if isinstance(_loaded_df, pd.DataFrame) and "ID" in _loaded_df.columns else set()
for _wn, _wm in list(_LOAD_WARNINGS.items()):
    st.warning(f"⚠️ {_wn} シートの読み込み解析でエラーが発生しました（{_wm}）。このシートは安全のため保存を停止しています。")
if "current_page" not in st.session_state: st.session_state.current_page = "📋 受注登録"
if "drill_product" not in st.session_state: st.session_state.drill_product = None
if "_flash" not in st.session_state: st.session_state._flash = None

def flash(type_, msg):
    _sf = st.session_state.pop("_save_failed_msg", None)
    if _sf and type_ == "success":
        type_, msg = "error", f"🚨 保存されていません。{_sf}"
    st.session_state._flash = {"type": type_, "msg": msg}

_left = st.session_state.pop("_save_failed_msg", None)
if _left: st.session_state["_app_err"] = f"🚨 {_left}"

def refresh_if_stale(max_age=45):
    if _time.time() - st.session_state.get("_loaded_ts", 0) > max_age:
        reload_all()

def show_flash_inline(placeholder=None):
    f = st.session_state.get("_flash")
    if f:
        st.session_state._flash = None
        msg = f.get("msg", "")
        ftype = f.get("type", "info")
        try:
            st.toast(msg, icon="✅" if ftype == "success" else "⚠️" if ftype in ["error", "warning"] else "ℹ️")
        except Exception:
            pass
        target = placeholder if placeholder else st
        if ftype == "success": target.success(msg)
        elif ftype == "error": target.error(msg)
        elif ftype == "warning": target.warning(msg)
        else: target.info(msg)

def show_flash():
    pass
odf = st.session_state.orders_df; mdf = st.session_state.manufactures_df; mst = st.session_state.master_df; cdf = st.session_state.customers_df
pk_m = st.session_state.packaging_master_df; pk_l = st.session_state.packaging_logs_df; sh_m = st.session_state.shipping_master_df; sp_s = st.session_state.special_schedule_df; lr_s = st.session_state.label_rules_df
po_df = st.session_state.order_purchases_df

CATS = ["🍝 つきこん","🟫 平こん","🍜 糸こん・しらたき","🔺 三角こん","🟤 玉こん","🎲 ダイスこん","🏷️ 短冊","🇯🇵 国産","🤲 ちぎりこん","🏮 大黒屋","🏭 かねこ","🍱 ショクカイ","❄️ 冷凍耐性","📦 その他"]
SP_T = ["（なし）","⭐ 特注","🚌 チャーター便"]

def fn(n): return f"⚫️ {n}" if "黒" in str(n) else f"⚪️ {n}" if "白" in str(n) else f"📦 {n}"

_PUI_CACHE = {}
def pui(pn):
    if mst.empty or not pn: return "ケース", 10, 4
    if not _PUI_CACHE:
        # 製品ごとに表全体を検索せず、1回だけまとめて辞書を作る
        for row in mst.drop_duplicates(subset=["製品名"]).to_dict("records"):
            kbn = str(row.get("製造登録区分", "ケース")).strip()
            if kbn not in ["ケース", "袋", "甲", "甲数管理"]: kbn = "ケース"
            _PUI_CACHE[row.get("製品名")] = (kbn, max(1, to_int(row.get("入数", 10))), max(1, to_int(row.get("甲消費数", 4))))
    return _PUI_CACHE.get(pn, ("ケース", 10, 4))

MAT_KINDS = ["原料", "資材", "備品"]
def unit_of(name):
    """原料・資材・備品の単位（未設定は「枚」）"""
    u = str(p_sum.get(name, {}).get("単位", "")).strip() if name else ""
    return u if u and u != "nan" else "枚"

def unit_short(p):
    return "甲" if pui(p)[0] == "甲数管理" else "cs"

def unit_long(p):
    return "甲" if pui(p)[0] == "甲数管理" else "ケース"

def to_case_qty(pn, raw_qty):
    kbn, nyu, kou = pui(pn)
    r = to_int(raw_qty)
    if kbn == "甲数管理": return r
    if kbn == "袋": return max(0, int(r / nyu + 0.5))
    if kbn == "甲": return r * kou
    return r

_TORI_SORTED = []
def tori_of(n):
    global _TORI_SORTED
    _cur_cdf = st.session_state.get("customers_df", cdf)
    if not _TORI_SORTED and isinstance(_cur_cdf, pd.DataFrame) and not _cur_cdf.empty:
        _TORI_SORTED = sorted([x for x in _tori_key(_cur_cdf).unique().tolist() if x], key=len, reverse=True)
    n = str(n).strip()
    for t in _TORI_SORTED:
        if n == t or n.startswith((t + " ", t + "　")): return t
    return re.split(r"[ 　]", n, maxsplit=1)[0]

def _tori_key(df):
    t = df["帳合先"].fillna("").astype(str).str.strip() if "帳合先" in df.columns else pd.Series("", index=df.index)
    n = df["顧客名"].fillna("").astype(str).str.strip() if "顧客名" in df.columns else pd.Series("", index=df.index)
    return t.where(t != "", n)
def get_toriatsuki_list(): return sorted(k for k in _tori_key(cdf).unique().tolist() if k) if not cdf.empty else []
def get_shiten_list(tori): return sorted(x for x in cdf[_tori_key(cdf) == tori]["支店名"].fillna("").astype(str).str.strip().unique().tolist() if x) if not cdf.empty and tori and "支店名" in cdf.columns else []

# ─────────────────────────────────────────────
# 在庫計算・資材計算エンジン（高速キャッシュ・ベクトル化版）
# ─────────────────────────────────────────────
today = pd.Timestamp(datetime.now(JST).replace(tzinfo=None)).normalize()
dates = pd.date_range(today, today + timedelta(days=60))

mst_u = mst[mst["製品名"].astype(str).str.strip() != ""].drop_duplicates(subset=["製品名"]) if not mst.empty else pd.DataFrame(
    columns=["大カテゴリ","製品名","初期在庫数","使用資材名","製造登録区分","入数","甲消費数","製造リードタイム日",
             "時間あたり生産量","歩留まり率","リードタイム時間","安全在庫数","段取りグループ"])

for _ext_col, _ext_def in [
    ("製造登録区分", "ケース"), ("入数", 10), ("甲消費数", 4), ("製造リードタイム日", 1),
    ("段取りタイプ", ""), ("ラインID", ""), ("最小製造ロット", 1),
    ("調合比率", 15), ("成形比率", 35), ("包装比率", 35), ("レトルト比率", 15),
    ("最少人員_調合", 1), ("最少人員_成形", 2), ("最少人員_包装", 2), ("最少人員_レトルト", 1),
    ("キーマン必要", "TRUE"),
]:
    if not mst.empty and _ext_col not in mst.columns:
        mst[_ext_col] = _ext_def
        mst_u = mst[mst["製品名"].astype(str).str.strip() != ""].drop_duplicates(subset=["製品名"])

TANAOSHI_TAG = "【棚卸確定"

def _after_checkpoint_mask(df, cp):
    if cp is None: return pd.Series(True, index=df.index)
    m = df["日付"] > cp["日付"]
    _pd = cp.get("準備済日")
    if _pd is not None and "src" in df.columns and len(df):
        _regs = pd.to_datetime(df["登録日時"], errors="coerce")
        _not_adj = ~df["備考"].fillna("").str.contains("【在庫調整|【不良廃棄】|【棚卸確定")
        _prepped = (df["src"] == "o") & (df["日付"] <= _pd) & _not_adj & (_regs.isna() | (_regs <= cp["登録日時"]))
        m = m & ~_prepped
    return m

def _floor_carry_balance(base_qty, ev_df):
    bal = to_int(base_qty)
    if ev_df is None or ev_df.empty: return bal
    daily = ev_df.groupby("日付")["qty"].sum().sort_index()
    for _, q in daily.items():
        bal += to_int(q)
        if bal < 0: bal = 0
    return bal

def _build_calc_engine():
    _ver = (st.session_state.get("_data_ver", 0), str(today.date()), len(po_df) if isinstance(po_df, pd.DataFrame) else 0)
    _cached = st.session_state.get("_eng_cache")
    if _cached and _cached.get("ver") == _ver:
        return _cached

    _master_names = set(mst_u["製品名"].astype(str).tolist()) if not mst_u.empty else set()
    _order_names = set(odf["製品名"].dropna().astype(str).tolist()) if not odf.empty and "製品名" in odf.columns else set()
    _manu_names = set(mdf["製品名"].dropna().astype(str).tolist()) if not mdf.empty and "製品名" in mdf.columns else set()
    _orphan_names_ = sorted(n for n in (_order_names | _manu_names) - _master_names if n.strip())
    if _orphan_names_:
        _orphan_rows = pd.DataFrame({"製品名": _orphan_names_, "大カテゴリ": "⚠️ マスタ未登録", "初期在庫数": 0})
        _fc_cols = mst_u.columns if not mst_u.empty else _orphan_rows.columns
        mst_fc_ = pd.concat([mst_u, _orphan_rows], ignore_index=True).reindex(columns=_fc_cols)
        if "大カテゴリ" not in mst_fc_.columns: mst_fc_["大カテゴリ"] = "⚠️ マスタ未登録"
        if "初期在庫数" not in mst_fc_.columns: mst_fc_["初期在庫数"] = 0
        mst_fc_["大カテゴリ"] = mst_fc_["大カテゴリ"].fillna("⚠️ マスタ未登録")
        mst_fc_["初期在庫数"] = mst_fc_["初期在庫数"].fillna(0)
    else:
        mst_fc_ = mst_u.copy()

    cs_ = {}; fs_ = {}
    ae_ = pd.DataFrame(columns=["日付", "製品名", "qty", "備考", "登録日時", "src"])
    checkpoints_ = {}

    if not mst_fc_.empty:
        ev_o = odf[["納品予定日","製品名","ケース数","備考","登録日時"]].copy().rename(columns={"納品予定日":"日付","ケース数":"qty"}) if not odf.empty else pd.DataFrame(columns=["日付","製品名","qty","備考","登録日時"])
        ev_o["src"] = "o"
        if not ev_o.empty: ev_o["qty"] = -pd.to_numeric(ev_o["qty"], errors='coerce').fillna(0).abs()
        vm = mdf[~mdf["備考"].fillna("").str.contains("【在庫非反映】")] if not mdf.empty else pd.DataFrame()
        ev_m = vm[["製造予定日","製品名","ケース数","備考","登録日時"]].copy().rename(columns={"製造予定日":"日付","ケース数":"qty"}) if not vm.empty else pd.DataFrame(columns=["日付","製品名","qty","備考","登録日時"])
        ev_m["src"] = "m"
        if not ev_m.empty: ev_m["qty"] = pd.to_numeric(ev_m["qty"], errors='coerce').fillna(0).abs()
        ae_ = pd.concat([ev_o, ev_m], ignore_index=True).dropna(subset=["製品名","日付"])
        ae_["qty"] = pd.to_numeric(ae_["qty"], errors="coerce").fillna(0).astype("int64")
        ae_["備考"] = ae_["備考"].fillna("")
        ae_["登録日時"] = pd.to_datetime(ae_["登録日時"], errors="coerce")
        ae_["日付"] = pd.to_datetime(ae_["日付"], errors="coerce").dt.normalize()
        ae_ = ae_.dropna(subset=["日付"])

        _tz_mask = ae_["備考"].str.contains(TANAOSHI_TAG, regex=False)
        if _tz_mask.any():
            _tz = ae_[_tz_mask].copy()
            _tz["実数"] = _tz["備考"].str.extract(r"棚卸確定:(-?\d+)】").astype(float)
            _tz["準備済日"] = pd.to_datetime(_tz["備考"].str.extract(r"出荷準備済:(\d{4}-\d{2}-\d{2})")[0], errors="coerce")
            _tz = _tz.dropna(subset=["実数"]).sort_values(["日付","登録日時"])
            for p, g in _tz.groupby("製品名"):
                last = g.iloc[-1]
                checkpoints_[p] = {"日付": last["日付"], "登録日時": last["登録日時"], "実数": to_int(last["実数"]),
                                   "準備済日": (None if pd.isna(last["準備済日"]) else pd.Timestamp(last["準備済日"]).normalize())}
        ae_ = ae_[~_tz_mask].copy()

        _daily = ae_.groupby(["製品名", "日付"], sort=True)["qty"].sum().reset_index()
        _np_empty = np.array([], dtype="int64"); _pd_empty = pd.Series(dtype=float)
        _pastd = {k: g["qty"].to_numpy() for k, g in _daily[_daily["日付"] < today].groupby("製品名")}
        _futd = {k: pd.Series(g["qty"].to_numpy(), index=g["日付"].to_numpy()) for k, g in _daily[_daily["日付"] >= today].groupby("製品名")}
        _ae_by_prod = {k: g for k, g in ae_[ae_["製品名"].isin(checkpoints_.keys())].groupby("製品名")} if checkpoints_ and not ae_.empty else {}

        def _reflect(base, arr):
            b0 = to_int(base)
            if len(arr) == 0: return b0
            cum = b0 + np.cumsum(arr.astype("int64"))
            return int(cum[-1] - min(0, int(cum.min())))

        for _, r in mst_fc_.iterrows():
            p = r["製品名"]; cp = checkpoints_.get(p)
            if cp:
                _pae = _ae_by_prod.get(p, ae_.iloc[0:0])
                _after_all = _pae[_after_checkpoint_mask(_pae, cp)]
                c_s = _floor_carry_balance(cp["実数"], _after_all[_after_all["日付"] < today][["日付","qty"]])
                _future_ev = _after_all[_after_all["日付"] >= today]
                pr = _future_ev.groupby("日付")["qty"].sum() if not _future_ev.empty else pd.Series(dtype=float)
            else:
                c_s = _reflect(r.get("初期在庫数", 0), _pastd.get(p, _np_empty))
                pr = _futd.get(p, _pd_empty)
            cs_[p] = c_s
            if len(pr) == 0:
                fs_[p] = dict.fromkeys(dates, c_s)
            else:
                pc = pr.reindex(dates, fill_value=0).fillna(0).cumsum().to_numpy().astype("int64")
                fs_[p] = dict(zip(dates, (c_s + pc).tolist()))

    fd_ = 90; pf_ = {}
    if not mst_u.empty and not odf.empty:
        _m_info = mst_u.set_index("製品名")[["使用資材名", "製造登録区分", "甲消費数", "製造リードタイム日"]].copy()
        _m_info["使用資材名"] = _m_info["使用資材名"].fillna("").astype(str).str.strip()
        _m_info = _m_info[_m_info["使用資材名"] != ""]
        _odf_dt = pd.to_datetime(odf["納品予定日"], errors="coerce")
        _end_fd = today + timedelta(days=fd_)
        _fut_mask = _odf_dt.notna() & (_odf_dt.dt.normalize() >= today) & (_odf_dt <= _end_fd) & odf["製品名"].isin(_m_info.index)
        if _fut_mask.any():
            _sub = pd.DataFrame({
                "pn": odf.loc[_fut_mask, "製品名"].map(_m_info["使用資材名"]),
                "kbn": odf.loc[_fut_mask, "製品名"].map(_m_info["製造登録区分"]).fillna("ケース").astype(str).str.strip(),
                "kou": pd.to_numeric(odf.loc[_fut_mask, "製品名"].map(_m_info["甲消費数"]), errors="coerce").fillna(4).clip(lower=1).astype(int),
                "lt": pd.to_numeric(odf.loc[_fut_mask, "製品名"].map(_m_info["製造リードタイム日"]), errors="coerce").fillna(0).clip(lower=0).astype(int),
                "q": pd.to_numeric(odf.loc[_fut_mask, "ケース数"], errors="coerce").fillna(0).astype(int),
                "dt": _odf_dt.loc[_fut_mask].dt.normalize(),
            })
            _sub["use_dt"] = (_sub["dt"] - pd.to_timedelta(_sub["lt"], unit="D")).clip(lower=today)
            _sub["use_qty"] = np.where(_sub["kbn"] == "甲数管理", _sub["q"] * _sub["kou"], _sub["q"])
            for (_pn, _udt), _uq in _sub.groupby(["pn", "use_dt"])["use_qty"].sum().items():
                pf_.setdefault(_pn, {})[_udt] = int(_uq)

    open_po_ = {}
    if "order_purchases_df" in st.session_state and not st.session_state.order_purchases_df.empty:
        podf = st.session_state.order_purchases_df
        for _, r in podf[podf["ステータス"].isin(["発注済", "一部納入"])].iterrows():
            pn = str(r.get("資材名",""))
            open_po_[pn] = open_po_.get(pn, 0) + max(0, to_int(r.get("発注数", 0)) - to_int(r.get("実際納入数", 0)))

    p_sum_ = {}
    pk_m_loc = pk_m.copy()
    if "管理区分" not in pk_m_loc.columns: pk_m_loc["管理区分"] = "定期発注(自動)"
    if not pk_m_loc.empty:
        for _, r in pk_m_loc.drop_duplicates(subset=["資材名"]).iterrows():
            if pd.isna(r["資材名"]) or str(r["資材名"]).strip() == "": continue
            p_sum_[r["資材名"]] = {
                "品番":str(r.get("品番","")), "規格":str(r.get("規格","")),
                "仕入先":str(r.get("仕入先","")), "保管場所":str(r.get("保管場所","")),
                "単位":str(r.get("単位","")), "期首在庫":to_int(r.get("初期在庫",0)),
                "発注点":to_int(r.get("発注点",0)), "発注リードタイム":to_int(r.get("発注リードタイム",7)),
                "管理区分":str(r.get("管理区分","定期発注(自動)")),
                "区分":str(r.get("区分","資材") or "資材"), "単価":float(r.get("単価",0) or 0),
                "入庫":0, "出庫":0, "現在庫":0
            }
    for pn in p_sum_.keys(): pf_.setdefault(pn, {})

    past_30_days = today - timedelta(days=30)
    daily_usage_ = {}; net_change_by_day_ = {}
    if not pk_l.empty and p_sum_:
        _l_dt = pd.to_datetime(pk_l["登録日"], errors="coerce") if "登録日" in pk_l.columns else pd.Series(today, index=pk_l.index)
        try:
            if _l_dt.dt.tz is not None: _l_dt = _l_dt.dt.tz_localize(None)
        except Exception:
            pass
        _valid = _l_dt.notna() & pk_l["資材名"].astype(str).isin(p_sum_.keys())
        if _valid.any():
            _pl = pd.DataFrame({
                "pn": pk_l.loc[_valid, "資材名"].astype(str),
                "q": pd.to_numeric(pk_l.loc[_valid, "数量"], errors="coerce").fillna(0).astype(int),
                "pt": pk_l.loc[_valid, "処理区分"].astype(str),
                "dt": _l_dt.loc[_valid].dt.normalize(),
            })
            _pl["is_in"] = _pl["pt"].str.contains("入庫", regex=False)
            _pl["is_out"] = _pl["pt"].str.contains("出庫", regex=False) | _pl["pt"].str.contains("連動", regex=False)
            _pl["net"] = np.where(_pl["is_in"], _pl["q"], np.where(_pl["is_out"], -_pl["q"], 0))
            for pn_, val_ in _pl[_pl["is_in"]].groupby("pn")["q"].sum().items(): p_sum_[pn_]["入庫"] = int(val_)
            for pn_, val_ in _pl[_pl["is_out"]].groupby("pn")["q"].sum().items(): p_sum_[pn_]["出庫"] = int(val_)
            for (pn_, d_), val_ in _pl.groupby(["pn", _pl["dt"].dt.date])["net"].sum().items():
                net_change_by_day_.setdefault(pn_, {})[d_] = int(val_)
            _p30 = _pl[(_pl["dt"] >= past_30_days) & _pl["is_out"]]
            if not _p30.empty:
                for (pn_, ds_), val_ in _p30.groupby(["pn", _p30["dt"].dt.strftime("%Y-%m-%d")])["q"].sum().items():
                    daily_usage_.setdefault(pn_, {})[ds_] = int(val_)

    total_usage = {pn: sum(daily_usage_.get(pn, {}).values()) for pn in p_sum_.keys()}
    total_all = sum(total_usage.values()) or 1
    sorted_usage = sorted(total_usage.items(), key=lambda x: x[1], reverse=True)
    abc_rank_ = {}; cum = 0
    for pn, u in sorted_usage:
        cum += u
        ratio = cum / total_all
        abc_rank_[pn] = "A" if ratio <= 0.7 else ("B" if ratio <= 0.95 else "C")

    for pn, d in p_sum_.items():
        d["現在庫"] = d["期首在庫"] + d["入庫"] - d["出庫"]
        d["発注残"] = open_po_.get(pn, 0)
        du = daily_usage_.get(pn, {})
        u_arr = [du.get((today - timedelta(days=i)).strftime("%Y-%m-%d"), 0) for i in range(1, 31)]
        mu = float(np.mean(u_arr)) if u_arr else 0
        sigma = float(np.std(u_arr)) if u_arr else 0
        lt = max(1, d["発注リードタイム"] or 7)
        rk = abc_rank_.get(pn, "C")
        sf_coef = 2.0 if rk == "A" else (1.65 if rk == "B" else 1.0)
        d["推奨発注点"] = int(np.ceil((mu * lt) + sf_coef * np.sqrt(lt) * sigma))
        d["1日平均消費"] = mu
        d["ABCランク"] = rk
        future_need = sum(pf_.get(pn, {}).values())
        d["受注残"] = future_need
        if d["管理区分"] == "都度発注(受注連動)":
            d["在庫日数"] = 999
            d["不足数"] = max(0, future_need - (d["現在庫"] + d["発注残"]))
            d["状態"] = "🚨 欠品予測" if d["不足数"] > 0 else "✅ 正常"
            d["アラート色"] = "#FEE2E2" if d["不足数"] > 0 else "#F0FDF4"
        else:
            d["在庫日数"] = (d["現在庫"] / mu) if mu > 0 else 999
            if d["現在庫"] < d["発注点"]:
                d["状態"] = "⚠️ 要発注"
                d["アラート色"] = "#FEF3C7" if d["現在庫"] > 0 else "#FEE2E2"
            else:
                d["状態"] = "✅ 正常"
                d["アラート色"] = "#FEE2E2" if d["在庫日数"] < 3 else ("#FFFBEB" if d["在庫日数"] < 10 else ("#EFF6FF" if (d["在庫日数"] > 30 and mu > 0) else "#F0FDF4"))

    res = {
        "ver": _ver, "mst_fc": mst_fc_, "orphan_names": _orphan_names_,
        "ae": ae_, "checkpoints": checkpoints_, "cs": cs_, "fs": fs_,
        "pf": pf_, "open_po": open_po_, "p_sum": p_sum_, "pk_m": pk_m_loc,
        "daily_usage": daily_usage_, "net_change_by_day": net_change_by_day_, "abc_rank": abc_rank_,
    }
    st.session_state["_eng_cache"] = res
    return res

_eng = _build_calc_engine()
mst_fc = _eng["mst_fc"]; _orphan_names = _eng["orphan_names"]
ae = _eng["ae"]; checkpoints = _eng["checkpoints"]; cs = _eng["cs"]; fs = _eng["fs"]
fd = 90; pf = _eng["pf"]; open_po = _eng["open_po"]; p_sum = _eng["p_sum"]; pk_m = _eng["pk_m"]
daily_usage = _eng["daily_usage"]; net_change_by_day = _eng["net_change_by_day"]; abc_rank = _eng["abc_rank"]

def is_prepared_order(p, dt, reg, note):
    cp = checkpoints.get(p)
    if not cp or cp.get("準備済日") is None: return False
    if any(t in str(note) for t in ["【在庫調整", "【不良廃棄】", "【棚卸確定"]): return False
    try:
        d = pd.Timestamp(dt).normalize()
        if not (pd.Timestamp(cp["日付"]) < d <= cp["準備済日"]): return False
        reg = pd.to_datetime(reg, errors="coerce")
        return bool(pd.isna(reg) or reg <= cp["登録日時"])
    except Exception:
        return False

def cur_stock(p):
    return fs.get(p, {}).get(today, cs.get(p, 0))

def stock_asof(p, asof_date):
    asof_ts = pd.Timestamp(asof_date).normalize()
    cp = checkpoints.get(p)
    if cp and cp["日付"] <= asof_ts:
        base_qty = cp["実数"]
    else:
        base_qty = to_int(mst_u[mst_u["製品名"] == p]["初期在庫数"].iloc[0]) if (not mst_u.empty and p in mst_u["製品名"].values) else 0
        cp = None
    ev = ae[(ae["製品名"] == p) & (ae["日付"] < asof_ts) & _after_checkpoint_mask(ae, cp)]
    return _floor_carry_balance(base_qty, ev[["日付","qty"]])
def ship_changes(before, after):
    isna = lambda v: v is None or (not isinstance(v, str) and pd.isna(v))
    nd = lambda v: None if isna(v) else pd.Timestamp(v).date()
    nl = lambda v: "" if isna(v) else str(v).strip()
    out = {}
    for pos in before.index:
        rb, ra = before.loc[pos], after.loc[pos]; ch = {}
        if bool(ra["消込"]) != bool(rb["消込"]): ch["消込"] = bool(ra["消込"])
        for c in ("賞味期限1", "賞味期限2", "賞味期限3"):
            if nd(ra[c]) != nd(rb[c]): ch[c] = nd(ra[c])
        if nl(ra["ロット"]) != nl(rb["ロット"]): ch["ロット"] = nl(ra["ロット"])
        if ch: out[str(rb["ID"])] = ch
    return out

def apply_ship_changes(df, changes):
    u = df.copy()
    for c in ("賞味期限1", "賞味期限2", "賞味期限3"):
        if c in u.columns: u[c] = u[c].astype(object)
    if "ロット" not in u.columns: u["ロット"] = ""
    u["荷姿チェック"] = u["荷姿チェック"].astype(bool)
    for rid, ch in changes.items():
        m = u["ID"].astype(str) == rid
        for c, v in ch.items():
            if c == "消込": u.loc[m, "荷姿チェック"] = v
            elif c == "ロット": u.loc[m, "ロット"] = v
            else: u.loc[m, c] = v.strftime("%Y-%m-%d") if v else ""
    return u

# ═════════════ ラベル発行・貼付確認管理 ═════════════
LABEL_ALERT_LEAD_DAYS = 1
LABEL_ALERT_LOOKBACK_DAYS = 14

def _lnorm(s):
    return unicodedata.normalize("NFKC", str(s)).replace("株式会社", "").replace("(株)", "").replace(" ", "").replace("　", "").lower()

_LBL_CTX = {}
def _label_ctx():
    if _LBL_CTX: return _LBL_CTX
    _cdf = st.session_state.get("customers_df", cdf)
    _mst = st.session_state.get("master_df", mst)
    _lrs = st.session_state.get("label_rules_df", lr_s)
    cf = {}
    if isinstance(_cdf, pd.DataFrame) and not _cdf.empty and "ラベル要フラグ" in _cdf.columns:
        for r in _cdf.to_dict("records"):
            fl = bool(r["ラベル要フラグ"]); t = str(r.get("帳合先", "")).strip(); b = str(r.get("支店名", "")).strip(); n = str(r.get("顧客名", "")).strip()
            keys = []
            if n: keys.append(_lnorm(n))
            if t: keys.append(_lnorm((t + " " + b).strip()))
            if t and not b: keys.append(_lnorm(t))
            for k in keys: cf[k] = cf.get(k, False) or fl
    pf_lbl = {}
    if isinstance(_mst, pd.DataFrame) and not _mst.empty and "ラベル要フラグ" in _mst.columns:
        for r in _mst.to_dict("records"):
            p = str(r.get("製品名", "")).strip()
            if p and p not in pf_lbl: pf_lbl[p] = (bool(r["ラベル要フラグ"]), str(r.get("ラベル種別メモ", "") or "").strip())
    rules = {}
    if isinstance(_lrs, pd.DataFrame) and not _lrs.empty:
        for r in _lrs.to_dict("records"):
            c, p, y = str(r.get("顧客名", "")).strip(), str(r.get("製品名", "")).strip(), str(r.get("ラベル要否", "")).strip()
            if c and p and y in ("要", "不要"): rules[(_lnorm(c), p)] = (y == "要", str(r.get("備考", "") or "").strip())
    _LBL_CTX.update({"cf": cf, "pf": pf_lbl, "rules": rules}); return _LBL_CTX

def _label_lookup(cust, prod):
    ctx = _label_ctx(); nk = _lnorm(cust); tk = _lnorm(tori_of(cust))
    rule = ctx["rules"].get((nk, prod)) or ctx["rules"].get((tk, prod))
    if rule: return rule[0], ("ルール：要" if rule[0] else "ルール：不要"), rule[1]
    c_on = ctx["cf"].get(nk, ctx["cf"].get(tk, False)); p_on, p_memo = ctx["pf"].get(prod, (False, ""))
    if c_on or p_on: return True, ("顧客＋製品" if (c_on and p_on) else "顧客" if c_on else "製品"), p_memo
    return False, "", ""

def label_attach(d):
    d = d.copy()
    if d.empty:
        for c in ("ラベル要", "ラベル根拠", "ラベルメモ", "ラベル発行済"): d[c] = pd.Series(dtype="object")
        return d
    keys = list(zip(d["顧客名"].astype(str), d["製品名"].astype(str)))
    memo = {k: _label_lookup(k[0], k[1]) for k in set(keys)}
    d["ラベル要"] = [memo[k][0] for k in keys]; d["ラベル根拠"] = [memo[k][1] for k in keys]; d["ラベルメモ"] = [memo[k][2] for k in keys]
    if "日付未定フラグ" in d.columns: d.loc[d["日付未定フラグ"].astype(bool), "ラベル要"] = False
    d["ラベル発行済"] = d["ラベル発行済"].map(_as_bool).astype(bool) if "ラベル発行済" in d.columns else False
    return d

def label_base_dates(d):
    nd = pd.to_datetime(d["納品予定日"], errors="coerce").dt.normalize()
    base = nd - pd.Timedelta(days=1)
    _sps = st.session_state.get("special_schedule_df", sp_s)
    if isinstance(_sps, pd.DataFrame) and not _sps.empty and "受注ID" in _sps.columns and "出荷予定日" in _sps.columns:
        m = _sps.dropna(subset=["出荷予定日"]).drop_duplicates("受注ID", keep="last").set_index("受注ID")["出荷予定日"]
        mapped = pd.to_datetime(d["ID"].map(m), errors="coerce").dt.normalize()
        base = mapped.where(mapped.notna(), base)
    return base

_LBL_ALERT = {}
def label_alert_df():
    if "df" in _LBL_ALERT: return _LBL_ALERT["df"]
    cols = ["ID", "基準日", "納品予定日", "顧客名", "製品名", "数量", "単位", "根拠", "メモ"]
    out = pd.DataFrame(columns=cols)
    _odf = st.session_state.get("orders_df", odf)
    if isinstance(_odf, pd.DataFrame) and not _odf.empty:
        t0 = pd.Timestamp(jst_today())
        b = exclude_adjust(_odf)
        b = b[b["不良廃棄フラグ"] == False] if "不良廃棄フラグ" in b.columns else b
        nd = pd.to_datetime(b["納品予定日"], errors="coerce").dt.normalize()
        b = b[(nd >= t0 - pd.Timedelta(days=LABEL_ALERT_LOOKBACK_DAYS)) & (nd <= t0 + pd.Timedelta(days=30))]
        if not b.empty:
            b = label_attach(b); b = b[b["ラベル要"] & ~b["ラベル発行済"]].copy()
            if not b.empty:
                b["基準日"] = label_base_dates(b)
                b = b[b["基準日"].notna() & ((b["基準日"] - pd.Timedelta(days=LABEL_ALERT_LEAD_DAYS)) <= t0)]
                if not b.empty:
                    b["数量"] = b["ケース数"].apply(to_int); b["単位"] = b["製品名"].map(unit_long); b["根拠"] = b["ラベル根拠"]; b["メモ"] = b["ラベルメモ"]
                    out = b.sort_values(["基準日", "顧客名", "製品名"])[cols]
    _LBL_ALERT["df"] = out
    return out

def toggle_label_issued(order_id, value):
    ok, msg = batch_toggle_label_issued({order_id: value})
    return ok, ("" if ok else msg)

def batch_toggle_label_issued(updates, work_date=None, work_memo=""):
    """複数の受注のラベル発行・貼付済状態を1回のAPI通信でまとめてスプレッドシートへ保存し、作業記録も残す。"""
    from gspread.utils import rowcol_to_a1
    if not updates:
        return True, 0
    try:
        with get_write_lock():
            ws = get_ws("orders")
            _norm = lambda h: str(h).strip().replace(" ", "").replace("　", "")
            _got = ws.batch_get(["1:1", "A:A"])
            hdr = [_norm(h) for h in (_got[0][0] if _got[0] else [])]
            if "ID" not in hdr:
                return False, "受注シートの見出しを読めませんでした。"
            if "ラベル発行済" not in hdr:
                need = len(hdr) + 1
                if getattr(ws, "col_count", need) < need:
                    ws.add_cols(need - ws.col_count)
                ws.update(values=[["ラベル発行済"]], range_name=rowcol_to_a1(1, len(hdr) + 1))
                hdr = list(hdr) + ["ラベル発行済"]
            lc = hdr.index("ラベル発行済") + 1
            if hdr[0] == "ID":
                ids = [r[0] if r else "" for r in _got[1]]
            else:
                ids = ws.col_values(hdr.index("ID") + 1)
            id_to_rows = {}
            for idx_, val_ in enumerate(ids[1:], start=2):
                s_ = str(val_).strip()
                if s_: id_to_rows.setdefault(s_, []).append(idx_)
            reqs = []
            missing = []
            applied = {}
            for oid, val in updates.items():
                soid = str(oid).strip()
                rows_ = id_to_rows.get(soid)
                if not rows_:
                    missing.append(soid)
                    continue
                want = "TRUE" if bool(val) else "FALSE"
                reqs.extend({"range": rowcol_to_a1(row, lc), "values": [[want]]} for row in rows_)
                applied[soid] = bool(val)
            if not reqs:
                return False, "対象の受注がシート上に見つかりません。サイドバーの「再読込」を押してからやり直してください。"
            ws.batch_update(reqs, value_input_option="USER_ENTERED")
        d = st.session_state.get("orders_df")
        _log_rows = []
        if isinstance(d, pd.DataFrame):
            if "ラベル発行済" not in d.columns:
                d["ラベル発行済"] = False
            for soid, bval in applied.items():
                m = d["ID"].astype(str) == soid
                d.loc[m, "ラベル発行済"] = bval
                if m.any():
                    r0 = d.loc[m].iloc[0]
                    _log_rows.append({
                        "ID": soid,
                        "状態": "貼付・発行済" if bval else "未発行へ戻し",
                        "貼付日": str(work_date or jst_today()),
                        "納品予定日": str(r0.get("納品予定日", ""))[:10],
                        "顧客名": str(r0.get("顧客名", "")),
                        "製品名": str(r0.get("製品名", "")),
                        "ケース数": to_int(r0.get("ケース数", 0)),
                        "作業メモ": str(work_memo or "").strip(),
                    })
        if _log_rows:
            audit_log("ラベル記録", "orders", _log_rows)
        st.cache_data.clear()
        st.session_state.pop("_raw_prev", None)
        st.session_state.setdefault("_lbl_recent", set()).update(applied)
        _LBL_ALERT.clear(); _LBL_CTX.clear()
        if missing:
            return True, f"{len(applied)}件更新しました（{len(missing)}件はシート上に見つからずスキップ）。"
        return True, len(applied)
    except Exception as e:
        return False, f"通信に失敗しました（{type(e).__name__}）。もう一度押してください。"

def exclude_adjust(df):
    if df is None or df.empty: return df
    n = df["備考"].fillna("").astype(str) if "備考" in df.columns else pd.Series("", index=df.index)
    c = df["顧客名"].fillna("").astype(str) if "顧客名" in df.columns else pd.Series("", index=df.index)
    return df[~(n.str.contains("【在庫調整|【棚卸確定") | c.isin(["在庫調整", "在庫調整（棚卸）"]))]

# ─────────────────────────────────────────────
# 💴 原料・資材・備品の 発注／使用 分析
# ─────────────────────────────────────────────
def _num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False), errors="coerce").fillna(0).astype(float)

def material_events():
    """発注と使用を、金額つきの明細にする。"""
    cur_price = {n: float(d.get("単価", 0)) for n, d in p_sum.items()}
    po = st.session_state.get("order_purchases_df", pd.DataFrame())
    orders = pd.DataFrame(columns=["資材名", "日付", "数量", "単価", "金額"])
    if not po.empty:
        o = po[po["ステータス"].astype(str) != "キャンセル"]
        o = pd.DataFrame({"資材名": o["資材名"].astype(str), "日付": pd.to_datetime(o["発注日"].astype(str), errors="coerce", format="mixed"),
                          "数量": _num(o["発注数"]), "単価": _num(o["発注単価"])}).dropna(subset=["日付"])
        o = o[o["資材名"].isin(p_sum.keys())].sort_values("日付", kind="stable")
        orders = o
    # 単価の履歴（発注時の単価。0円は除く）
    hist = orders.loc[orders["単価"] > 0, ["資材名", "日付", "単価"]].copy()
    if not orders.empty:
        orders = orders.assign(単価=orders["単価"].where(orders["単価"] > 0, orders["資材名"].map(cur_price)).fillna(0))
        orders["金額"] = orders["数量"] * orders["単価"]
    # 使用＝出庫・製造連動（棚卸調整は実際の使用ではないので除外）
    uses = pd.DataFrame(columns=["資材名", "日付", "数量", "単価", "金額"])
    if not pk_l.empty:
        kind = pk_l["処理区分"].astype(str)
        m = (kind.str.contains("出庫|連動")) & (pk_l["理由"].astype(str) != "棚卸調整") & pk_l["資材名"].astype(str).isin(p_sum.keys())
        u = pd.DataFrame({"資材名": pk_l.loc[m, "資材名"].astype(str), "日付": pd.to_datetime(pk_l.loc[m, "登録日"], errors="coerce"),
                          "数量": _num(pk_l.loc[m, "数量"])}).dropna(subset=["日付"])
        if not u.empty:
            u["日付"] = u["日付"].astype("datetime64[ns]"); u["資材名"] = u["資材名"].astype(object)
            u = u.sort_values("日付", kind="stable")
            if not hist.empty:
                h = hist.astype({"日付": "datetime64[ns]", "資材名": object}).sort_values("日付", kind="stable")
                u = pd.merge_asof(u, h, on="日付", by="資材名")   # その時点の直近の発注単価
            else:
                u["単価"] = np.nan
            u["単価"] = u["単価"].fillna(u["資材名"].map(cur_price)).fillna(0)
            u["金額"] = u["数量"] * u["単価"]
            uses = u
    return orders, uses, hist

def material_table(orders, uses, hist, over_months):
    """品目ごとの在庫・発注頻度・使用傾向と、見直しの判定。"""
    t0 = pd.Timestamp(jst_today()); d90, d180 = t0 - pd.Timedelta(days=90), t0 - pd.Timedelta(days=180)
    u_past = uses[uses["日付"] <= t0]
    u_all = {k: g for k, g in u_past.groupby("資材名")}
    o_all = {k: g for k, g in orders.groupby("資材名")}
    h_all = {k: g["単価"].tolist() for k, g in hist.groupby("資材名")}
    first_log = {}
    if not pk_l.empty:
        first_log = pd.to_datetime(pk_l["登録日"], errors="coerce").groupby(pk_l["資材名"].astype(str)).min().to_dict()
    rows = []
    for name, d in p_sum.items():
        u = u_all.get(name, u_past.iloc[0:0]); o = o_all.get(name, orders.iloc[0:0])
        recent = float(u.loc[u["日付"] > d90, "数量"].sum())
        before = float(u.loc[(u["日付"] > d180) & (u["日付"] <= d90), "数量"].sum())
        first = first_log.get(name)
        days = 90 if pd.isna(first) or first is None else min(90, max(30, (t0 - first).days + 1))
        monthly = recent / days * 30
        stock = int(d.get("現在庫", 0)); hp = h_all.get(name, [])
        price = float(d.get("単価", 0)) or (hp[-1] if hp else 0.0)
        cover = max(stock, 0) / monthly if monthly > 0 else None
        o_dates = o["日付"].drop_duplicates()
        gap = (o_dates.iloc[-1] - o_dates.iloc[0]).days / (len(o_dates) - 1) if len(o_dates) > 1 else None
        n90 = int((o["日付"] > d90).sum())
        if before > 0:
            chg = (recent - before) / before * 100
            trend = f"📈 増加 {chg:+.0f}%" if chg >= 20 else (f"📉 減少 {chg:+.0f}%" if chg <= -20 else f"➡️ 横ばい {chg:+.0f}%")
        else:
            trend = "🆕 使用開始" if recent > 0 else "―"
        on_demand = d.get("管理区分") == "都度発注(受注連動)"
        short = d.get("不足数", 0) > 0 if on_demand else stock < d.get("発注点", 0)
        if short: judge = "🔴 発注が必要"
        elif stock > 0 and recent == 0 and not d.get("受注残", 0): judge = "⚪ 90日間使用なし（滞留を確認）"
        elif cover is not None and cover > over_months and not on_demand: judge = "🟠 在庫が多い（発注を抑える）"
        elif n90 >= 6: judge = "🟡 発注が頻繁（まとめ発注を検討）"
        else: judge = "✅ 適正"
        rows.append({"区分": d.get("区分", "資材"), "品目": name, "判定": judge, "単位": unit_of(name), "単価": price,
                     "単価の変化": (f"{(hp[-1] / hp[-2] - 1) * 100:+.1f}%" if len(hp) > 1 else "―"),
                     "現在庫": stock, "在庫金額": round(max(stock, 0) * price), "月平均使用": round(monthly, 1),
                     "在庫月数": (round(cover, 1) if cover is not None else None), "使用傾向": trend,
                     "直近90日の発注回数": n90, "平均発注間隔(日)": (round(gap) if gap is not None else None),
                     "現在の発注点": int(d.get("発注点", 0)), "推奨発注点": (None if on_demand else int(d.get("推奨発注点", 0)))})
    return pd.DataFrame(rows)

def render_material_analysis():
    if not p_sum:
        st.info("「⚙️ マスタ・分析」→「📦 資材」で品目を登録してください。"); return
    orders, uses, hist = material_events()
    c1, c2, c3 = st.columns([2, 1, 1])
    kinds = c1.multiselect("区分", MAT_KINDS, default=MAT_KINDS, key="ma_kinds") or MAT_KINDS
    unit = c2.radio("集計単位", ["月", "年"], horizontal=True, key="ma_unit")
    span = c3.selectbox("期間", [12, 24, 36], format_func=lambda x: f"直近{x}ヶ月", key="ma_span", disabled=(unit == "年"))
    names = [n for n, d in p_sum.items() if d.get("区分", "資材") in kinds]
    if not names:
        st.info("選んだ区分の品目がありません。"); return
    orders = orders[orders["資材名"].isin(names)]; uses = uses[uses["資材名"].isin(names)]
    t0 = pd.Timestamp(jst_today()); tomorrow = t0 + pd.Timedelta(days=1)
    if unit == "月":
        start = t0.replace(day=1) - pd.DateOffset(months=span - 1)
        p_start, p_end = start - pd.DateOffset(months=span), tomorrow - pd.DateOffset(months=span)
        label, cmp_label, fmt = f"直近{span}ヶ月", f"その前の{span}ヶ月比", "%Y-%m"
    else:
        start = t0.replace(month=1, day=1)
        p_start, p_end = start - pd.DateOffset(years=1), tomorrow - pd.DateOffset(years=1)
        label, cmp_label, fmt = "今年", "前年同期比", "%Y年"

    def _in(df, a, b): return df[(df["日付"] >= a) & (df["日付"] < b)]
    def _delta(now, prev): return f"{(now / prev - 1) * 100:+.1f}%" if prev > 0 else None
    o_now, o_prev = _in(orders, start, tomorrow), _in(orders, p_start, p_end)
    u_now, u_prev = _in(uses, start, tomorrow), _in(uses, p_start, p_end)
    over = st.slider("「在庫が多い」と判定する在庫月数（何ヶ月分を超えたら）", 1.0, 12.0, 3.0, 0.5, key="ma_over")
    tbl = material_table(orders, uses, hist, over)
    tbl = tbl[tbl["区分"].isin(kinds)]
    k = st.columns(4)
    k[0].metric(f"{label}の発注金額", f"¥{o_now['金額'].sum():,.0f}", _delta(o_now["金額"].sum(), o_prev["金額"].sum()), delta_color="off")
    k[1].metric(f"{label}の使用金額", f"¥{u_now['金額'].sum():,.0f}", _delta(u_now["金額"].sum(), u_prev["金額"].sum()), delta_color="off")
    k[2].metric(f"{label}の発注回数", f"{len(o_now):,} 回", _delta(len(o_now), len(o_prev)), delta_color="off")
    k[3].metric("現在の在庫金額", f"¥{tbl['在庫金額'].sum():,.0f}")
    st.caption(f"増減は{cmp_label}。使用金額は使用時点の直近の発注単価（無ければマスタ単価）で計算します。棚卸調整とキャンセルした発注は含みません。今の月・年は途中の集計です。")
    n_np = int((tbl["単価"] <= 0).sum())
    if n_np: st.warning(f"単価が未設定の品目が {n_np} 件あり、金額は0円で集計されています。")

    # 推移（年は全期間）
    o_c = _in(orders, start, tomorrow) if unit == "月" else orders[orders["日付"] < tomorrow]
    u_c = _in(uses, start, tomorrow) if unit == "月" else uses[uses["日付"] < tomorrow]
    if unit == "月":
        periods = pd.date_range(start, t0, freq="MS").strftime(fmt).tolist()
    else:
        periods = sorted(set(o_c["日付"].dt.strftime(fmt)) | set(u_c["日付"].dt.strftime(fmt)))
    def _by(df, col, how="sum"):
        g = df.groupby(df["日付"].dt.strftime(fmt))[col]
        return (g.sum() if how == "sum" else g.count()).reindex(periods, fill_value=0)
    fig = go.Figure()
    fig.add_bar(x=periods, y=_by(o_c, "金額"), name="発注金額")
    fig.add_bar(x=periods, y=_by(u_c, "金額"), name="使用金額")
    fig.add_scatter(x=periods, y=_by(o_c, "数量", "count"), name="発注回数", yaxis="y2", mode="lines+markers")
    fig.update_layout(title=f"{unit}ごとの発注・使用金額と発注頻度", barmode="group", height=380, xaxis_type="category",
                      yaxis=dict(title="円"), yaxis2=dict(title="回", overlaying="y", side="right", rangemode="tozero", showgrid=False),
                      legend=dict(orientation="h"), margin=dict(l=10, r=10, t=50, b=10))
    st.plotly_chart(fig, use_container_width=True)

    sec("⚖️ 適正化と在庫管理（品目ごとの判定）")
    order_key = {"🔴": 0, "🟠": 1, "⚪": 2, "🟡": 3, "✅": 4}
    view = tbl.assign(_o=tbl["判定"].str[0].map(order_key)).sort_values(["_o", "在庫金額"], ascending=[True, False]).drop(columns="_o")
    st.dataframe(view, hide_index=True, use_container_width=True,
                 column_config={"単価": st.column_config.NumberColumn(format="¥%.2f"), "在庫金額": st.column_config.NumberColumn(format="¥%d")})
    excel_or_csv_download(view, f"原料資材備品_判定_{jst_today()}", sheet_name="判定", key="ma_dl_tbl")

    sec(f"📅 品目 × {unit} の一覧")
    metric = st.selectbox("表示する値", ["使用金額", "発注金額", "使用数", "発注数", "発注回数"], key="ma_metric")
    src = u_c if metric.startswith("使用") else o_c
    if src.empty:
        st.info("この期間のデータはありません。")
    else:
        col = "金額" if metric.endswith("金額") else "数量"
        piv = src.assign(期間=src["日付"].dt.strftime(fmt)).pivot_table(index="資材名", columns="期間", values=col,
                         aggfunc=("count" if metric == "発注回数" else "sum"), fill_value=0).reindex(columns=periods, fill_value=0)
        piv = piv.round().astype(int); piv["合計"] = piv.sum(axis=1)
        piv = piv.sort_values("合計", ascending=False).rename_axis("品目").reset_index()
        piv.columns.name = None
        st.dataframe(piv, hide_index=True, use_container_width=True)
        excel_or_csv_download(piv, f"{metric}_{unit}別_{jst_today()}", sheet_name=metric, key="ma_dl_piv")

    sec("🔎 品目ごとの推移")
    item = st.selectbox("品目", names, key="ma_item")
    if item:
        oi, ui = o_c[o_c["資材名"] == item], u_c[u_c["資材名"] == item]
        fig2 = go.Figure()
        fig2.add_bar(x=periods, y=_by(oi, "数量"), name="発注数")
        fig2.add_bar(x=periods, y=_by(ui, "数量"), name="使用数")
        fig2.update_layout(title=f"【{item}】発注数と使用数（{unit_of(item)}）", barmode="group", height=320, xaxis_type="category",
                           legend=dict(orientation="h"), margin=dict(l=10, r=10, t=50, b=10))
        st.plotly_chart(fig2, use_container_width=True)
        hi = hist[hist["資材名"] == item]
        if not hi.empty:
            fig3 = px.line(hi, x="日付", y="単価", markers=True, title=f"【{item}】発注単価の推移（円）")
            fig3.update_layout(height=260, margin=dict(l=10, r=10, t=50, b=10))
            st.plotly_chart(fig3, use_container_width=True)

# ─────────────────────────────────────────────
# サイドバー
# ─────────────────────────────────────────────
with st.sidebar:
    st.markdown("<div style='padding:16px 8px 8px;'><span style='font-size:22px;'>🏭</span><span style='font-size:16px; font-weight:900; color:#F1F5F9; margin-left:8px;'>丸実屋システム</span></div>", unsafe_allow_html=True)
    _today = jst_today()
    if not odf.empty and "納品予定日" in odf.columns:
        _odf_valid = exclude_adjust(odf[odf["不良廃棄フラグ"] == False] if "不良廃棄フラグ" in odf.columns else odf)
        _odf_valid = _odf_valid[_odf_valid["日付未定フラグ"] == False] if "日付未定フラグ" in _odf_valid.columns else _odf_valid
        toc = int((_nd_to_date(_odf_valid["納品予定日"]) == _today).sum())
    else:
        toc = 0
    scnt = sum(1 for f in fs.values() if any(v < 0 for v in list(f.values())[:7]))
    st.markdown(f'<div style="margin:8px 0 12px; background:rgba(255,255,255,0.07); border-radius:8px; padding:10px 14px;"><div style="font-size:12px; color:#94A3B8; margin-bottom:4px;">本日状況</div><div style="display:flex; gap:12px;"><div><span style="font-size:20px; font-weight:900; color:#60A5FA;">{toc}</span><span style="font-size:11px; color:#94A3B8;"> 出荷</span></div><div><span style="font-size:20px; font-weight:900; color:#F87171;">{scnt}</span><span style="font-size:11px; color:#94A3B8;"> 欠品予測</span></div></div></div><div style="height:1px; background:rgba(255,255,255,0.1); margin:0 0 10px;"></div>', unsafe_allow_html=True)
    
    menus = ["📋 受注登録","🏭 製造登録","🚚 出荷・発送管理","📦 資材・入出庫","📑 登録一覧","📊 在庫・スケジュール","⭐ 特注・チャータースケジュール","📈 経営・分析ダッシュボード","⚙️ マスタ・分析"]
    def _go_page(m):
        st.session_state.current_page = m; st.session_state.drill_product = None
        st.session_state.pop("_lbl_recent", None)
        refresh_if_stale(90)
    for m in menus:
        st.button(m, use_container_width=True, type="primary" if st.session_state.current_page == m else "secondary",
                  on_click=_go_page, args=(m,))

    st.markdown("<div style='height:1px; background:rgba(255,255,255,0.1); margin:14px 0 10px;'></div>", unsafe_allow_html=True)
    st.caption(f"🕒 最終読込: {st.session_state.get('_loaded_at','-')}")
    if st.button("🔓 ログアウト", use_container_width=True, key="btn_logout", help="共有のパソコンなどでは、使い終わったら押してください"):
        _auth_tokens().pop(st.session_state.get("_auth_tok"), None)
        st.session_state.password_correct = False; st.session_state["_auth_tok"] = None
        try: del st.query_params["t"]
        except Exception: pass
        st.rerun()
    if st.button("🔄 スプレッドシートを再読込", use_container_width=True, help="Googleスプレッドシートを直接編集した場合など、最新データを読み込み直します"):
        if reload_all(force=True): flash("success", "✅ スプレッドシートから最新データを再読込しました。")
        else: flash("error", "⚠️ 再読込に失敗しました（通信が混み合っている可能性）。直前の内容を表示しています。少し待ってからもう一度お試しください。")
        st.rerun()

if st.session_state.current_page not in menus: st.session_state.current_page = menus[0]
pg = st.session_state.current_page
hc = {"📋 受注登録": "#1E3A8A, #3B82F6", "🏭 製造登録": "#064E3B, #10B981", "🚚 出荷・発送管理": "#047857, #34D399", "📦 資材・入出庫": "#B45309, #F59E0B", "📑 登録一覧": "#0F766E, #14B8A6", "📊 在庫・スケジュール": "#1E3A8A, #6366F1", "🏗️ 製造スケ-ジューラー": "#1C1917, #78350F", "⭐ 特注・チャータースケジュール": "#5B21B6, #8B5CF6", "📈 経営・分析ダッシュボード": "#0C4A6E, #0EA5E9", "⚙️ マスタ・分析": "#475569, #1E293B"}
def page_header(t):
    _e = st.session_state.pop("_app_err", None)
    if _e: st.error(_e)
    if st.session_state.pop("_reload_failed", False):
        st.warning("⚠️ 最新データの取得に失敗したため、直前の内容を表示しています（自動で再試行します）。")
    _fr = st.session_state.get("_failed_regs") or []
    if _fr:
        st.error(f"🚨 まだ保存できていない登録が {len(_fr)}件 あります（スプレッドシートには入っていません）。通信が回復したら「再登録」を押してください。")
        for _i, _r in enumerate(list(_fr)):
            _c1, _c2, _c3 = st.columns([7, 1.4, 1])
            _c1.markdown(f"**{_r['t']}** ｜ {_r['name']} ｜ {_r['label']}")
            if _c2.button("🔁 再登録", key=f"fr_retry_{_i}_{_r['t']}"):
                _ok = retry_failed_reg(_i)
                flash("success" if _ok else "error", "✅ 再登録できました。" if _ok else "⚠️ まだ保存できません。通信が不安定です。少し待ってからもう一度お試しください。")
                st.rerun()
            if _c3.button("破棄", key=f"fr_drop_{_i}_{_r['t']}", help="この入力を捨てます（再登録はできなくなります）"):
                st.session_state["_failed_regs"].pop(_i); st.rerun()
    st.markdown(f'<div class="page-header" style="background:linear-gradient(135deg,{hc.get(t,"#1E3A8A, #3B82F6")});"><h1>{t}</h1></div>', unsafe_allow_html=True)
def sec(t): st.markdown(f'<div class="section-title">{t}</div>', unsafe_allow_html=True)

# ─────────────────────────────────────────────
# 📋 受注登録
# ─────────────────────────────────────────────
if pg == "📋 受注登録":
    page_header("📋 受注 登録")
    sl = sh_m["運送会社名"].tolist() if not sh_m.empty else []; tl = get_toriatsuki_list()
    @st.fragment
    def _order_form():
        idu = st.checkbox("📅 出荷日を後で決める（日付未定で登録）", value=False)
        od = None if idu else st.date_input("📅 出荷日", value=jst_today() + timedelta(days=1))
        if idu: st.markdown('<div class="info-card yellow" style="background:#FFFBEB;padding:10px 16px;">🟡 <b>日付未定</b> として登録されます。</div>', unsafe_allow_html=True)
        sl = sh_m["運送会社名"].tolist() if not sh_m.empty else []; tl = get_toriatsuki_list()
        t1,t2,t3 = st.columns([2, 2, 1])
        with t1:
            if "reg_stor" not in st.session_state: st.session_state.reg_stor = None
            stor = st.selectbox("🏢 帳合先", options=tl, index=None, placeholder="選択…", key="reg_stor")
        if stor and st.button("🔄 帳合先をクリア", key="clear_stor_btn", help="別の帳合先を検索したいときに押してください"):
            st.session_state.reg_stor = None; st.rerun()
        scands = get_shiten_list(stor)
        sv = t2.selectbox("🏬 支店・店舗名", options=["（なし）"]+scands, index=0) if scands else t2.text_input("🏬 支店・店舗名（直接入力）")
        sv = "" if sv=="（なし）" else sv
        sc = t3.selectbox("🚚 運送会社", options=sl, index=None, placeholder="未定")
        c_full = st.pills("カテゴリ", CATS, default=CATS[0], label_visibility="collapsed"); cat = c_full.split(" ",1)[1] if c_full else CATS[0].split(" ",1)[1]
        s1,s2,s3 = st.columns([1.5, 2.5, 1.5]); s_p = s1.text_input("🔍 製品検索", placeholder="名称一部...")
        p_lst = [p for p in mst_u["製品名"].tolist() if s_p in p] if s_p else (mst_u[mst_u["大カテゴリ"]==cat]["製品名"].tolist() if not mst_u.empty else [])
        prod = s2.selectbox("確定製品", options=p_lst, index=None, placeholder="選択", format_func=fn)
    
        pr = mst_u[mst_u["製品名"]==prod] if not mst_u.empty and prod else pd.DataFrame()
        spf = str(pr.iloc[0].get("特注フラグ","")).upper() in ["TRUE","1","YES"] if not pr.empty else False
        chf = str(pr.iloc[0].get("チャーターフラグ","")).upper() in ["TRUE","1","YES"] if not pr.empty else False
        stype = s3.selectbox("⭐ 種別", options=SP_T, index=SP_T.index("⭐ 特注" if spf else ("🚌 チャーター便" if chf else "（なし）")))

        kbn, nyu, kou = pui(prod)
        _kmg = (kbn == "甲数管理")
        if _kmg: kbn = "甲"
        if kbn == "袋":
            qty = st.number_input("📦 数量（袋）", min_value=1, step=1, value=None)
        elif kbn == "甲":
            qty = st.number_input("📦 数量（甲）", min_value=1, step=1, value=None)
        else:
            qty = st.number_input("📦 数量（ケース）", min_value=1, step=1, value=None)

        r1, r2 = st.columns([2, 2]); rem = r1.text_input("📝 備考"); c1, c2, c3 = r2.columns(3); isub = c1.checkbox("🔄 代替品"); iirr = c2.checkbox("⚠️ 不良廃棄"); iadj = c3.checkbox("📊 在庫調整（－）", help="在庫ずれ修正用。チェック時は出荷ではなく在庫を減らす（マイナス）処理として登録されます。")
    
        if iadj:
            st.markdown('<div style="background:#FEF2F2;border:1.5px solid #DC2626;border-radius:8px;padding:8px 14px;font-size:13px;color:#991B1B;margin:4px 0;">📊 <b>在庫調整（－）モード</b>：この登録は在庫を <b>減らす（－）</b> 処理として登録されます。在庫ずれ補正にご利用ください。</div>', unsafe_allow_html=True)
    
        _qty_cs = to_case_qty(prod, qty) if (prod and qty) else 0
        if _kmg and prod and qty:
            st.caption(f"↳ {to_int(qty):,}甲 のまま登録されます（この製品は在庫・受注・製造をすべて甲数で管理）")
        elif kbn != "ケース" and prod and qty:
            _how = f"{to_int(qty):,}甲 × 甲消費数{kou}（マスタ設定）" if kbn == "甲" else f"{to_int(qty):,}袋 ÷ 入数{nyu}（マスタ設定）"
            st.caption(f"↳ {_how} ＝ {_qty_cs:,} ケース として登録されます（在庫はすべてケース単位で管理）")
            if kbn == "甲":
                st.warning(f"⚠️ この製品はマスタが「甲（ケースに換算）」の設定のため、{to_int(qty):,}甲が {_qty_cs:,} ケースに変換されます。**甲のまま管理したい場合は、「⚙️ マスタ・分析」→製品で『製造登録区分』を「甲数管理」に変更してください**（変更後は {to_int(qty):,} と入力すれば {to_int(qty):,}甲 のまま登録されます）。")
            if _qty_cs < 1: st.error("⚠️ ケース換算すると 0 ケースになるため、このままでは登録できません（入数に対して数量が少なすぎます）。")
        _pv_ref = cur_stock(prod) if prod else 0; _pv_lbl = "現在庫"
        if prod and od and pd.Timestamp(od).normalize() >= today:
            _k_od = pd.Timestamp(od).normalize()
            if _k_od in fs.get(prod, {}): _pv_ref = fs[prod][_k_od]; _pv_lbl = f"{format_date_jp(od)} 時点の予測在庫"
        if prod and qty and _qty_cs>0 and not iadj and _pv_ref < _qty_cs:
            st.markdown(f'<div class="info-card red" style="background:#FEF2F2;">🚨 <b>製品在庫不足！</b> {_pv_lbl}: <b>{_pv_ref}</b> ／ 不足: <span class="shortage-red">－{_qty_cs-_pv_ref}</span></div>', unsafe_allow_html=True)
    
        _reg_msg_area = st.container()
        if st.button("✅ 受注を登録", type="primary", use_container_width=True):
            if not prod or not qty or to_int(qty)<1:
                flash("error", "⚠️ 製品・数量は必須です。")
                st.rerun()
            else:
                qty_cs = to_case_qty(prod, qty)
                if qty_cs < 1:
                    flash("error", f"⚠️ {to_int(qty):,}{kbn} はケース換算すると 0 ケースになるため登録できません。数量を見直してください（登録されていません）。")
                    st.rerun()
                frem = f"{'【代替品】' if isub else ''}{'【不良廃棄】' if iirr else ''}{'【在庫調整-】' if iadj else ''} {'特注' if '特注' in stype else ('チャーター便' if 'チャーター' in stype else '')} {rem}".strip()
                if kbn != "ケース" and not _kmg: frem = f"{frem} 【入力:{to_int(qty):,}{kbn}→{qty_cs:,}cs】".strip()
                cn = f"{stor or ''} {sv}".strip() if sv else (stor if stor else "未指定")
                _dsig = ("o", prod, qty_cs, cn, str(od), bool(iadj), bool(iirr))
                _lr = st.session_state.get("_last_reg")
                if _lr and _lr["sig"] == _dsig and _time.time() - _lr["t"] < 90 and st.session_state.get("_dup_ack") != _dsig:
                    st.session_state["_dup_ack"] = _dsig
                    flash("warning", "⚠️ 同じ内容を直前に登録済みです（二重登録防止）。もう一度登録する場合は、もう一度ボタンを押してください。")
                    st.rerun()
                nid = new_id(); ddt = pd.to_datetime(od) if od else pd.NaT
                if iadj:
                    app_sync("orders", pd.DataFrame([{"ID":nid,"納品予定日":ddt if not pd.isna(ddt) else pd.Timestamp(jst_today()),"顧客名":"在庫調整","大カテゴリ":cat,"製品名":prod,"ケース数":qty_cs,"運送会社":"","備考":f"【在庫調整-】{frem}","荷姿チェック":False,"発送備考":"","不良廃棄フラグ":False,"日付未定フラグ":False,"登録日時": datetime.now(JST).replace(tzinfo=None)}]))
                    st.session_state["_last_reg"] = {"sig": _dsig, "t": _time.time()}; st.session_state["_dup_ack"] = None
                    flash("success", f"📊 在庫調整(－)を登録しました！【{fn(prod)}】 －{qty_cs:,}{unit_short(prod)}" + ("" if _kmg else f"（{to_int(qty):,}{kbn}入力）") + f"  現在庫: {cur_stock(prod):,} → {cur_stock(prod)-qty_cs:,}")
                    rerun_app()
                else:
                    app_sync("orders", pd.DataFrame([{"ID":nid,"納品予定日":ddt,"顧客名":cn,"大カテゴリ":cat,"製品名":prod,"ケース数":qty_cs,"運送会社":sc or "","備考":frem,"荷姿チェック":False,"発送備考":"","不良廃棄フラグ":iirr,"日付未定フラグ":idu,"登録日時": datetime.now(JST).replace(tzinfo=None)}]))
                    if ("特注" in stype or "チャーター" in stype) and od:
                        _sp_ok = app_sync("special_schedule", fatal=False, nr=pd.DataFrame([{"ID":new_id(),"受注ID":nid,"製品名":prod,"顧客名":cn,"納品予定日":ddt,"出荷予定日":ddt-timedelta(days=1),"備考":frem,"更新日時":datetime.now(JST).replace(tzinfo=None)}]))
                    _sp_warn = "" if (("特注" not in stype and "チャーター" not in stype) or not od or _sp_ok) else "\n⚠️ 受注は登録済みですが、特注スケジュールへの記録に失敗しました（特注スケジュール画面で確認してください）。"
                    _cur = cur_stock(prod)
                    _d_key = pd.Timestamp(od).normalize() if od else None
                    _proj = fs.get(prod, {}).get(_d_key, _cur) if _d_key else _cur
                    _after = _proj - qty_cs
                    if idu:
                        _stk_msg = f"📦 現在庫: {_cur:,} （日付未定のため在庫影響は確定後に反映）"
                        _ftype = "info"
                    elif _after < 0:
                        _stk_msg = f"📦 現在庫: {_cur:,} ／ 出荷日予測在庫: {_proj:,} → 登録後: **{_after:,}** 🚨 在庫不足！"
                        _ftype = "error"
                    else:
                        _stk_msg = f"📦 現在庫: {_cur:,} ／ 出荷日予測在庫: {_proj:,} → 登録後: {_after:,} ✅ 充足"
                        _ftype = "success"
                    st.session_state["_last_reg"] = {"sig": _dsig, "t": _time.time()}; st.session_state["_dup_ack"] = None
                    _unit_msg = f"{to_int(qty):,}甲" if _kmg else (f"{to_int(qty):,}{kbn}（＝{qty_cs:,}ケース）" if kbn != "ケース" else f"{qty_cs:,}ケース")
                    flash(_ftype, f"✨ 登録完了（スプレッドシートへの書込を確認済み／登録番号 {nid}）\n【{fn(prod)}】 {_unit_msg}  出荷日: {format_date_jp(od) if od else '日付未定'}  顧客: {cn}\n{_stk_msg}{_sp_warn}")
                    rerun_app()
        with _reg_msg_area:
            show_flash_inline()

    _order_form()

    u_df = odf[odf["日付未定フラグ"]==True].copy().reset_index(drop=True) if not odf.empty and "日付未定フラグ" in odf.columns else pd.DataFrame()
    if not u_df.empty:
        with st.expander(f"🟡 日付未定受注を確定する ({len(u_df)}件)", expanded=True):
            udsp = u_df[["ID","製品名","ケース数","備考","顧客名","運送会社"]].copy(); udsp.insert(4,"納品予定日(確定)",None); udsp.insert(5,"帳合先(確定)",""); udsp.insert(6,"支店名(確定)","")
            ed_u = st.data_editor(udsp, use_container_width=True, hide_index=True, column_config={"ID":None,"製品名":st.column_config.TextColumn(disabled=True),"ケース数":st.column_config.NumberColumn(disabled=True),"備考":st.column_config.TextColumn(disabled=True),"顧客名":st.column_config.TextColumn(disabled=True),"納品予定日(確定)":st.column_config.DateColumn("📅 出荷日",format="YYYY/MM/DD"),"帳合先(確定)":st.column_config.SelectboxColumn("🏢 帳合先",options=tl),"運送会社":st.column_config.SelectboxColumn("🚚 運送会社",options=sl)})
            _udf_msg_area = st.container()
            if st.button("✅ 日付確定保存", type="primary", use_container_width=True):
                upd = odf.copy(); cnt=0
                for i, r in ed_u.iterrows():
                    oid = u_df.iloc[i]["ID"] if i<len(u_df) else None
                    if not oid or pd.isnull(r.get("納品予定日(確定)")): continue
                    m = upd["ID"]==oid
                    upd.loc[m,"納品予定日"] = pd.to_datetime(r.get("納品予定日(確定)")); upd.loc[m,"日付未定フラグ"] = False
                    if r.get("帳合先(確定)"): upd.loc[m,"顧客名"] = f"{r.get('帳合先(確定)')} {r.get('支店名(確定)','')}".strip()
                    if r.get("運送会社"): upd.loc[m,"運送会社"] = str(r.get("運送会社")).strip()
                    cnt+=1
                if cnt>0:
                    save_sync("orders", upd)
                    flash("success", f"✅ {cnt}件の出荷日を確定しました。")
                    st.rerun()
                else:
                    flash("warning", "⚠️ 確定する日付が入力されていません。")
                    st.rerun()
            with _udf_msg_area:
                show_flash_inline()

    sec("✏️ 直近データの修正・削除")
    if not odf.empty:
        do = odf.sort_values("登録日時",ascending=False).reset_index(drop=True)
        def _show_o(d):
            d = d.copy()
            _nf = d["日付未定フラグ"].astype(bool) if "日付未定フラグ" in d.columns else pd.Series(False, index=d.index)
            d["出荷予定日(表示)"] = np.where(_nf, "🟡 日付未定", d["納品予定日"].map(format_date_jp))
            d["登録日時(表示)"] = pd.to_datetime(d["登録日時"], errors="coerce").dt.strftime("%Y/%m/%d %H:%M").fillna("")
            return d
        _odf_limit = st.selectbox("編集件数", [5,10,20,50], format_func=lambda x: f"直近 {x} 件", index=0, key="odf_edit_limit")
        _sig_o = _sig(do.head(_odf_limit)["ID"].tolist())
        do_r = _show_o(do.head(_odf_limit))
        ed_o = st.data_editor(do_r[["ID","登録日時(表示)","出荷予定日(表示)","顧客名","製品名","ケース数","運送会社","備考","不良廃棄フラグ"]], num_rows="dynamic", use_container_width=True, hide_index=True, column_config={"ID":None,"登録日時(表示)":st.column_config.TextColumn("📝 登録日時",disabled=True,help="日本時間（東京）・24時間表記"),"ケース数":st.column_config.NumberColumn(min_value=1,step=1,format="%d")}, key=f"ord_recent_edit_{_sig_o}")
        _pend_o = do_r[~do_r["ID"].isin(ed_o["ID"].dropna().tolist())]
        if not _pend_o.empty:
            st.warning("🗑️ 「💾 直近データ保存」を押すと、次の受注が**削除**されます：" + " ／ ".join(f"{r['顧客名']} {r['製品名']} {to_int(r['ケース数'])}" for _, r in _pend_o.iterrows()) + "　（削除したくない場合は保存せず、画面を切り替えてください）")
        _o_save_msg_area = st.container()
        if st.button("💾 直近データ保存"):
            sv = ed_o.copy(); sv = sv[sv["ID"].notna() & (sv["ID"].astype(str).str.strip() != "")]
            sv["納品予定日"] = pd.to_datetime(sv["出荷予定日(表示)"].str.replace("🟡 日付未定","").str.replace("🟡 ","").str.split(" ").str[0], errors="coerce")
            sv = sv.drop(columns=[c for c in ["出荷予定日(表示)","登録日時(表示)"] if c in sv.columns])
            _o_ids = do.head(_odf_limit)["ID"].tolist()
            _o_ref = odf[[c for c in ["ID","大カテゴリ","荷姿チェック","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5","発送備考","日付未定フラグ","登録日時","ロット","ラベル発行済"] if c in odf.columns]].drop_duplicates(subset="ID", keep="first")
            save_sync("orders", pd.concat([odf[~odf["ID"].isin(_o_ids)], pd.merge(sv, _o_ref, on="ID", how="left")], ignore_index=True))
            flash("success", "✅ 受注データを保存しました。"); st.rerun()
        with _o_save_msg_area:
            show_flash_inline()
        with st.expander("📂 全データ一括編集"):
            if not st.toggle("開く（件数が多いと重くなるため、使うときだけオンにしてください）", key="ord_all_on"):
                pass
            else:
                _lim = st.selectbox("表示件数", ["最新1000件", "最新3000件", "全件"], key="ord_all_lim")
                do_a = _show_o(do if _lim == "全件" else do.head(int(re.sub(r"\D", "", _lim))))
                st.caption("列見出しをクリックすると、昇順・降順に並べ替えできます。行を削除するときは「🗑削除」にチェックして「💾 全データ保存」を押してください。")
                _sig_oa = _sig(do_a["ID"].tolist())
                ea_o = st.data_editor(do_a[["ID","登録日時(表示)","出荷予定日(表示)","顧客名","製品名","ケース数","運送会社","備考","不良廃棄フラグ"]].assign(削除=False), use_container_width=True, hide_index=True, column_config={"ID":None,"登録日時(表示)":st.column_config.TextColumn("📝 登録日時",disabled=True,help="日本時間（東京）・24時間表記"),"出荷予定日(表示)":st.column_config.TextColumn("出荷予定日",width="medium"),"ケース数":st.column_config.NumberColumn(min_value=1,step=1,format="%d"),"削除":st.column_config.CheckboxColumn("🗑削除",help="チェックして保存すると、この受注を削除します")}, height=400, key=f"ord_all_edit_{_sig_oa}")
                _pend_oa = do_a[do_a["ID"].isin(ea_o[ea_o["削除"] == True]["ID"].tolist())]
                if not _pend_oa.empty:
                    st.warning(f"🗑️ 「💾 全データ保存」を押すと、{len(_pend_oa)}件の受注が**削除**されます：" + " ／ ".join(f"{r['顧客名']} {r['製品名']} {to_int(r['ケース数'])}" for _, r in _pend_oa.head(8).iterrows()) + (" ほか" if len(_pend_oa) > 8 else ""))
                _o_all_msg_area = st.container()
                if st.button("💾 全データ保存"):
                    sva = ea_o[ea_o["削除"] != True].drop(columns=["削除"]); sva = sva[sva["ID"].notna() & (sva["ID"].astype(str).str.strip() != "")]
                    sva["納品予定日"] = pd.to_datetime(sva["出荷予定日(表示)"].str.replace("🟡 日付未定","").str.replace("🟡 ","").str.split(" ").str[0], errors="coerce")
                    sva = sva.drop(columns=[c for c in ["出荷予定日(表示)","登録日時(表示)"] if c in sva.columns])
                    _o_ref_all = odf[[c for c in ["ID","大カテゴリ","荷姿チェック","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5","発送備考","日付未定フラグ","登録日時","ロット","ラベル発行済"] if c in odf.columns]].drop_duplicates(subset="ID", keep="first")
                    _mg = pd.merge(sva, _o_ref_all, on="ID", how="left")
                    _rest = odf[~odf["ID"].isin(do_a["ID"])]
                    save_sync("orders", pd.concat([_rest, _mg], ignore_index=True))
                    flash("success", "✅ 受注全データを保存しました。"); st.rerun()
                with _o_all_msg_area:
                    show_flash_inline()

    with st.expander("🩺 登録状況チェック（登録漏れ・消失の点検／復元）", expanded=False):
        st.caption("画面の表示ではなく、スプレッドシートの『今の中身』を直接確認します。登録・削除の記録（audit_logシート）とも突き合わせ、記録にあるのにシートから無くなっている行を見つけて復元できます。")
        _ck_sheet = st.radio("対象", ["受注（orders）", "製造（manufactures）"], horizontal=True, key="chk_sheet")
        _ck_name = "orders" if _ck_sheet.startswith("受注") else "manufactures"
        _ck_kw = st.text_input("🔍 顧客名・製品名・備考の一部（例：ジーエフシー、カルラ。全角半角・㈱の違いは自動で吸収します）", key="chk_kw")
        if st.button("🔍 スプレッドシートの最新状態を確認", type="primary", key="chk_run"):
            try:
                _raw_ck = get_ws(_ck_name, refresh=True).get_all_values()
                _had_w = _ck_name in _LOAD_WARNINGS
                _fresh = _parse_sheet(_ck_name, _raw_ck)
                if not _had_w: _LOAD_WARNINGS.pop(_ck_name, None)
                st.session_state["_chk_res"] = {"name": _ck_name, "fresh": _fresh, "raw_n": max(0, len(_raw_ck) - 1), "audit": _read_audit(), "at": datetime.now(JST).strftime("%H:%M:%S")}
            except Exception as _e:
                st.error(f"確認に失敗しました（通信エラーの可能性）：{type(_e).__name__}: {_e}")
        _res = st.session_state.get("_chk_res")
        if _res and _res["name"] == _ck_name:
            _fr = _res["fresh"]; _sess = st.session_state.get(f"{_ck_name}_df")
            _sess_ids = set(_sess["ID"].astype(str).tolist()) if isinstance(_sess, pd.DataFrame) and "ID" in _sess.columns else set()
            _fr_ids = set(_fr["ID"].astype(str).tolist()) if (not _fr.empty and "ID" in _fr.columns) else set()
            st.markdown(f"**確認時刻 {_res['at']}**　シート上の行数：**{_res['raw_n']:,}**　／　この画面が持っている行数：**{len(_sess_ids):,}**")
            _not_shown = sorted(i for i in _fr_ids - _sess_ids if i)
            if _not_shown:
                st.warning(f"⚠️ シートには有るのに、この画面にはまだ表示されていない行が **{len(_not_shown)}件** あります（他の端末・他の人が登録した分）。下のボタンで読み込み直すと表示されます。")
                if st.button("🔄 今すぐ最新を読み込む", key="chk_reload"):
                    reload_all(force=True); st.rerun()
            else:
                st.success("✅ シートの全行がこの画面に反映されています。")

            def _nz(s): return unicodedata.normalize("NFKC", str(s)).replace("(株)", "").replace("株式会社", "").replace(" ", "").replace("　", "").lower()
            _cols_show = [c for c in (["ID","登録日時","納品予定日","顧客名","製品名","ケース数","運送会社","備考","日付未定フラグ","不良廃棄フラグ"] if _ck_name == "orders" else ["ID","登録日時","製造予定日","製品名","ケース数","備考"]) if c in _fr.columns]
            if _ck_kw.strip() and not _fr.empty:
                _k = _nz(_ck_kw)
                _hay = _fr[[c for c in ["顧客名","製品名","備考"] if c in _fr.columns]].astype(str).apply(lambda r: _nz(" ".join(r)), axis=1)
                _hit = _fr[_hay.str.contains(re.escape(_k), na=False)].copy()
                st.markdown(f"##### 「{_ck_kw}」に一致するシート上の行：{len(_hit)}件")
                if _hit.empty: st.info("シート上に該当する行はありません。下の『登録・削除の記録』に残っていないかも確認してください。")
                else:
                    _hit["画面に表示"] = _hit["ID"].astype(str).isin(_sess_ids).map({True: "✅", False: "❌ 未反映"})
                    st.dataframe(_hit.sort_values("登録日時", ascending=False)[_cols_show + ["画面に表示"]].head(100), hide_index=True, use_container_width=True)
                _ahit = [a for a in _res["audit"] if a["シート"] == _ck_name and _k in _nz(json.dumps(a["内容"], ensure_ascii=False))]
                if _ahit:
                    st.markdown(f"##### 「{_ck_kw}」に一致する登録・削除の記録：{len(_ahit)}件")
                    st.dataframe(pd.DataFrame([{"記録日時": a["日時"], "操作": a["操作"], "ID": a["ID"], "シートに現存": "✅" if a["ID"] in _fr_ids else "❌ 無い", "顧客/製品": f'{a["内容"].get("顧客名","")} {a["内容"].get("製品名","")}'.strip(), "数量": a["内容"].get("ケース数",""), "備考": a["内容"].get("備考","")} for a in reversed(_ahit)]).head(100), hide_index=True, use_container_width=True)
                else:
                    st.caption("登録・削除の記録（audit_log）には該当がありません。※記録は、このバージョンへ更新した後の登録分から残ります。")

            if not _fr.empty and "登録日時" in _fr.columns:
                st.markdown("##### 直近の登録（シート上の最新20件）")
                _rc = _fr.copy(); _rc["画面に表示"] = _rc["ID"].astype(str).isin(_sess_ids).map({True: "✅", False: "❌ 未反映"})
                st.dataframe(_rc.sort_values("登録日時", ascending=False)[_cols_show + ["画面に表示"]].head(20), hide_index=True, use_container_width=True)

            _miss = {}
            for a in _res["audit"]:
                if a["シート"] != _ck_name or not a["ID"] or a["ID"] in _fr_ids: continue
                if a["操作"] in ("登録", "削除"):
                    _miss.setdefault(a["ID"], []).append(a)
            if _miss:
                st.markdown(f"##### ⚠️ 記録にあるのに、今のシートに無い行：{len(_miss)}件")
                _mrows = []
                for _i, _lst in _miss.items():
                    _last = _lst[-1]; _dele = [x for x in _lst if x["操作"] == "削除"]
                    _mrows.append({"ID": _i, "状態": (f"🗑️ 保存処理による削除の記録あり（{_dele[-1]['日時']}）" if _dele else "❓ 削除の記録なし（原因不明の消失・またはシート上で直接削除）"),
                                   "登録/記録日時": _lst[0]["日時"], "顧客/製品": f'{_last["内容"].get("顧客名","")} {_last["内容"].get("製品名","")}'.strip(), "数量": _last["内容"].get("ケース数",""), "備考": _last["内容"].get("備考","")})
                st.dataframe(pd.DataFrame(_mrows).sort_values("登録/記録日時", ascending=False), hide_index=True, use_container_width=True)
                _pick = st.multiselect("復元する行を選択（意図して削除したものは選ばないでください）", options=list(_miss.keys()), key="chk_restore_pick",
                                       format_func=lambda i: f'{i}  {_miss[i][-1]["内容"].get("顧客名","")} {_miss[i][-1]["内容"].get("製品名","")}')
                if _pick and st.button(f"♻️ 選択した{len(_pick)}件をスプレッドシートに復元する", type="primary", key="chk_restore_btn"):
                    for _i in _pick:
                        _row = _miss[_i][-1]["内容"]
                        app_sync(_ck_name, pd.DataFrame([{k: ("" if v is None else str(v)) for k, v in _row.items()}]))
                    reload_all(force=True); st.session_state.pop("_chk_res", None)
                    flash("success", f"♻️ {len(_pick)}件を復元しました。"); st.rerun()
            else:
                st.caption("✅ 登録・削除の記録と照らして、シートから消えている行は見つかりませんでした。")

            if not _fr.empty and "ID" in _fr.columns:
                _dup = _fr[_fr["ID"].astype(str).duplicated(keep=False) & (_fr["ID"].astype(str).str.strip() != "")]
                _blank = _fr[_fr["ID"].astype(str).str.strip() == ""]
                _bad_date = pd.DataFrame()
                if _ck_name == "orders" and "納品予定日" in _fr.columns and "日付未定フラグ" in _fr.columns:
                    _bad_date = _fr[_fr["納品予定日"].isna() & (_fr["日付未定フラグ"] == False) & (_fr["ID"].astype(str).str.strip() != "")]
                st.markdown("##### データ健全性")
                st.write(f"IDの重複：**{len(_dup)}行**　／　IDが空の行：**{len(_blank)}行**" + (f"　／　日付が読めず画面の日付別一覧に出ない行：**{len(_bad_date)}行**" if _ck_name == "orders" else ""))
                if len(_dup): st.dataframe(_dup[_cols_show].sort_values("ID"), hide_index=True, use_container_width=True)
                if len(_bad_date): st.dataframe(_bad_date[_cols_show], hide_index=True, use_container_width=True)
                if not (len(_dup) or len(_blank) or len(_bad_date)): st.caption("✅ 問題は見つかりませんでした。")
                # ─────────────────────────────────────────────
# 🚚 出荷・発送管理
# ─────────────────────────────────────────────
elif pg == "🚚 出荷・発送管理":
    page_header("🚚 出荷・発送 消込管理")

    @st.fragment
    def _render_ship_page():
        _LBL_CTX.clear(); _LBL_ALERT.clear()
        show_flash_inline()
        odf_s = st.session_state.get("orders_df", odf)
        sh_m_s = st.session_state.get("shipping_master_df", sh_m)
        _n_ship_lbl = len(label_alert_df())
        _ship_tab = render_tabs("ship_tab", [
            ("d", "📋 日次消込"),
            ("lbl", f"🏷️ ラベル貼付確認 ({_n_ship_lbl}件)" if _n_ship_lbl > 0 else "🏷️ ラベル貼付確認"),
            ("w", "📅 週間出荷一覧"),
            ("c", "📥 出荷CSV出力"),
        ])

        if _ship_tab == "d":
            _local_today = jst_today()
            td = st.date_input("📅 対象日", value=_local_today)
            if not odf_s.empty:
                _mask = (
                    (_nd_to_date(odf_s["納品予定日"]) == td) &
                    (odf_s["不良廃棄フラグ"] == False) &
                    (odf_s.get("日付未定フラグ", pd.Series(False, index=odf_s.index)) == False)
                )
                d_ord = exclude_adjust(odf_s[_mask]).copy()
            else:
                d_ord = pd.DataFrame()
            if d_ord.empty: st.info(f"📭 {format_date_jp(td)} の予定なし")
            else:
                d_ord["ケース数"] = d_ord["ケース数"].apply(to_int)
                dn = d_ord[d_ord["荷姿チェック"]==True]; udn = d_ord[d_ord["荷姿チェック"]==False]
                c1,c2,c3 = st.columns(3); c1.metric("出荷件数", f"{len(d_ord)} 件"); c2.metric("✅ 消込済", f"{len(dn)} 件"); c3.metric("⏳ 未消込", f"{len(udn)} 件", delta_color="inverse")
                if not udn.empty and td <= jst_today(): st.error(f"🚨 出荷漏れ（荷姿未チェック）が **{len(udn)} 件** あります！")

                _snap_k = f"ship_snap_{td}"
                if st.session_state.pop("_ship_snap_refresh", None) == str(td) or _snap_k not in st.session_state:
                    _sd = label_attach(d_ord.copy())
                    for _c in ["運送会社", "発送備考", "顧客名", "製品名", "備考", "ロット"]:
                        if _c not in _sd.columns: _sd[_c] = ""
                        _sd[_c] = _sd[_c].fillna("").astype(str)
                    _sd = _sd.reset_index(drop=True)
                    _sd["消込"] = _sd["荷姿チェック"].astype(bool)
                    _sd["ラベル"] = np.where(_sd["ラベル要"], np.where(_sd["ラベル発行済"], "✅済", "🏷️未"), "―")
                    _sd["登録日時(表示)"] = pd.to_datetime(_sd["登録日時"], errors="coerce").dt.strftime("%Y/%m/%d %H:%M").fillna("")
                    for _c in ("賞味期限1", "賞味期限2", "賞味期限3"):
                        _dd = pd.to_datetime(_sd[_c], errors="coerce") if _c in _sd.columns else pd.Series(pd.NaT, index=_sd.index)
                        _sd[_c] = [x.date() if pd.notna(x) else None for x in _dd]
                    st.session_state[_snap_k] = {"df": _sd[["ID", "消込", "ラベル", "顧客名", "ケース数", "製品名", "運送会社", "備考", "登録日時(表示)", "賞味期限1", "賞味期限2", "賞味期限3", "ロット", "発送備考"]].copy(),
                                                 "at": datetime.now(JST).strftime("%H:%M:%S")}
                _snap = st.session_state[_snap_k]
                _hc1, _hc2 = st.columns([3, 1])
                _hc1.markdown(f'<div style="font-size:13px;color:#64748B;line-height:1.7;">💡 <b>チェックはこの画面の中だけで操作でき、「保存」を押すまで通信しません</b>。「ラベル」列は「🏷️ ラベル貼付確認」タブ・カレンダーと連動しています。<br>🕒 この一覧の取得時刻：{_snap["at"]}</div>', unsafe_allow_html=True)
                if _hc2.button("🔄 一覧を最新にする", use_container_width=True, key=f"ship_snap_btn_{td}", help="他の人の消込や新しい受注を反映します。"):
                    reload_all(force=True); st.session_state["_ship_snap_refresh"] = str(td); rerun_app()

                with st.form(f"ship_form_{td}", clear_on_submit=False):
                    _save_top = st.form_submit_button("💾 消込を保存（チェックの変更をまとめて登録）", type="primary", use_container_width=True)
                    _h = int(min(720, 46 + 38 * max(3, len(_snap["df"]))))
                    _ed_chk = st.data_editor(_snap["df"], key=f"ship_chk_{td}_{_snap['at']}", hide_index=True, use_container_width=True, height=_h,
                                             disabled=["ID", "ラベル", "運送会社", "顧客名", "製品名", "ケース数", "備考", "登録日時(表示)", "発送備考"],
                                             column_config={"ID": None, "消込": st.column_config.CheckboxColumn("消込✅", help="出荷準備ができたらチェック", width="small"),
                                                            "ラベル": st.column_config.TextColumn("🏷️ラベル", width="small"),
                                                            "ケース数": st.column_config.NumberColumn("数量", width="small"),
                                                            "備考": st.column_config.TextColumn("備考（登録時）", width="medium"),
                                                            "登録日時(表示)": st.column_config.TextColumn("登録日時", width="small"),
                                                            "賞味期限1": st.column_config.DateColumn("賞味期限1", format="YYYY-MM-DD", width="small"),
                                                            "賞味期限2": st.column_config.DateColumn("賞味期限2", format="YYYY-MM-DD", width="small"),
                                                            "賞味期限3": st.column_config.DateColumn("賞味期限3", format="YYYY-MM-DD", width="small"),
                                                            "ロット": st.column_config.TextColumn("ロット", width="small")})
                    _save_bottom = st.form_submit_button("💾 消込を保存（一覧の下から保存）", type="primary", use_container_width=True)
                if _save_top or _save_bottom:
                    _chg = ship_changes(_snap["df"], _ed_chk)
                    if not _chg:
                        flash("info", "ℹ️ 変更はありません。"); st.rerun()
                    _u = apply_ship_changes(odf_s, _chg)
                    if save_sync("orders", _u):
                        st.session_state["_ship_snap_refresh"] = str(td)
                        _n_on = sum(1 for v in _chg.values() if v.get("消込") is True); _n_off = sum(1 for v in _chg.values() if v.get("消込") is False)
                        _n_ex = sum(1 for v in _chg.values() if any(k.startswith("賞味期限") for k in v)); _n_lot = sum(1 for v in _chg.values() if "ロット" in v)
                        flash("success", "✅ 保存しました（" + "／".join(x for x in [f"消込 {_n_on}件" if _n_on else "", f"取消 {_n_off}件" if _n_off else "", f"賞味期限 {_n_ex}件" if _n_ex else "", f"ロット {_n_lot}件" if _n_lot else ""] if x) + "）")
                        rerun_app()
                    else:
                        flash("success", ""); st.rerun()

                st.markdown("---")
                st.markdown("##### 🚚 運送会社・賞味期限・発送備考の編集")
                ddf = d_ord[["ID","顧客名","製品名","ケース数","運送会社","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5","発送備考"]].copy()
                for c in ["賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5"]: ddf[c] = pd.to_datetime(ddf[c], errors="coerce").dt.date
                _date_col_cfg = {c: st.column_config.DateColumn(f"賞味{c[-1]}", format="YYYY-MM-DD") for c in ["賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5"]}
                ed_s = st.data_editor(ddf, use_container_width=True, hide_index=True, key="ship_edit_grid", column_config={"ID":None,"顧客名":st.column_config.TextColumn(disabled=True),"製品名":st.column_config.TextColumn(disabled=True),"ケース数":st.column_config.NumberColumn(disabled=True),"運送会社":st.column_config.SelectboxColumn(options=sh_m_s["運送会社名"].tolist() if not sh_m_s.empty else []), **_date_col_cfg})
                if st.button("💾 保存", type="primary", use_container_width=True, key="ship_detail_save"):
                    u = odf_s.copy().astype(object)
                    for i, r in ed_s.iterrows():
                        m = u["ID"]==r["ID"]
                        if m.any():
                            u.loc[m,"運送会社"] = str(r.get("運送会社","")); u.loc[m,"発送備考"] = str(r.get("発送備考",""))
                            for c in ["賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5"]: v=r.get(c); u.loc[m,c] = v.strftime("%Y-%m-%d") if pd.notnull(v) and v else ""
                    save_sync("orders", u)
                    st.session_state["_ship_snap_refresh"] = str(td)
                    flash("success", "✅ 出荷情報を保存しました。"); rerun_app()

        elif _ship_tab == "lbl":
            st.markdown('<div class="info-tip">💡 発送日よりも前にラベルを貼る（先貼り）場合や、貼り忘れの確認・消込に使えます。顧客や期間で絞り込んでチェックし、<b>「💾 貼付確認を保存・記録する」</b>を押すと、貼付日・メモとともに記録され、特注カレンダーや日次消込にも即反映されます。</div>', unsafe_allow_html=True)
            _smode = st.radio(
                "表示対象",
                ["🔥 直近の未貼付（過去14日〜7日先の発送分）", "📅 発送予定日の範囲を指定（先取り・過去）", "📆 すべての未貼付", "✅ 貼付済み（履歴・戻し用）"],
                horizontal=True, key="ship_lbl_mode"
            )
            _t0 = pd.Timestamp(jst_today())
            _drng = None
            if _smode.startswith("📅"):
                _drng = st.date_input("発送予定日の範囲", value=(jst_today(), jst_today() + timedelta(days=14)), key="ship_lbl_rng")

            _recent = st.session_state.get("_lbl_recent", set())
            _base = exclude_adjust(odf_s) if not odf_s.empty else pd.DataFrame()
            if not _base.empty and "不良廃棄フラグ" in _base.columns:
                _base = _base[_base["不良廃棄フラグ"] == False]
            if not _base.empty and "日付未定フラグ" in _base.columns:
                _base = _base[_base["日付未定フラグ"] == False]
            if not _base.empty:
                _base = label_attach(_base)
                _base = _base[_base["ラベル要"]].copy()
                if not _base.empty:
                    _nd = pd.to_datetime(_base["納品予定日"], errors="coerce").dt.normalize()
                    _base = _base[_nd.notna()].copy()
                    _nd = _nd[_base.index]
                    _kept = _base["ID"].astype(str).isin(_recent)
                    _todo = ~_base["ラベル発行済"] | _kept
                    if _smode.startswith("🔥"):
                        _base = _base[_todo & (_nd >= _t0 - pd.Timedelta(days=14)) & (_nd <= _t0 + pd.Timedelta(days=7))]
                    elif _smode.startswith("📅"):
                        if isinstance(_drng, (tuple, list)) and len(_drng) == 2:
                            _base = _base[_todo & (_nd >= pd.Timestamp(_drng[0])) & (_nd <= pd.Timestamp(_drng[1]))]
                        else:
                            _base = _base[_todo]
                    elif _smode.startswith("📆"):
                        _base = _base[_todo & (_nd >= _t0 - pd.Timedelta(days=30))]
                    else:
                        _base = _base[(_base["ラベル発行済"] | _kept) & (_nd >= _t0 - pd.Timedelta(days=30))]

            _fc1, _fc2 = st.columns([2, 2])
            _cust_opts = sorted(set(_base["顧客名"].astype(str).str.strip() if not _base.empty else []) | set(st.session_state.get("ship_lbl_custs", [])))
            _sel_custs = _fc1.multiselect("👤 顧客で簡単絞り込み（複数可）", options=_cust_opts, key="ship_lbl_custs")
            _kw = _fc2.text_input("🔍 製品名・ラベルメモ検索", placeholder="一部を入力...", key="ship_lbl_kw")
            if _sel_custs and not _base.empty:
                _base = _base[_base["顧客名"].astype(str).str.strip().isin(_sel_custs)]
            if _kw.strip() and not _base.empty:
                _kn = _lnorm(_kw)
                _hay = (_base["製品名"].astype(str) + " " + _base["ラベルメモ"].astype(str) + " " + _base["備考"].fillna("").astype(str)).map(_lnorm)
                _base = _base[_hay.str.contains(re.escape(_kn), na=False)]

            if _base.empty:
                st.success("✅ 該当するラベル対象はありません。")
            else:
                _base = _base.sort_values(["納品予定日", "顧客名", "製品名"]).reset_index(drop=True)
                _wc1, _wc2 = st.columns([1.5, 2.5])
                _wdate = _wc1.date_input("📅 実際の貼付日（記録用）", value=jst_today(), key="ship_lbl_wdate")
                _wmemo = _wc2.text_input("📝 貼付作業メモ・担当者（記録用・任意）", placeholder="例：先貼り完了 / 担当:田中", key="ship_lbl_wmemo")

                _tbl = pd.DataFrame({
                    "ID": _base["ID"].astype(str),
                    "貼付済": _base["ラベル発行済"].astype(bool),
                    "発送予定日": _base["納品予定日"].map(format_date_jp),
                    "顧客名": _base["顧客名"].astype(str),
                    "製品名": _base["製品名"].astype(str),
                    "数量": _base["ケース数"].apply(to_int),
                    "単位": _base["製品名"].map(unit_long),
                    "ラベルメモ": _base["ラベルメモ"].astype(str),
                    "根拠": _base["ラベル根拠"].astype(str),
                    "発送備考": _base["発送備考"].fillna("").astype(str) if "発送備考" in _base.columns else "",
                })
                _ver = st.session_state.get("_ship_lbl_ver", 0)
                _preset = st.session_state.get("_ship_lbl_preset")
                _tbl_ed_in = _tbl.copy()
                if _preset in (True, False):
                    _tbl_ed_in["貼付済"] = _preset

                _ba1, _ba2, _ba3 = st.columns([2, 1.5, 1.5])
                _ba1.markdown(f"表示中：**{len(_tbl)}件**")
                _n_kept = int(_tbl["ID"].isin(_recent).sum())
                if _n_kept:
                    st.caption(f"今処理した {_n_kept}件は、取り消せるように一覧に残しています。")
                    if st.button("🧹 処理済みを一覧から外す", key="ship_lbl_clear_recent"):
                        st.session_state.pop("_lbl_recent", None); rerun_here()
                if _ba2.button("☑️ 表示中をすべて選択", use_container_width=True, key="ship_lbl_all_on"):
                    st.session_state["_ship_lbl_preset"] = True
                    st.session_state["_ship_lbl_ver"] = _ver + 1
                    rerun_here()
                if _ba3.button("⬜ 選択をすべて解除", use_container_width=True, key="ship_lbl_all_off"):
                    st.session_state["_ship_lbl_preset"] = False
                    st.session_state["_ship_lbl_ver"] = _ver + 1
                    rerun_here()

                _ed = st.data_editor(
                    _tbl_ed_in, hide_index=True, use_container_width=True,
                    disabled=["ID", "発送予定日", "顧客名", "製品名", "数量", "単位", "ラベルメモ", "根拠", "発送備考"],
                    column_config={
                        "ID": None,
                        "貼付済": st.column_config.CheckboxColumn("貼付済✅", width="small"),
                        "数量": st.column_config.NumberColumn(format="%d", width="small"),
                        "単位": st.column_config.TextColumn(width="small"),
                    },
                    height=min(560, 48 + 36 * max(4, len(_tbl_ed_in))),
                    key=f"ship_lbl_ed_{_ver}_{_sig(_tbl['ID'].tolist())}",
                )

                _chg = {}
                for _i in range(len(_tbl)):
                    _o = bool(_tbl.iloc[_i]["貼付済"]); _n = bool(_ed.iloc[_i]["貼付済"])
                    if _o != _n: _chg[str(_tbl.iloc[_i]["ID"])] = _n

                if _chg:
                    st.info(f"📝 {len(_chg)}件の変更があります。下のボタンを押すとスプレッドシートへ反映＆記録されます。")
                if st.button(f"💾 貼付確認を保存・記録する（{len(_chg)}件）", type="primary", use_container_width=True, disabled=(len(_chg)==0), key="ship_lbl_save"):
                    ok, res = batch_toggle_label_issued(_chg, work_date=_wdate, work_memo=_wmemo)
                    st.session_state.pop("_ship_lbl_preset", None)
                    st.session_state["_ship_lbl_ver"] = _ver + 1
                    st.session_state.pop("_ship_lbl_logs", None)
                    if ok:
                        flash("success", f"✅ {res}件のラベル貼付を記録しました（貼付日:{_wdate}）。特注カレンダー・日次消込にも反映済みです。")
                    else:
                        flash("error", f"⚠️ {res}")
                    rerun_here()

            with st.expander("📜 最近のラベル貼付・更新記録を見る"):
                if st.button("🔄 貼付記録を読み込む", key="ship_lbl_load_logs"):
                    _alogs = [a for a in _read_audit() if a["操作"] == "ラベル記録"]
                    st.session_state["_ship_lbl_logs"] = list(reversed(_alogs[-40:]))
                _logs_cached = st.session_state.get("_ship_lbl_logs")
                if _logs_cached is None:
                    st.caption("上の「🔄 貼付記録を読み込む」を押すと最近の貼付履歴を表示します。")
                elif not _logs_cached:
                    st.info("まだラベル貼付の記録はありません。")
                else:
                    st.dataframe(pd.DataFrame([{
                        "記録日時": a["日時"],
                        "状態": a["内容"].get("状態", ""),
                        "貼付日": a["内容"].get("貼付日", ""),
                        "発送予定日": a["内容"].get("納品予定日", ""),
                        "顧客名": a["内容"].get("顧客名", ""),
                        "製品名": a["内容"].get("製品名", ""),
                        "数量": a["内容"].get("ケース数", ""),
                        "作業メモ": a["内容"].get("作業メモ", ""),
                    } for a in _logs_cached]), hide_index=True, use_container_width=True)

        elif _ship_tab == "w":
            c1, c2 = st.columns([2, 2]); sw = c1.date_input("開始日", value=jst_today()); wd = c2.number_input("表示日数", min_value=1, max_value=30, value=7)
            def _ord_for_date(df, target_date):
                if df.empty: return pd.DataFrame()
                df = exclude_adjust(df)
                return df[_nd_to_date(df["納品予定日"]) == target_date].copy()
            if st.radio("モード", ["📋 日別折りたたみ", "📊 全件一覧"], horizontal=True) == "📋 日別折りたたみ":
                for i in range(int(wd)):
                    d = pd.Timestamp(sw)+timedelta(days=i)
                    wo = _ord_for_date(odf_s, d.date())
                    if not wo.empty:
                        wo["ケース数"] = wo["ケース数"].apply(to_int)
                        with st.expander(f"**{format_date_jp(d)}**　{len(wo)}件 ✅{len(wo[wo['荷姿チェック']==True])}件完了", expanded=(d.date()==jst_today())):
                            st.dataframe(wo[["顧客名","製品名","ケース数","運送会社","荷姿チェック","発送備考"]].style.apply(lambda r: ['background-color:#D1FAE5;']*len(r) if r.get("荷姿チェック")==True else ['']*len(r), axis=1), use_container_width=True, hide_index=True)
            else:
                frames = [_ord_for_date(odf_s, (pd.Timestamp(sw)+timedelta(days=i)).date()).assign(出荷日=format_date_jp(pd.Timestamp(sw)+timedelta(days=i))) for i in range(int(wd))]
                aw = pd.concat([f for f in frames if not f.empty], ignore_index=True) if any(not f.empty for f in frames) else pd.DataFrame()
                if aw.empty: st.info("予定なし")
                else:
                    aw["ケース数"] = aw["ケース数"].apply(to_int)
                    c1,c2,c3=st.columns(3); c1.metric("件数",f"{len(aw)}件"); c2.metric("✅ 消込済",f"{len(aw[aw['荷姿チェック']==True])}件"); c3.metric("総数",f"{aw['ケース数'].sum():,}cs")
                    sc = [c for c in ["出荷日","顧客名","製品名","ケース数","運送会社","荷姿チェック","発送備考","備考"] if c in aw.columns]
                    aw["荷姿チェック"] = aw["荷姿チェック"].map({True:"済",False:"未"}).fillna("")
                    st.dataframe(aw[sc].style.apply(lambda r: ['background-color:#D1FAE5;color:#065F46;']*len(r) if r.get("荷姿チェック")=="済" else ['']*len(r), axis=1), use_container_width=True, hide_index=True, height=min(600, max(300, len(aw)*38+60)))
                    excel_or_csv_download(aw[sc], f"週間出荷_{sw}", sheet_name="週間出荷", key="ts2_dl", use_container_width=True, type_="primary")

        elif _ship_tab == "c":
            ce1, ce2 = st.columns(2); es = ce1.date_input("開始", value=jst_today().replace(day=1)); ee = ce2.date_input("終了", value=jst_today())
            if not odf_s.empty:
                _nd3_date = _nd_to_date(odf_s["納品予定日"])
                edf = exclude_adjust(odf_s[(_nd3_date >= es) & (_nd3_date <= ee)]).copy()
                edf["ケース数"] = edf["ケース数"].apply(to_int)
                for c in ["納品予定日","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5"]:
                    if c in edf.columns: edf[c] = pd.to_datetime(edf[c],errors='coerce').apply(lambda x: x.strftime("%Y/%m/%d") if pd.notnull(x) else "")
                edf["荷姿チェック"] = edf["荷姿チェック"].map({True:"済",False:"未"}).fillna("")
                st.metric("対象件数", f"{len(edf)} 件")
                _edf_out = edf[[c for c in ["納品予定日","顧客名","製品名","ケース数","運送会社","荷姿チェック","賞味期限1","賞味期限2","賞味期限3","賞味期限4","賞味期限5","ロット","発送備考","備考"] if c in edf.columns]]
                excel_or_csv_download(_edf_out, f"出荷データ_{es}_{ee}", sheet_name="出荷データ", key="ts3_dl", use_container_width=True, type_="primary")

    _render_ship_page()

# ─────────────────────────────────────────────
# 🏭 製造登録
# ─────────────────────────────────────────────
elif pg == "🏭 製造登録":
    page_header("🏭 製造・リパック 登録")
    @st.fragment
    def _mfg_form():
        c1, c2 = st.columns([1,1])
        mdt = c1.date_input("📅 製造日", value=jst_today())
        cf = st.pills("カテゴリ", CATS, default=CATS[0], label_visibility="collapsed"); c_m = cf.split(" ",1)[1] if cf else CATS[0].split(" ",1)[1]
        s1, s2 = st.columns([1.5, 2.5]); sp = s1.text_input("🔍 製品名検索", placeholder="検索...")
        pl = [p for p in mst_u["製品名"].tolist() if sp in p] if sp else (mst_u[mst_u["大カテゴリ"]==c_m]["製品名"].tolist() if not mst_u.empty else [])
        pm = s2.selectbox("確定製品", options=pl, index=None, format_func=fn)
    
        kbn, nyu, kou = pui(pm)
        _mkmg = (kbn == "甲数管理")
        if _mkmg: kbn = "甲"
        if kbn == "袋":
            mq = c2.number_input(f"📦 数量（袋） ※{nyu}袋で1箱(ﾀﾞﾝﾎﾞｰﾙ)消費", min_value=1, step=1, value=None)
        elif kbn == "甲":
            mq = c2.number_input(f"📦 数量（甲） ※1甲で{kou}箱(ﾀﾞﾝﾎﾞｰﾙ)消費", min_value=1, step=1, value=None)
        else:
            mq = c2.number_input("📦 数量（ケース） ※1ケースで1箱(ﾀﾞﾝﾎﾞｰﾙ)消費", min_value=1, step=1, value=None)

        mr = s2.text_input("📝 備考（製造）")
        irp = st.checkbox("🔄 リパック製造（在庫加算）")
        iadj_m = st.checkbox("📊 在庫調整（＋）", help="在庫ずれ修正用。チェック時は在庫を増やす（プラス）処理として製造登録されます。")
        if iadj_m:
            st.markdown('<div style="background:#EFF6FF;border:1.5px solid #2563EB;border-radius:8px;padding:8px 14px;font-size:13px;color:#1E40AF;margin:4px 0;">📊 <b>在庫調整（＋）モード</b>：この登録は在庫を <b>増やす（＋）</b> 処理として登録されます。在庫ずれ補正にご利用ください。</div>', unsafe_allow_html=True)
        ipl = st.checkbox("📦 紐づく資材の在庫も同時に減らす", value=True) if (irp and not iadj_m) else (True if not iadj_m else False)

        _mq_cs = to_case_qty(pm, mq) if (pm and mq) else 0
        if _mkmg and pm and mq:
            st.caption(f"↳ {to_int(mq):,}甲 として在庫に反映されます（この製品は甲数で管理）。資材は {to_int(mq):,}甲 × {kou}（甲消費数）＝ {to_int(mq)*kou:,} 枚を消費します")
        elif kbn != "ケース" and pm and mq:
            _how_m = f"{to_int(mq):,}甲 × 甲消費数{kou}（マスタ設定）" if kbn == "甲" else f"{to_int(mq):,}袋 ÷ 入数{nyu}（マスタ設定）"
            st.caption(f"↳ {_how_m} ＝ {_mq_cs:,} ケース として在庫に反映されます（在庫はすべてケース単位で管理）")
            if kbn == "甲":
                st.warning(f"⚠️ この製品はマスタが「甲（ケースに換算）」の設定のため、{to_int(mq):,}甲が {_mq_cs:,} ケースに変換されます。**甲のまま管理したい場合は、「⚙️ マスタ・分析」→製品で『製造登録区分』を「甲数管理」に変更してください**（資材は {to_int(mq):,}甲 × {kou} ＝ {to_int(mq)*kou:,} 枚で、どちらの設定でも同じです）。")
            if _mq_cs < 1: st.error("⚠️ ケース換算すると 0 ケースになるため、このままでは登録できません（入数に対して数量が少なすぎます）。")

        if pm and mq and ipl and not mst_u.empty and pm in mst_u["製品名"].values:
            _mrow = mst_u[mst_u["製品名"]==pm].iloc[0]
            _mat_name = str(_mrow.get("使用資材名","")).strip()
            _kbn = str(_mrow.get("製造登録区分","ケース")).strip()
            _nyu = max(1, to_int(_mrow.get("入数", 10)))
            _kou = max(1, to_int(_mrow.get("甲消費数", 4)))

            if _mat_name:
                if _kbn == "袋":
                    _mat_deduct = _mq_cs
                    _calc_desc = f"{to_int(mq)} 袋 ÷ {_nyu} (入数) = {_mat_deduct:,} 枚のダンボール消費"
                elif _kbn in ("甲", "甲数管理"):
                    _mat_deduct = to_int(to_int(mq) * _kou)
                    _calc_desc = f"{to_int(mq)} 甲 × {_kou} (甲消費数) = {_mat_deduct:,} 枚のダンボール消費"
                else:
                    _mat_deduct = to_int(mq)
                    _calc_desc = f"{to_int(mq)} ケース = {_mat_deduct:,} 枚のダンボール消費"

                _cur_mat = p_sum.get(_mat_name,{}).get("現在庫",0)
                _after_mat = _cur_mat - _mat_deduct
                _color = "#FEE2E2" if _after_mat < 0 else "#D1FAE5"
                st.markdown(f"""<div style="background:{_color};border-radius:8px;padding:10px 14px;margin:6px 0;font-size:13px;">
                📦 <b>資材自動減算プレビュー</b>：【{_mat_name}】<br>
                計算式: {_calc_desc}<br>
                現在庫 <b>{_cur_mat:,} 枚</b> → 減算後 <b style="color:{'#DC2626' if _after_mat<0 else '#059669'}">{_after_mat:,} 枚</b>
                {"　⚠️ <b>資材不足！</b>" if _after_mat < 0 else "　✅ 充足"}
                </div>""", unsafe_allow_html=True)

        if pm and mq and cur_stock(pm)<=0 and not iadj_m:
            st.markdown(f"<div class='info-card red' style='background:#FEF2F2; padding:10px;'>現在庫: <span class='shortage-red'>{cur_stock(pm)} {unit_short(pm)}</span> → 製造後: <b>{cur_stock(pm)+_mq_cs} {unit_short(pm)}</b></div>", unsafe_allow_html=True)
        st.write("---")
        _mfg_reg_msg_area = st.container()
        if st.button("➕ 製造データを記録", type="primary", use_container_width=True):
            if not pm or not mq: 
                flash("error", "⚠️ 製品・数量は必須")
                st.rerun()
            else:
                nid = new_id()
                mq_cs = to_case_qty(pm, mq)
                if mq_cs < 1:
                    flash("error", f"⚠️ {to_int(mq):,}{kbn} はケース換算すると 0 ケースになるため登録できません。数量を見直してください（登録されていません）。")
                    st.rerun()
                if kbn != "ケース" and not _mkmg: mr = f"{mr} 【入力:{to_int(mq):,}{kbn}→{mq_cs:,}cs】".strip()
                _dsig = ("m", pm, mq_cs, str(mdt), bool(iadj_m), bool(irp))
                _lr = st.session_state.get("_last_reg")
                if _lr and _lr["sig"] == _dsig and _time.time() - _lr["t"] < 90 and st.session_state.get("_dup_ack") != _dsig:
                    st.session_state["_dup_ack"] = _dsig
                    flash("warning", "⚠️ 同じ内容を直前に登録済みです（二重登録防止）。もう一度登録する場合は、もう一度ボタンを押してください。")
                    st.rerun()
                if iadj_m:
                    rt_adj = f"【在庫調整+】 {mr}".strip()
                    app_sync("manufactures", pd.DataFrame([{
                        "ID": nid, "製造予定日": pd.to_datetime(mdt),
                        "大カテゴリ": c_m, "製品名": pm, "ケース数": mq_cs,
                        "リパックフラグ": False, "備考": rt_adj,
                        "登録日時": datetime.now(JST).replace(tzinfo=None)
                    }]))
                    st.session_state["_last_reg"] = {"sig": _dsig, "t": _time.time()}; st.session_state["_dup_ack"] = None
                    flash("success", f"📊 在庫調整(＋)を登録しました！【{fn(pm)}】 ＋{mq_cs:,}{unit_short(pm)}" + ("" if _mkmg else f"（{to_int(mq):,}{kbn}入力）") + f"  現在庫: {cur_stock(pm):,} → {cur_stock(pm)+mq_cs:,} {unit_short(pm)}")
                    rerun_app()
                else:
                    rt = f"{'【リパック】' if irp else ''} {'【資材非連動】' if irp and not ipl else ''} {mr}".strip()
                    app_sync("manufactures", pd.DataFrame([{"ID":nid,"製造予定日":pd.to_datetime(mdt),"大カテゴリ":c_m,"製品名":pm,"ケース数":mq_cs,"リパックフラグ":irp,"備考":rt,"登録日時": datetime.now(JST).replace(tzinfo=None)}]))
                    _mfg_mat_msg = ""
                    if ipl and not mst_u.empty and pm in mst_u["製品名"].values:
                        _mrow2 = mst_u[mst_u["製品名"]==pm].iloc[0]
                        _pnn = str(_mrow2.get("使用資材名","")).strip()
                        _kbn2 = str(_mrow2.get("製造登録区分","ケース")).strip()
                        _nyu2 = max(1, to_int(_mrow2.get("入数",10)))
                        _kou2 = max(1, to_int(_mrow2.get("甲消費数",4)))
                        if _pnn:
                            if _kbn2 == "袋":
                                _deduct_qty = abs(mq_cs)
                                _calc_memo = f"製造{to_int(mq)}袋 ÷ {_nyu2}(入数)"
                            elif _kbn2 in ("甲", "甲数管理"):
                                _deduct_qty = abs(to_int(to_int(mq) * _kou2))
                                _calc_memo = f"製造{to_int(mq)}甲 × {_kou2}(甲消費数)"
                            else:
                                _deduct_qty = abs(to_int(mq))
                                _calc_memo = f"製造{to_int(mq)}ケース"
                            _pk_ok = app_sync("packaging_logs", fatal=False, nr=pd.DataFrame([{
                                "ID": new_id(), "登録日": pd.to_datetime(mdt), "資材名": _pnn,
                                "処理区分": "製造連動", "数量": _deduct_qty, "理由": f"製造ID:{nid} ({_calc_memo})",
                                "関連製品名": pm, "理論在庫": p_sum.get(_pnn,{}).get("現在庫",0) - _deduct_qty,
                                "備考": f"自動記録 [{_calc_memo}]", "登録日時": datetime.now(JST).replace(tzinfo=None)
                            }]))
                            _mfg_mat_msg = f"  ＋【{_pnn}】 {_deduct_qty:,}枚 自動減算（{_calc_memo}）" if _pk_ok else f"\n⚠️ 製造は登録済みですが、【{_pnn}】の自動減算の記録に失敗しました。資材入出庫から手動で登録してください。"
                    st.session_state["_last_reg"] = {"sig": _dsig, "t": _time.time()}; st.session_state["_dup_ack"] = None
                    flash("success", f"✅ 登録しました！【{fn(pm)}】 " + (f"{to_int(mq):,}甲" if _mkmg else f"{mq_cs:,}cs（{to_int(mq):,}{kbn}入力）") + f"  製造日: {mdt.strftime('%Y/%m/%d')}{_mfg_mat_msg}")
                    rerun_app()
        with _mfg_reg_msg_area:
            show_flash_inline()

    _mfg_form()

    sec("✏️ 直近データの修正・削除")
    if not mdf.empty:
        dm = mdf.sort_values("登録日時", ascending=False).reset_index(drop=True)
        def _show_m(d):
            d = d.copy(); d["製造予定日(表示)"] = d["製造予定日"].map(format_date_jp)
            d["登録日時(表示)"] = pd.to_datetime(d["登録日時"], errors="coerce").dt.strftime("%Y/%m/%d %H:%M").fillna("")
            return d
        _mdf_limit = st.selectbox("編集件数", [5,10,20,50], format_func=lambda x: f"直近 {x} 件", index=0, key="mdf_edit_limit")
        _sig_m = _sig(dm.head(_mdf_limit)["ID"].tolist())
        dm_r = _show_m(dm.head(_mdf_limit))
        edm = st.data_editor(dm_r[["ID","登録日時(表示)","製造予定日(表示)","製品名","ケース数","リパックフラグ","備考"]], num_rows="dynamic", use_container_width=True, hide_index=True, column_config={"ID":None,"登録日時(表示)":st.column_config.TextColumn("📝 登録日時",disabled=True,help="日本時間（東京）・24時間表記"),"ケース数":st.column_config.NumberColumn(min_value=1,step=1,format="%d")}, key=f"mfg_recent_edit_{_sig_m}")
        _pend_m = dm_r[~dm_r["ID"].isin(edm["ID"].dropna().tolist())]
        if not _pend_m.empty:
            st.warning("🗑️ 「💾 直近データ保存」を押すと、次の製造記録が**削除**されます：" + " ／ ".join(f"{r['製品名']} {to_int(r['ケース数'])}" for _, r in _pend_m.iterrows()))
        _mfg_save_msg_area = st.container()
        if st.button("💾 直近データ保存"):
            sm = edm.copy(); sm = sm[sm["ID"].notna() & (sm["ID"].astype(str).str.strip() != "")]
            sm["製造予定日"] = pd.to_datetime(sm["製造予定日(表示)"].str.split(" ").str[0], errors="coerce")
            sm = sm.drop(columns=[c for c in ["製造予定日(表示)","登録日時(表示)"] if c in sm.columns])
            sm_ids = dm.head(_mdf_limit)["ID"].tolist()
            save_sync("manufactures", pd.concat([mdf[~mdf["ID"].isin(sm_ids)], pd.merge(sm, mdf[["ID","大カテゴリ","登録日時"]], on="ID", how="left")], ignore_index=True))
            flash("success", "✅ 製造データを保存しました。"); rerun_app()
        with _mfg_save_msg_area:
            show_flash_inline()
        with st.expander("📂 全データ一括編集・削除"):
            if not st.toggle("開く（件数が多いと重くなるため、使うときだけオンにしてください）", key="mfg_all_on"):
                pass
            else:
                _lim = st.selectbox("表示件数", ["最新1000件", "最新3000件", "全件"], key="mfg_all_lim")
                dm_a = _show_m(dm if _lim == "全件" else dm.head(int(re.sub(r"\D", "", _lim))))
                st.caption("列見出しをクリックすると、昇順・降順に並べ替えできます。行を削除するときは「🗑削除」にチェックして「💾 全データ保存」を押してください。")
                _sig_ma = _sig(dm_a["ID"].tolist())
                ea_m = st.data_editor(dm_a[["ID","登録日時(表示)","製造予定日(表示)","製品名","ケース数","リパックフラグ","備考"]].assign(削除=False), use_container_width=True, hide_index=True, column_config={"ID":None,"登録日時(表示)":st.column_config.TextColumn("📝 登録日時",disabled=True,help="日本時間（東京）・24時間表記"),"製造予定日(表示)":st.column_config.TextColumn("製造予定日",width="medium"),"ケース数":st.column_config.NumberColumn(min_value=1,step=1,format="%d"),"削除":st.column_config.CheckboxColumn("🗑削除",help="チェックして保存すると、この製造記録を削除します")}, height=400, key=f"mfg_all_edit_{_sig_ma}")
                _pend_ma = dm_a[dm_a["ID"].isin(ea_m[ea_m["削除"] == True]["ID"].tolist())]
                if not _pend_ma.empty:
                    st.warning(f"🗑️ 「💾 全データ保存」を押すと、{len(_pend_ma)}件の製造記録が**削除**されます。")
                _mfg_all_msg_area = st.container()
                if st.button("💾 全データ保存", key="btn_ea_m"):
                    sma = ea_m[ea_m["削除"] != True].drop(columns=["削除"]); sma = sma[sma["ID"].notna() & (sma["ID"].astype(str).str.strip() != "")]
                    sma["製造予定日"] = pd.to_datetime(sma["製造予定日(表示)"].str.split(" ").str[0], errors="coerce")
                    sma = sma.drop(columns=[c for c in ["製造予定日(表示)","登録日時(表示)"] if c in sma.columns])
                    _mg = pd.merge(sma, mdf[["ID","大カテゴリ","登録日時"]], on="ID", how="left")
                    _rest = mdf[~mdf["ID"].isin(dm_a["ID"])]
                    save_sync("manufactures", pd.concat([_rest, _mg], ignore_index=True))
                    flash("success", "✅ 製造全データを保存しました。"); rerun_app()
                with _mfg_all_msg_area:
                    show_flash_inline()
                    # ─────────────────────────────────────────────
# 📦 資材・入出庫
# ─────────────────────────────────────────────
elif pg == "📦 資材・入出庫":
    page_header("📦 資材・段ボール入出庫")
    s_pks = [pn for pn,d in p_sum.items() if (d.get("管理区分","")=="定期発注(自動)" and d.get("現在庫",0) < d.get("発注点",0)) or (d.get("管理区分","")=="都度発注(受注連動)" and d.get("不足数",0)>0)]
    if s_pks: st.error("🚨 **要発注アラート:** " + "、".join(s_pks))
    _pk_tab = render_tabs("pk_tab", [("p1", "📦 発注予測"), ("p2", "📊 サマリ"), ("p3", "📝 入出庫"), ("p4", "✏️ 履歴"), ("p5", "🛒 発注管理")])

    if _pk_tab == "p1":
        if pk_m.empty: st.warning("マスタに資材がありません。")
        else:
            oa = []
            for pn, du in pf.items():
                d_info = p_sum.get(pn, {})
                kbn = d_info.get("管理区分", "定期発注(自動)")
                lt = d_info.get("発注リードタイム", 7) or 7
                ci = d_info.get("現在庫", 0)
                pt = d_info.get("発注点", 0)
                rec_pt = d_info.get("推奨発注点", 0)
                
                if kbn == "都度発注(受注連動)":
                    req = sum(du.values())
                    rem = ci + d_info.get("発注残", 0) - req
                    if rem < 0:
                        urg, uc, bc = "🔴 即手配(受注連動)", "#FEE2E2", "#DC2626"
                        dl = 0
                    else:
                        urg, uc, bc = "✅ 充足(受注連動)", "#F0FDF4", "#059669"
                        dl = 999
                    oa.append({
                        "資材名": f"{pn} [都度]", "現在庫": ci, "設定点/推奨": f"0 / {req}(必要量)", 
                        "LT": lt, "在庫日数": "連動", "発注推奨日": "都度", "枯渇予測": "―",
                        "緊急度": urg, "_s": dl, "_c": uc, "_b": bc
                    })
                else:
                    ri = ci; ro_d = None; z_d = None; io = None; cu = 0
                    for d_lt in pd.date_range(today, today+timedelta(days=fd)):
                        u = du.get(d_lt,0); ri-=u; cu+=u
                        if ri<=pt and ro_d is None: ro_d=d_lt; io=ri
                        if ri<=0 and z_d is None: z_d=d_lt
                    
                    if ro_d:
                        od = ro_d - timedelta(days=lt); dl = (od.date() - jst_today()).days
                        urg, uc, bc = ("🔴 今すぐ発注！","#FEE2E2","#DC2626") if dl<=0 else (f"🟠 {dl}日以内","#FFF7ED","#EA580C") if dl<=3 else (f"🟡 {dl}日以内","#FFFBEB","#D97706") if dl<=7 else (f"🔵 {dl}日後","#EFF6FF","#2563EB")
                    else: od=None; io=None; dl=999; urg, uc, bc = "✅ 問題なし", "#F0FDF4", "#059669"
                    
                    days_str = f"{int(d_info.get('在庫日数',999))}日" if d_info.get('在庫日数',999) < 999 else "潤沢"
                    oa.append({
                        "資材名": pn, "現在庫": ci, "設定点/推奨": f"{pt} / {rec_pt}",
                        "LT": lt, "在庫日数": days_str, "発注推奨日": od.strftime("%Y/%m/%d") if od else "―",
                        "枯渇予測": z_d.strftime("%Y/%m/%d") if z_d else "―", "緊急度": urg,
                        "_s": dl, "_c": uc, "_b": bc
                    })
            
            if not oa:
                df_a = pd.DataFrame(columns=["資材名","現在庫","設定点/推奨","LT","在庫日数","発注推奨日","枯渇予測","緊急度","_s","_c","_b"])
            else:
                df_a = pd.DataFrame(oa).sort_values("_s").reset_index(drop=True)
                
            u_df = df_a[df_a["_s"]<=7] if not df_a.empty else pd.DataFrame()
            if not u_df.empty:
                st.markdown("### 🚨 直近7日以内に発注手配が必要")
                for _, r in u_df.iterrows(): st.markdown(f'<div style="background:{r["_c"]};border-left:6px solid {r["_b"]};border-radius:10px;padding:14px;margin-bottom:10px;"><b>📦 {r["資材名"]}</b> <span style="float:right;font-weight:900;">{r["緊急度"]}</span><br><span style="font-size:13px;">現在庫: {r["現在庫"]:,} | 設定/推奨: {r.get("設定点/推奨","")} | LT: {r["LT"]}日<br>⏰ <b>発注点到達: {r["発注推奨日"]}</b><br>📉 <b>枯渇予測: {r["枯渇予測"]}</b></span></div>', unsafe_allow_html=True)
            
            st.dataframe(df_a[["資材名","現在庫","設定点/推奨","LT","在庫日数","発注推奨日","枯渇予測","緊急度"]].style.apply(lambda r: ['background-color:#FEE2E2;font-weight:bold;']*len(r) if "即手配" in str(r.get("緊急度","")) or "今すぐ" in str(r.get("緊急度","")) else (['background-color:#FFF7ED;']*len(r) if "🟠" in str(r.get("緊急度","")) else (['background-color:#FFFBEB;']*len(r) if "🟡" in str(r.get("緊急度","")) else (['background-color:#EFF6FF;']*len(r) if "🔵" in str(r.get("緊急度","")) else ['background-color:#F0FDF4;']*len(r)))), axis=1), use_container_width=True, hide_index=True, height=500)

            pack_mst_unique = pk_m.drop_duplicates(subset=["資材名"]) if not pk_m.empty else pd.DataFrame(columns=["資材名"])
            spg = st.selectbox("グラフ表示", options=[r["資材名"] for _, r in pack_mst_unique.iterrows() if r["資材名"]])
            if spg:
                ri = p_sum.get(spg,{}).get("現在庫",0)
                ri_future = ri
                gd, gs, gu = [], [], []
                
                for d_g in pd.date_range(today, today+timedelta(days=fd)):
                    ug = pf.get(spg,{}).get(d_g,0)
                    ri_future -= ug
                    gd.append(d_g)
                    gs.append(ri_future)
                    gu.append(-ug)
                
                ri_past = ri
                past_dates = pd.date_range(today-timedelta(days=30), today-timedelta(days=1))
                past_gd, past_gs, past_gu = [], [], []
                for d_g in reversed(past_dates):
                    net = net_change_by_day.get(spg, {}).get((d_g + timedelta(days=1)).date(), 0)
                    ri_past = ri_past - net
                    past_gd.insert(0, d_g)
                    past_gs.insert(0, ri_past)
                    past_u = daily_usage.get(spg, {}).get(d_g.strftime("%Y-%m-%d"), 0)
                    past_gu.insert(0, -past_u)
                
                full_gd = past_gd + gd
                full_gs = past_gs + gs
                full_gu = past_gu + gu

                fig = go.Figure()
                fig.add_trace(go.Bar(x=full_gd, y=full_gu, name="日別出庫/消費", marker_color="#F43F5E", opacity=0.55))
                fig.add_trace(go.Scatter(x=full_gd, y=full_gs, name="予測/実績在庫", mode="lines+markers", line=dict(color="#2563EB", width=2.5)))
                fig.add_hline(y=p_sum.get(spg,{}).get("発注点",0), line_dash="dash", line_color="#F59E0B", annotation_text="発注点")
                fig.add_hline(y=0, line_dash="dot", line_color="#DC2626", annotation_text="ゼロ")
                add_today_vline(fig, today, color="#10B981", text="今日")
                fig.update_layout(title=f"【{spg}】 過去30日実績〜未来予測 在庫推移", hovermode="x unified", barmode="relative", margin=dict(l=10,r=10,t=55,b=10), height=380)
                st.plotly_chart(fig, use_container_width=True)

    elif _pk_tab == "p2":
        if not p_sum:
            st.info("資材マスタが登録されていません。")
        else:
            c_btn1, c_btn2 = st.columns([2, 3])
            if c_btn1.button("✨ 推奨発注点をマスタに一括反映して保存", type="primary", key="btn_apply_rec_pt"):
                upd = pk_m.copy()
                _n_applied, _n_skipped = 0, 0
                for pn, d_info in p_sum.items():
                    if d_info.get("管理区分") == "定期発注(自動)":
                        _rec = d_info.get("推奨発注点", 0)
                        if _rec > 0:
                            upd.loc[upd["資材名"] == pn, "発注点"] = _rec
                            _n_applied += 1
                        else:
                            _n_skipped += 1
                save_sync("packaging_master", upd)
                _msg = f"✅ {_n_applied}件の発注点をマスタに反映しました。"
                if _n_skipped: _msg += f"（直近30日の使用実績が無い{_n_skipped}件は、既存の発注点を維持し変更していません）"
                flash("success", _msg)
                st.rerun()

            for item in p_sum.values():
                if item.get("管理区分") == "都度発注(受注連動)":
                    item["在庫日数表示"] = "連動"
                else:
                    item["在庫日数表示"] = f"{int(item.get('在庫日数', 999))}日" if item.get("在庫日数", 999) < 999 else "潤沢"
                    
            _sum_df = pd.DataFrame([{"資材名":k, **v} for k,v in p_sum.items()])
            
            if not _sum_df.empty:
                _sum_df["発注点(推奨)"] = _sum_df.get("発注点", 0).astype(str) + " (" + _sum_df.get("推奨発注点", 0).astype(str) + ")"
                if "在庫日数" in _sum_df.columns:
                    _sum_df = _sum_df.drop(columns=["在庫日数"])
                _sum_df = _sum_df.rename(columns={"在庫日数表示": "在庫日数"})
                _sum_df["在庫金額"] = (_sum_df["現在庫"].clip(lower=0) * _sum_df["単価"]).round().astype(int)
                _kc = st.columns(len(MAT_KINDS) + 1)
                _kc[0].metric("在庫金額 合計", f"¥{_sum_df['在庫金額'].sum():,}")
                for _i, _k in enumerate(MAT_KINDS, start=1):
                    _kc[_i].metric(f"{_k}", f"¥{_sum_df.loc[_sum_df['区分'] == _k, '在庫金額'].sum():,}")
                _n_np = int((_sum_df["単価"] <= 0).sum())
                if _n_np: st.caption(f"⚠️ 単価が未設定の品目が {_n_np} 件あります（在庫金額は0円で計算）。「⚙️ マスタ・分析」→「📦 資材」で設定できます。")
                _sum_cols = [c for c in ["区分","資材名","単価","在庫金額","管理区分","現在庫","発注点(推奨)","状態","在庫日数","単位"] if c in _sum_df.columns]
                
                def _highlight_mat(row):
                    mat_name = row.get("資材名", "")
                    color = p_sum.get(mat_name, {}).get("アラート色", "")
                    return [f"background-color: {color}" if color else ""] * len(row)

                st.dataframe(_sum_df[_sum_cols].style.apply(_highlight_mat, axis=1), use_container_width=True, hide_index=True)
            else:
                st.info("表示できる資材データがありません。")
    elif _pk_tab == "p3":
        pd_t = st.date_input("📅 処理日", value=jst_today())
        pack_mst_unique = pk_m.drop_duplicates(subset=["資材名"]) if not pk_m.empty else pd.DataFrame(columns=["資材名"])
        _kf = st.radio("品目の区分", ["すべて"] + MAT_KINDS, horizontal=True, key="pk_kind_in")
        c1,c2 = st.columns([1.5,2.5]); s_pk = c1.text_input("🔍 検索"); f_pk = [p for p in pack_mst_unique["資材名"].tolist() if str(p) and s_pk in str(p) and (_kf == "すべて" or p_sum.get(p, {}).get("区分") == _kf)]
        sl_pk = c2.selectbox("📦 資材", options=f_pk, index=None)
        pt = st.radio("区分", ["📥 入庫","📤 出庫","📋 棚卸"], horizontal=True)
        if "棚卸" in pt: pq = st.number_input("実在庫数", min_value=0, step=1, value=None); ro = ["棚卸調整"]
        else: pq = st.number_input("数量", min_value=1, step=1, value=None); ro = ["仕入","返品","その他入庫"] if "入庫" in pt else ["破損","サンプル","その他出庫"]
        pr = st.selectbox("理由", options=ro); prm = st.text_input("📝 備考")
        _pk_msg_area = st.container()
        if st.button("➕ 登録", type="primary", use_container_width=True):
            if not sl_pk or pq is None:
                flash("error", "⚠️ 資材と数量は必須です")
                st.rerun()
            else:
                lq = to_int(pq); fpt = "入庫" if "入庫" in pt else "出庫"
                if "棚卸" in pt:
                    diff = lq - p_sum.get(sl_pk,{}).get("現在庫",0)
                    if diff == 0:
                        flash("info", f"ℹ️ 【{sl_pk}】 在庫数に変更なし（棚卸一致）")
                        st.rerun()
                    else:
                        fpt, lq = ("入庫", diff) if diff > 0 else ("出庫", abs(diff))
                        app_sync("packaging_logs", pd.DataFrame([{"ID":new_id(),"登録日":pd.to_datetime(pd_t),"資材名":sl_pk,"処理区分":fpt,"数量":lq,"理由":pr,"関連製品名":"","理論在庫":"","備考":prm,"登録日時":datetime.now(JST).replace(tzinfo=None)}]))
                        flash("success", f"✅ 登録しました！【{sl_pk}】 棚卸調整 {'+' if fpt=='入庫' else '-'}{lq} ({fpt})")
                        st.rerun()
                elif lq > 0:
                    app_sync("packaging_logs", pd.DataFrame([{"ID":new_id(),"登録日":pd.to_datetime(pd_t),"資材名":sl_pk,"処理区分":fpt,"数量":lq,"理由":pr,"関連製品名":"","理論在庫":"","備考":prm,"登録日時":datetime.now(JST).replace(tzinfo=None)}]))
                    disp_type = "入庫" if "入庫" in pt else "出庫"
                    flash("success", f"✅ 登録しました！【{sl_pk}】 {disp_type} {lq:,} {unit_of(sl_pk)} / {pr}")
                    st.rerun()
                else:
                    flash("error", "⚠️ 数量は1以上を入力してください")
                    st.rerun()
        with _pk_msg_area:
            show_flash_inline()

    elif _pk_tab == "p4":
        if pk_l.empty:
            st.info("履歴がありません。")
        else:
            dpk = pk_l.sort_values("登録日時", ascending=False).copy() if "登録日時" in pk_l.columns else pk_l.copy()
            dpk["登録日(表示)"] = dpk["登録日"].apply(format_date_jp) if "登録日" in dpk.columns else ""
            _tp4_cols = [c for c in ["ID","登録日(表示)","資材名","処理区分","数量","理由","関連製品名","備考"] if c in dpk.columns]

            c_lim, c_del_mode = st.columns([2, 2])
            _h_limit = c_lim.selectbox("表示・編集件数", options=[10, 20, 50, 100, len(dpk)],
                format_func=lambda x: f"直近 {x} 件" if x < len(dpk) else f"全件 ({x} 件)",
                index=0, key="pk_hist_limit")
            _del_mode = c_del_mode.toggle("🗑️ 削除モード", value=False, key="pk_del_mode")
            _dpk_show = dpk.head(_h_limit).reset_index(drop=True)

            if _del_mode:
                st.markdown('<div style="background:#FEF2F2;border:1.5px solid #FCA5A5;border-radius:8px;padding:8px 14px;margin-bottom:8px;font-size:13px;color:#991B1B;">⚠️ <b>削除モード</b>：削除したい行にチェックを入れて「選択行を削除」ボタンを押してください。削除は取り消せません。</div>', unsafe_allow_html=True)
                _del_df = _dpk_show[_tp4_cols].copy()
                _del_df.insert(0, "削除", False)
                _del_editor = st.data_editor(
                    _del_df, hide_index=True, use_container_width=True,
                    height=min(600, _h_limit * 38 + 60),
                    column_config={
                        "削除": st.column_config.CheckboxColumn("🗑️ 削除", width="small"),
                        "ID": None,
                        "処理区分": st.column_config.SelectboxColumn(options=["入庫","出庫","製造連動"]),
                        "数量": st.column_config.NumberColumn(min_value=1, step=1, format="%d"),
                    }, key=f"pack_log_del_ed_{_sig(_dpk_show['ID'].tolist())}"
                )
                _del_ids = []
                for i, row in _del_editor.iterrows():
                    if row.get("削除", False):
                        _del_ids.append(_dpk_show.iloc[i]["ID"])

                _del_msg_area = st.container()
                _del_col1, _del_col2 = st.columns([1, 3])
                if _del_col1.button(f"🗑️ 選択行を削除（{len(_del_ids)}件）", type="primary", disabled=(len(_del_ids)==0), key="btn_del_log"):
                    if _del_ids:
                        new_pk = pk_l[~pk_l["ID"].isin(_del_ids)].copy()
                        save_sync("packaging_logs", new_pk)
                        flash("success" if len(_del_ids) > 0 else "info", f"🗑️ {len(_del_ids)}件の履歴を削除しました。")
                        st.rerun()
                with _del_msg_area:
                    show_flash_inline()
            else:
                edp = st.data_editor(
                    _dpk_show[_tp4_cols], hide_index=True,
                    use_container_width=True,
                    height=min(600, _h_limit * 38 + 60),
                    column_config={
                        "ID": None,
                        "処理区分": st.column_config.SelectboxColumn(options=["入庫","出庫","製造連動"]),
                        "数量": st.column_config.NumberColumn(min_value=1, step=1, format="%d"),
                    }, key=f"pack_log_edit_ed_{_sig(_dpk_show['ID'].tolist())}"
                )
                _hist_save_msg_area = st.container()
                if st.button("💾 履歴を保存", key="btn_spk", type="primary"):
                    edited_ids = edp["ID"].tolist()
                    rest = pk_l[~pk_l["ID"].isin(edited_ids)].copy()
                    edp_with_id = edp.copy()
                    edp_with_id["登録日"] = pd.to_datetime(edp_with_id["登録日(表示)"].str.split(" ").str[0], errors="coerce")
                    keep_cols = [c for c in ["ID","理論在庫","登録日時"] if c in pk_l.columns]
                    merged = pd.merge(edp_with_id.drop(columns=["登録日(表示)"], errors="ignore"), pk_l[keep_cols], on="ID", how="left")
                    merged = merged.reindex(columns=pk_l.columns)
                    save_sync("packaging_logs", pd.concat([rest, merged], ignore_index=True))
                    flash("success", "✅ 資材履歴を保存しました。")
                    st.rerun()
                with _hist_save_msg_area:
                    show_flash_inline()

    elif _pk_tab == "p5":
        st.markdown('<div class="section-title">🛒 資材発注管理</div>', unsafe_allow_html=True)
        st.markdown('<div class="info-tip">💡 発注登録 → 一覧管理 → 納入完了処理（在庫自動加算）の流れで管理できます。</div>', unsafe_allow_html=True)
        _PO_COLS = ["発注ID","発注日","資材名","発注時在庫","発注数","発注単価","仕入先","納入予定日","実際納入日","実際納入数","ステータス","備考","登録日時"]
        if "po_df_loaded" not in st.session_state:
            try:
                _ws_po = get_ws("order_purchases")
                _po_data = _ws_po.get_all_values()
                if len(_po_data) > 1:
                    po_df = pd.DataFrame(_po_data[1:], columns=_po_data[0])
                    po_df.columns = po_df.columns.str.strip()
                    po_df = po_df.reindex(columns=_PO_COLS, fill_value="")
                else: po_df = pd.DataFrame(columns=_PO_COLS)
            except Exception:
                po_df = pd.DataFrame(columns=_PO_COLS); st.session_state["_po_load_failed"] = True
            st.session_state.order_purchases_df = po_df
            st.session_state.po_df_loaded = True

        po_df = st.session_state.order_purchases_df
        def _save_po(df):
            if st.session_state.get("_po_load_failed"):
                return _save_fail("⚠️ 資材発注の読み込みに失敗していたため、データ保護のため保存を中止しました。ページを再読み込みしてからやり直してください。")
            try:
                _wsp = get_or_create_ws("order_purchases", "500", "20")
                _ds = df.copy().fillna("").astype(str)
                with get_write_lock():
                    _ok, _ = _overwrite_verified(_wsp, [_ds.columns.tolist()] + _ds.values.tolist())
                if not _ok:
                    return _save_fail("⚠️ 資材発注を書き込んだ後の確認で、シートの内容が保存内容と一致しませんでした。もう一度保存してください。")
                _fetch_all_raw.clear()
                st.session_state.order_purchases_df = df
                st.session_state.po_df_loaded = True
                bump_data_ver()
                return True
            except Exception as e:
                return _save_fail(f"🚨 資材発注の保存エラー（保存されていません）: {e}")

        _alert_mats = [(pn, d) for pn,d in p_sum.items() if (d.get("管理区分")=="定期発注(自動)" and d.get("現在庫",0) < d.get("発注点",0)) or (d.get("管理区分")=="都度発注(受注連動)" and d.get("不足数",0)>0)]
        if _alert_mats:
            st.markdown(f'<div class="danger-banner">🚨 手配が必要な資材が <b>{len(_alert_mats)}件</b> あります：{" / ".join(m for m,_ in _alert_mats[:5])}{"…" if len(_alert_mats)>5 else ""}</div>', unsafe_allow_html=True)

        _po_nav = st.radio(
            "発注管理メニュー", ["➕ 新規発注登録", "📋 発注一覧", "✅ 納入完了処理"],
            horizontal=True, key="po_nav_radio", label_visibility="collapsed"
        )
        st.write("")
        if _po_nav == "➕ 新規発注登録":
            st.markdown("**📝 新発注を登録**")
            pack_names = [pn for pn in p_sum.keys()] if p_sum else []
            po_c1, po_c2 = st.columns([1.5, 2.5])
            _po_s = po_c1.text_input("🔍 資材検索", key="po_search")
            _po_filtered = [p for p in pack_names if _po_s in p] if _po_s else pack_names
            _po_mat = po_c2.selectbox("📦 資材名", options=_po_filtered, index=None, key="po_mat_sel")
            po_r1, po_r2, po_r3 = st.columns(3)
            _po_date  = po_r1.date_input("📅 発注日", value=jst_today(), key="po_date")
            _po_qty   = po_r2.number_input("発注数", min_value=1, step=100, value=1000, key="po_qty")
            _po_unit = unit_of(_po_mat)
            _po_mprice = float(p_sum.get(_po_mat, {}).get("単価", 0)) if _po_mat else 0.0
            _po_price = po_r3.number_input(f"単価（円/{_po_unit}）", min_value=0.0, step=1.0, value=_po_mprice, key=f"po_price_{_po_mat}", format="%.2f")
            _po_upd_price = False
            if _po_mat:
                st.caption(f"発注金額：¥{_po_qty * _po_price:,.0f}（{_po_qty:,}{_po_unit} × ¥{_po_price:,.2f}）")
                if _po_price > 0 and abs(_po_price - _po_mprice) > 0.001:
                    _po_upd_price = st.checkbox("この単価を資材マスタにも反映する", value=True, key="po_upd_price")
            po_r4, po_r5 = st.columns(2)
            _po_supplier = po_r4.text_input("🏢 仕入先", key="po_supplier", placeholder=p_sum.get(_po_mat,{}).get("仕入先","") if _po_mat else "")
            _lt_days = to_int(pk_m[pk_m["資材名"]==_po_mat]["発注リードタイム"].iloc[0]) if (not pk_m.empty and _po_mat and _po_mat in pk_m["資材名"].values) else 7
            _po_eta = po_r5.date_input(f"📦 納入予定日（LT:{_lt_days}日から自動算出）", value=jst_today() + timedelta(days=_lt_days), key="po_eta")
            _po_rem = st.text_input("📝 備考", key="po_rem")
            if _po_mat:
                _d_info = p_sum.get(_po_mat,{})
                _cur_inv = _d_info.get("現在庫",0)
                _order_pt = _d_info.get("発注点",0)
                if _d_info.get("管理区分") == "都度発注(受注連動)":
                    _req = _d_info.get("受注残", 0)
                    _col = "#FEE2E2" if _cur_inv + _d_info.get("発注残",0) < _req else "#D1FAE5"
                    st.markdown(f'<div style="background:{_col};border-radius:8px;padding:8px 14px;font-size:13px;margin:4px 0;">📊 <b>{_po_mat} [受注連動]</b>  現在庫: <b>{_cur_inv:,} {_po_unit}</b>  必要量: {_req:,} {_po_unit}  → 発注後予定在庫: <b>{_cur_inv + _po_qty:,} {_po_unit}</b></div>', unsafe_allow_html=True)
                else:
                    _col = "#FEE2E2" if _cur_inv < _order_pt else "#D1FAE5"
                    st.markdown(f'<div style="background:{_col};border-radius:8px;padding:8px 14px;font-size:13px;margin:4px 0;">📊 <b>{_po_mat}</b>  現在庫: <b>{_cur_inv:,} {_po_unit}</b>  発注点: {_order_pt:,} {_po_unit}  {"⚠️ 発注点以下！" if _cur_inv < _order_pt else "✅ 在庫充足"}  → 発注後予定在庫: <b>{_cur_inv + _po_qty:,} {_po_unit}</b></div>', unsafe_allow_html=True)
            
            _po_reg_msg_area = st.container()
            if st.button("✅ 発注を登録", type="primary", use_container_width=True, key="po_reg_btn"):
                if not _po_mat:
                    flash("error", "⚠️ 資材名は必須です")
                    st.rerun()
                else:
                    _submit_key = f"{_po_mat}|{_po_qty}|{_po_price}|{_po_date}|{_po_supplier}|{_po_eta}"
                    _now_ts = datetime.now(JST).replace(tzinfo=None)
                    _last_key = st.session_state.get("_last_po_submit_key")
                    _last_ts = st.session_state.get("_last_po_submit_ts")
                    if _last_key == _submit_key and _last_ts is not None and (_now_ts - _last_ts).total_seconds() < 10:
                        flash("warning", "⚠️ 直前と同じ内容の発注が数秒以内に送信されたため、二重登録を防止してスキップしました。既に登録済みか「📋 発注一覧」でご確認ください。")
                        st.rerun()
                    else:
                        _new_po = pd.DataFrame([{
                            "発注ID": f"PO-{str(uuid.uuid4())[:8].upper()}",
                            "発注日": _po_date.strftime("%Y-%m-%d"),
                            "資材名": _po_mat,
                            "発注時在庫": p_sum.get(_po_mat, {}).get("現在庫", 0),
                            "発注数": _po_qty,
                            "発注単価": _po_price,
                            "仕入先": _po_supplier,
                            "納入予定日": _po_eta.strftime("%Y-%m-%d"),
                            "実際納入日": "",
                            "実際納入数": 0,
                            "ステータス": "発注済",
                            "備考": _po_rem,
                            "登録日時": _now_ts.strftime("%Y-%m-%d %H:%M:%S")
                        }])
                        merged_po = pd.concat([po_df, _new_po], ignore_index=True)
                        if _save_po(merged_po) and _po_upd_price:
                            _pm = st.session_state.packaging_master_df.copy()
                            _pm.loc[_pm["資材名"] == _po_mat, "単価"] = float(_po_price)
                            save_sync("packaging_master", _pm)
                        st.session_state._last_po_submit_key = _submit_key
                        st.session_state._last_po_submit_ts = _now_ts
                        flash("success", f"✅ 発注を登録しました！【{_po_mat}】 {_po_qty:,}{_po_unit}  納入予定: {_po_eta.strftime('%Y/%m/%d')}")
                        st.rerun()
            with _po_reg_msg_area:
                show_flash_inline()

        elif _po_nav == "📋 発注一覧":
            if po_df.empty: st.info("発注データがありません。")
            else:
                _dup_key_cols = ["資材名","発注日","発注数","仕入先"]
                if all(c in po_df.columns for c in _dup_key_cols):
                    _dup_counts = po_df.groupby(_dup_key_cols).size().reset_index(name="件数")
                    _dups = _dup_counts[_dup_counts["件数"] > 1]
                    if not _dups.empty:
                        st.markdown(f'<div class="danger-banner">🚨 内容が完全に一致する発注が {len(_dups)} 組見つかりました。二重登録の可能性があります。下の一覧で確認し、不要な行は🗑️削除にチェックして保存してください。</div>', unsafe_allow_html=True)
                        for _, _d in _dups.iterrows():
                            st.markdown(f"- 【{_d['資材名']}】 {_d['発注日']}　{_d['発注数']}{unit_of(_d['資材名'])}　仕入先:{_d['仕入先'] or '（空欄）'}　→ {_d['件数']}件重複")

                _po_disp = po_df.copy()
                _po_disp["_eta"] = pd.to_datetime(_po_disp["納入予定日"], errors="coerce")
                def _po_status_label(r):
                    if r.get("ステータス") == "キャンセル": return "🚫 キャンセル"
                    if r.get("ステータス") == "納入完了": return f"✅ 納品済み ({r.get('実際納入日','')})"
                    d_eta = r.get("_eta")
                    if pd.isna(d_eta): return "📦 納品待ち"
                    _days = (d_eta.normalize() - today).days
                    if _days < 0: return f"🔴 納品待ち（予定日超過 {-_days}日）"
                    elif _days == 0: return "🟠 納品待ち（本日納品予定）"
                    else: return f"📦 納品待ち（あと{_days}日）"
                _po_disp["🚦状態"] = _po_disp.apply(_po_status_label, axis=1)
                _n_pending = (_po_disp["ステータス"].isin(["発注済","一部納入"])).sum()
                _n_done = (_po_disp["ステータス"]=="納入完了").sum()
                _n_cancel = (_po_disp["ステータス"]=="キャンセル").sum()
                mc1, mc2, mc3 = st.columns(3)
                mc1.metric("📦 納品待ち", f"{_n_pending} 件")
                mc2.metric("✅ 納品済み", f"{_n_done} 件")
                mc3.metric("🚫 キャンセル", f"{_n_cancel} 件")

                _status_order = {"発注済":0, "一部納入":0, "納入完了":1, "キャンセル":2}
                _po_disp["_sort1"] = _po_disp["ステータス"].map(_status_order).fillna(0)
                _po_disp = _po_disp.sort_values(["_sort1","_eta"], na_position="last").drop(columns=["_eta","_sort1"])

                st.markdown("💡 編集して「保存」ボタンを押してください。削除は行チェックボックスで行います。（📦納品待ちが上、✅納品済みが下に並びます）")

                po_edit = _po_disp.copy()
                po_edit.insert(0, "🗑️ 削除", False)
                _po_edit_cols = ["🗑️ 削除","🚦状態"] + [c for c in _PO_COLS if c in po_edit.columns]
                po_edit = po_edit[_po_edit_cols]

                edited_df = st.data_editor(
                    po_edit, 
                    use_container_width=True, 
                    hide_index=True,
                    column_config={
                        "🗑️ 削除": st.column_config.CheckboxColumn(width="small"),
                        "🚦状態": st.column_config.TextColumn("🚦状態", disabled=True),
                        "ステータス": st.column_config.SelectboxColumn(
                            options=["発注済", "一部納入", "納入完了", "キャンセル"]
                        ),
                    },
                    key="po_edit_editor"
                )
                
                _po_edit_msg_area = st.container()
                c1, c2 = st.columns(2)
                if c1.button("💾 変更を保存"):
                    to_keep = edited_df[edited_df["🗑️ 削除"] == False].drop(columns=["🗑️ 削除","🚦状態"])
                    _save_po(to_keep)
                    flash("success", "✅ 発注データを更新しました。")
                    st.rerun()
                
                with _po_edit_msg_area:
                    show_flash_inline() 

        elif _po_nav == "✅ 納入完了処理":
            st.markdown("**✅ 納入完了処理**")
            st.markdown('<div class="info-tip">💡 納入された資材の実数量を入力し「納入完了」を押すと、資材在庫に自動加算されます。</div>', unsafe_allow_html=True)
            _open_po = po_df[po_df["ステータス"].isin(["発注済","一部納入"])].copy() if not po_df.empty else pd.DataFrame()
            if _open_po.empty: st.success("✅ 処理待ちの発注はありません。")
            else:
                _open_po["表示"] = _open_po.apply(lambda r: f"[{r.get('発注ID','')}] {r.get('資材名','')}  発注{r.get('発注数','')}{unit_of(r.get('資材名',''))}  納入予定:{r.get('納入予定日','')}", axis=1)
                _sel_po_label = st.selectbox("処理する発注を選択", options=_open_po["表示"].tolist(), key="po_sel_complete")
                _sel_po_idx = _open_po[_open_po["表示"]==_sel_po_label].index[0] if _sel_po_label else None
                if _sel_po_idx is not None:
                    _sel_row = _open_po.loc[_sel_po_idx]
                    _mat_nm = _sel_row.get("資材名","")
                    _ord_qty = to_int(_sel_row.get("発注数",0))
                    _already = to_int(_sel_row.get("実際納入数",0))
                    st.markdown(f"""<div style="background:#EFF6FF;border-radius:8px;padding:10px 14px;margin:6px 0;font-size:13px;">📦 <b>{_mat_nm}</b>　発注数: {_ord_qty:,}{unit_of(_mat_nm)}　既納入数: {_already:,}{unit_of(_mat_nm)}　残: {max(0,_ord_qty-_already):,}{unit_of(_mat_nm)}</div>""", unsafe_allow_html=True)
                    _del_c1, _del_c2, _del_c3 = st.columns(3)
                    _actual_date = _del_c1.date_input("📅 実際の納入日", value=jst_today(), key="po_actual_date")
                    _actual_qty  = _del_c2.number_input("📦 実際の納入数", min_value=1, step=100, value=max(1, _ord_qty - _already), key="po_actual_qty")
                    _po_comp_rem = _del_c3.text_input("備考", key="po_comp_rem")
                    _new_total = _already + _actual_qty
                    _new_status = "納入完了" if _new_total >= _ord_qty else "一部納入"
                    st.caption(f"納入後合計: {_new_total:,}{unit_of(_mat_nm)} / {_ord_qty:,}{unit_of(_mat_nm)}  → ステータス:「{_new_status}」　現在庫: {p_sum.get(_mat_nm,{}).get('現在庫',0):,}{unit_of(_mat_nm)} → {p_sum.get(_mat_nm,{}).get('現在庫',0)+_actual_qty:,}{unit_of(_mat_nm)}")
                    _comp_msg_area = st.container()
                    if st.button("✅ 納入完了処理を実行", type="primary", use_container_width=True, key="po_comp_btn"):
                        app_sync("packaging_logs", pd.DataFrame([{
                            "ID": new_id(), "登録日": pd.to_datetime(_actual_date), "資材名": _mat_nm, "処理区分": "入庫", "数量": _actual_qty,
                            "理由": f"発注納入 [{_sel_row.get('発注ID','')}]", "関連製品名": "", "理論在庫": p_sum.get(_mat_nm,{}).get("現在庫",0) + _actual_qty,
                            "備考": f"発注納入完了 仕入先:{_sel_row.get('仕入先','')} {_po_comp_rem}", "登録日時": datetime.now(JST).replace(tzinfo=None)
                        }]))
                        _po_updated = po_df.copy()
                        _po_updated.loc[_po_updated["発注ID"]==_sel_row["発注ID"], "実際納入日"] = _actual_date.strftime("%Y-%m-%d")
                        _po_updated.loc[_po_updated["発注ID"]==_sel_row["発注ID"], "実際納入数"] = str(_new_total)
                        _po_updated.loc[_po_updated["発注ID"]==_sel_row["発注ID"], "ステータス"] = _new_status
                        _save_po(_po_updated)
                        flash("success", f"✅ 納入完了！【{_mat_nm}】 {_actual_qty:,}{unit_of(_mat_nm)} 入庫  現在庫: {p_sum.get(_mat_nm,{}).get('現在庫',0):,} → {p_sum.get(_mat_nm,{}).get('現在庫',0)+_actual_qty:,}{unit_of(_mat_nm)}  ステータス→「{_new_status}」")
                        st.rerun()
                    with _comp_msg_area:
                        show_flash_inline()

# ─────────────────────────────────────────────
# 📑 登録一覧
# ─────────────────────────────────────────────
elif pg == "📑 登録一覧":
    page_header("📑 登録データ一覧・出力")
    @st.fragment
    def _render_reg_list_page():
        _all_rows = st.checkbox("全件表示（初期表示は最新500件。件数が多いと表示が遅くなります）", key="reg_list_all")
        _rl_tab = render_tabs("rl_tab", [("o", "📋 受注・出荷"), ("m", "🏭 製造"), ("p", "📦 資材")])
        if _rl_tab == "o":
            if not odf.empty:
                eo = odf.sort_values("登録日時", ascending=False); eo = (eo if _all_rows else eo.head(500)).copy(); eo["出荷日"] = eo["納品予定日"].apply(format_date_jp)
                def _zaiko_status(r):
                    try:
                        d = pd.Timestamp(str(r["納品予定日"])).normalize()
                        v = fs.get(r["製品名"],{}).get(d, 0)
                        return f"不足 ({v})" if v < 0 else "OK"
                    except Exception: return "―"
                eo["在庫状況"] = eo.apply(_zaiko_status, axis=1)
                st.dataframe(eo[["ID","出荷日","顧客名","製品名","ケース数","運送会社","備考","荷姿チェック","在庫状況","不良廃棄フラグ"]].style.apply(lambda r: ['background-color:#D1FAE5;']*len(r) if str(r.get("荷姿チェック")).upper()=="TRUE" else (['background-color:#FEE2E2;font-weight:bold;']*len(r) if "不足" in str(r.get("在庫状況","")) else ['']*len(r)), axis=1), hide_index=True, height=600)
        elif _rl_tab == "m":
            if not mdf.empty:
                em = mdf.sort_values("登録日時",ascending=False); em = (em if _all_rows else em.head(500)).copy(); em["製造日"] = em["製造予定日"].apply(format_date_jp)
                st.dataframe(em[["ID","製造日","製品名","ケース数","リパックフラグ","備考"]].style.apply(lambda r: ['background-color:#DBEAFE;font-weight:bold;']*len(r) if str(r.get("リパックフラグ")).upper()=="TRUE" else (['background-color:#F8FAFC;color:#64748B;']*len(r) if "【在庫非反映】" in str(r.get("備考","")) else ['']*len(r)), axis=1), hide_index=True, height=600)
        elif _rl_tab == "p":
            if not pk_l.empty:
                el = pk_l.sort_values("登録日時",ascending=False).copy(); el["日"] = el["登録日"].apply(format_date_jp)
                st.dataframe(el[["ID","日","資材名","処理区分","数量","理由","関連製品名","備考"]], hide_index=True, height=600)
    _render_reg_list_page()
    # ─────────────────────────────────────────────
# 📊 在庫・スケジュール
# ─────────────────────────────────────────────
elif pg == "📊 在庫・スケジュール":
    page_header("📊 在庫予測 ＆ スケジュール")
    _inv_tab = render_tabs("inv_tab", [("t1", "📉 1ヶ月在庫予測"), ("t0", "⚠️ 7日以内欠品予測"), ("t2", "📅 週間カレンダー"), ("t3", "🔍 製品別詳細ビュー"), ("t4", "👤 顧客別スケジュール"), ("t5", "📋 棚卸入力")])

    if _inv_tab == "t0":
        al = []
        _odf_d_all = safe_dt_date(odf["納品予定日"]) if not odf.empty else None
        for p, d_fs in fs.items():
            p_norm = str(p).strip()
            for d in pd.date_range(today, today+timedelta(days=7)):
                if d_fs.get(d,0)<0:
                    do = odf[(odf["製品名"]==p)&(_odf_d_all==d.date())&(odf["不良廃棄フラグ"]==False)] if not odf.empty else pd.DataFrame()
                    al.append({"日付":d,"製品名":p_norm,"予測在庫":d_fs.get(d,0),"現在庫":cur_stock(p),"顧客名":" / ".join(do["顧客名"].dropna().unique()) if not do.empty else "―","備考":" / ".join(do["備考"].dropna().unique()) if not do.empty else ""})
        if al:
            def _uniq_join(vals):
                seen = []
                for part in vals:
                    for x in str(part).split(" / "):
                        x = x.strip()
                        if x and x != "―" and x not in seen: seen.append(x)
                return " / ".join(seen) if seen else "―"
            _da_raw = pd.DataFrame(al).sort_values(["製品名","日付"])
            rows = []
            for pn, g in _da_raw.groupby("製品名", sort=False):
                g = g.sort_values("日付").reset_index(drop=True)
                buf = [g.loc[0]]; start = g.loc[0,"日付"]; prev = start
                def _flush(buf, start, end):
                    sub = pd.DataFrame(buf)
                    date_disp = format_date_jp(start) if start==end else f"{format_date_jp(start)}〜{format_date_jp(end)}"
                    rows.append({"日付":date_disp,"製品名":pn,"予測在庫(最小)":int(sub["予測在庫"].min()),"現在庫":int(sub["現在庫"].max()),"顧客名":_uniq_join(sub["顧客名"]),"備考":_uniq_join(sub["備考"])})
                for i in range(1, len(g)):
                    cur_d = g.loc[i,"日付"]
                    if (cur_d - prev).days == 1:
                        buf.append(g.loc[i]); prev = cur_d
                    else:
                        _flush(buf, start, prev); buf = [g.loc[i]]; start = cur_d; prev = cur_d
                _flush(buf, start, prev)
            da = pd.DataFrame(rows)
            st.dataframe(da.style.map(lambda v: 'color:#DC2626;font-weight:900;background-color:#FEE2E2;' if isinstance(v,(int,float)) and v<0 else '', subset=["予測在庫(最小)"]), use_container_width=True, hide_index=True)
        else: st.success("✅ 欠品予測なし")

    @st.dialog("📑 受注・製造 内訳", width="large")
    def _show_breakdown_dialog(product_name):
        st.markdown(f"**製品名：{product_name}**")
        tab_a, tab_b = st.tabs(["🚚 出荷（受注）予定", "🏭 製造予定（試算含む）"])
        with tab_a:
            _o = odf[(odf["製品名"]==product_name) & (pd.to_datetime(odf["納品予定日"],errors='coerce')>=today) & (odf["不良廃棄フラグ"]==False)].copy() if not odf.empty else pd.DataFrame()
            if _o.empty:
                st.info("今後の出荷予定はありません。")
            else:
                _o["日付"] = _o["納品予定日"].apply(format_date_jp)
                _o = _o.sort_values("納品予定日")
                st.dataframe(_o[["日付","顧客名","ケース数","備考"]], hide_index=True, use_container_width=True)
                st.caption(f"出荷予定合計：{_o['ケース数'].apply(to_int).sum():,} cs")
        with tab_b:
            _m = mdf[(mdf["製品名"]==product_name) & (pd.to_datetime(mdf["製造予定日"],errors='coerce')>=today)].copy() if not mdf.empty else pd.DataFrame()
            _wip_rows = [{"日付":format_date_jp(k[1]),"顧客名/備考":"🧪 試算（未保存）","ケース数":v} for k,v in st.session_state.get("what_if_plan",{}).items() if k[0]==product_name]
            _rows = []
            if not _m.empty:
                _m2 = _m.copy(); _m2["日付"] = _m2["製造予定日"].apply(format_date_jp)
                for _,r in _m2.sort_values("製造予定日").iterrows():
                    _rows.append({"日付":r["日付"],"顧客名/備考":r.get("備考",""),"ケース数":to_int(r.get("ケース数",0))})
            _rows.extend(_wip_rows)
            if not _rows:
                st.info("今後の製造予定はありません。")
            else:
                st.dataframe(pd.DataFrame(_rows), hide_index=True, use_container_width=True)
        if st.button("閉じる", key="v1_dialog_close"):
            st.rerun()

    if _inv_tab == "t1":
        if mst_fc.empty: st.info("マスタ空")
        else:
            sd = pd.date_range(today, today+timedelta(days=30))
            if "what_if_plan" not in st.session_state: st.session_state.what_if_plan = {}
            _wip = st.session_state.what_if_plan

            f1, f2 = st.columns([2, 3])
            with f1:
                _stock_filter = st.radio("🔍 表示フィルター", ["すべて表示", "欠品ありのみ", "安全在庫割れのみ"], horizontal=True, key="v1_stock_filter")
            with f2:
                with st.popover("🧪 製造予定を試算（保存されません）"):
                    st.markdown('<div class="info-tip">💡 ここでの入力はこの画面上だけの試算です。実際のスプレッドシートには保存されません。本当に製造する場合は「🏭 製造登録」から登録してください。</div>', unsafe_allow_html=True)
                    _wp_prod = st.selectbox("製品", options=mst_fc["製品名"].tolist(), key="v1_wip_prod")
                    _wp_date = st.date_input("製造予定日", value=today.date(), min_value=today.date(), max_value=(today+timedelta(days=30)).date(), key="v1_wip_date")
                    _wp_qty = st.number_input("製造予定数(cs)", min_value=0, step=1, value=0, key="v1_wip_qty")
                    if st.button("➕ 試算に反映", key="v1_wip_apply"):
                        if _wp_qty > 0:
                            _k = (_wp_prod, pd.Timestamp(_wp_date).normalize())
                            _wip[_k] = _wip.get(_k, 0) + int(_wp_qty)
                            st.rerun()
                        else:
                            st.warning("1以上の数量を入力してください。")
                    if _wip:
                        st.markdown("---")
                        st.caption("現在の試算入力：")
                        st.dataframe(pd.DataFrame([{"製品名":k[0],"日付":format_date_jp(k[1]),"数量":v} for k,v in _wip.items()]), hide_index=True, use_container_width=True)
                        if st.button("🗑️ 試算をクリア", key="v1_wip_clear"):
                            st.session_state.what_if_plan = {}; st.rerun()

            def _fc_val(pn, d):
                base = fs.get(pn,{}).get(d, cs.get(pn,0))
                if _wip:
                    base = base + sum(q for (wp,wd),q in _wip.items() if wp==pn and wd<=d)
                return base

            _WD = "月火水木金土日"
            _date_cols = [("★" if d == today else "") + f"{d.month}/{d.day}({_WD[d.weekday()]})" for d in sd]
            _dcol_map = dict(zip(sd, _date_cols))

            _mv = {}
            _ae_f = ae[(ae["日付"] >= today) & (ae["日付"] <= today + timedelta(days=30))] if not ae.empty else ae
            for _p, _g in (_ae_f.groupby("製品名") if not _ae_f.empty else []):
                _cp0 = checkpoints.get(_p)
                if _cp0: _g = _g[_after_checkpoint_mask(_g, _cp0)]
                _mv[_p] = ((-_g[_g["qty"] < 0].groupby("日付")["qty"].sum()).to_dict(), _g[_g["qty"] > 0].groupby("日付")["qty"].sum().to_dict())

            _view_mode = st.radio("🔎 表示形式", ["📦 在庫数のみ", "📦＋🚚 在庫数と出荷・製造量を併記", "🚚 出荷・製造量のみ"], horizontal=True, key="v1_view_mode",
                                  help="併記：「3 ▼4 ▲10」＝その日の終わりの在庫が3、出荷4・製造10。出荷・製造量のみ：動きがあった日だけ表示。")
            iv = []
            for _,r in mst_fc.iterrows():
                pn = r["製品名"]
                row = {"カテゴリ":r["大カテゴリ"],"製品名":pn,"現在庫":cur_stock(pn),"30日出荷計":int(sum(_mv.get(pn, ({}, {}))[0].values())),"単位":unit_long(pn)}
                _shortage_date = None
                for d in sd:
                    v = _fc_val(pn, d)
                    row[_dcol_map[d]] = v
                    if _shortage_date is None and v < 0: _shortage_date = d
                row["最速欠品日"] = f"{_shortage_date.month:02d}/{_shortage_date.day:02d}" if _shortage_date is not None else "OK"
                iv.append(row)
            idf = pd.DataFrame(iv)
            _cat_order = {c.split(" ", 1)[1]: i for i, c in enumerate(CATS)}
            idf["_ord"] = idf["カテゴリ"].map(lambda c: _cat_order.get(c, 999))
            idf = idf.sort_values("_ord", kind="stable").drop(columns="_ord").reset_index(drop=True)
            idf = idf[["カテゴリ","製品名","現在庫","30日出荷計","単位","最速欠品日"] + _date_cols]

            if _stock_filter == "欠品ありのみ":
                idf = idf[idf[_date_cols].lt(0).any(axis=1)].reset_index(drop=True)
            elif _stock_filter == "安全在庫割れのみ":
                _safety_map = mst_fc.set_index("製品名")["安全在庫数"].apply(to_int).to_dict() if "安全在庫数" in mst_fc.columns else {}
                idf = idf[idf.apply(lambda r: r["現在庫"] < _safety_map.get(r["製品名"], 0), axis=1)].reset_index(drop=True)

            with st.popover(f"🔍 製品を絞り込む（{len(idf)}件中、選択した製品だけを表示・出力）"):
                _prod_opts = idf["製品名"].tolist()
                _sel_prods = st.multiselect("表示する製品を選択（未選択＝すべて表示）", options=_prod_opts, format_func=fn, key="v1_prod_multiselect")
            if _sel_prods:
                idf = idf[idf["製品名"].isin(_sel_prods)].reset_index(drop=True)

            c1, c2, c3 = st.columns([3, 1, 1]); c1.markdown('<div style="font-size:13px;color:#64748B;">💡 行クリックで詳細展開　／　「現在庫」と★今日の列は、今日の出荷・製造の登録分まで反映した「今日の終了時点」の在庫です。製造登録前は一時的にマイナスになることがあります（登録すると自動で更新されます）</div>', unsafe_allow_html=True)
            c2.download_button("📥 CSV出力", data=make_csv_bytes(idf), file_name=f"1ヶ月在庫予測_{jst_today()}.csv", mime="text/csv", key="v1_csv_dl", use_container_width=True)
            if c3.button("🔄 閉じる"): st.session_state.drill_product = None; st.rerun()
            if idf.empty:
                st.info("条件に一致する製品はありません。")
            st.markdown('<div style="font-size:12.5px;color:#475569;line-height:1.9;">'
                        '<span style="background:#EAF1FB;color:#1E3A8A;padding:1px 6px;border-radius:4px;">5</span> 出荷日　'
                        '<span style="background:#FEE2E2;color:#DC2626;font-weight:bold;padding:1px 6px;border-radius:4px;">-3</span> 不足（累計）　'
                        '<span style="background:#FEF3C7;color:#B45309;font-weight:bold;padding:1px 6px;border-radius:4px;">0</span> 出荷で在庫ゼロ　'
                        '<span style="background:#ECFDF5;color:#047857;padding:1px 6px;border-radius:4px;">8</span> 製造日　'
                        '<span style="background:#F1F5F9;color:#94A3B8;padding:1px 6px;border-radius:4px;">0</span> 動きなし　'
                        '／　数字は日末の予測在庫　▼出荷 ▲製造　★今日</div>', unsafe_allow_html=True)
            _prods = idf["製品名"].tolist(); _nr = len(_prods); _nc = len(sd)
            _bal = idf[_date_cols].to_numpy(dtype=float) if _nr else np.zeros((0, _nc))
            _out = np.array([[_mv.get(p, ({}, {}))[0].get(d, 0) for d in sd] for p in _prods], dtype=float).reshape(_nr, _nc)
            _inn = np.array([[_mv.get(p, ({}, {}))[1].get(d, 0) for d in sd] for p in _prods], dtype=float).reshape(_nr, _nc)

            _disp = idf.copy()
            if not _view_mode.startswith("📦 在庫数のみ"):
                for _c, _col in enumerate(_date_cols):
                    _cells = []
                    for _r in range(_nr):
                        _mvt = (f"▼{int(_out[_r][_c]):,}" if _out[_r][_c] else "") + ((" " if _out[_r][_c] and _inn[_r][_c] else "") + f"▲{int(_inn[_r][_c]):,}" if _inn[_r][_c] else "")
                        _cells.append(f"{int(_bal[_r][_c]):,}" + (f" {_mvt}" if _mvt else "") if _view_mode.startswith("📦＋") else _mvt)
                    _disp[_col] = _cells

            def _css_all(_df):
                _arr = np.full(_df.shape, "", dtype=object)
                if _nr:
                    _pos = [_df.columns.get_loc(_col) for _col in _date_cols]
                    _arr[:, _pos] = np.select(
                        [_bal < 0, (_bal == 0) & (_out > 0), _out > 0, _bal == 0, _inn > 0],
                        ["color:#DC2626;font-weight:bold;background-color:#FEE2E2;",
                         "color:#B45309;font-weight:bold;background-color:#FEF3C7;",
                         "color:#1E3A8A;background-color:#EAF1FB;",
                         "color:#94A3B8;background-color:#F1F5F9;",
                         "color:#047857;background-color:#ECFDF5;"], default="")
                return pd.DataFrame(_arr, index=_df.index, columns=_df.columns)

            _sty = _disp.style.apply(_css_all, axis=None)
            _sty = _sty.map(lambda v: 'color:#B45309;font-weight:bold;background-color:#FEF3C7;' if isinstance(v,str) and v!="OK" else '', subset=["最速欠品日"])
            _sty = _sty.set_properties(subset=["カテゴリ", "製品名"], **{"color": "#000000", "font-weight": "700"})
            _sty = _sty.set_properties(subset=["現在庫", "30日出荷計"], **{"color": "#000000", "font-weight": "600"})
            try:
                _colcfg = {"カテゴリ": st.column_config.TextColumn("カテゴリ", pinned=True),
                           "製品名": st.column_config.TextColumn("製品名", pinned=True),
                           "現在庫": st.column_config.NumberColumn("現在庫", pinned=True),
                           "30日出荷計": st.column_config.NumberColumn("30日出荷計", pinned=True)}
            except TypeError:
                _colcfg = {}
            se = st.dataframe(_sty, use_container_width=True, hide_index=True, on_select="rerun", selection_mode="single-row", column_config=_colcfg)
            if se.selection.get("rows"): st.session_state.drill_product = idf.iloc[se.selection.get("rows")[0]]["製品名"]

            dp = st.session_state.drill_product
            if dp:
                st.markdown(f'<div class="drill-panel"><h4 style="margin:0;">📦 {fn(dp)} 詳細</h4></div>', unsafe_allow_html=True)
                if st.button("📑 内訳をポップアップで見る（出荷・製造予定の一覧）", key="v1_open_dialog"):
                    _show_breakdown_dialog(dp)
                oy = today - timedelta(days=365)
                ph = odf[(odf["製品名"]==dp)&(pd.to_datetime(odf["納品予定日"],errors='coerce')>=oy)&(pd.to_datetime(odf["納品予定日"],errors='coerce')<=today)].copy() if not odf.empty else pd.DataFrame()
                mh = mdf[(mdf["製品名"]==dp)&(pd.to_datetime(mdf["製造予定日"],errors='coerce')>=oy)&(pd.to_datetime(mdf["製造予定日"],errors='coerce')<=today)].copy() if not mdf.empty else pd.DataFrame()

                _adj_tags = ["【棚卸確定", "【不良廃棄】", "【在庫調整+】", "【在庫調整-】", "【在庫非反映】"]
                def _is_adjustment(note): return any(t in str(note) for t in _adj_tags)
                ph_real = ph[~ph["備考"].apply(_is_adjustment)] if not ph.empty else ph
                mh_real = mh[~mh["備考"].apply(_is_adjustment)] if not mh.empty else mh
                _n_adj = (ph["備考"].apply(_is_adjustment).sum() if not ph.empty else 0) + (mh["備考"].apply(_is_adjustment).sum() if not mh.empty else 0)

                def _adjustment_note(note, diff):
                    m = re.search(r"棚卸確定:(-?\d+)", str(note))
                    if m:
                        jissu = int(m.group(1))
                        _pm2 = re.search(r"出荷準備済:(\d{4}-\d{2}-\d{2})", str(note))
                        _pt = f"［{_pm2.group(1)}出荷分の準備済を除く］" if _pm2 else ""
                        if diff == 0: return f"📋 棚卸確認：実数{jissu:,}cs{_pt}（システム計算と一致・補正なし）"
                        return f"📋 棚卸補正：実数{jissu:,}cs{_pt}（システム計算との差分 {diff:+,}csを補正）"
                    if "【不良廃棄】" in str(note): return f"🗑️ 不良廃棄：{note}"
                    if "【在庫調整" in str(note): return f"🔧 手動在庫調整：{note}"
                    return str(note)

                def _daily_balance_walk(p, start_d, end_d):
                    bal = stock_asof(p, start_d)
                    cp = checkpoints.get(p)
                    _pmask = ae["製品名"] == p
                    out = {}
                    for d in pd.date_range(start_d, end_d):
                        day_ev = ae[_pmask & (ae["日付"] == d)]
                        if cp and cp["日付"] == d:
                            after = day_ev[_after_checkpoint_mask(day_ev, cp)]
                            bal = cp["実数"] + to_int(after["qty"].sum())
                        else:
                            if cp and d > cp["日付"]:
                                day_ev = day_ev[_after_checkpoint_mask(day_ev, cp)]
                            bal += to_int(day_ev["qty"].sum())
                            if d < today and bal < 0: bal = 0
                        out[d.normalize()] = bal
                    return out

                with st.expander("📜 実績（過去）＋ 📅 予定（今後）をまとめて確認", expanded=True):
                    tho = ph_real["ケース数"].apply(to_int).sum() if not ph_real.empty else 0
                    thm = mh_real["ケース数"].apply(to_int).sum() if not mh_real.empty else 0
                    _diff = thm - tho
                    if _diff > 0: _diff_lbl, _diff_val = "📈 製造超過(実績)", f"+{_diff:,} cs"
                    elif _diff < 0: _diff_lbl, _diff_val = "📉 出荷超過(実績)", f"{_diff:,} cs"
                    else: _diff_lbl, _diff_val = "⚖️ 均衡(実績)", "0 cs"
                    k1,k2,k3,k4 = st.columns(4)
                    k1.metric("出荷合計(実出荷・過去1年)",f"{tho:,} cs"); k2.metric("製造合計(実製造・過去1年)",f"{thm:,} cs")
                    k3.metric(_diff_lbl, _diff_val, help="製造合計－出荷合計の差です。マイナス(出荷超過)は期首在庫を取り崩して出荷した分や棚卸補正を含む場合があり、欠品や未出荷を意味するものではありません。")
                    k4.metric("現在庫",f"{cur_stock(dp):,} cs", help="本日すでに登録済みの出荷・製造分まで反映した、今この瞬間の在庫です。")
                    if _n_adj > 0:
                        st.caption(f"ℹ️ 上の合計には棚卸・在庫調整・不良廃棄などの補正（計{int(_n_adj)}件）は含めていません。下の一覧には区分を付けて含めて表示しています。")

                    pof = odf[(odf["製品名"]==dp)&(pd.to_datetime(odf["納品予定日"],errors='coerce')>=today)] if not odf.empty else pd.DataFrame()
                    pmf = mdf[(mdf["製品名"]==dp)&(pd.to_datetime(mdf["製造予定日"],errors='coerce')>=today)&(~mdf["備考"].fillna("").str.contains("【在庫非反映】"))] if not mdf.empty else pd.DataFrame()
                    dtl = []; ts = cs.get(dp,0)
                    for d2 in pd.date_range(today, today+timedelta(days=59)):
                        do = pof[safe_dt_date(pof["納品予定日"])==d2.date()] if not pof.empty else pd.DataFrame()
                        oq = to_int(do["ケース数"].sum()) if not do.empty else 0
                        _prep_q = 0
                        if not do.empty and checkpoints.get(dp, {}).get("準備済日") is not None:
                            _pm = do.apply(lambda _r: is_prepared_order(dp, _r["納品予定日"], _r.get("登録日時"), _r.get("備考","")), axis=1)
                            _prep_q = to_int(do[_pm]["ケース数"].sum()); oq = oq - _prep_q
                        cust = " / ".join(do["顧客名"].dropna().astype(str).unique()) if not do.empty else ""
                        if len(do) > 1: cust = f"{cust}（{len(do)}件合算）"
                        _notes = " / ".join(n for n in do["備考"].dropna().astype(str).unique() if n.strip()) if not do.empty and "備考" in do.columns else ""
                        _dest = cust if cust else "―"
                        if _notes: _dest = f"{_dest}　📝{_notes}"
                        if _prep_q: _dest = f"{_dest}　🧺出荷準備済{_prep_q}cs（棚卸に反映済）"
                        dm = pmf[safe_dt_date(pmf["製造予定日"])==d2.date()] if not pmf.empty else pd.DataFrame()
                        iq = to_int(dm["ケース数"].sum()) if not dm.empty else 0
                        if d2.normalize() == today: ts = cur_stock(dp)
                        else: ts += (iq-oq)
                        if iq>0 or oq>0 or _prep_q>0 or ts<0: dtl.append({"_dt":d2,"日付":format_date_jp(d2),"出荷先":_dest,"製造(入)":iq or "","出荷(出)":oq or "","予定在庫":ts})

                    _g_past_start = today - timedelta(days=30)
                    _g_bal = _daily_balance_walk(dp, _g_past_start, today - timedelta(days=1))
                    _g_dates, _g_bal_vals, _g_flow = [], [], []
                    for d3 in pd.date_range(_g_past_start, today - timedelta(days=1)):
                        _g_dates.append(format_date_jp(d3)); _g_bal_vals.append(_g_bal.get(d3.normalize(),0))
                        _dayo = ph[safe_dt_date(ph["納品予定日"])==d3.date()] if not ph.empty else pd.DataFrame()
                        _daym = mh[safe_dt_date(mh["製造予定日"])==d3.date()] if not mh.empty else pd.DataFrame()
                        _g_flow.append(to_int(_daym["ケース数"].apply(to_int).sum() if not _daym.empty else 0) - to_int(_dayo["ケース数"].apply(to_int).sum() if not _dayo.empty else 0))
                    _dtl30 = [d for d in dtl if d["_dt"] <= today + timedelta(days=30)]
                    if not (_dtl30 and _dtl30[0]["_dt"] == today):
                        _g_dates.append(format_date_jp(today)); _g_bal_vals.append(cur_stock(dp)); _g_flow.append(0)
                    for d in _dtl30:
                        _g_dates.append(d["日付"]); _g_bal_vals.append(d["予定在庫"]); _g_flow.append((d["製造(入)"] or 0) - (d["出荷(出)"] or 0))

                    if _g_dates:
                        fig = go.Figure()
                        fig.add_trace(go.Bar(x=_g_dates, y=_g_flow, name="製造(入)/出荷(出)", marker_color=["#10B981" if v>=0 else "#F43F5E" for v in _g_flow]))
                        fig.add_trace(go.Scatter(x=_g_dates, y=_g_bal_vals, name="在庫(実績/予定)", mode="lines+markers", line=dict(color="#2563EB",width=2.5)))
                        add_today_vline(fig, format_date_jp(today), color="#94A3B8", text="今日")
                        fig.update_layout(title="過去30日実績 〜 今後30日予定 在庫推移",barmode="relative",hovermode="x unified",margin=dict(l=10,r=10,t=30,b=10),height=280); st.plotly_chart(fig, use_container_width=True)

                    _period_opt = st.radio("表示する過去期間", ["過去30日","過去90日","過去1年"], horizontal=True, key=f"drill_period_{dp}", index=0)
                    _period_days = {"過去30日":30, "過去90日":90, "過去1年":365}[_period_opt]
                    _win_start = today - timedelta(days=_period_days)
                    ph_win = ph[pd.to_datetime(ph["納品予定日"],errors='coerce')>=_win_start] if not ph.empty else ph
                    mh_win = mh[pd.to_datetime(mh["製造予定日"],errors='coerce')>=_win_start] if not mh.empty else mh

                    _cp = checkpoints.get(dp)
                    _rows = []
                    if not ph_win.empty:
                        for _idx, r in ph_win.sort_values("納品予定日").iterrows():
                            _note = str(r.get("備考",""))
                            _diff_q = -to_int(r.get("ケース数",0))
                            _reg = pd.to_datetime(r.get("登録日時"), errors="coerce")
                            _is_cp_row = (_cp is not None) and (TANAOSHI_TAG in _note) and (pd.Timestamp(r["納品予定日"]).normalize()==pd.Timestamp(_cp["日付"]).normalize()) and (_reg==pd.to_datetime(_cp.get("登録日時"),errors="coerce"))
                            _prepd = is_prepared_order(dp, r["納品予定日"], _reg, _note)
                            _rows.append({"_dt": r["納品予定日"], "_reg": _reg, "_is_cp": _is_cp_row, "_prepped": _prepd, "日付": format_date_jp(r["納品予定日"]), "区分": "📊 補正" if _is_adjustment(_note) else ("🧺 出荷(準備済・棚卸に反映済)" if _prepd else "🚚 出荷(実績)"),
                                          "出荷先/備考": _adjustment_note(_note, _diff_q) if _is_adjustment(_note) else f'{r.get("顧客名","")} {_note}'.strip(),
                                          "数量(±)": _diff_q, "実績在庫": ""})
                    if not mh_win.empty:
                        for _idx, r in mh_win.sort_values("製造予定日").iterrows():
                            _note = str(r.get("備考",""))
                            _diff_q = to_int(r.get("ケース数",0))
                            _kubun = "📊 補正" if _is_adjustment(_note) else ("🏭 製造(在庫非反映)" if "【在庫非反映】" in _note else "🏭 製造(実績)")
                            _reg = pd.to_datetime(r.get("登録日時"), errors="coerce")
                            _is_cp_row = (_cp is not None) and (TANAOSHI_TAG in _note) and (pd.Timestamp(r["製造予定日"]).normalize()==pd.Timestamp(_cp["日付"]).normalize()) and (_reg==pd.to_datetime(_cp.get("登録日時"),errors="coerce"))
                            _rows.append({"_dt": r["製造予定日"], "_reg": _reg, "_is_cp": _is_cp_row, "日付": format_date_jp(r["製造予定日"]), "区分": _kubun,
                                          "出荷先/備考": _adjustment_note(_note, _diff_q) if _is_adjustment(_note) else _note,
                                          "数量(±)": _diff_q, "実績在庫": ""})
                    _rows.sort(key=lambda x: (x["_dt"], x["_reg"] if pd.notna(x["_reg"]) else pd.Timestamp.min))

                    _wbal = stock_asof(dp, _win_start); _wday = None; _synced_today = False; _cp_day = None
                    for _r in _rows:
                        _d = pd.Timestamp(_r["_dt"]).normalize()
                        if _r["_is_cp"]:
                            _wbal = _cp["実数"]; _wday = _d; _cp_day = _d; _r["実績在庫"] = _wbal
                            continue
                        if _cp_day is not None and _d == _cp_day:
                            _r["実績在庫"] = _wbal
                            continue
                        if _r.get("_prepped"):
                            _r["実績在庫"] = _wbal
                            continue
                        if _d == today and not _synced_today:
                            _wbal = cs.get(dp, 0); _synced_today = True
                        elif _wday is not None and _d != _wday and _wday < today and _wbal < 0:
                            _wbal = 0
                        _wday = _d
                        _wbal += to_int(_r["数量(±)"])
                        _r["実績在庫"] = _wbal

                    _past_rows = [r for r in _rows if pd.Timestamp(r["_dt"]).normalize() < today]
                    _today_rows = [r for r in _rows if pd.Timestamp(r["_dt"]).normalize() == today]
                    _today_marker = [{"_dt": today, "日付": f"── ↓ 本日 {format_date_jp(today)} の記録 ↓ ──", "区分": "現在庫", "出荷先/備考": "本日開始時点の在庫", "数量(±)": "", "実績在庫": f"{cs.get(dp,0):,}"}]
                    _future_rows = [{"_dt": d["_dt"], "日付": d["日付"], "区分": "📅 予定", "出荷先/備考": d["出荷先"], "数量(±)": (d["製造(入)"] or 0) - (d["出荷(出)"] or 0), "実績在庫": d["予定在庫"]} for d in dtl if d["_dt"] > today]
                    
                    _combined = _past_rows + _today_marker + _today_rows + _future_rows
                    if _combined:
                        _dtl_df = pd.DataFrame(_combined)[["日付","区分","出荷先/備考","数量(±)","実績在庫"]]
                        _isnum = lambda v: pd.api.types.is_number(v) and not pd.isna(v)
                        _neg = [bool(_isnum(v) and v < 0) for v in _dtl_df["実績在庫"]]
                        for _c in ("数量(±)", "実績在庫"):
                            _dtl_df[_c] = [f"{int(v):,}" if _isnum(v) else ("" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v)) for v in _dtl_df[_c]]
                        def _row_style(r):
                            if str(r["日付"]).startswith("── ↓ 本日"): return ['background-color:#E0F2FE;font-weight:900;color:#0369A1;']*len(r)
                            if "補正" in str(r["区分"]): return ['background-color:#F8FAFC;color:#64748B;']*len(r)
                            if _neg[r.name]: return ['color:#DC2626;font-weight:bold;']*len(r)
                            return ['']*len(r)
                        _today_row_idx = len(_past_rows)
                        _h = min(600, max(320, (_today_row_idx + 12) * 36))
                        st.dataframe(_dtl_df.style.apply(_row_style, axis=1), use_container_width=True, hide_index=True, height=_h)
                        st.caption("💡「表示する過去期間」を短くすると、本日の行までのスクロール量が少なくなります（初期値：過去30日）。")
                    else:
                        st.info("履歴・予定なし")
                st.markdown('</div>', unsafe_allow_html=True)

    elif _inv_tab == "t2":
        html = '<table class="sched-table"><tr><th style="width:130px;">日付</th><th style="width:38%;">🏭 製造 / リパック</th><th style="width:44%;">🚚 出荷 / 不良廃棄</th></tr>'
        _odf_dates = _nd_to_date(odf["納品予定日"]) if not odf.empty else pd.Series(dtype=object)
        _mdf_dates = _nd_to_date(mdf["製造予定日"]) if not mdf.empty else pd.Series(dtype=object)
        for i in range(7):
            d2 = today + timedelta(days=i); d2_date = d2.date(); mh=""; oh=""
            if not mdf.empty:
                for _,r in mdf[_mdf_dates == d2_date].iterrows():
                    bg,bc = ("#DBEAFE","#1E3A8A") if r.get("リパックフラグ") in [True,"TRUE"] else ("#F0FFF4","#10B981")
                    mh+=f'<div style="background:{bg};border-left:4px solid {bc};padding:6px;margin-bottom:4px;"><b>{fn(r["製品名"])}</b><span style="float:right;">{to_int(r.get("ケース数",0))}cs</span></div>'
            if not odf.empty:
                for _,r in odf[_odf_dates == d2_date].iterrows():
                    sod = fs.get(r["製品名"],{}).get(d2, cs.get(r["製品名"],0))
                    if r.get("荷姿チェック") in [True,"TRUE"]:
                        qh,bg,bc = f'<span style="text-decoration:line-through;">{to_int(r.get("ケース数",0))}cs ✅</span>',"#D1FAE5","#059669"
                    elif sod < 0:
                        qh,bg,bc = f'<span class="shortage-red">{to_int(r.get("ケース数",0))}cs ⚠️予定在庫:{sod}cs</span>',"#FEE2E2","#DC2626"
                    elif sod < to_int(r.get("ケース数",0)):
                        qh,bg,bc = f'<span style="color:#D97706;font-weight:900;">{to_int(r.get("ケース数",0))}cs ⚡予定在庫:{sod}cs</span>',"#FFFBEB","#D97706"
                    else:
                        qh,bg,bc = f'<span style="color:#1D4ED8;font-weight:900;">{to_int(r.get("ケース数",0))}cs ✓{sod}cs</span>',"#F0F7FF","#2563EB"
                    oh+=f'<div style="background:{bg};border-left:4px solid {bc};padding:6px;margin-bottom:4px;"><b>{r["顧客名"]}: {fn(r["製品名"])}</b><span style="float:right;">{qh}</span></div>'
            html+=f'<tr><td><b>{format_date_jp(d2)}</b></td><td>{mh or "なし"}</td><td>{oh or "なし"}</td></tr>'
        st.markdown(html+'</table>', unsafe_allow_html=True)

    elif _inv_tab == "t3":
        sec("🔍 製品別 詳細ビュー")
        cfd = st.pills("カテ詳細", CATS, default=CATS[0], label_visibility="collapsed"); c_det = cfd.split(" ",1)[1] if cfd else CATS[0].split(" ",1)[1]
        sc1, sc2 = st.columns([1.5,2.5]); s_d = sc1.text_input("🔍 検索", key="sd")
        p_d = [p for p in mst_u["製品名"].tolist() if s_d in p] if s_d else mst_u[mst_u["大カテゴリ"]==c_det]["製品名"].tolist() if not mst_u.empty else []
        sp = sc2.selectbox("製品", options=p_d, index=None, format_func=fn)
        if sp:
            oy = today-timedelta(days=365)
            poa = odf[(odf["製品名"]==sp)&(pd.to_datetime(odf["納品予定日"],errors='coerce')>=oy)&(pd.to_datetime(odf["納品予定日"],errors='coerce')<today)] if not odf.empty else pd.DataFrame()
            pma = mdf[(mdf["製品名"]==sp)&(pd.to_datetime(mdf["製造予定日"],errors='coerce')>=oy)&(pd.to_datetime(mdf["製造予定日"],errors='coerce')<today)] if not mdf.empty else pd.DataFrame()
            k1,k2,k3,k4 = st.columns(4); k1.metric("現在庫",f"{cur_stock(sp):,} cs", help="本日すでに登録済みの出荷・製造分まで反映した、今この瞬間の在庫です。"); k2.metric("過去1年 出荷",f"{poa['ケース数'].apply(to_int).sum() if not poa.empty else 0:,} cs"); k3.metric("過去1年 製造",f"{pma['ケース数'].apply(to_int).sum() if not pma.empty else 0:,} cs"); k4.metric("7日以内 欠品日数",f"{sum(1 for d in pd.date_range(today,today+timedelta(days=7)) if fs.get(sp,{}).get(d,0)<0)} 日")
            _dv_nav = st.radio(
                "詳細表示メニュー", ["📜 履歴", "📅 予定", "📈 月次グラフ"],
                horizontal=True, key="dv_nav_radio", label_visibility="collapsed"
            )
            st.write("")
            if _dv_nav == "📜 履歴":
                with st.expander("➕ 過去の製造実績を登録（在庫非反映）", expanded=False):
                    h1,h2,h3 = st.columns([1,1,2]); hd = h1.date_input("日", value=today-timedelta(days=1)); hq = h2.number_input("数", min_value=1, step=1); hr = h3.text_input("備考", placeholder="過去実績")
                    if st.button("💾 登録（非反映）"): app_sync("manufactures", pd.DataFrame([{"ID":new_id(),"製造予定日":pd.to_datetime(hd),"大カテゴリ":c_det,"製品名":sp,"ケース数":to_int(hq),"リパックフラグ":False,"備考":f"【在庫非反映】 {hr}".strip(),"登録日時":datetime.now(JST).replace(tzinfo=None)}])); st.rerun()
                tc1, tc2 = st.columns(2)
                with tc1:
                    st.markdown('<div style="font-weight:800;color:#DC2626;border-left:4px solid #DC2626;padding-left:8px;">🚚 出荷履歴</div>', unsafe_allow_html=True)
                    if not poa.empty: st.dataframe(poa.assign(日付=poa["納品予定日"].apply(format_date_jp))[["日付","顧客名","ケース数","備考"]].sort_values("日付",ascending=False), hide_index=True)
                with tc2:
                    st.markdown('<div style="font-weight:800;color:#059669;border-left:4px solid #059669;padding-left:8px;">🏭 製造履歴</div>', unsafe_allow_html=True)
                    if not pma.empty: st.dataframe(pma.assign(日付=pma["製造予定日"].apply(format_date_jp))[["日付","ケース数","備考"]].sort_values("日付",ascending=False).style.apply(lambda r: ["background:#F8FAFC;color:#64748B;"]*len(r) if "【在庫非反映】" in str(r.get("備考","")) else [""]*len(r), axis=1), hide_index=True)

            elif _dv_nav == "📅 予定":
                st.markdown('<div class="section-title">📅 今後60日間スケジュール</div>', unsafe_allow_html=True)
                pof = odf[(odf["製品名"]==sp)&(pd.to_datetime(odf["納品予定日"],errors='coerce')>=pd.Timestamp(today))&(odf["不良廃棄フラグ"]==False)] if not odf.empty else pd.DataFrame()
                vm3 = mdf[~mdf["備考"].fillna("").str.contains("【在庫非反映】")] if not mdf.empty else pd.DataFrame()
                pmf = vm3[(vm3["製品名"]==sp)&(pd.to_datetime(vm3["製造予定日"],errors='coerce')>=pd.Timestamp(today))] if not vm3.empty else pd.DataFrame()
                fk1,fk2,fk3,fk4 = st.columns(4)
                fk1.metric("現在庫", f"{cur_stock(sp):,} cs", help="本日すでに登録済みの出荷・製造分まで反映した、今この瞬間の在庫です。")
                fk2.metric("今後60日 出荷予定", f"{pof['ケース数'].apply(to_int).sum() if not pof.empty else 0:,} cs")
                fk3.metric("今後60日 製造予定", f"{pmf['ケース数'].apply(to_int).sum() if not pmf.empty else 0:,} cs")
                fk4.metric("7日以内欠品", f"{sum(1 for d in pd.date_range(today,today+timedelta(days=7)) if fs.get(sp,{}).get(d,0)<0)} 日", delta_color="inverse")

                dtl = []; ts2_ = cs.get(sp,0)
                for d2 in pd.date_range(today, today+timedelta(days=59)):
                    do2 = pof[safe_dt_date(pof["納品予定日"])==d2.date()] if not pof.empty else pd.DataFrame()
                    oq2 = to_int(do2["ケース数"].sum()) if not do2.empty else 0
                    dm2 = pmf[safe_dt_date(pmf["製造予定日"])==d2.date()] if not pmf.empty else pd.DataFrame()
                    iq2 = to_int(dm2["ケース数"].sum()) if not dm2.empty else 0
                    if d2.normalize() == today: ts2_ = cur_stock(sp)
                    else: ts2_ += (iq2 - oq2)
                    if iq2>0 or oq2>0 or ts2_<0:
                        cust = " / ".join(do2["顧客名"].dropna().astype(str).unique()) if not do2.empty else ""
                        if len(do2) > 1: cust = f"{cust}（{len(do2)}件合算）"
                        dtl.append({"日付":format_date_jp(d2),"顧客":cust,"製造(入)":iq2 or "","出荷(出)":oq2 or "","予定在庫":ts2_})

                if dtl:
                    dfd = pd.DataFrame(dtl)
                    fig_dtf = go.Figure()
                    fig_dtf.add_trace(go.Bar(x=dfd["日付"],y=[r["製造(入)"] if r["製造(入)"]!="" else 0 for _,r in dfd.iterrows()],name="製造",marker_color="#10B981"))
                    fig_dtf.add_trace(go.Bar(x=dfd["日付"],y=[-(r["出荷(出)"] if r["出荷(出)"]!="" else 0) for _,r in dfd.iterrows()],name="出荷",marker_color="#F43F5E"))
                    fig_dtf.add_trace(go.Scatter(x=dfd["日付"],y=dfd["予定在庫"],name="予定在庫",mode="lines+markers",line=dict(color="#2563EB",width=2.5)))
                    fig_dtf.add_hline(y=0,line_dash="dot",line_color="#DC2626",annotation_text="在庫ゼロ")
                    fig_dtf.update_layout(barmode="relative",hovermode="x unified",margin=dict(l=10,r=10,t=30,b=10),height=320,plot_bgcolor="white")
                    st.plotly_chart(fig_dtf, use_container_width=True)
                    _dfd_show = dfd.copy()
                    for _c in ("製造(入)", "出荷(出)"):
                        _dfd_show[_c] = ["" if v == "" or v is None else f"{int(v):,}" for v in _dfd_show[_c]]
                    st.dataframe(_dfd_show.style.map(lambda v: 'color:#DC2626;font-weight:900;background-color:#FEE2E2;' if isinstance(v,(int,float)) and v<0 else '', subset=["予定在庫"]), hide_index=True, use_container_width=True)
                else: st.info("今後60日間の出荷・製造予定はありません。")

                if not pof.empty:
                    st.markdown('<div class="section-title">📋 出荷予定一覧</div>', unsafe_allow_html=True)
                    pof_disp = pof.copy()
                    pof_disp["納品予定日"] = pof_disp["納品予定日"].apply(format_date_jp)
                    pof_disp["在庫状況"] = pof_disp.apply(lambda r: (f"❌ 欠品 ({fs.get(sp,{}).get(pd.Timestamp(str(r.get('納品予定日',''))).normalize() if pd.notnull(r.get('納品予定日')) else pd.Timestamp(today), 0)})" if fs.get(sp,{}).get(pd.Timestamp(today),0) < 0 else "✅ OK"), axis=1)
                    st.dataframe(pof_disp[["納品予定日","顧客名","ケース数","在庫状況","備考"]].sort_values("納品予定日"), hide_index=True, use_container_width=True)
            elif _dv_nav == "📈 月次グラフ":
                gr = []
                if not poa.empty:
                    po_m = poa.copy(); po_m["年月"] = pd.to_datetime(po_m["納品予定日"],errors='coerce').dt.to_period("M").astype(str)
                    for ym, g in po_m.groupby("年月"): gr.append({"年月": ym, "種別": "出荷(実績)", "ケース数": g["ケース数"].apply(to_int).sum()})
                if not pma.empty:
                    pm_m = pma.copy(); pm_m["年月"] = pd.to_datetime(pm_m["製造予定日"],errors='coerce').dt.to_period("M").astype(str)
                    for ym, g in pm_m.groupby("年月"): gr.append({"年月": ym, "種別": "製造(実績)", "ケース数": g["ケース数"].apply(to_int).sum()})
                fo = odf[(odf["製品名"]==sp)&(pd.to_datetime(odf["納品予定日"],errors='coerce')>=today)] if not odf.empty else pd.DataFrame()
                vm3 = mdf[~mdf["備考"].fillna("").str.contains("【在庫非反映】")] if not mdf.empty else pd.DataFrame()
                fm = vm3[(vm3["製品名"]==sp)&(pd.to_datetime(vm3["製造予定日"],errors='coerce')>=today)] if not vm3.empty else pd.DataFrame()
                if not fo.empty:
                    fom = fo.copy(); fom["年月"] = pd.to_datetime(fom["納品予定日"],errors='coerce').dt.to_period("M").astype(str)
                    for ym, g in fom.groupby("年月"): gr.append({"年月": ym, "種別": "出荷(予定)", "ケース数": g["ケース数"].apply(to_int).sum()})
                if not fm.empty:
                    fmm = fm.copy(); fmm["年月"] = pd.to_datetime(fmm["製造予定日"],errors='coerce').dt.to_period("M").astype(str)
                    for ym, g in fmm.groupby("年月"): gr.append({"年月": ym, "種別": "製造(予定)", "ケース数": g["ケース数"].apply(to_int).sum()})
                if gr:
                    dg = pd.DataFrame(gr).sort_values("年月")
                    fig = px.bar(dg, x="年月", y="ケース数", color="種別", barmode="group", color_discrete_map={"出荷(実績)":"#F43F5E","出荷(予定)":"#FCA5A5","製造(実績)":"#10B981","製造(予定)":"#6EE7B7"}, title=f"【{sp}】 月次 製造・出荷量 / 今月: {today.strftime('%Y-%m')}")
                    st.plotly_chart(fig, use_container_width=True)

    elif _inv_tab == "t4":
        sec("👤 顧客別 今後の予定")
        cl = sorted(odf[odf["顧客名"].astype(str).str.strip()!=""]["顧客名"].unique().tolist()) if not odf.empty else []
        sc1c,sc2c = st.columns([1.5,2.5]); sc_c = sc1c.text_input("🔍 顧客検索"); sl_c = sc2c.selectbox("顧客", options=[c for c in cl if sc_c in c] if sc_c else cl, index=None)
        if sl_c:
            co = odf[(odf["顧客名"]==sl_c)&(pd.to_datetime(odf["納品予定日"],errors='coerce')>=today)].copy()
            if co.empty: st.info("予定なし")
            else:
                co=co.sort_values("納品予定日"); co["在庫状況"]=co.apply(lambda r: f"❌ 欠品 ({fs.get(r['製品名'],{}).get(pd.Timestamp(r['納品予定日']).normalize(),0)})" if fs.get(r['製品名'],{}).get(pd.Timestamp(r['納品予定日']).normalize(),0)<0 else "✅ OK",axis=1)
                co["納品予定日"]=co["納品予定日"].apply(format_date_jp)
                st.dataframe(co[["納品予定日","製品名","ケース数","在庫状況","備考"]].style.map(lambda v: 'color:#DC2626;font-weight:bold;background-color:#FEE2E2;' if "❌" in str(v) else '', subset=["在庫状況"]), hide_index=True)

    elif _inv_tab == "t5":
        st.markdown('<div class="section-title">📋 製品 棚卸入力</div>', unsafe_allow_html=True)
        st.markdown("""<div class="info-tip">💡 実際に数えた在庫数を入力すると、その日の営業終了時の実数を新しい基準点として登録します。以後の在庫計算は棚卸日以前の履歴を参照せず、この実数からの増減だけで計算されます（マスタの「初期在庫数」は変更しません）。<br><b>おすすめ運用：</b>その日の出荷・製造がすべて終わり、翌営業日の出荷準備まで済ませた後に数え、「出荷準備済みの分を除いて数える」で入力します。準備分が足りない製品はマイナスで入力してください。</div>""", unsafe_allow_html=True)
        
        _t5_msg_area = st.container()

        inv_d = st.date_input("📅 棚卸日", value=jst_today(), key="inv_date")
        inv_cat_full = st.pills("カテゴリ", CATS, default=CATS[0], label_visibility="collapsed", key="inv_cat")
        inv_cat = inv_cat_full.split(" ",1)[1] if inv_cat_full else CATS[0].split(" ",1)[1]
        ic1, ic2 = st.columns([1.5, 2.5])
        inv_s = ic1.text_input("🔍 検索", key="inv_search")
        inv_f = [p for p in mst_fc["製品名"].tolist() if inv_s in p] if inv_s else (mst_fc[mst_fc["大カテゴリ"]==inv_cat]["製品名"].tolist() if not mst_fc.empty else [])
        sel_p = ic2.selectbox("📦 製品を選択", options=inv_f, index=None, key="inv_prod", format_func=fn)
        if sel_p:
            _us = unit_short(sel_p)
            _inv_ts = pd.Timestamp(inv_d).normalize()
            _start_cs = stock_asof(sel_p, inv_d)
            _end_cs = stock_asof(sel_p, _inv_ts + timedelta(days=1))
            st.markdown(f'<div class="info-card">{format_date_jp(_inv_ts)} 営業終了時点の計算上の在庫：<b style="font-size:18px;">{_end_cs:,} {_us}</b>　<span style="font-size:12px;color:#64748B;">（朝の在庫 {_start_cs:,} ＋ 当日の出荷・製造を反映）</span></div>', unsafe_allow_html=True)

            _mode = st.radio("🧺 明日以降の出荷準備の扱い", ["📦 出荷準備済みの分を除いて数える（推奨）", "📋 出荷準備分も含めて数える（現物すべて）"], key="inv_mode",
                             help="推奨：夕方に翌営業日の出荷準備（ピッキング）まで終えたあとで棚卸をする運用。準備済みの現物は数えず、足りない分はマイナスで入力できます。")
            _prep_mode = _mode.startswith("📦")

            _prep_date = None; _prep_q = 0
            if _prep_mode:
                _ovalid = odf[(odf["日付未定フラグ"] == False)] if (not odf.empty and "日付未定フラグ" in odf.columns) else odf
                if not _ovalid.empty:
                    _ovalid = _ovalid[~_ovalid["備考"].fillna("").str.contains("【在庫調整|【不良廃棄】|【棚卸確定")]
                    _od = pd.to_datetime(_ovalid["納品予定日"], errors="coerce").dt.normalize()
                    _later = _od[_od > _inv_ts].dropna()
                    _auto_next = _later.min().date() if len(_later) else None
                else:
                    _auto_next = None
                if _auto_next is None:
                    st.markdown('<div class="info-tip">ℹ️ 棚卸日より後の出荷予定が登録されていないため、除外する出荷準備分はありません（実数をそのまま入力してください）。</div>', unsafe_allow_html=True)
                else:
                    _pd_in = st.date_input("🚚 出荷準備を済ませた出荷日（自動：次に出荷がある日）", value=_auto_next, min_value=(_inv_ts + timedelta(days=1)).date(), key=f"inv_prep_date_{_inv_ts.date()}")
                    _prep_date = pd.Timestamp(_pd_in).normalize()
                    _po = odf[(odf["製品名"] == sel_p)]
                    if not _po.empty:
                        _po = _po[(pd.to_datetime(_po["納品予定日"], errors="coerce").dt.normalize() > _inv_ts) & (pd.to_datetime(_po["納品予定日"], errors="coerce").dt.normalize() <= _prep_date)]
                        _po = _po[~_po["備考"].fillna("").str.contains("【在庫調整|【不良廃棄】|【棚卸確定")]
                        _prep_q = to_int(_po["ケース数"].apply(to_int).sum())
                    st.markdown(f'<div class="info-card yellow" style="background:#FFFBEB;">🧺 {format_date_jp(_prep_date)} までの出荷指示（この製品）：<b>{_prep_q:,} {_us}</b>　→ 準備済みとして<b>棚卸の数から除いて</b>数えます。</div>', unsafe_allow_html=True)
            _same_cp = checkpoints.get(sel_p)
            _same_day_cp = bool(_same_cp) and pd.Timestamp(_same_cp["日付"]).normalize() == _inv_ts
            _expected = _end_cs - (_prep_q if (_prep_mode and not _same_day_cp) else 0)
            if _same_day_cp:
                st.markdown(f'<div class="info-tip">ℹ️ この製品は同じ日にすでに棚卸済み（実数 {_same_cp["実数"]:,} {_us}）です。再登録すると最後の棚卸が有効になります。予想値は前回の棚卸値を基準にしています。</div>', unsafe_allow_html=True)
            if _prep_mode:
                st.markdown(f'<div class="info-card">🎯 システム上の予想値（数える数）：<b style="font-size:18px;">{_expected:,} {_us}</b>　<span style="font-size:12px;color:#64748B;">＝ {_end_cs:,} － 出荷準備済み {_prep_q:,}</span></div>', unsafe_allow_html=True)
                st.markdown('<div class="info-tip">💡 <b>マイナスも入力できます。</b>例：現物3ケース・翌日の出荷指示4ケースで4ケース分を準備済みなら、準備後の在庫は <b>－1</b>（＝1ケース不足）と入力します。この不足は在庫予測に欠品として表示され、製造登録すると解消されます。</div>', unsafe_allow_html=True)
            else:
                st.markdown('<div class="info-tip">💡 このモードでは「棚卸日の現物すべて」を数え、翌日以降の出荷は通常どおり在庫から差し引かれます。翌営業日の出荷準備を先に終えた場合は、上の「除いて数える」を選んでください。</div>', unsafe_allow_html=True)

            actual_q = st.number_input(f"実際に数えた在庫数（{unit_long(sel_p)}）", min_value=(None if _prep_mode else 0), step=1, value=None, key="inv_qty")
            inv_note = st.text_input("📝 備考", key="inv_note")
            if actual_q is not None:
                _diff = to_int(actual_q) - _expected
                if _diff == 0:
                    st.markdown('<div class="ok-banner">✅ システムの予想値と一致しています（登録するとこの日を新しい基準点として確定します）</div>', unsafe_allow_html=True)
                else:
                    _dcolor = "#059669" if _diff > 0 else "#DC2626"
                    st.markdown(f'<div class="info-card" style="border-left-color:{_dcolor};">差分：<b style="color:{_dcolor};">{_diff:+,} {_us}</b>　（予想 {_expected:,} → 実数 {to_int(actual_q):,}）</div>', unsafe_allow_html=True)
                if _prep_mode and to_int(actual_q) < 0:
                    st.markdown(f'<div class="info-card red" style="background:#FEF2F2;">🚨 準備済みの出荷に対して <b>{abs(to_int(actual_q)):,} {_us} 不足</b>として登録されます。</div>', unsafe_allow_html=True)

            if st.button("✅ 棚卸を確定（この時点にリセット）", type="primary", use_container_width=True, key="inv_submit"):
                if actual_q is None:
                    flash("error", "⚠️ 実棚卸数を入力してください")
                    st.rerun()
                elif (not _prep_mode) and to_int(actual_q) < 0:
                    flash("error", "⚠️ 「準備分も含めて数える」モードでは、マイナスは入力できません。")
                    st.rerun()
                else:
                    _diff = to_int(actual_q) - _expected
                    nid = new_id()
                    _cat = mst_fc[mst_fc["製品名"] == sel_p]["大カテゴリ"].iloc[0] if (not mst_fc.empty and sel_p in mst_fc["製品名"].values) else "その他"
                    _prep_tag = f"【出荷準備済:{_prep_date.strftime('%Y-%m-%d')}】" if (_prep_mode and _prep_date is not None) else ""
                    _tag = f"【棚卸確定:{to_int(actual_q)}】{_prep_tag}{inv_note}".strip()
                    if _diff >= 0:
                        app_sync("manufactures", pd.DataFrame([{
                            "ID": nid, "製造予定日": pd.to_datetime(inv_d),
                            "大カテゴリ": _cat, "製品名": sel_p, "ケース数": _diff,
                            "リパックフラグ": False, "備考": _tag,
                            "登録日時": datetime.now(JST).replace(tzinfo=None),
                        }]))
                    else:
                        app_sync("orders", pd.DataFrame([{
                            "ID": nid, "納品予定日": pd.to_datetime(inv_d),
                            "顧客名": "在庫調整（棚卸）", "大カテゴリ": _cat, "製品名": sel_p,
                            "ケース数": abs(_diff), "運送会社": "",
                            "備考": _tag, "荷姿チェック": False, "発送備考": "",
                            "不良廃棄フラグ": False, "日付未定フラグ": False,
                            "登録日時": datetime.now(JST).replace(tzinfo=None),
                        }]))
                    _pm_msg = f"（{format_date_jp(_prep_date)} 分の出荷準備 {_prep_q:,} {_us} は反映済みとして扱います）" if _prep_tag else ""
                    flash("success", f"✅【{sel_p}】{format_date_jp(_inv_ts)} の棚卸を {to_int(actual_q):,} {_us} で確定しました（予想 {_expected:,} → {to_int(actual_q):,}）。{_pm_msg}")
                    st.rerun()
        
        with _t5_msg_area:
            show_flash_inline()

        st.markdown('<div class="section-title">📜 棚卸 履歴</div>', unsafe_allow_html=True)
        _adj_o = odf[odf["備考"].fillna("").str.contains(re.escape(TANAOSHI_TAG))] if not odf.empty else pd.DataFrame()
        _adj_m = mdf[mdf["備考"].fillna("").str.contains(re.escape(TANAOSHI_TAG))] if not mdf.empty else pd.DataFrame()
        _hist_rows = []
        if not _adj_o.empty:
            for _, r in _adj_o.iterrows():
                _hist_rows.append({"ID": r.get("ID",""), "_sheet": "orders", "日付": format_date_jp(r.get("納品予定日")), "製品名": r.get("製品名", ""), "差分": -to_int(r.get("ケース数", 0)), "備考": r.get("備考", ""), "登録日時": r.get("登録日時", "")})
        if not _adj_m.empty:
            for _, r in _adj_m.iterrows():
                _hist_rows.append({"ID": r.get("ID",""), "_sheet": "manufactures", "日付": format_date_jp(r.get("製造予定日")), "製品名": r.get("製品名", ""), "差分": to_int(r.get("ケース数", 0)), "備考": r.get("備考", ""), "登録日時": r.get("登録日時", "")})
        if _hist_rows:
            _hist_df = pd.DataFrame(_hist_rows).sort_values("登録日時", ascending=False).reset_index(drop=True)
            _hist_df["登録日時(表示)"] = pd.to_datetime(_hist_df["登録日時"], errors="coerce").dt.strftime("%Y/%m/%d %H:%M").fillna("")
            st.markdown('<div class="info-tip">💡 誤って登録した棚卸確定は、行を選択して削除（🗑️）し「🗑️ 選択した棚卸確定を削除」を押すと取り消せます。取り消すと、その棚卸確定が無かった状態で以後の在庫計算がやり直されます。この表からの行の追加はできません（追加しても保存されません）。</div>', unsafe_allow_html=True)
            _hist_ed = st.data_editor(_hist_df[["ID","_sheet","登録日時(表示)","日付","製品名","差分","備考"]], num_rows="dynamic", hide_index=True, use_container_width=True, height=300,
                column_config={"ID":None,"_sheet":None,"登録日時(表示)":st.column_config.TextColumn("登録日時",disabled=True),"日付":st.column_config.TextColumn(disabled=True),"製品名":st.column_config.TextColumn(disabled=True),"差分":st.column_config.NumberColumn(disabled=True),"備考":st.column_config.TextColumn(disabled=True)}, key="tanaoshi_hist_ed")
            _th_msg_area = st.container()
            if st.button("🗑️ 選択した棚卸確定を削除", key="btn_del_tanaoshi"):
                _remaining_ids = set(_hist_ed["ID"].tolist())
                _deleted = _hist_df[~_hist_df["ID"].isin(_remaining_ids)]
                if _deleted.empty:
                    flash("info", "ℹ️ 削除対象がありません。表の行を削除（🗑️）してから押してください。")
                    st.rerun()
                else:
                    _del_o_ids = set(_deleted[_deleted["_sheet"]=="orders"]["ID"].tolist())
                    _del_m_ids = set(_deleted[_deleted["_sheet"]=="manufactures"]["ID"].tolist())
                    if _del_o_ids:
                        save_sync("orders", odf[~odf["ID"].isin(_del_o_ids)])
                    if _del_m_ids:
                        save_sync("manufactures", mdf[~mdf["ID"].isin(_del_m_ids)])
                    flash("success", f"✅ 棚卸確定を{len(_deleted)}件削除しました。以後の在庫計算に反映されます。")
                    st.rerun()
            with _th_msg_area:
                show_flash_inline()
        else:
            st.info("棚卸調整の履歴はまだありません。")
            # ─────────────────────────────────────────────
# ⭐ 特注・チャータースケジュール
# ─────────────────────────────────────────────
elif pg == "⭐ 特注・チャータースケジュール":
    page_header("⭐ 特注・チャータースケジュール")

    @st.dialog("📅 日別スケジュール・ラベル一括管理", width="large")
    def _open_cal_day_dialog(day_label, items_list):
        st.markdown(f"**{day_label} の予定・ラベル一覧（全{len(items_list)}件）**")
        lbl_items = [x for x in items_list if x["要"]]
        non_lbl_items = [x for x in items_list if not x["要"]]

        if lbl_items:
            st.markdown("##### 🏷️ ラベル対象（チェックを変更して下の保存ボタンを押してください）")
            _dl_rows = []
            for x in lbl_items:
                _dl_rows.append({
                    "ID": str(x["id"]),
                    "発行済": bool(x["済"]),
                    "顧客名": x["顧客"],
                    "製品名": x["製品"],
                    "数量": f"{x['数']:,}{unit_long(x['製品'])}",
                    "種別": x["種別"] or "ラベル要",
                    "在庫": "❌ 不足" if x["欠品"] else "OK",
                    "ラベルメモ": x["メモ"],
                    "備考": x["備考"],
                })
            _dl_df = pd.DataFrame(_dl_rows)
            _dl_ed = st.data_editor(
                _dl_df,
                hide_index=True,
                use_container_width=True,
                disabled=["ID", "顧客名", "製品名", "数量", "種別", "在庫", "ラベルメモ", "備考"],
                column_config={
                    "ID": None,
                    "発行済": st.column_config.CheckboxColumn("発行済✅", width="small"),
                    "在庫": st.column_config.TextColumn(width="small"),
                },
                height=min(420, 48 + 36 * len(_dl_df)),
                key=f"cal_dlg_ed_{day_label}_{_sig([x['id'] for x in lbl_items])}",
            )
            _c_sv1, _c_sv2, _c_sv3 = st.columns([2, 2, 1])
            if _c_sv1.button("💾 チェックの変更を保存", type="primary", use_container_width=True, key=f"cal_dlg_save_{day_label}"):
                _chg = {}
                for _i in range(len(_dl_df)):
                    _b = bool(_dl_df.iloc[_i]["発行済"])
                    _a = bool(_dl_ed.iloc[_i]["発行済"])
                    if _b != _a:
                        _chg[str(_dl_df.iloc[_i]["ID"])] = _a
                if not _chg:
                    st.info("変更はありません。")
                else:
                    ok, res = batch_toggle_label_issued(_chg)
                    if ok:
                        flash("success", f"✅ {res}件のラベル状態を保存しました。")
                        st.rerun()
                    else:
                        st.error(f"⚠️ {res}")
            if _c_sv2.button("✅ この日の未発行をすべて発行済にする", use_container_width=True, key=f"cal_dlg_all_{day_label}", disabled=all(x["済"] for x in lbl_items)):
                _all_chg = {str(x["id"]): True for x in lbl_items if not x["済"]}
                ok, res = batch_toggle_label_issued(_all_chg)
                if ok:
                    flash("success", f"✅ {len(_all_chg)}件をすべて発行済にしました。")
                    st.rerun()
                else:
                    st.error(f"⚠️ {res}")
            if _c_sv3.button("閉じる", use_container_width=True, key=f"cal_dlg_close1_{day_label}"):
                st.rerun()
        else:
            if st.button("閉じる", key=f"cal_dlg_close2_{day_label}"):
                st.rerun()

        if non_lbl_items:
            st.markdown("##### ⭐🚌 特注・チャーター（ラベル対象外）")
            _nl_df = pd.DataFrame([{
                "種別": x["種別"] or "特注",
                "顧客名": x["顧客"],
                "製品名": x["製品"],
                "数量": f"{x['数']:,}{unit_long(x['製品'])}",
                "在庫": "❌ 不足" if x["欠品"] else "OK",
                "備考": x["備考"],
            } for x in non_lbl_items])
            st.dataframe(_nl_df, hide_index=True, use_container_width=True)

    def _cal_toggle_label(order_id, new_value, name):
        ok, msg = toggle_label_issued(order_id, new_value)
        if ok: flash("success", f'✅ ラベルを{"発行済にしました" if new_value else "未発行に戻しました"}：{name}')
        else: flash("error", f"⚠️ {msg}")
        refresh_if_stale(180)

    @st.fragment
    def _render_special_schedule_page():
        _LBL_CTX.clear(); _LBL_ALERT.clear()
        show_flash_inline()
        odf_sp = st.session_state.get("orders_df", odf)
        sp_s_cur = st.session_state.get("special_schedule_df", sp_s)
        _mst_cur = st.session_state.get("master_df", mst)
        mst_u_cur = _mst_cur[_mst_cur["製品名"].astype(str).str.strip() != ""].drop_duplicates(subset=["製品名"]) if isinstance(_mst_cur, pd.DataFrame) and not _mst_cur.empty else pd.DataFrame()

        _al_now = label_alert_df()
        _n_al = len(_al_now)
        _lbl_tab_title = f"🏷️ ラベル未発行 ({_n_al}件)" if _n_al > 0 else "🏷️ ラベル一覧・消込"

        _sp_tab = render_tabs("sp_tab", [
            ("list", "📋 一覧"),
            ("prod", "📅 製品別スケジュール"),
            ("edit", "✏️ 編集・保存"),
            ("cal", "🗓️ 月間スケジュール"),
            ("unissued", _lbl_tab_title),
        ])

        def _get_spo():
            _mst_sp = mst_u_cur[["製品名","特注フラグ","チャーターフラグ"]].copy() if not mst_u_cur.empty and "特注フラグ" in mst_u_cur.columns else pd.DataFrame(columns=["製品名","特注フラグ","チャーターフラグ"])
            _mst_sp_prods = set(_mst_sp[(_mst_sp["特注フラグ"]==True)|(_mst_sp["チャーターフラグ"]==True)]["製品名"].tolist()) if not _mst_sp.empty else set()
            spo_text = odf_sp[odf_sp["備考"].apply(is_special_order)].copy() if not odf_sp.empty else pd.DataFrame()
            spo_mst = odf_sp[odf_sp["製品名"].isin(_mst_sp_prods)].copy() if not odf_sp.empty and _mst_sp_prods else pd.DataFrame()
            _res = pd.concat([spo_text, spo_mst], ignore_index=True).drop_duplicates(subset="ID") if not spo_text.empty or not spo_mst.empty else pd.DataFrame()
            if not _res.empty and "ケース数" in _res.columns:
                _res["ケース数"] = _res["ケース数"].apply(to_int)
            if not _res.empty:
                _txt = _res["備考"].fillna("").astype(str)
                _has_t = _txt.str.contains("特注", regex=False); _has_c = _txt.str.contains("チャーター便", regex=False)
                if not _mst_sp.empty:
                    _fl = _mst_sp.set_index("製品名")
                    _none = ~_has_t & ~_has_c
                    _has_t = _has_t | (_none & _res["製品名"].isin(_fl.index[_fl["特注フラグ"] == True]))
                    _has_c = _has_c | (_none & _res["製品名"].isin(_fl.index[_fl["チャーターフラグ"] == True]))
                _res["種別"] = np.select([_has_t & _has_c, _has_c], ["特注+チャーター便", "チャーター便"], default="特注")
            return _res

        def _stock_status(pn, d):
            if pd.isnull(d): return "―"
            v = fs.get(pn, {}).get(pd.Timestamp(d).normalize(), 0)
            return f"❌ 欠品 ({v:,})" if v < 0 else "✅ OK"

        if _sp_tab == "list":
            spo = _get_spo()
            if spo.empty: st.info("なし")
            else:
                st.markdown('<div class="info-tip">💡 受注時に「特注」「チャーター便」と登録されたもの、または製品マスタで⭐特注品／🚌チャーター品に設定されている製品の受注を、登録日時に関わらず自動的に表示しています。在庫状況は、その出荷予定日時点の予測在庫（この先の他の受注・製造もすべて加味した数字）で判定しています。</div>', unsafe_allow_html=True)
                spo["出荷予定日"] = spo["納品予定日"].apply(format_date_jp)
                spo["在庫状況"] = spo.apply(lambda r: _stock_status(r["製品名"], r.get("納品予定日")), axis=1)
                _cl1 = sorted(spo["顧客名"].astype(str).str.strip().replace("", np.nan).dropna().unique().tolist())
                fcol1, fcol2 = st.columns([3, 2])
                with fcol1:
                    _sel_cust1 = st.multiselect("👤 顧客で絞り込み（複数選択可・未選択＝全顧客）", options=_cl1, key="ts1_cust_filter")
                spo_f = spo if not _sel_cust1 else spo[spo["顧客名"].astype(str).str.strip().isin(_sel_cust1)]
                sc = [c for c in ["種別","顧客名","出荷予定日","製品名","ケース数","在庫状況","備考"] if c in spo_f.columns]
                with fcol2:
                    st.write("")
                    _fname1 = "_".join(_sel_cust1) if _sel_cust1 else "全顧客"
                    excel_or_csv_download(spo_f[sc], f"特注チャータースケジュール_{_fname1}_{jst_today()}", sheet_name="特注チャーター一覧", key="ts1_csv_dl")
                if spo_f.empty:
                    st.info("該当する予定はありません。")
                else:
                    def _sty1(r):
                        if "❌" in str(r.get("在庫状況","")): return ['background-color:#FEE2E2;font-weight:bold;']*len(r)
                        if "特注" in str(r.get("種別","")) and "チャーター" in str(r.get("種別","")): return ['background-color:#F3E8FF;font-weight:bold;']*len(r)
                        if "特注" in str(r.get("種別","")): return ['background-color:#EDE9FE;font-weight:bold;']*len(r)
                        return ['background-color:#E0F2FE;font-weight:bold;']*len(r)
                    st.dataframe(spo_f[sc].style.apply(_sty1, axis=1), hide_index=True)

        elif _sp_tab == "prod":
            spo = _get_spo()
            if spo.empty: st.info("なし")
            else:
                c1, c2 = st.columns(2)
                pl = sorted(spo["製品名"].unique().tolist())
                sl = c1.multiselect("製品で絞り込み（複数選択可・未選択＝全製品）", options=pl, format_func=fn, key="ts2_prod_filter")
                _cl2 = sorted(spo["顧客名"].astype(str).str.strip().replace("", np.nan).dropna().unique().tolist())
                sl_c2 = c2.multiselect("👤 顧客で絞り込み（複数選択可・未選択＝全顧客）", options=_cl2, key="ts2_cust_filter")
                fsp = spo.copy()
                if sl: fsp = fsp[fsp["製品名"].isin(sl)]
                if sl_c2: fsp = fsp[fsp["顧客名"].astype(str).str.strip().isin(sl_c2)]
                fsp = fsp.sort_values("納品予定日")
                fsp["出荷予定日"] = fsp["納品予定日"].apply(format_date_jp)
                fsp["在庫状況"] = fsp.apply(lambda r: _stock_status(r["製品名"], r.get("納品予定日")), axis=1)
                if fsp.empty:
                    st.info("該当する予定はありません。")
                else:
                    sc2 = [c for c in ["製品名","顧客名","出荷予定日","ケース数","在庫状況","備考"] if c in fsp.columns]
                    st.dataframe(fsp[sc2].style.map(lambda v: 'color:#DC2626;font-weight:bold;background-color:#FEE2E2;' if "❌" in str(v) else '', subset=["在庫状況"]), hide_index=True)
                    excel_or_csv_download(fsp[sc2], f"製品別特注チャータースケジュール_{jst_today()}", sheet_name="製品別スケジュール", key="ts2_csv_dl")

        elif _sp_tab == "edit":
            spo = _get_spo()
            if spo.empty: st.info("なし")
            else:
                ex = sp_s_cur["受注ID"].tolist() if not sp_s_cur.empty else []; nr = [{"ID":new_id(),"受注ID":r["ID"],"製品名":r["製品名"],"顧客名":r["顧客名"],"納品予定日":r["納品予定日"],"出荷予定日":r["納品予定日"]-timedelta(days=1) if pd.notnull(r["納品予定日"]) else None,"備考":r.get("備考",""),"更新日時": datetime.now(JST).replace(tzinfo=None)} for _,r in spo.iterrows() if r["ID"] not in ex]
                sw = pd.concat([sp_s_cur, pd.DataFrame(nr)], ignore_index=True) if nr else sp_s_cur.copy()
                se = pd.merge(sw, odf_sp[["ID","備考"]].rename(columns={"ID":"受注ID","備考":"受注備考"}), on="受注ID", how="left")
                se["種別"] = se["受注備考"].apply(lambda x: "特注" if "特注" in str(x) else "チャーター便"); se["出荷予定日(表示)"] = pd.to_datetime(se["納品予定日"],errors='coerce').apply(format_date_jp); se["出荷予定日_edit"] = pd.to_datetime(se["出荷予定日"],errors='coerce').dt.date
                ed = st.data_editor(se[[c for c in ["ID","種別","製品名","顧客名","出荷予定日(表示)","出荷予定日_edit","備考"] if c in se.columns]], hide_index=True, column_config={"ID":None,"種別":st.column_config.TextColumn(disabled=True),"製品名":st.column_config.TextColumn(disabled=True),"顧客名":st.column_config.TextColumn(disabled=True),"出荷予定日(表示)":st.column_config.TextColumn(disabled=True),"出荷予定日_edit":st.column_config.DateColumn("📅 出荷予定日",format="YYYY/MM/DD")})
                _sp_save_msg_area = st.container()
                if st.button("💾 保存", type="primary"):
                    for i, r in ed.iterrows():
                        m = sw["ID"]==se.iloc[i]["ID"]
                        if r.get("出荷予定日_edit"): sw.loc[m,"出荷予定日"] = pd.to_datetime(r.get("出荷予定日_edit"))
                        sw.loc[m,"備考"] = str(r.get("備考","")); sw.loc[m,"更新日時"] = datetime.now(JST).replace(tzinfo=None)
                    save_sync("special_schedule", sw)
                    flash("success", "✅ 特注スケジュールを保存しました。"); rerun_app()
                with _sp_save_msg_area:
                    show_flash_inline()

        elif _sp_tab == "cal":
            st.markdown('<div class="info-tip">💡 1か月分の特注・チャーター便と、<b>🏷️ラベルが必要な受注</b>をカレンダーで表示します。ラベル対象は<b>枠をクリックするだけで ✅発行済 ⇄ 🏷️未発行</b> を切り替えられます（「🏷️ ラベル未発行」タブ／出荷の貼付確認タブとも連動）。件数が多い日は「📋 他○件」ボタンからその日の全件を確認・一括消込できます。</div>', unsafe_allow_html=True)
            from html import escape as _esc
            import calendar as _cal
            spo = _get_spo()
            st.session_state.setdefault("ts4_month", today.date().replace(day=1))
            def _ts4_shift(n):
                m_ = st.session_state["ts4_month"]; y_, mo_ = m_.year, m_.month + n
                y_ += (mo_ - 1) // 12; mo_ = (mo_ - 1) % 12 + 1
                st.session_state["ts4_month"] = date(y_, mo_, 1)
            def _ts4_now(): st.session_state["ts4_month"] = today.date().replace(day=1)
            _mo = st.session_state["ts4_month"]
            n1, n2, n3, n4 = st.columns([1, 1, 1, 4])
            n1.button("◀ 前月", on_click=_ts4_shift, args=(-1,), key="ts4_prev", use_container_width=True)
            n2.button("今月", on_click=_ts4_now, key="ts4_today", use_container_width=True)
            n3.button("次月 ▶", on_click=_ts4_shift, args=(1,), key="ts4_next", use_container_width=True)
            n4.markdown(f"### {_mo.year}年{_mo.month}月")
            v1, v2 = st.columns([2, 2])
            _view = v1.radio("表示切替", ["📅 カレンダー（ラベル消込）", "📊 日別一覧（1〜31日）"], horizontal=True, key="ts4_view")
            _day_lim_opt = v2.radio("1日の表示上限", ["4件（すっきり）", "6件", "すべて表示"], horizontal=True, key="ts4_day_limit") if not _view.startswith("📊") else "すべて表示"
            _lim_n = 4 if _day_lim_opt.startswith("4") else 6 if _day_lim_opt.startswith("6") else 999

            _first = pd.Timestamp(_mo); _last = pd.Timestamp(date(_mo.year, _mo.month, _cal.monthrange(_mo.year, _mo.month)[1]))
            _ad = pd.to_datetime(odf_sp["納品予定日"], errors="coerce").dt.normalize() if not odf_sp.empty else pd.Series(dtype="datetime64[ns]")
            _mon = odf_sp[(_ad >= _first) & (_ad <= _last)].copy() if not odf_sp.empty else pd.DataFrame()
            if not _mon.empty:
                _mon["日付"] = _ad[_mon.index]; _mon = exclude_adjust(_mon); _mon = label_attach(_mon)
                _spids = set(spo["ID"]) if not spo.empty else set()
                _defect = _mon["不良廃棄フラグ"].astype(bool) if "不良廃棄フラグ" in _mon.columns else pd.Series(False, index=_mon.index)
                ms = _mon[_mon["ID"].isin(_spids) | (_mon["ラベル要"] & ~_defect)].copy()
                _kmap = dict(zip(spo["ID"], spo["種別"])) if not spo.empty else {}
                ms["種別"] = ms["ID"].map(_kmap).fillna("")
            else:
                ms = pd.DataFrame(columns=["ID", "日付", "顧客名", "製品名", "ケース数", "備考", "種別", "ラベル要", "ラベル発行済", "ラベル根拠", "ラベルメモ"])
            _cl4 = sorted(set(ms["顧客名"].astype(str).str.strip()) - {""} | set(st.session_state.get("ts4_cust_show", [])) | set(st.session_state.get("ts4_cust_hide", [])))
            f1, f2 = st.columns(2)
            _show4 = f1.multiselect("👤 表示する顧客（未選択＝全顧客）", options=_cl4, key="ts4_cust_show")
            _hide4 = f2.multiselect("🙈 非表示にする顧客", options=_cl4, key="ts4_cust_hide")
            f3, f4 = st.columns(2)
            _only_lbl = f3.checkbox("🏷️ ラベル対象のみ表示", key="ts4_only_lbl")
            _only_un = f4.checkbox("⏳ ラベル未発行のみ表示", key="ts4_only_unissued")
            ms["顧客名"] = ms["顧客名"].astype(str).str.strip()
            if _show4: ms = ms[ms["顧客名"].isin(_show4)]
            if _hide4: ms = ms[~ms["顧客名"].isin(_hide4)]
            if _only_lbl: ms = ms[ms["ラベル要"]]
            if _only_un: ms = ms[ms["ラベル要"] & (~ms["ラベル発行済"].astype(bool) | ms["ID"].astype(str).isin(st.session_state.get("_lbl_recent", set())))]
            ms["在庫状況"] = ms.apply(lambda r: _stock_status(r["製品名"], r.get("納品予定日")), axis=1) if not ms.empty else []
            _by_day = {}
            for _, r_ in ms.sort_values(["日付", "顧客名", "製品名"], kind="stable").iterrows():
                _by_day.setdefault(r_["日付"], []).append({"id": r_["ID"], "顧客": r_["顧客名"], "製品": r_["製品名"], "数": to_int(r_["ケース数"]), "種別": r_["種別"],
                                                           "備考": str(r_.get("備考", "")).strip(), "欠品": "❌" in str(r_["在庫状況"]),
                                                           "要": bool(r_["ラベル要"]), "済": bool(r_["ラベル発行済"]), "根拠": r_["ラベル根拠"], "メモ": r_["ラベルメモ"]})
            _kcol = {"特注": ("#EDE9FE", "#7C3AED"), "チャーター便": ("#E0F2FE", "#0284C7"), "特注+チャーター便": ("#F3E8FF", "#A855F7"), "": ("#FEF9C3", "#CA8A04")}
            _wd = ["日", "月", "火", "水", "木", "金", "土"]
            def _clean_corp(s):
                s = str(s)
                for w_ in ("株式会社", "有限会社", "合同会社", "（株）", "(株)", "㈱", "（有）", "(有)"):
                    s = s.replace(w_, "")
                toks = re.sub(r"[ 　]+", " ", s).strip().split(" ")
                toks = [t for i_, t in enumerate(toks) if i_ == 0 or t != toks[i_ - 1]]
                toks = [t for i_, t in enumerate(toks) if not (i_ + 1 < len(toks) and len(t) >= 2 and toks[i_ + 1].startswith(t))]
                return " ".join(toks)
            def _sn(s, n):
                s = _clean_corp(s)
                return s if len(s) <= n else s[:n - 1] + "…"
            def _incl(prod, cust):
                c0 = _clean_corp(cust).split(" ")[0]
                return len(c0) >= 2 and c0 in str(prod)
            def _kind_txt(e_): return e_["種別"] or "ラベル要のみ"

            if _view.startswith("📊"):
                _nd = _cal.monthrange(_mo.year, _mo.month)[1]
                _ents = [(d_, e_) for d_, lst in _by_day.items() for e_ in lst]
                _left_cnt = {}
                for d_, e_ in _ents:
                    if "チャーター" not in e_["種別"]: _left_cnt[e_["顧客"]] = _left_cnt.get(e_["顧客"], 0) + 1
                _lc = sorted(_left_cnt, key=lambda c_: (-_left_cnt[c_], c_))
                _other = len(_lc) > 4
                if _other: _lc = _lc[:3]
                _lcols = _lc + (["その他"] if _other else [])
                _K = max(1, len(_lcols))
                _by_cell = {}
                for d_, e_ in _ents:
                    if "チャーター" in e_["種別"]: key_ = "チャーター"
                    else: key_ = e_["顧客"] if e_["顧客"] in _lc else "その他"
                    _by_cell.setdefault((d_.day, key_), []).append(e_)
                _bcss = ("<style>.tsb{width:100%;border-collapse:collapse;table-layout:fixed;font-size:12.5px}.tsb th,.tsb td{border:1px solid rgba(128,128,128,.4);padding:3px 6px;vertical-align:top}"
                         ".tsb th{text-align:center;font-weight:700;background:rgba(128,128,128,.15)}.tsb .sub{font-weight:400;font-size:11px;opacity:.8}.tsb td.d{width:84px;white-space:nowrap}"
                         ".tsb tr.we td{background:rgba(128,128,128,.08)}.tsb tr.tdy td.d{outline:3px solid #2563EB;outline-offset:-3px;background:#EFF6FF;font-weight:900;}"
                         ".tsb .e{line-height:1.35;margin:1px 0;word-break:break-all}.tsb .e.bad{color:#DC2626;font-weight:700}.tsb .e.done{text-decoration:line-through;opacity:.6}</style>")
                _hh = ['<table class="tsb"><tr><th rowspan="2" style="width:84px">日付</th>' + f'<th colspan="{_K}">予定</th><th rowspan="2" style="width:24%">チャーター</th></tr>']
                _hh.append("<tr>" + ("".join(f'<th class="sub" title="{_esc(c_, quote=True)}">{_esc(_sn(c_, 14))}</th>' for c_ in _lcols) if _lcols else "<th></th>") + "</tr>")
                for dd in range(1, _nd + 1):
                    dt_ = date(_mo.year, _mo.month, dd); wi = (dt_.weekday() + 1) % 7
                    col = "#DC2626" if wi == 0 else "#2563EB" if wi == 6 else "inherit"
                    cl = ("we " if wi in (0, 6) else "") + ("tdy" if dt_ == today.date() else "")
                    row_ = [f'<tr class="{cl.strip()}"><td class="d" style="color:{col}">{dd}日 ({_wd[wi]}){" 📍今日" if dt_ == today.date() else ""}</td>']
                    for key_ in (_lcols if _lcols else [None]) + ["チャーター"]:
                        cell_ = ""
                        for e_ in _by_cell.get((dd, key_), []) if key_ else []:
                            un_ = unit_long(e_["製品"]); dup_ = _incl(e_["製品"], e_["顧客"])
                            if key_ == "チャーター": txt_ = f'{"" if dup_ else _clean_corp(e_["顧客"]) + " "}{e_["製品"]} {e_["数"]:,}{un_}'
                            elif key_ == "その他": txt_ = f'{"" if dup_ else _clean_corp(e_["顧客"]) + "｜"}{e_["製品"]} {e_["数"]:,}{un_}'
                            else: txt_ = f'{e_["製品"]} {e_["数"]:,}{un_}'
                            if e_["要"]: txt_ = ("✅ " if e_["済"] else "🏷️ ") + txt_
                            tip_ = _esc(f'{_kind_txt(e_)}｜{e_["顧客"]}｜{e_["製品"]} {e_["数"]:,}{un_}' + (f'｜備考: {e_["備考"]}' if e_["備考"] else "") + (f'｜ラベル: {"発行済" if e_["済"] else "未発行"}（{e_["根拠"]}）' if e_["要"] else "") + ("｜⚠ 在庫不足" if e_["欠品"] else ""), quote=True)
                            cell_ += f'<div class="e{" bad" if e_["欠品"] else ""}{" done" if (e_["要"] and e_["済"]) else ""}" title="{tip_}">{_esc(txt_)}</div>'
                        row_.append(f"<td>{cell_}</td>")
                    _hh.append("".join(row_) + "</tr>")
                _hh.append("</table>")
                st.markdown("".join([_bcss] + _hh), unsafe_allow_html=True)
                st.caption("右の列＝チャーター、左の列＝それ以外（顧客ごと）。🏷️＝ラベル未発行、✅＝発行済（打ち消し線）。赤字＝出荷日時点で在庫不足。")
            else:
                def _mdesc(s): return re.sub(r"([*_`~\[\]])", r"\\\1", str(s))
                with _kbox(key="cal_grid_box"):
                    hc = st.columns(7)
                    for i, w in enumerate(_wd):
                        hc[i].markdown(f'<div style="text-align:center;font-weight:800;font-size:14px;padding:4px 0;color:{"#DC2626" if i == 0 else "#2563EB" if i == 6 else "#0F172A"} !important;">{w}</div>', unsafe_allow_html=True)
                    for wk in _cal.Calendar(firstweekday=6).monthdatescalendar(_mo.year, _mo.month):
                        wc = st.columns(7)
                        for i, d_ in enumerate(wk):
                            with wc[i]:
                                if d_.month != _mo.month: continue
                                _is_today = (d_ == today.date())
                                _day_key = f"cal_day_today_{d_.day}" if _is_today else f"cal_day_{d_.day}"
                                with _kbox(border=True, key=_day_key):
                                    _day_items = _by_day.get(pd.Timestamp(d_), [])
                                    _day_sorted = sorted(_day_items, key=lambda x: (0 if x["要"] else 1, 0 if x["欠品"] else 1))
                                    _n_tot = len(_day_sorted)
                                    _n_un = sum(1 for x in _day_sorted if x["要"] and not x["済"])
                                    _badge = f"未{_n_un}/全{_n_tot}" if _n_un > 0 else (f"✅{_n_tot}" if _n_tot > 0 else "")

                                    if _is_today:
                                        st.markdown('<span class="cal-today-marker"></span>', unsafe_allow_html=True)
                                        st.markdown(
                                            f'<div class="cal-today-hdr" style="background:#2563EB;border-radius:6px;padding:3px 7px;margin-bottom:6px;display:flex;justify-content:space-between;align-items:center;font-weight:900;font-size:13px;">'
                                            f'<span>{d_.day}日 📍今日</span>'
                                            f'<span style="font-size:11px;font-weight:700;">{_esc(_badge)}</span>'
                                            f'</div>', unsafe_allow_html=True
                                        )
                                    else:
                                        _dcol = "#DC2626" if i == 0 else "#2563EB" if i == 6 else "#0F172A"
                                        _bcol = "#DC2626" if _n_un > 0 else "#059669"
                                        st.markdown(
                                            f'<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #E2E8F0;padding-bottom:3px;margin-bottom:5px;">'
                                            f'<span style="font-weight:800;font-size:13.5px;color:{_dcol} !important;">{d_.day}</span>'
                                            f'<span style="font-size:11px;font-weight:700;color:{_bcol} !important;">{_esc(_badge)}</span>'
                                            f'</div>', unsafe_allow_html=True
                                        )

                                    _seen_ids = set()
                                    _shown_cnt = 0
                                    for e_ in _day_sorted:
                                        if _shown_cnt >= _lim_n:
                                            break
                                        _shown_cnt += 1
                                        un_ = unit_short(e_["製品"])
                                        ic_ = ("⭐" if "特注" in e_["種別"] else "") + ("🚌" if "チャーター" in e_["種別"] else "")
                                        _cust_clean = _clean_corp(e_["顧客"])
                                        _prod_clean = str(e_["製品"]).strip()
                                        _qty_txt = f"{e_['数']:,}{un_}"
                                        tip = (f'{_kind_txt(e_)}｜{e_["顧客"]}｜{e_["製品"]} {e_["数"]:,}{unit_long(e_["製品"])}'
                                               + (f'\n備考: {e_["備考"]}' if e_["備考"] else "")
                                               + (f'\nラベル: {e_["根拠"]}' + (f'／{e_["メモ"]}' if e_["メモ"] else "") if e_["要"] else "")
                                               + ("\n⚠ 在庫不足" if e_["欠品"] else ""))
                                        _eid = str(e_["id"]).strip()
                                        if e_["要"] and _eid and _eid not in _seen_ids:
                                            _seen_ids.add(_eid)
                                            _warn_ic = "⚠️" if e_["欠品"] else ""
                                            if e_["済"]:
                                                lbl = f'✅{ic_} ~~{_mdesc(_cust_clean)}~~  \n~~{_mdesc(_prod_clean)} {_qty_txt}~~'
                                            else:
                                                lbl = f'🏷️{_warn_ic}{ic_} {_mdesc(_cust_clean)}  \n**{_mdesc(_prod_clean)} {_qty_txt}**'
                                            st.button(lbl, key=f"lblbtn_{_eid}", type=("secondary" if e_["済"] else "primary"), use_container_width=True,
                                                      help=tip + "\n（クリックで 発行済 ⇄ 未発行）",
                                                      on_click=_cal_toggle_label, args=(_eid, not e_["済"], f'{e_["顧客"]}｜{e_["製品"]}'))
                                        else:
                                            bg, bd = ("#FEE2E2", "#DC2626") if e_["欠品"] else _kcol.get(e_["種別"], ("#EDE9FE", "#7C3AED"))
                                            st.markdown(
                                                f'<div style="background:{bg};border-left:4px solid {bd};border-radius:6px;padding:4px 6px;margin-bottom:4px;font-size:11.5px;line-height:1.35;word-break:break-word;" title="{_esc(tip, quote=True)}">'
                                                f'<div style="font-weight:700;color:#1E293B !important;">{_esc(ic_ + " " + _cust_clean)}</div>'
                                                f'<div style="color:#334155 !important;">{_esc(_prod_clean)} <b>{_esc(_qty_txt)}</b></div>'
                                                f'</div>', unsafe_allow_html=True
                                            )

                                    if _n_tot > _lim_n:
                                        _extra_n = _n_tot - _lim_n
                                        _hid_un = sum(1 for x in _day_sorted[_lim_n:] if x["要"] and not x["済"])
                                        _more_txt = f"📋 他 {_extra_n}件（全{_n_tot}件）" + (f"・未発行{_hid_un}" if _hid_un else "")
                                        with _kbox(key=f"cal_more_{d_.day}"):
                                            if st.button(_more_txt, key=f"cal_more_btn_{d_.isoformat()}", use_container_width=True, help="クリックしてこの日の全件を表示・一括消込"):
                                                _open_cal_day_dialog(format_date_jp(d_), _day_sorted)

                st.markdown('<div style="font-size:12px;margin-top:8px;line-height:1.8;">'
                            '🔵 <b>青い太枠</b>＝今日　'
                            '🏷️ <b>赤枠</b>＝ラベル未発行（クリックで発行済へ）　'
                            '✅ <b>緑帯・打ち消し線</b>＝発行済（クリックで未発行へ戻る）　'
                            '<span style="background:#EDE9FE;border-left:4px solid #7C3AED;padding:1px 8px;color:#1F2937;">⭐特注</span> '
                            '<span style="background:#E0F2FE;border-left:4px solid #0284C7;padding:1px 8px;color:#1F2937;">🚌チャーター</span> '
                            '<span style="background:#FEE2E2;border-left:4px solid #DC2626;padding:1px 8px;color:#1F2937;">在庫不足</span>　'
                            '📋 <b>他○件</b>＝クリックでその日の全件をポップアップ表示・一括消込</div>', unsafe_allow_html=True)

            if ms.empty:
                st.caption("この月に該当する予定はありません。")
            else:
                _csv = ms.sort_values("日付").assign(出荷予定日=lambda x: x["日付"].map(format_date_jp))
                _csv["ラベル"] = np.where(_csv["ラベル要"], np.where(_csv["ラベル発行済"], "要・発行済", "要・未発行"), "")
                _sc4 = [c for c in ["出荷予定日", "種別", "顧客名", "製品名", "ケース数", "ラベル", "在庫状況", "備考"] if c in _csv.columns]
                excel_or_csv_download(_csv[_sc4], f"月間特注チャータースケジュール_{_mo.year}{_mo.month:02d}", sheet_name="月間スケジュール", key="ts4_csv_dl")

        elif _sp_tab == "unissued":
            st.markdown('<div class="info-tip">💡 ラベル発行が必要な受注の確認・消込を行います。チェックを入れて<b>「💾 チェック変更を保存」</b>を押すと、1回の通信でまとめてスプレッドシートに反映され、月間カレンダー・出荷管理にも即座に反映されます。</div>', unsafe_allow_html=True)
            _u_mode = st.radio(
                "表示対象",
                ["🚨 要発行（期限到来・未発行）", "📅 今後の予定含む未発行すべて", "✅ 発行済（取消・確認用）"],
                horizontal=True,
                key="sp_lbl_mode",
            )
            _recent = st.session_state.get("_lbl_recent", set())
            _uc1, _uc2 = st.columns([2, 2])
            _u_kw = _uc1.text_input("🔍 顧客・製品・メモ検索", placeholder="一部を入力...", key="sp_lbl_kw")
            _use_dt = _uc2.checkbox("📅 納品予定日で絞り込む", value=False, key="sp_lbl_use_dt")
            _u_rng = None
            if _use_dt:
                _u_rng = st.date_input("納品予定日（開始〜終了）", value=(jst_today() - timedelta(days=7), jst_today() + timedelta(days=7)), key="sp_lbl_dt_rng")

            _t0 = pd.Timestamp(jst_today())
            _base = exclude_adjust(odf_sp) if not odf_sp.empty else pd.DataFrame()
            if not _base.empty and "不良廃棄フラグ" in _base.columns:
                _base = _base[_base["不良廃棄フラグ"] == False]
            if not _base.empty:
                _nd = pd.to_datetime(_base["納品予定日"], errors="coerce").dt.normalize()
                _base = _base[_nd >= (_t0 - pd.Timedelta(days=LABEL_ALERT_LOOKBACK_DAYS))].copy()
                if not _base.empty:
                    _base = label_attach(_base)
                    _base = _base[_base["ラベル要"]].copy()
                    if not _base.empty:
                        _base["基準日"] = label_base_dates(_base)
                        _kept = _base["ID"].astype(str).isin(_recent)
                        _todo = ~_base["ラベル発行済"] | _kept
                        if _u_mode.startswith("🚨"):
                            _base = _base[_todo & _base["基準日"].notna() & ((_base["基準日"] - pd.Timedelta(days=LABEL_ALERT_LEAD_DAYS)) <= _t0)]
                        elif _u_mode.startswith("📅"):
                            _base = _base[_todo]
                        else:
                            _base = _base[_base["ラベル発行済"] | _kept]

            if _use_dt and isinstance(_u_rng, (tuple, list)) and len(_u_rng) == 2 and not _base.empty:
                _bd = pd.to_datetime(_base["納品予定日"], errors="coerce").dt.normalize()
                _base = _base[(_bd >= pd.Timestamp(_u_rng[0])) & (_bd <= pd.Timestamp(_u_rng[1]))]

            if _u_kw.strip() and not _base.empty:
                _kn = _lnorm(_u_kw)
                _hay = (_base["顧客名"].astype(str) + " " + _base["製品名"].astype(str) + " " + _base["ラベルメモ"].astype(str) + " " + _base["備考"].fillna("").astype(str)).map(_lnorm)
                _base = _base[_hay.str.contains(re.escape(_kn), na=False)]

            if _base.empty:
                st.success("✅ 該当するデータはありません。")
            else:
                _base = _base.sort_values(["基準日", "納品予定日", "顧客名", "製品名"]).reset_index(drop=True)
                _tbl = pd.DataFrame({
                    "ID": _base["ID"].astype(str),
                    "発行済": _base["ラベル発行済"].astype(bool),
                    "納品予定日": _base["納品予定日"].map(format_date_jp),
                    "出荷基準日": _base["基準日"].map(format_date_jp),
                    "顧客名": _base["顧客名"].astype(str),
                    "製品名": _base["製品名"].astype(str),
                    "数量": _base["ケース数"].apply(to_int),
                    "単位": _base["製品名"].map(unit_long),
                    "根拠": _base["ラベル根拠"].astype(str),
                    "メモ": _base["ラベルメモ"].astype(str),
                })

                _ver = st.session_state.get("_lbl_chk_ver", 0)
                _preset = st.session_state.get("_lbl_chk_preset")
                _tbl_edit = _tbl.copy()
                if _preset in (True, False):
                    _tbl_edit["発行済"] = _preset

                _ba1, _ba2, _ba3 = st.columns([2, 1.5, 1.5])
                _ba1.markdown(f"表示中：**{len(_tbl)}件**")
                _n_kept = int(_tbl["ID"].isin(_recent).sum())
                if _n_kept:
                    st.caption(f"今処理した {_n_kept}件は、取り消せるように一覧に残しています。")
                    if st.button("🧹 処理済みを一覧から外す", key="sp_lbl_clear_recent"):
                        st.session_state.pop("_lbl_recent", None); rerun_here()
                if _ba2.button("☑️ 表示中をすべてチェックON", use_container_width=True, key="lbl_chk_all_on"):
                    st.session_state["_lbl_chk_preset"] = True
                    st.session_state["_lbl_chk_ver"] = _ver + 1
                    rerun_here()
                if _ba3.button("⬜ チェックをすべて外す", use_container_width=True, key="lbl_chk_all_off"):
                    st.session_state["_lbl_chk_preset"] = False
                    st.session_state["_lbl_chk_ver"] = _ver + 1
                    rerun_here()

                _ed_lbl = st.data_editor(
                    _tbl_edit,
                    hide_index=True,
                    use_container_width=True,
                    disabled=["ID", "納品予定日", "出荷基準日", "顧客名", "製品名", "数量", "単位", "根拠", "メモ"],
                    column_config={
                        "ID": None,
                        "発行済": st.column_config.CheckboxColumn("発行済✅", width="small", help="チェックを変更して下の保存ボタンを押してください"),
                        "数量": st.column_config.NumberColumn(format="%d", width="small"),
                        "単位": st.column_config.TextColumn(width="small"),
                    },
                    height=min(600, 48 + 36 * max(4, len(_tbl_edit))),
                    key=f"sp_lbl_ed_{_ver}_{_sig(_tbl['ID'].tolist())}",
                )

                _pending_chg = {}
                for _i in range(len(_tbl)):
                    _orig = bool(_tbl.iloc[_i]["発行済"])
                    _now = bool(_ed_lbl.iloc[_i]["発行済"])
                    if _orig != _now:
                        _pending_chg[str(_tbl.iloc[_i]["ID"])] = _now

                if _pending_chg:
                    st.info(f"📝 {len(_pending_chg)}件の変更があります。下の「💾 チェック変更を保存」を押すと確定します。")

                if st.button(f"💾 チェック変更を保存（{len(_pending_chg)}件）", type="primary", use_container_width=True, disabled=(len(_pending_chg) == 0), key="sp_lbl_save_btn"):
                    ok, res = batch_toggle_label_issued(_pending_chg)
                    st.session_state.pop("_lbl_chk_preset", None)
                    st.session_state["_lbl_chk_ver"] = _ver + 1
                    if ok:
                        flash("success", f"✅ {res}件のラベル状態を保存しました（カレンダーにも反映済み）。")
                    else:
                        flash("error", f"⚠️ {res}")
                    rerun_here()

    _render_special_schedule_page()
    # ─────────────────────────────────────────────
# 📈 経営・分析ダッシュボード
# ─────────────────────────────────────────────
elif pg == "📈 経営・分析ダッシュボード":
    page_header("📈 経営・製造管理 ダッシュボード")
    @st.fragment
    def _render_dash_page():
        _dash_tab = render_tabs("dash_tab", [
            ("d1", "🏠 経営サマリ"),
            ("d2", "📦 製品・ABC分析"),
            ("d3", "🔎 製品×顧客 検索・分析"),
            ("d5", "🗑️ 廃盤検討"),
            ("d6", "👥 顧客分析"),
            ("d7", "💴 原料・資材・備品"),
        ])
        if _dash_tab == "d7":
            render_material_analysis()
        elif _dash_tab == "d1":
            if not odf.empty:
                tm = jst_today().replace(day=1); om = odf[(safe_dt_date(odf["納品予定日"])>=tm)&(odf["不良廃棄フラグ"]==False)]
                c1,c2,c3,c4 = st.columns(4); c1.metric("今月 出荷", f"{om['ケース数'].apply(to_int).sum():,} cs", delta=f"{om['顧客名'].nunique()} 顧客"); c2.metric("今月 不良", f"{odf[(safe_dt_date(odf['納品予定日'])>=tm)&(odf['不良廃棄フラグ']==True)]['ケース数'].apply(to_int).sum():,} cs", delta_color="inverse"); c3.metric("荷姿チェック率", f"{int(len(odf[odf['荷姿チェック']==True])/max(len(odf),1)*100)} %"); c4.metric("欠品品目数", f"{sum(1 for v in cs.values() if v<=0)} 品目", delta_color="inverse")
                ca,cb = st.columns(2)
                with ca:
                    ss = odf[odf["運送会社"].astype(str).str.strip()!=""]["運送会社"].value_counts().reset_index()
                    if not ss.empty: ss.columns=["運","件"]; st.plotly_chart(px.pie(ss,names="運",values="件",title="運送会社別"), use_container_width=True)
                with cb:
                    cua = odf[odf["顧客名"]!="未指定"].groupby("顧客名")["ケース数"].apply(lambda x: x.apply(to_int).sum()).reset_index().sort_values("ケース数",ascending=False).head(5)
                    if not cua.empty: st.plotly_chart(px.bar(cua,x="ケース数",y="顧客名",orientation='h',title="主要顧客 TOP5"), use_container_width=True)
        elif _dash_tab == "d2":
            if odf.empty:
                st.info("受注（出荷）データがありません。")
            else:
                st.markdown('<div class="info-tip">💡 <b>ABC分析</b>：出荷ケース数の多い順に並べ、累計比率が70%までを<b>Aランク（主力）</b>、90%までを<b>Bランク（中堅）</b>、残り10%を<b>Cランク（その他）</b>とする一般的な「パレート分析（70/90/100）」で分類しています。実際に売れている量に基づくランクなので、廃盤・リニューアル検討の土台として使えます（原価・利益データはこのシステムに無いため、あくまで出荷量ベースの目安です）。</div>', unsafe_allow_html=True)
                _abc_period = st.radio("集計期間", ["直近3ヶ月","直近6ヶ月","直近12ヶ月","全期間"], index=2, horizontal=True, key="abc_period_sel")
                _period_months = {"直近3ヶ月":3,"直近6ヶ月":6,"直近12ヶ月":12,"全期間":None}[_abc_period]
                _today_ts = pd.Timestamp(jst_today())
                _abc_start = _today_ts - pd.DateOffset(months=_period_months) if _period_months else None

                o2 = odf[odf["不良廃棄フラグ"]==False].copy()
                o2["ケース数"] = o2["ケース数"].apply(to_int)
                o2["_納品日dt"] = pd.to_datetime(o2["納品予定日"], errors="coerce")
                o2 = o2[o2["_納品日dt"].notna()]
                o2w = o2[o2["_納品日dt"]>=_abc_start].copy() if _abc_start is not None else o2.copy()

                if o2w.empty or o2w["ケース数"].sum()<=0:
                    st.info("選択した期間に出荷データがありません。")
                else:
                    abc = o2w.groupby("製品名")["ケース数"].sum().reset_index().sort_values("ケース数",ascending=False)
                    _grand_total = abc["ケース数"].sum()
                    abc["累計比率"] = abc["ケース数"].cumsum()/_grand_total*100
                    abc["ランク"] = pd.cut(abc["累計比率"], bins=[-0.01,70,90,100.01], labels=["A(主力)","B(中堅)","C(その他)"])

                    o2w["_年月"] = o2w["_納品日dt"].dt.to_period("M")
                    _months_active = o2w.groupby("製品名")["_年月"].nunique().rename("出荷月数")
                    _window_month_cnt = max(1, o2w["_年月"].nunique())
                    _first_ship_all = o2.groupby("製品名")["_納品日dt"].min().rename("初回出荷日")
                    _last_ship_all = o2.groupby("製品名")["_納品日dt"].max().rename("直近出荷日")
                    abc = abc.merge(_months_active, on="製品名", how="left").merge(_first_ship_all, on="製品名", how="left").merge(_last_ship_all, on="製品名", how="left")
                    abc["出荷月数"] = abc["出荷月数"].fillna(0).astype(int)

                    _mid_ts = o2w["_納品日dt"].min() + (o2w["_納品日dt"].max()-o2w["_納品日dt"].min())/2
                    _fh = o2w[o2w["_納品日dt"]<_mid_ts].groupby("製品名")["ケース数"].sum()
                    _sh = o2w[o2w["_納品日dt"]>=_mid_ts].groupby("製品名")["ケース数"].sum()
                    _trend = pd.DataFrame({"前半cs":_fh,"後半cs":_sh}).fillna(0).reset_index()
                    def _trend_tag(r):
                        if r["前半cs"]<=0 and r["後半cs"]>0: return "🆕新規/再開"
                        if r["前半cs"]>0 and r["後半cs"]<=0: return "📉消滅"
                        if r["前半cs"]==0: return "➡️横ばい"
                        ratio = r["後半cs"]/r["前半cs"]
                        if ratio>=1.1: return "📈増加"
                        if ratio<=0.7: return "📉減少"
                        return "➡️横ばい"
                    _trend["傾向"] = _trend.apply(_trend_tag, axis=1)
                    abc = abc.merge(_trend[["製品名","傾向"]], on="製品名", how="left")

                    st.markdown(f"**ランク別サマリ（{_abc_period} / 全{abc['製品名'].nunique()}品目・{int(_grand_total):,}cs）**")
                    _rc1,_rc2,_rc3 = st.columns(3)
                    for _rc,_rk,_color in [(_rc1,"A(主力)","#DCFCE7"),(_rc2,"B(中堅)","#FEF9C3"),(_rc3,"C(その他)","#FEE2E2")]:
                        _sub = abc[abc["ランク"]==_rk]
                        _cs_sum = int(_sub["ケース数"].sum()); _pct = (_cs_sum/_grand_total*100) if _grand_total else 0
                        with _rc:
                            st.markdown(f'<div style="background:{_color};border-radius:10px;padding:12px 14px;"><div style="font-size:13px;font-weight:700;">{_rk}</div><div style="font-size:22px;font-weight:900;">{len(_sub)}品目</div><div style="font-size:13px;">{_cs_sum:,} cs（全体の{_pct:.1f}%）</div></div>', unsafe_allow_html=True)

                    abc["累計比率表示"] = abc["累計比率"].round(1).astype(str)+"%"
                    abc["初回出荷日表示"] = abc["初回出荷日"].apply(format_date_jp)
                    abc["直近出荷日表示"] = abc["直近出荷日"].apply(format_date_jp)
                    abc["出荷月数表示"] = abc["出荷月数"].astype(str)+f"/{_window_month_cnt}ヶ月"

                    st.plotly_chart(px.bar(abc.head(20),x="製品名",y="ケース数",color="ランク",
                        color_discrete_map={"A(主力)":"#16A34A","B(中堅)":"#CA8A04","C(その他)":"#DC2626"},
                        title=f"ABC分析 TOP20（{_abc_period}・出荷ケース数）"), use_container_width=True)

                    _abc_disp = abc[["製品名","ランク","ケース数","累計比率表示","出荷月数表示","傾向","初回出荷日表示","直近出荷日表示"]].rename(
                        columns={"累計比率表示":"累計比率","出荷月数表示":"出荷月数","初回出荷日表示":"初回出荷日","直近出荷日表示":"直近出荷日"})
                    def _abc_row_style(r):
                        c = "#F0FDF4" if r["ランク"]=="A(主力)" else ("#FFFBEB" if r["ランク"]=="B(中堅)" else "#FEF2F2")
                        return [f'background-color:{c};']*len(r)
                    st.dataframe(_abc_disp.style.apply(_abc_row_style, axis=1), hide_index=True, use_container_width=True, height=420)
                    excel_or_csv_download(_abc_disp, f"ABC分析_{_abc_period}_{jst_today()}", sheet_name="ABC分析", key="v3_abc_dl")

                    with st.expander("🗓️ 製品×月別 出荷ケース数（季節性・トレンド確認用）"):
                        st.markdown('<div class="info-tip">💡 廃盤・リニューアルを検討する前に、季節商品（お歳暮・夏季需要など）でないかをここで必ず確認してください。年間で数ヶ月しか出荷されない商品でも、季節性が理由であれば廃盤対象にすべきではありません。</div>', unsafe_allow_html=True)
                        _piv = o2w.groupby(["製品名","_年月"])["ケース数"].sum().reset_index()
                        _piv["_年月"] = _piv["_年月"].astype(str)
                        _top_n = st.slider("表示する上位品目数", 5, min(60,max(5,abc['製品名'].nunique())), min(20,abc['製品名'].nunique()), key="v3_abc_heat_n")
                        _top_products = abc.head(_top_n)["製品名"].tolist()
                        _piv_top = _piv[_piv["製品名"].isin(_top_products)]
                        if not _piv_top.empty:
                            _piv_wide = _piv_top.pivot(index="製品名", columns="_年月", values="ケース数").reindex(_top_products).fillna(0)
                            fig_heat = px.imshow(_piv_wide, aspect="auto", color_continuous_scale="Blues",
                                labels=dict(x="年月", y="製品名", color="ケース数"), title="製品×月別 出荷ケース数ヒートマップ")
                            st.plotly_chart(fig_heat, use_container_width=True)
                        _piv_disp = _piv.pivot(index="製品名", columns="_年月", values="ケース数").fillna(0).astype(int)
                        st.dataframe(_piv_disp, use_container_width=True)
                        excel_or_csv_download(_piv_disp.reset_index(), f"製品別月次出荷_{_abc_period}_{jst_today()}", sheet_name="月次出荷", key="v3_abc_monthly_dl")
        elif _dash_tab == "d3":
            try:
                _s3 = exclude_adjust(odf) if not odf.empty else odf
                if _s3.empty:
                    st.info("受注（出荷）データがありません。")
                else:
                    _u3 = _s3[(_s3["不良廃棄フラグ"] == False) & (_s3["日付未定フラグ"] == False)].copy()
                    _u3["日付"] = pd.to_datetime(_u3["納品予定日"], errors="coerce").dt.normalize()
                    _u3 = _u3[_u3["日付"].notna()].copy()
                    _u3["数量"] = _u3["ケース数"].apply(to_int)
                    _u3["顧客名"] = _u3["顧客名"].astype(str).str.strip()
                    _tm3 = {n_: tori_of(n_) for n_ in _u3["顧客名"].unique()}
                    _u3["帳合先"] = _u3["顧客名"].map(_tm3)
                    _t0 = jst_today()
                    g1, g2, g3 = st.columns([2, 3, 3])
                    _rg = g1.date_input("期間", value=(_t0 - timedelta(days=90), _t0), key="ux_range")
                    _fp = g2.multiselect("製品", sorted(_u3["製品名"].astype(str).unique().tolist()), key="ux_prod")
                    _fc = g3.multiselect("顧客（帳合先）", sorted(_u3["帳合先"].unique().tolist()), key="ux_cust")
                    _q = st.text_input("🔎 検索（製品名・顧客名・備考の一部）", key="ux_q")
                    if not (isinstance(_rg, (tuple, list)) and len(_rg) == 2):
                        st.info("期間の開始日と終了日の両方を選んでください。")
                    else:
                        _f = _u3[(_u3["日付"] >= pd.Timestamp(_rg[0])) & (_u3["日付"] <= pd.Timestamp(_rg[1]))]
                        if _fp: _f = _f[_f["製品名"].isin(_fp)]
                        if _fc: _f = _f[_f["帳合先"].isin(_fc)]
                        if _q.strip():
                            _nz3 = lambda x: unicodedata.normalize("NFKC", str(x)).replace(" ", "").replace("　", "").lower()
                            _hay = (_f["製品名"].astype(str) + " " + _f["顧客名"] + " " + _f["備考"].fillna("").astype(str)).map(_nz3)
                            _f = _f[_hay.str.contains(re.escape(_nz3(_q)), na=False)]
                        _vw = st.radio("表示", ["📋 明細（注文ごと）", "📊 製品×顧客 集計", "🗓 月別マトリクス"], horizontal=True, key="ux_view")
                        st.caption(f"{len(_f):,}件／製品 {_f['製品名'].nunique()}品目／顧客 {_f['帳合先'].nunique()}社　（数量は各製品の登録単位）")
                        if _f.empty:
                            st.info("条件に合うデータがありません。")
                        elif _vw.startswith("📋"):
                            _d3 = _f.sort_values(["日付", "顧客名", "製品名"], ascending=[False, True, True], kind="stable")
                            _tb = pd.DataFrame({"出荷日": _d3["日付"].map(format_date_jp), "顧客名": _d3["顧客名"], "製品名": _d3["製品名"].astype(str), "数量": _d3["数量"].astype(int),
                                                "単位": _d3["製品名"].map(unit_long), "運送会社": _d3["運送会社"].fillna("").astype(str), "備考": _d3["備考"].fillna("").astype(str),
                                                "ロット": (_d3["ロット"] if "ロット" in _d3.columns else pd.Series("", index=_d3.index)).fillna("").astype(str),
                                                "登録日時": pd.to_datetime(_d3["登録日時"], errors="coerce").dt.strftime("%Y/%m/%d %H:%M").fillna("")})
                            st.dataframe(_tb, hide_index=True, use_container_width=True, height=min(640, 48 + 36 * min(len(_tb), 16)))
                            excel_or_csv_download(_tb, "製品顧客_明細", sheet_name="明細", key="ux_dl_detail")
                        elif _vw.startswith("📊"):
                            _g = _f.groupby(["製品名", "帳合先"]).agg(出荷回数=("日付", "nunique"), 合計数量=("数量", "sum"), 初回=("日付", "min"), 最終=("日付", "max")).reset_index()
                            _g["1回平均"] = (_g["合計数量"] / _g["出荷回数"]).round(1)
                            _g["期間(日)"] = (_g["最終"] - _g["初回"]).dt.days + 1
                            _g["単位"] = _g["製品名"].map(unit_long)
                            _g["初回出荷"] = _g["初回"].map(format_date_jp); _g["最終出荷"] = _g["最終"].map(format_date_jp)
                            _g = _g.sort_values(["製品名", "合計数量"], ascending=[True, False])
                            _tb = _g[["製品名", "帳合先", "合計数量", "単位", "出荷回数", "1回平均", "初回出荷", "最終出荷", "期間(日)"]]
                            st.dataframe(_tb, hide_index=True, use_container_width=True, height=min(640, 48 + 36 * min(len(_tb), 16)))
                            excel_or_csv_download(_tb, "製品顧客_集計", sheet_name="集計", key="ux_dl_sum")
                        else:
                            _rb = st.radio("行", ["製品", "顧客（帳合先）", "製品×顧客"], horizontal=True, key="ux_rowby")
                            _ix = {"製品": ["製品名"], "顧客（帳合先）": ["帳合先"], "製品×顧客": ["製品名", "帳合先"]}[_rb]
                            _pv = _f.assign(月=_f["日付"].dt.to_period("M").astype(str)).pivot_table(index=_ix, columns="月", values="数量", aggfunc="sum", fill_value=0)
                            _pv["合計"] = _pv.sum(axis=1)
                            _pv = _pv.reset_index().sort_values("合計", ascending=False); _pv.columns.name = None
                            _mc = [c for c in _pv.columns if c not in _ix + ["合計"]]
                            st.dataframe(_pv.style.map(lambda v: "color:#B0B0B0" if v == 0 else "", subset=_mc), hide_index=True, use_container_width=True, height=min(640, 48 + 36 * min(len(_pv), 16)))
                            excel_or_csv_download(_pv, "製品顧客_月別", sheet_name="月別", key="ux_dl_mx")
            except Exception as _e:
                st.error(f"製品×顧客の集計でエラーが発生しました: {_e}")

        elif _dash_tab == "d5":
            st.markdown('<div class="info-tip">💡 <b>廃盤・リニューアル検討の目安（食品メーカー向けの一般的な考え方）</b><br>①<b>ABCランク</b>：出荷ケース数の累計比率で下位（Cランク）の商品は、売上への影響が小さい候補です。<br>②<b>出荷頻度</b>：年間のうち出荷があった月数が少ない商品は、需要が細く・不定期で、製造の切替ロスや欠品リスクに対して割に合わない可能性があります。<br>③<b>トレンド</b>：Cランクでなくても、期間の後半に大きく落ち込んでいる商品はリニューアル・テコ入れ or 廃盤の検討材料になります。<br>④<b>新製品の除外</b>：発売直後の商品は実績が少なくて当然のため、一定期間は候補から外します。<br>⑤<b>季節商品への配慮</b>：お歳暮・夏季需要など季節性がある商品は、年間の出荷月数が少なくても廃盤対象ではありません。上の「📦 製品・ABC分析」タブのヒートマップで必ず確認してください。<br>※このシステムには原価・利益率のデータが無いため、この判定は<b>出荷量ベースの目安</b>です。実際の廃盤判断では、利益率・専用資材の有無・得意先との契約・欠品時のクレームリスクなども必ず合わせてご確認ください。</div>', unsafe_allow_html=True)

            if odf.empty:
                st.info("受注（出荷）データがありません。")
            else:
                with st.expander("⚙️ 廃盤検討の判定基準（調整可能）", expanded=True):
                    _dc1,_dc2,_dc3 = st.columns(3)
                    _dc_period_months = _dc1.selectbox("集計対象期間", [12,6,24], index=0, format_func=lambda x: f"直近{x}ヶ月", key="v3_dc_period")
                    _dc_min_months = _dc2.number_input("出荷頻度の目安：直近期間中、出荷があった月数がこれ未満なら「出荷が細い」", min_value=1, max_value=24, value=3, key="v3_dc_minmonths")
                    _dc_decline_pct = _dc3.number_input("トレンドの目安：後半が前半よりこの割合(%)以上減っていれば「減少傾向」", min_value=10, max_value=90, value=30, step=5, key="v3_dc_decline")
                    _dc4,_dc5 = st.columns(2)
                    _dc_new_grace = _dc4.number_input("新製品として除外する期間（初回出荷からの月数）", min_value=0, max_value=24, value=6, key="v3_dc_newgrace")
                    _dc_ranks = _dc5.multiselect("廃盤検討の対象ランク", ["A(主力)","B(中堅)","C(その他)"], default=["C(その他)"], key="v3_dc_ranks")
                    st.caption("上記はあくまで初期値の目安です。自社の実情（製造ロット、賞味期限、得意先事情など）に合わせて調整してください。")

                _today_ts2 = pd.Timestamp(jst_today())
                _dc_start = _today_ts2 - pd.DateOffset(months=_dc_period_months)
                o_all = odf[odf["不良廃棄フラグ"]==False].copy()
                o_all["ケース数"] = o_all["ケース数"].apply(to_int)
                o_all["_納品日dt"] = pd.to_datetime(o_all["納品予定日"], errors="coerce")
                o_all = o_all[o_all["_納品日dt"].notna()]
                o_win = o_all[o_all["_納品日dt"]>=_dc_start].copy()

                _all_products = sorted(mst_u["製品名"].unique().tolist()) if not mst_u.empty else sorted(o_all["製品名"].unique().tolist())
                _first_ship = o_all.groupby("製品名")["_納品日dt"].min()
                _last_ship = o_all.groupby("製品名")["_納品日dt"].max()

                if o_win.empty or o_win["ケース数"].sum()<=0:
                    st.info("選択した期間に出荷データがありません。")
                else:
                    _abc2 = o_win.groupby("製品名")["ケース数"].sum().reset_index().sort_values("ケース数",ascending=False)
                    _grand2 = _abc2["ケース数"].sum()
                    _abc2["累計比率"] = _abc2["ケース数"].cumsum()/_grand2*100
                    _abc2["ランク"] = pd.cut(_abc2["累計比率"], bins=[-0.01,70,90,100.01], labels=["A(主力)","B(中堅)","C(その他)"])
                    o_win["_年月"] = o_win["_納品日dt"].dt.to_period("M")
                    _win_months = max(1, o_win["_年月"].nunique())
                    _months_active2 = o_win.groupby("製品名")["_年月"].nunique()
                    _mid2 = o_win["_納品日dt"].min() + (o_win["_納品日dt"].max()-o_win["_納品日dt"].min())/2
                    _fh2 = o_win[o_win["_納品日dt"]<_mid2].groupby("製品名")["ケース数"].sum()
                    _sh2 = o_win[o_win["_納品日dt"]>=_mid2].groupby("製品名")["ケース数"].sum()

                    _cand_rows = []
                    for _p in _all_products:
                        _fs = _first_ship.get(_p); _ls = _last_ship.get(_p)
                        _is_new = (_fs is not None) and ((_today_ts2 - _fs).days < _dc_new_grace*30)
                        _cs_win = int(_abc2.loc[_abc2["製品名"]==_p, "ケース数"].sum())
                        _rank = _abc2.loc[_abc2["製品名"]==_p, "ランク"].iloc[0] if _p in _abc2["製品名"].values else None
                        _months_cnt = int(_months_active2.get(_p, 0))
                        _fh_v = float(_fh2.get(_p, 0)); _sh_v = float(_sh2.get(_p, 0))
                        _declining = (_fh_v>0) and (_sh_v <= _fh_v*(1-_dc_decline_pct/100))
                        _no_ship_in_win = _cs_win<=0

                        _reasons = []
                        if _is_new:
                            _tag = "🆕新製品（対象外）"
                        else:
                            if _no_ship_in_win: _reasons.append(f"直近{_dc_period_months}ヶ月間 出荷実績なし")
                            else:
                                if _rank is not None and _rank in _dc_ranks: _reasons.append(f"{_rank}")
                                if _months_cnt < _dc_min_months: _reasons.append(f"出荷月数 {_months_cnt}/{_win_months}ヶ月（少ない）")
                                if _declining: _reasons.append(f"後半に{_dc_decline_pct}%以上減少")
                            _tag = "🗑️ 廃盤検討" if (_no_ship_in_win or (_rank is not None and _rank in _dc_ranks and (_months_cnt<_dc_min_months or _declining))) else ""
                        if _tag:
                            _cand_rows.append({"製品名":_p, "判定":_tag, "理由":"、".join(_reasons) if _reasons else "-",
                                "直近期間ケース数":_cs_win, "ランク":_rank if _rank is not None else "-",
                                "出荷月数":f"{_months_cnt}/{_win_months}" if not _is_new else "-",
                                "初回出荷日":format_date_jp(_fs) if _fs is not None else "不明",
                                "直近出荷日":format_date_jp(_ls) if _ls is not None else "出荷履歴なし"})

                    _cand_df = pd.DataFrame(_cand_rows)
                    _new_df = _cand_df[_cand_df["判定"].str.contains("新製品")] if not _cand_df.empty else pd.DataFrame()
                    _disc_df = _cand_df[_cand_df["判定"].str.contains("廃盤検討")] if not _cand_df.empty else pd.DataFrame()

                    _sc1,_sc2,_sc3 = st.columns(3)
                    _sc1.metric("廃盤検討 候補数", f"{len(_disc_df)} 品目")
                    _sc2.metric("新製品（対象外）", f"{len(_new_df)} 品目")
                    _sc3.metric("マスタ登録 総品目数", f"{len(_all_products)} 品目")

                    if _disc_df.empty:
                        st.success("✅ 現在の基準では廃盤検討候補は見つかりませんでした。")
                    else:
                        st.markdown(f"**🗑️ 廃盤検討候補：{len(_disc_df)}品目**")
                        st.dataframe(_disc_df[["製品名","理由","ランク","出荷月数","直近期間ケース数","初回出荷日","直近出荷日"]].sort_values("直近期間ケース数"),
                            hide_index=True, use_container_width=True, height=min(480, 60+len(_disc_df)*36))
                        excel_or_csv_download(_disc_df, f"廃盤検討候補_{jst_today()}", sheet_name="廃盤検討", key="v3_disc_dl")
                        st.caption("⚠️ このリストは出荷量ベースの機械的な目安です。季節商品・得意先専用品・利益率の高い少量商品などは、上記のヒートマップや現場の状況を必ず確認したうえで最終判断してください。")

                    if not _new_df.empty:
                        with st.expander(f"🆕 新製品として対象外にした品目（{len(_new_df)}品目）"):
                            st.dataframe(_new_df[["製品名","初回出荷日","直近出荷日"]], hide_index=True, use_container_width=True)


        elif _dash_tab == "d6":
            try:
                _src = exclude_adjust(odf) if not odf.empty else odf
                if _src.empty:
                    st.info("受注（出荷）データがありません。")
                else:
                    _today = pd.Timestamp(jst_today())
                    _o = _src[(_src["不良廃棄フラグ"] == False) & (_src["日付未定フラグ"] == False)].copy()
                    _o["日付"] = pd.to_datetime(_o["納品予定日"], errors="coerce").dt.normalize()
                    _o["数量"] = _o["ケース数"].apply(to_int)
                    _o = _o[_o["日付"].notna() & (_o["数量"] > 0) & (~_o["顧客名"].astype(str).str.strip().isin(["", "未指定"]))]
                    _tori = sorted([t for t in _tori_key(cdf).unique().tolist() if t], key=len, reverse=True) if not cdf.empty else []
                    def _to_tori(n):
                        n = str(n).strip()
                        for t in _tori:
                            if n == t or n.startswith((t + " ", t + "　")): return t
                        return re.split(r"[ 　]", n, maxsplit=1)[0]
                    _by = st.radio("集計単位", ["帳合先ごと", "支店ごと（細かく）"], horizontal=True, key="cs_unit")
                    _tmap = {n_: _to_tori(n_) for n_ in _o["顧客名"].unique()} if _by == "帳合先ごと" else {}
                    _o["顧客"] = _o["顧客名"].map(_tmap) if _by == "帳合先ごと" else _o["顧客名"].astype(str).str.strip()
                    _past = _o[_o["日付"] <= _today]
                    _p12 = _past[_past["日付"] > _today - pd.DateOffset(months=12)]
                    st.caption("直近12か月の出荷実績から集計しています。数量は各製品の登録単位です（甲数管理の製品は甲）。")
                    if _p12.empty:
                        st.info("直近12か月の出荷データがありません。")
                    else:
                        _spec = set()
                        if not mst.empty:
                            for _fc in ("特注フラグ", "チャーターフラグ"):
                                if _fc in mst.columns: _spec |= set(mst[mst[_fc].astype(str).str.upper().isin(["TRUE", "1"])]["製品名"])
                        _ctab = render_tabs("dash_cust_tab", [
                            ("c1", "🔁 注文サイクル（製造・在庫）"),
                            ("c2", "🎯 営業（減少・クロスセル）"),
                            ("c3", "📉 製品の見直し"),
                        ])

                        if _ctab == "c1":
                            _d = _p12.groupby(["顧客", "製品名", "日付"], as_index=False)["数量"].sum()
                            _rows = []
                            _future = set(map(tuple, _o[_o["日付"] > _today][["顧客", "製品名"]].drop_duplicates().to_numpy()))
                            for (_c, _p), g in _d.groupby(["顧客", "製品名"]):
                                if len(g) < 3: continue
                                ds = g["日付"].sort_values().tolist()
                                gap = float(np.mean(np.diff([x.value for x in ds]) / 86400e9))
                                if gap <= 0: continue
                                nxt = ds[-1] + pd.Timedelta(days=int(round(gap)))
                                late = (_today - nxt).days
                                if (_c, _p) in _future: stt = "✅ 注文済み"
                                elif late > max(3, 0.5 * gap): stt = "⚠️ 間隔が空いている"
                                elif nxt <= _today + pd.Timedelta(days=7): stt = "⏰ 7日以内に注文見込み"
                                else: stt = ""
                                _rows.append({"顧客": _c, "製品名": _p, "注文回数": len(ds), "平均間隔(日)": int(round(gap)), "平均数量": int(round(g["数量"].mean())),
                                              "最終注文日": ds[-1], "次回予測日": nxt, "状態": stt})
                            if not _rows:
                                st.info("注文が3回以上ある顧客×製品がまだありません。")
                            else:
                                _cy = pd.DataFrame(_rows).sort_values("次回予測日")
                                _soon = _cy[_cy["状態"] == "⏰ 7日以内に注文見込み"]
                                st.markdown("##### ⏰ 7日以内に注文が見込まれる製品（製造の目安）")
                                if _soon.empty:
                                    st.caption("該当はありません。")
                                else:
                                    _pp = _soon.groupby("製品名").agg(見込み顧客数=("顧客", "nunique"), 見込み数量=("平均数量", "sum")).reset_index()
                                    _pp["現在庫"] = _pp["製品名"].map(lambda p: cur_stock(p))
                                    _pp["単位"] = _pp["製品名"].map(unit_long)
                                    st.dataframe(_pp.sort_values("見込み数量", ascending=False), hide_index=True, use_container_width=True)
                                st.markdown("##### 🔁 顧客×製品ごとの注文サイクル")
                                _only = st.checkbox("近日に注文が見込まれる／間隔が空いているものだけ表示", value=True, key="cs_cycle_only")
                                _show = _cy[_cy["状態"].isin(["⏰ 7日以内に注文見込み", "⚠️ 間隔が空いている"])] if _only else _cy
                                _show = _show.copy()
                                _show["最終注文日"] = _show["最終注文日"].map(format_date_jp); _show["次回予測日"] = _show["次回予測日"].map(format_date_jp)
                                st.dataframe(_show, hide_index=True, use_container_width=True, height=min(520, 48 + 36 * max(3, len(_show))))
                                st.caption("次回予測日＝最終注文日＋平均間隔。注文が3回以上ある組み合わせだけを対象にしています。")

                        elif _ctab == "c2":
                            _rec = _past[_past["日付"] > _today - pd.DateOffset(months=3)]
                            _pri = _past[(_past["日付"] <= _today - pd.DateOffset(months=3)) & (_past["日付"] > _today - pd.DateOffset(months=6))]
                            _cu = pd.DataFrame({"前3か月": _pri.groupby("顧客")["数量"].sum(), "直近3か月": _rec.groupby("顧客")["数量"].sum()}).fillna(0).astype(int)
                            _cu["最終注文日"] = _past.groupby("顧客")["日付"].max()
                            _cu = _cu[(_cu["前3か月"] >= 5)].copy()
                            _cu["増減率(%)"] = ((_cu["直近3か月"] - _cu["前3か月"]) / _cu["前3か月"] * 100).round(0).astype(int)
                            _dn = _cu[_cu["増減率(%)"] <= -30].sort_values("増減率(%)").reset_index()
                            st.markdown("##### 📉 出荷が減っている顧客（前3か月より30%以上減）")
                            if _dn.empty: st.caption("該当はありません。")
                            else:
                                _dn["最終注文日"] = _dn["最終注文日"].map(format_date_jp)
                                st.dataframe(_dn[["顧客", "前3か月", "直近3か月", "増減率(%)", "最終注文日"]].head(20), hide_index=True, use_container_width=True)
                            st.markdown("##### 🎯 主力製品をまだ買っていない顧客（クロスセル候補）")
                            _main = _p12[~_p12["製品名"].isin(_spec)].groupby("製品名")["数量"].sum().nlargest(5).index.tolist()
                            _active = set(_rec["顧客"])
                            _xr = []
                            for p in _main:
                                buyers = set(_p12[_p12["製品名"] == p]["顧客"]); miss = sorted(_active - buyers)
                                _xr.append({"主力製品": p, "取引顧客数": len(buyers), "未購入の顧客数": len(miss),
                                            "未購入の顧客": "、".join(miss[:10]) + (f" ほか{len(miss)-10}社" if len(miss) > 10 else "")})
                            st.dataframe(pd.DataFrame(_xr), hide_index=True, use_container_width=True)
                            st.caption("主力製品＝直近12か月の出荷量が多い上位5製品（特注・チャーター品は除く）／対象の顧客＝直近3か月に注文がある顧客。")

                        elif _ctab == "c3":
                            _g = _p12.groupby("製品名").agg(取引顧客数=("顧客", "nunique"), 出荷量=("数量", "sum"), 注文日数=("日付", "nunique")).reset_index()
                            _top = _p12.groupby(["製品名", "顧客"])["数量"].sum().reset_index().sort_values("数量", ascending=False).drop_duplicates("製品名").set_index("製品名")["顧客"]
                            _g["主な顧客"] = _g["製品名"].map(_top)
                            _g["1回あたり"] = (_g["出荷量"] / _g["注文日数"]).round(0).astype(int)
                            _low = _g["出荷量"].quantile(0.25)
                            _one = _g[(_g["取引顧客数"] == 1) & (~_g["製品名"].isin(_spec))].copy()
                            _one["判断の目安"] = _one["出荷量"].map(lambda v: "🔻 1社のみ・少量" if v <= _low else "1社のみ")
                            st.markdown("##### 📉 1社にしか出ていない製品（直近12か月）")
                            if _one.empty: st.caption("該当はありません。")
                            else:
                                st.dataframe(_one.sort_values("出荷量")[["製品名", "主な顧客", "出荷量", "注文日数", "1回あたり", "判断の目安"]], hide_index=True, use_container_width=True, height=min(520, 48 + 36 * max(3, len(_one))))
                                st.caption(f"「少量」＝全製品の出荷量の下位25%（{int(_low):,}以下）。特注・チャーター品は除いています。価格交渉・廃番の判断材料にしてください。")
            except Exception as _e:
                st.error(f"顧客分析の集計でエラーが発生しました: {_e}")
    _render_dash_page()

# ─────────────────────────────────────────────
# ⚙️ マスタ・分析
# ─────────────────────────────────────────────
elif pg == "⚙️ マスタ・分析":
    page_header("⚙️ マスタ")

    import unicodedata
    def _kata_to_hira(s):
        return ''.join(chr(ord(c)-0x60) if 'ァ' <= c <= 'ヶ' else c for c in s)
    def _norm_name(s):
        s = unicodedata.normalize('NFKC', str(s))
        s = re.sub(r'\s+', '', s)
        return _kata_to_hira(s).lower()

    _dupe_msgs = []
    for _label, _series in [("製品名", mst_u["製品名"] if not mst_u.empty else pd.Series(dtype=str)),
                             ("資材名", pk_m["資材名"] if not pk_m.empty else pd.Series(dtype=str))]:
        _names = [str(n) for n in _series.dropna().unique() if str(n).strip()]
        _groups = {}
        for n in _names: _groups.setdefault(_norm_name(n), []).append(n)
        for _k, _v in _groups.items():
            if len(set(_v)) > 1: _dupe_msgs.append((_label, sorted(set(_v))))
    if _dupe_msgs:
        with st.expander(f"🚨 表記ゆれの疑いがある名称を{len(_dupe_msgs)}組検出しました（在庫がずれる主な原因になります）", expanded=True):
            st.markdown('<div class="info-card red" style="background:#FEF2F2;">全角/半角・カタカナ/ひらがな・空白だけが違う「別名」でマスタや資材が登録されていると、受注・製造・棚卸がそれぞれ別の名前に記録され、片方だけ棚卸で合わせても他方がずれたままになります。同じ商品であれば、どちらか一方の名称に統一してください（統一後は、旧名称で登録済みの受注・製造データも新名称に書き換える必要があります）。下の「🔁 製品名の変更」ツールで一括反映できます。</div>', unsafe_allow_html=True)
            for _label, _v in _dupe_msgs:
                st.markdown(f"- **[{_label}]** {' 　⇔　 '.join(_v)}")

    with st.expander("🔁 製品名の変更（旧名称の受注・製造履歴もすべて引き継ぎます）"):
        st.markdown('<div class="info-tip">💡 製品名を変更すると、過去に旧名称で登録された受注・製造・資材ログ・特注チャータースケジュールのデータを、すべて新しい名称に一括で書き換えます。データの紐づけ（履歴・在庫計算）はそのまま維持されます。</div>', unsafe_allow_html=True)
        _rn_c1, _rn_c2 = st.columns(2)
        _rn_old = _rn_c1.selectbox("変更前の製品名", options=[""] + (sorted(mst_u["製品名"].tolist()) if not mst_u.empty else []), key="rn_old_prod", format_func=lambda x: fn(x) if x else "")
        _rn_new = _rn_c2.text_input("変更後の製品名", key="rn_new_prod")
        if _rn_old and _rn_new and _rn_old.strip() != _rn_new.strip():
            _pl_df = st.session_state.get("packaging_logs_df", pd.DataFrame())
            _ss_df = st.session_state.get("special_schedule_df", pd.DataFrame())
            _rn_targets = [
                ("受注データ (orders)", odf, "製品名"),
                ("製造データ (manufactures)", mdf, "製品名"),
                ("資材ログの関連製品名 (packaging_logs)", _pl_df, "関連製品名"),
                ("特注・チャータースケジュール (special_schedule)", _ss_df, "製品名"),
            ]
            _rn_affected = [(nm, int((df[col] == _rn_old).sum())) for nm, df, col in _rn_targets if not df.empty and col in df.columns and (df[col] == _rn_old).any()]
            if _rn_affected:
                st.markdown("**あわせて書き換えられるデータ：**")
                for nm, cnt in _rn_affected: st.markdown(f"- {nm}：{cnt:,} 件")
            else:
                st.caption("この製品名を参照している受注・製造データは見つかりませんでした（マスタのみ変更されます）。")
            if st.button(f"🔁「{_rn_old}」→「{_rn_new}」に一括変更する", type="primary", key="btn_rename_prod"):
                _m2 = mst.copy(); _m2.loc[_m2["製品名"] == _rn_old, "製品名"] = _rn_new
                save_sync("master", _m2)
                cascade_rename(_rn_old, _rn_new)
                flash("success", f"✅「{_rn_old}」を「{_rn_new}」に変更し、関連するすべてのデータを引き継ぎました。")
                st.rerun()

    _mst_tab = render_tabs("mst_tab", [
        ("m1", "📦 製品"),
        ("m2", "🏢 顧客"),
        ("m3", "📦 資材"),
        ("m4", "🚚 運送会社"),
        ("m5", f"⚠️ マスタ未登録品 ({len(_orphan_names)})" if _orphan_names else "⚠️ マスタ未登録品"),
        ("m6", "🏷️ ラベル設定"),
    ])
    if _mst_tab == "m1":
        st.markdown('<div class="info-tip">💡 <b>製造登録区分</b>：製造・受注の登録単位とダンボール消費の計算をシンプルに設定できます。<br>・<b>ケース</b>：1登録で1枚消費<br>・<b>袋</b>：登録数 ÷ 入数 ＝ 消費枚数（例: 10袋登録 ÷ 入数10 = 1枚消費）<br>・<b>甲</b>：登録数 × 甲消費数 ＝ ケース数に換算して管理（例: 5甲登録 × 甲消費数4 ＝ 20ケースとして在庫管理・20枚消費）<br>・<b>甲数管理</b>：在庫・受注・製造を<b>甲のまま</b>管理します（5甲の受注は「5」と登録）。資材は 登録数 × 甲消費数 を消費（例: 5甲 × 4 ＝ 20枚）。この製品の「初期在庫数」「安全在庫数」も甲数で入力してください。<br>※すでにケース換算で登録済みの製品を「甲数管理」へ切り替えるときは、切り替えた日に「棚卸」で甲数の実数を登録し直してください（棚卸より前の履歴は参照されません）。</div>', unsafe_allow_html=True)
        _legacy_kou = mst_u[mst_u["製造登録区分"].astype(str).str.strip() == "甲"]["製品名"].tolist() if (not mst_u.empty and "製造登録区分" in mst_u.columns) else []
        _mgmt_kou = mst_u[mst_u["製造登録区分"].astype(str).str.strip() == "甲数管理"]["製品名"].tolist() if (not mst_u.empty and "製造登録区分" in mst_u.columns) else []
        if _legacy_kou:
            st.warning("🔁 現在「甲（ケースに換算して管理）」の設定になっている製品：" + "、".join(_legacy_kou) + "　→ 甲のまま管理したい製品は、下の表で『製造登録区分』を「甲数管理」に変えて「💾 保存」してください。")
        if _mgmt_kou:
            st.success("✅ 「甲数管理」（甲のまま管理）の製品：" + "、".join(_mgmt_kou))
        em_base = mst.copy()
        
        if "製造登録区分" not in em_base.columns: em_base["製造登録区分"] = em_base.get("資材消費単位", "ケース")
        if "入数" not in em_base.columns: em_base["入数"] = em_base.get("入数(袋/cs)", 10)
        if "甲消費数" not in em_base.columns: em_base["甲消費数"] = em_base.get("甲入数", 4)
        if "製造リードタイム日" not in em_base.columns: em_base["製造リードタイム日"] = 1
        if "特注フラグ" not in em_base.columns: em_base["特注フラグ"] = False
        if "チャーターフラグ" not in em_base.columns: em_base["チャーターフラグ"] = False
        if "ラベル要フラグ" not in em_base.columns: em_base["ラベル要フラグ"] = False
        if "ラベル種別メモ" not in em_base.columns: em_base["ラベル種別メモ"] = ""
        
        _mst_active = ["大カテゴリ","製品名","初期在庫数",
                       "使用資材名","製造登録区分","入数","甲消費数","製造リードタイム日",
                       "時間あたり生産量","歩留まり率","リードタイム時間","安全在庫数","段取りグループ",
                       "特注フラグ","チャーターフラグ","ラベル要フラグ","ラベル種別メモ"]
        
        em_show = em_base[[c for c in _mst_active if c in em_base.columns]]
        st.markdown('<div class="info-tip">💡 <b>特注フラグ／チャーターフラグ</b>：ここでONにした製品は、受注登録時の種別が自動で選択されるほか、既に登録済みの受注も含めて「⭐ 特注・チャータースケジュール」に自動反映されます。</div>', unsafe_allow_html=True)
        em = st.data_editor(em_show, num_rows="dynamic", use_container_width=True, hide_index=True,
            column_config={
                "大カテゴリ": st.column_config.SelectboxColumn(options=[c.split(" ",1)[1] for c in CATS]),
                "使用資材名": st.column_config.SelectboxColumn(options=pk_m.loc[pk_m["区分"] == "資材", "資材名"].tolist() if not pk_m.empty else []),
                "製造登録区分": st.column_config.SelectboxColumn("製造登録区分", options=["ケース","袋","甲","甲数管理"], help="ケース：ケース数で管理／袋：袋数→ケースに換算／甲：甲数→ケースに換算／甲数管理：在庫・受注・製造をすべて甲数のまま管理（資材は 甲数×甲消費数）"),
                "入数": st.column_config.NumberColumn("入数(袋)", min_value=1, step=1, format="%d", help="区分が「袋」の場合：何袋でダンボール1箱になるか"),
                "甲消費数": st.column_config.NumberColumn("甲消費数(枚/甲)", min_value=1, step=1, format="%d", help="区分が「甲」の場合：1甲でダンボールを何箱消費するか"),
                "製造リードタイム日": st.column_config.NumberColumn("製造LT(日)", min_value=0, step=1, format="%d", help="出荷予定日の何日前に製造するか。資材の消費予定日をこの日数分前倒しして発注アラートを計算します。"),
                "初期在庫数": st.column_config.NumberColumn(min_value=0, step=1, format="%d"),
                "時間あたり生産量": st.column_config.NumberColumn("生産量(cs/h)", min_value=1, step=1, format="%d"),
                "歩留まり率": st.column_config.NumberColumn("歩留まり(%)", min_value=1, max_value=100, step=1, format="%d"),
                "リードタイム時間": st.column_config.NumberColumn("LT(h)", min_value=0, step=1, format="%d"),
                "安全在庫数": st.column_config.NumberColumn("安全在庫(cs)", min_value=0, step=1, format="%d"),
                "段取りグループ": st.column_config.TextColumn("段取りG"),
                "特注フラグ": st.column_config.CheckboxColumn("⭐ 特注品"),
                "チャーターフラグ": st.column_config.CheckboxColumn("🚌 チャーター品"),
                "ラベル要フラグ": st.column_config.CheckboxColumn("🏷️ ラベル要", help="ONの製品は、どの顧客でも「ラベル要」として特注・チャータースケジュールに自動表示されます"),
                "ラベル種別メモ": st.column_config.TextColumn("ラベル種別メモ", help="例：製品ラベル、箱ラベル など（カレンダーのマウスオーバーに表示）"),
            }, height=500, key=f"prod_mst_ed_{_content_sig(em_show)}")
        _m1_msg_area = st.container()
        if st.button("💾 製品マスタ保存", type="primary", key="btn_save_prod_mst"):
            try:
                save_target = em.copy() 

                missing_cols = [c for c in mst.columns if c not in save_target.columns]
                if not mst.empty and missing_cols:
                    save_target = pd.concat([save_target, mst[missing_cols].reindex(save_target.index)], axis=1)
                for c in missing_cols:
                    if c not in save_target.columns:
                        save_target[c] = ""

                numeric_cols = ["初期在庫数", "時間あたり生産量", "歩留まり率", "リードタイム時間", "安全在庫数", "入数", "甲消費数", "最小製造ロット", "製造リードタイム日"]
                for col in numeric_cols:
                    if col in save_target.columns:
                        save_target[col] = pd.to_numeric(save_target[col], errors='coerce').fillna(0).astype(int)

                for col in ["特注フラグ","チャーターフラグ","ラベル要フラグ"]:
                    if col in save_target.columns:
                        save_target[col] = save_target[col].fillna(False).astype(bool)

                save_target["製造登録区分"] = save_target["製造登録区分"].replace(["", None], "ケース")
                save_target["大カテゴリ"] = save_target["大カテゴリ"].replace(["", None], "その他")

                _dupnames = lambda d: set(d["製品名"].astype(str).str.strip()[d["製品名"].astype(str).str.strip().duplicated() & (d["製品名"].astype(str).str.strip() != "")])
                _new_dups = _dupnames(save_target) - _dupnames(mst)
                if _new_dups:
                    flash("error", "⚠️ 同じ名前の製品が複数になるため保存しませんでした：" + "、".join(sorted(_new_dups)) + "（名前を重ならないよう直してから保存してください）")
                    st.rerun()
                _renames = []
                for _i in em.index.intersection(em_show.index):
                    _o, _n = str(em_show.at[_i, "製品名"]).strip(), str(em.at[_i, "製品名"]).strip()
                    if _o and _n and _o != _n: _renames.append((_o, _n))

                _saved = save_sync("master", save_target)
                if _saved and _renames:
                    _bad = [f"{o}→{n}" for o, n in _renames if not cascade_rename(o, n)]
                    if _bad:
                        st.session_state.pop("_save_failed_msg", None)
                        flash("warning", "⚠️ 製品マスタは保存しましたが、受注・製造などの履歴の名称書き換えに一部失敗しました（" + "、".join(_bad) + "）。『マスタ未登録品』タブで旧名称を統合してください。")
                    else:
                        flash("success", f"✅ 製品マスタを保存しました（名称変更 {len(_renames)}件：受注・製造などの履歴も新しい名称に書き換えました）。")
                else:
                    flash("success", "✅ 製品マスタを保存しました。")
                st.rerun()
            except Exception as e:
                st.error(f"保存失敗: {e}")
                st.exception(e)
        with _m1_msg_area:
            show_flash_inline()

    elif _mst_tab == "m2":
        _cust_sig = _sig((cdf.fillna("").astype(str).agg("|".join, axis=1)).tolist()) if not cdf.empty else "empty"
        ec = st.data_editor(cdf.copy(), num_rows="dynamic", use_container_width=True, hide_index=True,
                            column_config={"ラベル要フラグ": st.column_config.CheckboxColumn("🏷️ ラベル要", help="ONの顧客の受注は、「ラベル要」として特注・チャータースケジュールに自動表示されます（製品側のフラグや、顧客×製品ルールもあわせて判定）")},
                            key=f"cust_mst_ed_{_cust_sig}")
        _m2_msg_area = st.container()
        if st.button("💾 顧客マスタ保存", type="primary", key="btn_save_cust_mst"):
            _ec = ec[ec.fillna("").astype(str).apply(lambda r: "".join(r).strip() != "", axis=1)]
            save_sync("customers", _ec); flash("success", "✅ 顧客マスタを保存しました。"); st.rerun()
        with _m2_msg_area:
            show_flash_inline()

    elif _mst_tab == "m3":
        st.markdown('<div class="info-tip">💡 原料・備品もこの表の一番下の行に追加できます。<b>区分</b>・<b>単位</b>・<b>単価</b>を入力して保存してください。数量は整数で管理するため、端数が出る原料はgなど小さい単位にしてください。</div>', unsafe_allow_html=True)
        if "管理区分" not in pk_m.columns: pk_m["管理区分"] = "定期発注(自動)"
        ep = st.data_editor(pk_m.copy(), num_rows="dynamic", use_container_width=True, hide_index=True,
            column_config={
                "区分": st.column_config.SelectboxColumn("区分", options=MAT_KINDS, default="資材"),
                "単価": st.column_config.NumberColumn("単価(円)", min_value=0.0, step=0.01, format="%.2f", help="「単位」1つあたりの価格。例：単位がkgなら1kgの価格"),
                "管理区分": st.column_config.SelectboxColumn("管理区分", options=["定期発注(自動)", "都度発注(受注連動)"]),
                "初期在庫": st.column_config.NumberColumn(min_value=0, step=1, format="%d"),
                "発注点": st.column_config.NumberColumn(min_value=0, step=1, format="%d"),
                "発注リードタイム": st.column_config.NumberColumn(min_value=1, step=1, format="%d"),
            }, key=f"pack_mst_ed_{_content_sig(pk_m)}"
        )
        _m3_msg_area = st.container()
        if st.button("💾 資材マスタ保存", type="primary", key="btn_save_pack_mst"): 
            save_sync("packaging_master", ep)
            flash("success", "✅ 資材マスタを保存しました。")
            st.rerun()
        with _m3_msg_area:
            show_flash_inline()

    elif _mst_tab == "m4":
        es = st.data_editor(sh_m.copy(), num_rows="dynamic", use_container_width=True, hide_index=True, key=f"ship_mst_ed_{_content_sig(sh_m)}")
        _m4_msg_area = st.container()
        if st.button("💾 運送会社保存", type="primary", key="btn_save_ship_mst"): save_sync("shipping_master", es); flash("success", "✅ 運送会社マスタを保存しました。"); st.rerun()
        with _m4_msg_area:
            show_flash_inline()

    elif _mst_tab == "m5":
        st.markdown('<div class="info-tip">💡 受注・製造データに存在するが、製品マスタに未登録の製品名の一覧です（特注・チャーター品の反映漏れの原因になります）。<br>①<b>既存製品に統合</b>：この製品名の受注・製造履歴を、選んだ既存マスタ製品名へ一括で付け替えます。件数や数量は一切減りません、名前が揃うだけです。<br>②<b>新規にマスタ登録</b>：この製品名のまま、新しい製品としてマスタに追加します。</div>', unsafe_allow_html=True)
        _m5_msg_area = st.container()
        with _m5_msg_area:
            show_flash_inline()
        if not _orphan_names:
            st.success("✅ マスタ未登録の製品名はありません。")
        else:
            for _oname in _orphan_names:
                _o_ord = odf[odf["製品名"]==_oname] if not odf.empty and "製品名" in odf.columns else pd.DataFrame()
                _o_man = mdf[mdf["製品名"]==_oname] if not mdf.empty and "製品名" in mdf.columns else pd.DataFrame()
                _o_cs = (_o_ord["ケース数"].apply(to_int).sum() if not _o_ord.empty else 0)
                with st.expander(f"⚠️ {_oname} 　（受注{len(_o_ord)}件 / {_o_cs:,}cs）", expanded=False):
                    if not _o_ord.empty:
                        st.dataframe(_o_ord.sort_values("納品予定日",ascending=False).assign(日付=lambda d: d["納品予定日"].apply(format_date_jp))[["日付"] + [c for c in ["顧客名","ケース数","備考"] if c in _o_ord.columns]].head(15), hide_index=True, use_container_width=True)
                    else:
                        st.caption("受注データはありません（製造登録のみに存在）。")
                    _act = st.radio("対応方法", ["① 既存製品に統合する", "② 新規にマスタ登録する"], key=f"orphan_act_{_oname}", horizontal=True)
                    if _act == "① 既存製品に統合する":
                        _target = st.selectbox("統合先の既存製品", options=sorted(mst_u["製品名"].tolist()) if not mst_u.empty else [], index=None, placeholder="選択…", key=f"orphan_target_{_oname}", format_func=fn)
                        if st.button(f"🔗「{_oname}」を統合する", key=f"orphan_merge_{_oname}", type="primary"):
                            if not _target:
                                st.error("統合先の製品を選択してください。")
                            else:
                                _did = False
                                if not odf.empty and "製品名" in odf.columns and (odf["製品名"]==_oname).any():
                                    _no = odf.copy(); _no.loc[_no["製品名"]==_oname, "製品名"] = _target
                                    save_sync("orders", _no); _did = True
                                if not mdf.empty and "製品名" in mdf.columns and (mdf["製品名"]==_oname).any():
                                    _nm = mdf.copy(); _nm.loc[_nm["製品名"]==_oname, "製品名"] = _target
                                    save_sync("manufactures", _nm); _did = True
                                if not sp_s.empty and "製品名" in sp_s.columns and (sp_s["製品名"]==_oname).any():
                                    _ns = sp_s.copy(); _ns.loc[_ns["製品名"]==_oname, "製品名"] = _target
                                    save_sync("special_schedule", _ns); _did = True
                                if _did:
                                    flash("success", f"✅「{_oname}」の受注・製造履歴を「{_target}」に統合しました。")
                                    st.rerun()
                                else:
                                    st.warning("統合対象のデータが見つかりませんでした。")
                    else:
                        _cat_new = st.selectbox("大カテゴリ", options=[c.split(" ",1)[1] for c in CATS], key=f"orphan_cat_{_oname}")
                        _init_new = st.number_input("初期在庫数", min_value=0, step=1, value=0, key=f"orphan_init_{_oname}")
                        _mat_new = st.selectbox("使用資材名", options=pk_m.loc[pk_m["区分"] == "資材", "資材名"].tolist() if not pk_m.empty else [], index=None, placeholder="（任意・後で製品マスタから編集も可）", key=f"orphan_mat_{_oname}")
                        if st.button(f"➕「{_oname}」を新規マスタ登録する", key=f"orphan_add_{_oname}", type="primary"):
                            _new_row = {c: "" for c in mst.columns} if not mst.empty else {}
                            _new_row.update({"製品名": _oname, "大カテゴリ": _cat_new, "初期在庫数": to_int(_init_new), "使用資材名": _mat_new or ""})
                            for _dc, _dv in [("製造登録区分","ケース"),("入数",10),("甲消費数",4),("時間あたり生産量",10),("歩留まり率",95),("リードタイム時間",0),("安全在庫数",0),("段取りグループ","")]:
                                _new_row.setdefault(_dc, _dv)
                            _nmst = pd.concat([mst, pd.DataFrame([_new_row])], ignore_index=True) if not mst.empty else pd.DataFrame([_new_row])
                            save_sync("master", _nmst)
                            flash("success", f"✅「{_oname}」を新規製品としてマスタに登録しました。")
                            st.rerun()

    elif _mst_tab == "m6":
        st.markdown('<div class="info-tip">💡 <b>ラベルが必要かの判定</b>：①下の<b>顧客×製品ルール</b>に該当があれば、その「要／不要」を最優先 → ②なければ、<b>顧客マスタ</b>または<b>製品マスタ</b>の「🏷️ ラベル要」がONなら「要」 → ③どちらでもなければ「不要」。<br>日付未定の受注は対象外で、出荷日が決まった時点から対象になります。顧客名は「帳合先」だけを選ぶと全支店に、「帳合先 支店名」を選ぶとその支店だけに効きます。</div>', unsafe_allow_html=True)
        _lc = ["ID", "顧客名", "製品名", "ラベル要否", "備考"]
        _rules_show = lr_s[[c for c in _lc if c in lr_s.columns]].copy() if not lr_s.empty else pd.DataFrame(columns=_lc)
        _copts = set()
        if not cdf.empty:
            for _, _r in cdf.iterrows():
                _t, _b = str(_r.get("帳合先", "")).strip(), str(_r.get("支店名", "")).strip()
                if _t: _copts.add(_t)
                if _t and _b: _copts.add(f"{_t} {_b}")
        if not odf.empty: _copts |= {str(x).strip() for x in odf["顧客名"].dropna().unique() if str(x).strip() and str(x).strip() != "未指定"}
        if not _rules_show.empty: _copts |= {str(x) for x in _rules_show["顧客名"].dropna().unique() if str(x).strip()}
        _popts = sorted(set(mst_u["製品名"].astype(str)) | ({str(x) for x in _rules_show["製品名"].dropna().unique()} if not _rules_show.empty else set())) if not mst_u.empty else []
        er = st.data_editor(_rules_show, num_rows="dynamic", use_container_width=True, hide_index=True, height=360,
                            column_config={"ID": None,
                                           "顧客名": st.column_config.SelectboxColumn("顧客（帳合先／帳合先 支店）", options=sorted(_copts), width="large"),
                                           "製品名": st.column_config.SelectboxColumn("製品", options=_popts, width="large"),
                                           "ラベル要否": st.column_config.SelectboxColumn("ラベル要否", options=["要", "不要"], width="small"),
                                           "備考": st.column_config.TextColumn("備考・ラベル種別メモ", width="large")},
                            key=f"lbl_rule_ed_{_content_sig(_rules_show)}")
        _m6_msg_area = st.container()
        if st.button("💾 ルールを保存", type="primary", key="btn_save_lbl_rules"):
            _r = er.copy()
            _ok_row = _r["顧客名"].astype(str).str.strip().replace("nan", "").ne("") & _r["製品名"].astype(str).str.strip().replace("nan", "").ne("") & _r["ラベル要否"].isin(["要", "不要"])
            _skipped = int((~_ok_row).sum()); _r = _r[_ok_row].copy()
            _r["_k"] = _r["顧客名"].map(_lnorm) + "|" + _r["製品名"].astype(str)
            _dups = int(_r["_k"].duplicated(keep="last").sum()); _r = _r.drop_duplicates("_k", keep="last").drop(columns="_k")
            _r["ID"] = [str(i) if (pd.notna(i) and str(i).strip() not in ("", "nan")) else new_id() for i in _r["ID"]]
            _r["備考"] = _r["備考"].fillna("").astype(str)
            if _r.empty:
                with get_write_lock():
                    _okc, _ = _overwrite_verified(get_or_create_ws("label_rules", "500", "10"), [SHEET_COLS["label_rules"]])
                if _okc: st.session_state["label_rules_df"] = pd.DataFrame(columns=SHEET_COLS["label_rules"]); st.cache_data.clear(); bump_data_ver()
                flash("success" if _okc else "error", "✅ ルールをすべて削除しました。" if _okc else "⚠️ 保存できませんでした。もう一度お試しください。")
            else:
                _sv = save_sync("label_rules", _r[_lc])
                _note = (f"（未入力の行 {_skipped}件は保存していません）" if _skipped else "") + (f"（同じ顧客×製品の重複 {_dups}件は、下の行を採用）" if _dups else "")
                flash("success", f"✅ ラベルルールを保存しました（{len(_r)}件）。{_note}")
            st.rerun()
        with _m6_msg_area:
            show_flash_inline()
