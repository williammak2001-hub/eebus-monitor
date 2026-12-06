import os
import re
import time
from datetime import datetime,timezone,timedelta
HKT=timezone(timedelta(hours=8))
from datetime import datetime, timezone, timedelta
HKT = timezone(timedelta(hours=8))
import threading
import requests
import streamlit as st
from playwright.sync_api import sync_playwright

# 首次在雲端啟動時自動安裝 Chromium 瀏覽器核心
if not os.path.exists("/tmp/pw_installed"):
    os.system("playwright install chromium")
    with open("/tmp/pw_installed", "w") as f:
        f.write("ok")

st.set_page_config(page_title="永東巴士餘票監測站", page_icon="🚌", layout="centered")
st.title("🚌 永東巴士餘票監測站")
st.caption("中山完美金鷹廣場（逸衡酒店） ➔ 香港沙田（希爾頓中心）")

TELEGRAM_BOT_TOKEN = st.secrets.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = st.secrets.get("TELEGRAM_CHAT_ID", "")

# 使用共享狀態保存背景執行緒設定與最新紀錄
@st.cache_resource
def get_shared_state():
    return {
        "day": "26",
        "time": "19:15",
        "running": True,
        "last_check": "尚未執行",
        "last_status": "等待首次檢查...",
        "last_notified": 0
    }

state = get_shared_state()

def send_telegram(message: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = "https://" + "api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendMessage"
    try:
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": message}, timeout=10)
    except Exception:
        pass

def check_once(day_str: str, time_str: str):
    target_url = "https://" + "www." + "myeebus" + ".com/eebusfans/"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]
            )
            page = browser.new_page()
            page.goto(target_url, wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1500)

            page.locator("div").filter(has_text=re.compile(r"^请选择$")).first.click()
            page.get_by_text("香港").click()
            page.get_by_text("中山").nth(1).click()
            page.locator("div").filter(has_text=re.compile(r"^请选择$")).first.click()
            page.get_by_text("沙田(希尔顿中心)").click()
            page.get_by_role("button").nth(2).click()
            page.locator("div").filter(has_text=re.compile(r"^香港$")).click()
            page.locator("[id=\"22555042\"]").click()
            page.get_by_role("list").filter(has_text="香港 深圳 珠海").locator("[id=\"2\"]").click()
            page.locator("div").filter(has_text=re.compile(r"^请选择$")).first.click()
            page.get_by_text("完美金鹰广场（逸衡酒店）").click()
            page.get_by_text("沙田(希尔顿中心)").click()
            page.get_by_role("textbox", name="请选择").click()
            page.get_by_role("gridcell", name=day_str, exact=False).first.click()
            page.get_by_role("button", name="确定").click()
            page.get_by_role("button", name="点击查询").first.click()

            page.wait_for_timeout(4000)
            body_text = page.inner_text("body")
            browser.close()
    except Exception as e:
        return "ERROR", f"⚠️ 連線或查詢超時：{str(e)[:80]}"

    idx = body_text.find(time_str)
    if idx == -1:
        return "NOT_FOUND", f"❓ 12月{day_str}日 未找到 {time_str} 班次"
    snippet = body_text[max(0, idx - 80):min(len(body_text), idx + 140)]

    if any(w in snippet for w in ["售罄", "满座", "无票", "已满"]):
        return "SOLD_OUT", f"❌ 12月{day_str}日 {time_str} 班次已顯示「售罄」！"
    if "紧张" in snippet:
        return "LOW_STOCK", f"🚨 12月{day_str}日 {time_str} 班次餘票緊張（顯示「紧张」，少於 10 張）！"
    if "有票" in snippet or "选为单程并购票" in snippet:
        return "PLENTY", f"✅ 12月{day_str}日 {time_str} 班次：餘票充足（顯示「有票」，大於 10 張）"
    return "UNKNOWN", f"❓ 無法識別狀態（{time_str}）"

def background_worker():
    while True:
        if state["running"]:
            code, msg = check_once(state["day"], state["time"])
            now_hk = datetime.now(HKT).strftime("%H:%M:%S (香港時間)")
            state["last_check"] = now_hk
            state["last_status"] = msg
            if code in ["LOW_STOCK", "SOLD_OUT"] and (time.time() - state["last_notified"] > 3600):
                send_telegram(msg + "\n立即購票：https://" + "www." + "myeebus" + ".com/eebusfans/")
                state["last_notified"] = time.time()
        time.sleep(300)

if "worker_started" not in state:
    state["worker_started"] = True
    t = threading.Thread(target=background_worker, daemon=True)
    t.start()

# ================= 手機網頁控制介面 =================
with st.container(border=True):
    st.subheader("⚙️ 監測目標設定")
    col1, col2 = st.columns(2)
    with col1:
        days = [str(d) for d in range(6, 32)]
        selected_day = st.selectbox("2026年12月 日期", days, index=days.index(state["day"]))
    with col2:
        selected_time = st.text_input("出發時間（如 19:15）", value=state["time"])
    
    auto_toggle = st.toggle("開啟背景每 5 分鐘自動監測", value=state["running"])

    if selected_day != state["day"] or selected_time != state["time"] or auto_toggle != state["running"]:
        state["day"] = selected_day
        state["time"] = selected_time
        state["running"] = auto_toggle
        state["last_notified"] = 0
        st.toast("✅ 設定已更新並套用到背景監測！")

with st.container(border=True):
    st.subheader("📊 最新餘票狀態")
    st.write(f"**上次自動檢查時間**：`{state['last_check']}`")
    st.info(state["last_status"])

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("🔍 立即手動檢查", use_container_width=True):
            with st.spinner("正在查詢永東系統..."):
                code, msg = check_once(state["day"], state["time"])
                state["last_check"] = datetime.now(HKT).strftime("%H:%M:%S (香港時間)") + " (手動)"
                state["last_status"] = msg
                if code in ["LOW_STOCK", "SOLD_OUT"]:
                    send_telegram(msg)
                st.rerun()
    with col_btn2:
        if st.button("📲 發送測試通知", use_container_width=True):
            send_telegram(f"🔔 測試成功！你的永東巴士雲端監測面板連線正常（目前目標：12月{state['day']}日 {state['time']}）。")
            st.success("已發送測試訊息到你的 Telegram！")
