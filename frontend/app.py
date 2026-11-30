import os
import uuid
import httpx
import pandas as pd
import streamlit as st

DEFAULT_API_BASE = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

st.set_page_config(
    page_title="OrderFlow Ops — Payment & Order Simulation",
    page_icon="💳",
    layout="wide",
)

st.markdown(
    """
    <style>
    .sim-banner {
        background: linear-gradient(90deg, #0f172a 0%, #1e293b 100%);
        color: #f8fafc;
        border-left: 5px solid #38bdf8;
        padding: 12px 16px;
        border-radius: 8px;
        margin-bottom: 16px;
        font-size: 0.9rem;
    }
    .kpi-card {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 14px 16px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .badge-paid, .badge-succeeded, .badge-processed {
        background-color: #dcfce7; color: #166534; padding: 2px 8px; border-radius: 999px; font-weight: 600; font-size: 0.78rem;
    }
    .badge-pending, .badge-initiated, .badge-authorized {
        background-color: #fef9c3; color: #854d0e; padding: 2px 8px; border-radius: 999px; font-weight: 600; font-size: 0.78rem;
    }
    .badge-failed, .badge-cancelled, .badge-refunded, .badge-ignored_duplicate, .badge-ignored_out_of_order {
        background-color: #fee2e2; color: #991b1b; padding: 2px 8px; border-radius: 999px; font-weight: 600; font-size: 0.78rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Sidebar configuration & auth
with st.sidebar:
    st.title("💳 OrderFlow Ops")
    st.caption("Fintech Operations & Simulation Control Plane")
    api_base = st.text_input("FastAPI Base URL", value=DEFAULT_API_BASE)

    if "auth_token" not in st.session_state:
        st.session_state["auth_token"] = ""
    if "user_email" not in st.session_state:
        st.session_state["user_email"] = ""

    auth_mode = st.radio("Auth Method", ["Login (Email/Password)", "API Key / Bearer Token"])
    if auth_mode == "Login (Email/Password)":
        login_email = st.text_input("Email", value="merchant@orderflow.sim")
        login_pass = st.text_input("Password", type="password", value="MerchantPass123!")
        if st.button("Authenticate", type="primary"):
            try:
                r = httpx.post(f"{api_base}/auth/login", json={"email": login_email, "password": login_pass}, timeout=10.0)
                if r.status_code == 200:
                    data = r.json()
                    st.session_state["auth_token"] = data["access_token"]
                    st.session_state["user_email"] = data["user"]["email"]
                    st.success(f"Signed in as {data['user']['email']} ({data['user']['role']})")
                else:
                    st.error(r.text)
            except Exception as exc:
                st.error(f"Connection error: {exc}")
    else:
        manual_token = st.text_input("Bearer JWT or API Key", value=st.session_state["auth_token"])
        if st.button("Use Token"):
            st.session_state["auth_token"] = manual_token.strip()
            st.success("Token set.")

    if st.session_state["auth_token"]:
        st.info(f"Active session: `{st.session_state['user_email'] or 'Token Configured'}`")

    nav = st.radio(
        "Navigation",
        [
            "Overview",
            "Orders & Checkout Simulator",
            "Webhook Inspector & Simulator",
            "State & Ledger Explorer",
        ],
    )

st.markdown(
    '<div class="sim-banner">🧪 <b>SIMULATION ENVIRONMENT ONLY:</b> All payments, refunds, idempotency locks, and provider webhooks are simulated locally. <b>Never real money.</b></div>',
    unsafe_allow_html=True,
)

headers = {}
if st.session_state["auth_token"]:
    headers["Authorization"] = f"Bearer {st.session_state['auth_token']}"


def safe_get(path: str, require_auth: bool = True):
    req_headers = headers if require_auth else {}
    with httpx.Client(base_url=api_base, timeout=10.0) as client:
        resp = client.get(path, headers=req_headers)
        resp.raise_for_status()
        return resp.json()


try:
    products = safe_get("/products/", require_auth=False)
    webhook_events = safe_get("/webhooks/events", require_auth=False)
except Exception as exc:
    st.error(f"Backend unreachable at `{api_base}`: {exc}")
    st.stop()

orders_data = []
payments_data = []
idem_data = []
if st.session_state["auth_token"]:
    try:
        orders_data = safe_get("/orders/")
        payments_data = safe_get("/payments/")
        idem_data = safe_get("/payments/idempotency-records")
    except httpx.HTTPStatusError as exc:
        st.warning(f"Auth check notice ({exc.response.status_code}): sign in via the sidebar to view protected orders/payments.")


# ==============================================================================
# VIEW 1: OVERVIEW
# ==============================================================================
if nav == "Overview":
    st.subheader("Operational Overview")

    total_vol_cents = sum(p["amount_cents"] for p in payments_data if p["status"] in {"succeeded", "refunded"})
    tx_count = len(payments_data)
    succeeded_count = sum(1 for p in payments_data if p["status"] == "succeeded")
    success_rate = round((succeeded_count / tx_count) * 100, 1) if tx_count > 0 else 0.0
    processed_wh = sum(1 for w in webhook_events if w["processing_status"] == "processed")
    wh_health = f"{processed_wh}/{len(webhook_events)} processed" if webhook_events else "0 events"

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Simulated Volume", f"${total_vol_cents / 100:,.2f}")
    k2.metric("Transactions", tx_count)
    k3.metric("Success Rate", f"{success_rate}%")
    k4.metric("Webhook Health", wh_health)

    col_left, col_right = st.columns([2, 1])
    with col_left:
        st.markdown("### Recent Payments")
        if payments_data:
            df_pay = pd.DataFrame(payments_data)
            df_pay["amount_usd"] = df_pay["amount_cents"] / 100.0
            st.dataframe(
                df_pay[["id", "order_id", "provider_ref", "amount_usd", "currency", "status", "idempotency_key"]],
                use_container_width=True,
            )
        else:
            st.info("Sign in via the sidebar to inspect payment transactions.")

    with col_right:
        st.markdown("### Order Status Breakdown")
        if orders_data:
            status_counts = pd.Series([o["status"] for o in orders_data]).value_counts()
            st.bar_chart(status_counts)
        else:
            st.info("No order metrics available yet.")


# ==============================================================================
# VIEW 2: ORDERS & CHECKOUT SIMULATOR
# ==============================================================================
elif nav == "Orders & Checkout Simulator":
    st.subheader("Orders & Simulated Checkout")

    st.markdown("### Inventory & Products")
    if products:
        df_prod = pd.DataFrame(products)
        df_prod["price_usd"] = df_prod["price_cents"] / 100.0
        st.dataframe(df_prod[["id", "sku", "name", "price_usd", "currency", "stock_quantity", "version"]], use_container_width=True)

    c_order, c_pay = st.columns(2)

    with c_order:
        st.markdown("### 1. Create Order (Row-Locked Stock)")
        with st.form("create_order_form"):
            prod_map = {f"{p['sku']} — {p['name']} (${p['price_cents']/100:.2f}, stock={p['stock_quantity']})": p["id"] for p in products}
            sel_prod = st.selectbox("Select Product", list(prod_map.keys()))
            qty = st.number_input("Quantity", min_value=1, max_value=50, value=1)
            order_idem = st.text_input("Order Idempotency-Key (optional)", value=f"ord_idem_{uuid.uuid4().hex[:8]}")
            submit_ord = st.form_submit_button("Place Order", type="primary")

            if submit_ord:
                req_headers = {**headers}
                if order_idem.strip():
                    req_headers["Idempotency-Key"] = order_idem.strip()
                r = httpx.post(
                    f"{api_base}/orders/",
                    json={"items": [{"product_id": prod_map[sel_prod], "quantity": int(qty)}], "currency": "USD"},
                    headers=req_headers,
                    timeout=10.0,
                )
                if r.status_code == 201:
                    st.success(f"Order #{r.json()['id']} created with status '{r.json()['status']}'.")
                    st.rerun()
                else:
                    st.error(f"Order failed ({r.status_code}): {r.text}")

    with c_pay:
        st.markdown("### 2. Simulate Payment & Idempotency")
        pending_orders = [o for o in orders_data if o["status"] == "pending"]
        if "last_pay_idem" not in st.session_state:
            st.session_state["last_pay_idem"] = f"pay_idem_{uuid.uuid4().hex[:8]}"

        with st.form("sim_payment_form"):
            if pending_orders:
                ord_map = {f"Order #{o['id']} (${o['total_amount_cents']/100:.2f} {o['currency']})": o["id"] for o in pending_orders}
                sel_ord = st.selectbox("Pending Order", list(ord_map.keys()))
            else:
                sel_ord = None
                st.info("No pending orders right now.")

            outcome = st.selectbox("Simulated Outcome", ["succeeded", "authorized", "failed"])
            pay_idem = st.text_input("Idempotency-Key", key="pay_idem_input", value=st.session_state["last_pay_idem"])
            pay_btn = st.form_submit_button("Submit Simulated Payment", type="primary", disabled=sel_ord is None)

            if pay_btn and sel_ord is not None:
                st.session_state["last_pay_idem"] = pay_idem
                r = httpx.post(
                    f"{api_base}/payments/",
                    json={"order_id": ord_map[sel_ord], "simulate_outcome": outcome},
                    headers={**headers, "Idempotency-Key": pay_idem},
                    timeout=10.0,
                )
                if r.status_code == 201:
                    st.success(f"Payment #{r.json()['id']} -> {r.json()['status']} (ref: {r.json()['provider_ref']})")
                    st.rerun()
                else:
                    st.error(f"Payment response ({r.status_code}): {r.text}")

        if st.button("🔁 Send Duplicate Idempotency Key (Test Replay Protection)") and pending_orders:
            target_order_id = pending_orders[0]["id"]
            dup_r = httpx.post(
                f"{api_base}/payments/",
                json={"order_id": target_order_id, "simulate_outcome": "succeeded"},
                headers={**headers, "Idempotency-Key": st.session_state["last_pay_idem"]},
                timeout=10.0,
            )
            st.info(f"Duplicate replay status: {dup_r.status_code} | Body: {dup_r.json()}")

    st.divider()
    st.markdown("### 3. Simulate Refund on Succeeded Payment")
    refundable = [p for p in payments_data if p["status"] == "succeeded"]
    if refundable:
        with st.form("refund_form"):
            ref_map = {f"Payment #{p['id']} (Order #{p['order_id']}, ${p['amount_cents']/100:.2f}, {p['provider_ref']})": p["id"] for p in refundable}
            sel_ref = st.selectbox("Succeeded Payment", list(ref_map.keys()))
            ref_idem = st.text_input("Refund Idempotency-Key", value=f"ref_idem_{uuid.uuid4().hex[:8]}")
            ref_reason = st.text_input("Reason", value="Simulated customer refund")
            if st.form_submit_button("Issue Simulated Refund"):
                rr = httpx.post(
                    f"{api_base}/payments/{ref_map[sel_ref]}/refund",
                    json={"reason": ref_reason},
                    headers={**headers, "Idempotency-Key": ref_idem},
                    timeout=10.0,
                )
                if rr.status_code == 200:
                    st.success(f"Payment #{rr.json()['id']} refunded!")
                    st.rerun()
                else:
                    st.error(f"Refund failed ({rr.status_code}): {rr.text}")
    else:
        st.info("No succeeded payments eligible for simulated refund.")


# ==============================================================================
# VIEW 3: WEBHOOK INSPECTOR & SIMULATOR
# ==============================================================================
elif nav == "Webhook Inspector & Simulator":
    st.subheader("Webhook Simulator & Event Audit Log")

    with st.form("webhook_sim_form"):
        c1, c2, c3 = st.columns(3)
        ev_id = c1.text_input("Event ID", value=f"evt_sim_{uuid.uuid4().hex[:8]}")
        ev_type = c2.selectbox(
            "Event Type",
            ["payment.authorized", "payment.succeeded", "payment.failed", "payment.refunded", "order.cancelled"],
        )
        tamper = c3.checkbox("Tamper HMAC Signature (expect 401)", value=False)

        c4, c5, c6 = st.columns(3)
        p_id = c4.number_input("Payment ID (optional)", min_value=0, value=payments_data[0]["id"] if payments_data else 0)
        o_id = c5.number_input("Order ID (optional)", min_value=0, value=orders_data[0]["id"] if orders_data else 0)
        p_ref = c6.text_input("Provider Ref (optional)", value="")

        if st.form_submit_button("Sign & Dispatch Webhook", type="primary"):
            sign_req = {
                "event_id": ev_id,
                "event_type": ev_type,
                "payment_id": int(p_id) if p_id > 0 else None,
                "order_id": int(o_id) if o_id > 0 else None,
                "provider_ref": p_ref.strip() or None,
                "tamper_signature": tamper,
            }
            signed = httpx.post(f"{api_base}/webhooks/simulate-sign", json=sign_req, timeout=10.0).json()
            wh_resp = httpx.post(
                f"{api_base}/webhooks/provider",
                content=signed["raw_body"].encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Signature": signed["signature"]},
                timeout=10.0,
            )
            st.write(f"Webhook HTTP Response: `{wh_resp.status_code}`")
            st.json(wh_resp.json())
            st.rerun()

    st.markdown("### Recorded Webhook Events")
    if webhook_events:
        st.dataframe(
            pd.DataFrame(webhook_events)[
                ["id", "event_id", "event_type", "signature_valid", "processing_status", "attempts", "error_message", "occurred_at"]
            ],
            use_container_width=True,
        )
    else:
        st.info("No webhook events recorded yet.")


# ==============================================================================
# VIEW 4: STATE & LEDGER EXPLORER
# ==============================================================================
elif nav == "State & Ledger Explorer":
    st.subheader("State & Idempotency Ledger Explorer")

    st.markdown("### Orders")
    if orders_data:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "id": o["id"],
                        "user_id": o["user_id"],
                        "status": o["status"],
                        "total_usd": o["total_amount_cents"] / 100.0,
                        "currency": o["currency"],
                        "items_count": len(o.get("items", [])),
                        "created_at": o["created_at"],
                    }
                    for o in orders_data
                ]
            ),
            use_container_width=True,
        )

    st.markdown("### Payments")
    if payments_data:
        st.dataframe(pd.DataFrame(payments_data), use_container_width=True)

    st.markdown("### Idempotency Records")
    if idem_data:
        st.dataframe(pd.DataFrame(idem_data), use_container_width=True)
