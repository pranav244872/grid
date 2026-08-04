import time, json, subprocess, httpx
BASE = "http://localhost:5000/api"
FAILS = []

def db_trail_last():
    code = ("import sqlite3, json\n"
            "conn=sqlite3.connect('/app/data/catalog.db')\n"
            "conn.row_factory=sqlite3.Row\n"
            "e=conn.execute(\"SELECT session_id, trigger_event, at_risk, risk_score, root_cause_id, confidence, guardrail_applied, decision_source FROM evaluation_log ORDER BY id DESC LIMIT 1\").fetchone()\n"
            "sid=e['session_id'] if e else None\n"
            "i=conn.execute(\"SELECT root_cause_id, decision_source, headline FROM intervention_log WHERE session_id=? ORDER BY id DESC LIMIT 1\", (sid,)).fetchone() if sid else None\n"
            "print(json.dumps({'ev': dict(e) if e else None, 'iv': dict(i) if i else None}))")
    out = subprocess.run(["docker", "exec", "-i", "cartflip_storefront", "python3", "-"],
                         input=code, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(out.stdout.strip())
    except ValueError:
        return {"ev": None, "iv": None}

def db_sql(sql):
    code = ("import sqlite3, json\n"
            "conn=sqlite3.connect('/app/data/catalog.db'); conn.row_factory=sqlite3.Row\n"
            f"r=conn.execute({sql!r}).fetchone()\n"
            "conn.commit()\n"
            "print(json.dumps(dict(r) if r else None))")
    out = subprocess.run(["docker", "exec", "-i", "cartflip_storefront", "python3", "-"],
                         input=code, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(out.stdout.strip())
    except ValueError:
        return None

def db_count(sql):
    code = ("import sqlite3, json\n"
            "conn=sqlite3.connect('/app/data/catalog.db'); conn.row_factory=sqlite3.Row\n"
            f"r=conn.execute({sql!r}).fetchone()\n"
            "conn.commit()\n"
            "print(json.dumps(r['c']))")
    out = subprocess.run(["docker", "exec", "-i", "cartflip_storefront", "python3", "-"],
                         input=code, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(out.stdout.strip())
    except ValueError:
        return -1

def db_all(sql):
    code = ("import sqlite3, json\n"
            "conn=sqlite3.connect('/app/data/catalog.db'); conn.row_factory=sqlite3.Row\n"
            "rs=conn.execute(%s).fetchall()\n"
            "print(json.dumps([dict(r) for r in rs]))")
    out = subprocess.run(["docker", "exec", "-i", "cartflip_storefront", "python3", "-"],
                         input=code, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(out.stdout.strip())
    except ValueError:
        return []

def wait_state(c, timeout=30):
    d = None
    last = None
    for _ in range(int(timeout / 0.5)):
        d = c.get(f"{BASE}/session/current").json()
        if d.get("state") in ("specific", "guardrail_default"):
            return d
        if d.get("state") not in ("none", "evaluating"):
            last = d
        time.sleep(0.5)
    return last or d

def reset(c, secs=0.8):
    c.post(f"{BASE}/cart/reset")
    time.sleep(secs)

def beat(c, sku):
    return c.post(f"{BASE}/products/{sku}/heartbeat").json()

def iv_count():
    return db_count("SELECT COUNT(*) AS c FROM intervention_log")

def phase(tag, ok, detail):
    print(f"  [{'PASS' if ok else 'FAIL'}] {tag}: {detail}")
    if not ok:
        FAILS.append(tag)

def run(pass_no):
    print(f"\n===== DRY RUN #{pass_no} =====")
    c = httpx.Client(timeout=30.0)
    r = c.post(f"{BASE}/auth/login", json={"username": "arjun.mehta", "password": "password123"})
    c.headers.update({"Authorization": f"Bearer {r.json()['token']}"})

    # A) FAST native RC_PRICE: add Fujifilm then REMOVE (decisive, ~2s) — P1
    reset(c)
    t0 = time.time()
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    time.sleep(0.4)
    c.post(f"{BASE}/cart/remove", json={"sku_id": "SKU-CAM-003"})
    time.sleep(1.0)
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    dt = time.time() - t0
    ok = (d.get("root_cause_id") == "RC_PRICE"
          and d.get("confidence") is not None
          and tr["ev"]["confidence"] is not None
          and d.get("confidence") == tr["ev"]["confidence"]
          and tr["ev"]["decision_source"] == "taxonomy_rule" and tr["ev"]["guardrail_applied"] == 0)
    phase("A) FAST RC_PRICE via remove (P1 rule)", ok,
          f"state={d.get('state', 'modal')} cause={d.get('root_cause_id')} conf={d.get('confidence')} src={tr['ev']['decision_source']} elapsed={dt:.1f}s")

    # C) close fallback on a low-bucket session: Asics (bucket 5) + one PDP touch
    #    + idle to the 120s close. No rule fires (P3 needs bucket >= 8, P4 needs
    #    4+ views) → Model B decides; RC_DELIVERY (old label space) must never
    #    leak, and eval/intervention rows must agree.
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-FAS-004"})
    time.sleep(50)
    c.get(f"{BASE}/products/SKU-FAS-004")
    time.sleep(66)
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    ev_cause = tr.get("ev", {}).get("root_cause_id") if tr.get("ev") else None
    iv_cause = tr.get("iv", {}).get("root_cause_id") if tr.get("iv") else None
    ok = (tr.get("ev") and tr["ev"].get("trigger_event") == "window_close"
          and tr["ev"].get("decision_source") == "model"
          and ev_cause != "RC_DELIVERY" and iv_cause != "RC_DELIVERY"
          and (iv_cause is None or iv_cause == ev_cause))
    phase("C) close fallback: model decides, RC_DELIVERY never leaks (remap)", ok,
          f"state={d.get('state')} ev_cause={ev_cause} iv_cause={iv_cause} src={tr.get('ev',{}).get('decision_source')}")

    # D) COMPARISON recipe: iPhone in cart + Samsung + OnePlus PDPs (3 same-category
    #    SKUs) + 4 dwell beats (42s covers both 30s/40s randomized floors). skus=3
    #    always satisfies the P2 SKU threshold, so this fires in every session.
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-MOB-001"})
    time.sleep(0.4)
    c.get(f"{BASE}/products/SKU-MOB-002")
    c.get(f"{BASE}/products/SKU-MOB-003")
    time.sleep(10.5)
    beat(c, "SKU-MOB-003")
    time.sleep(10.5)
    beat(c, "SKU-MOB-003")
    time.sleep(10.5)
    beat(c, "SKU-MOB-003")
    time.sleep(10.5)
    beat(c, "SKU-MOB-003")
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    cur = c.get(f"{BASE}/session/current").json()
    ok = (tr["ev"] and tr["ev"]["root_cause_id"] == "RC_COMPARISON" and tr["ev"]["decision_source"] == "taxonomy_rule")
    sim_titles = [s.get("title", "") for s in cur.get("similar_products", [])]
    ok = ok and any("iPhone" in t or "Samsung" in t for t in sim_titles)
    phase("D) COMPARISON (3 same-category SKUs + 4 beats, P2 rule)", ok,
          f"state={d.get('state')} cause={tr.get('ev',{}).get('root_cause_id')} src={tr.get('ev',{}).get('decision_source')} similar={sim_titles[:2]}")

    # D2) negative: a bare search must NOT trigger any widget (eval runs, stays quiet)
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-MOB-001"})
    iv_before = iv_count()
    c.post(f"{BASE}/search", json={"query": "playstation"})
    time.sleep(6)
    d = wait_state(c, timeout=5)
    ok = (d.get("state") != "specific" and d.get("root_cause_id") is None
          and iv_count() == iv_before)
    phase("D2) search alone stays quiet (no widget)", ok,
          f"state={d.get('state')} new_interventions={iv_count() - iv_before}")

    # E) reset lifecycle clean
    reset(c)
    d = wait_state(c, timeout=5)
    ok = d.get("state") == "none"
    phase("E) reset lifecycle clean", ok, f"state={d.get('state')} headline={d.get('headline')!r}")

    # ── F) STICKER SHOCK + offer matrix (deterministic, instant) ──
    # F1) single EMI-eligible item (Fujifilm X-T5 ₹1,69,999) -> EMI modal
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    m = c.post(f"{BASE}/cart/remove-preview", json={"sku_id": "SKU-CAM-003"}).json()["modal"]
    ok = m.get("tier") == "emi" and m.get("offer_type") == "emi" and "3 EMIs of ₹56,670" in m.get("headline", "")
    phase("F1) single EMI-eligible -> EMI modal", ok,
          f"tier={m.get('tier')} offer={m.get('offer_type')} headline={m.get('headline')!r}")

    # F2) multi-SKU (Fujifilm + Asics) -> free_delivery modal with a real midnight deadline
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-FAS-004"})
    m = c.post(f"{BASE}/cart/remove-preview", json={"sku_id": "SKU-FAS-004"}).json()["modal"]
    now_ms = int(time.time() * 1000)
    ok = m.get("offer_type") == "free_delivery" and m.get("offer_expires_at") and m["offer_expires_at"] > now_ms
    phase("F2) multi-SKU -> free-delivery offer", ok,
          f"offer={m.get('offer_type')} expires={m.get('offer_expires_at')} (now={now_ms})")

    # F3) single non-EMI item (Samsung M15 ₹12,999) -> free-delivery offer
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-MOB-011"})
    m = c.post(f"{BASE}/cart/remove-preview", json={"sku_id": "SKU-MOB-011"}).json()["modal"]
    ok = m.get("offer_type") == "free_delivery"
    phase("F3) single non-EMI item -> free-delivery offer", ok,
          f"offer={m.get('offer_type')} tier={m.get('tier')}")

    # F4) sticker-shock math: Fujifilm ₹1,69,999 -> GST 30,600 + delivery 17,000 = 2,17,599
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    cart = c.get(f"{BASE}/cart").json()
    ok = (cart["tax_amount"] == 30600 and cart["delivery_fee"] == 17000
          and cart["total"] == 217599 and cart["delivery_waived"] is False)
    phase("F4) sticker-shock math (18% GST + 10% delivery)", ok,
          f"subtotal={cart['subtotal']} tax={cart['tax_amount']} fee={cart['delivery_fee']} total={cart['total']}")

    # F5) claim waiver (via modal intervention) -> fee 0, persists after new adds
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    m = c.post(f"{BASE}/cart/remove-preview", json={"sku_id": "SKU-CAM-003"}).json()["modal"]
    w = c.post(f"{BASE}/cart/waive_delivery",
               json={"intervention_id": m["intervention_id"]}).json()
    cart = c.get(f"{BASE}/cart").json()
    ok = w.get("ok") and cart["delivery_waived"] and cart["delivery_fee"] == 0 and cart["total"] == 200599
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-FAS-004"})
    cart2 = c.get(f"{BASE}/cart").json()
    ok = ok and cart2["delivery_waived"] and cart2["delivery_fee"] == 0 and cart2["count"] == 2 and cart2["total"] == 219478
    phase("F5) waiver claim -> fee 0, persists on new adds", ok,
          f"total={cart['total']} waived={cart['delivery_waived']} after_add fee={cart2['delivery_fee']} total2={cart2['total']}")

    # F6) waiver claim flips the intervention row to interacted (checkout_now)
    uid = db_sql("SELECT id AS uid FROM users WHERE username='arjun.mehta'")["uid"]
    sid = db_sql(f"SELECT session_id AS sid FROM user_state WHERE user_id = {uid}")["sid"]
    row = db_sql("SELECT ia.action FROM intervention_actions ia JOIN intervention_log il "
                 "ON ia.intervention_id = il.id WHERE il.session_id = ? "
                 "ORDER BY ia.action_ts DESC LIMIT 1".replace("?", repr(sid)))
    ok = row and row.get("action") == "checkout_now"
    phase("F6) waiver claim logged as interacted/checkout_now", ok, f"action={row}")

    # F7) expired waiver -> fee charged again (server re-validation).
    # Cart holds Fujifilm + Asics: subtotal 1,85,998, GST 33,480, fee 18,600 -> 2,38,078.
    db_sql(f"UPDATE user_state SET delivery_waived_until = 1 WHERE user_id = {uid}")
    cart = c.get(f"{BASE}/cart").json()
    ok = cart["delivery_waived"] is False and cart["delivery_fee"] == 18600 and cart["total"] == 238078
    phase("F7) expired waiver -> delivery fee returns", ok,
          f"waived={cart['delivery_waived']} fee={cart['delivery_fee']} total={cart['total']}")

    # ── G) TAXONOMY WIDGETS (randomized floors: 30s/40s 50-50, views 4/5 50-50) ──
    # G1) PRIORITY demo: 2-SKU cart + FAST beats (5s x4 -> 5 views by 20s, under any
    #     30s floor) -> RC_QUALITY. Deep dwelling wins over P3/offers on views.
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-FAS-004"})
    c.get(f"{BASE}/products/SKU-FAS-004")
    time.sleep(5)
    beat(c, "SKU-FAS-004")
    time.sleep(5)
    beat(c, "SKU-FAS-004")
    time.sleep(5)
    beat(c, "SKU-FAS-004")
    time.sleep(5)
    beat(c, "SKU-FAS-004")
    d = wait_state(c, timeout=15)
    ok = (d.get("root_cause_id") == "RC_QUALITY" and d.get("decision_source") == "taxonomy_rule")
    phase("G1) 2-SKU + fast beats -> RC_QUALITY (P4 beats P3/offers)", ok,
          f"cause={d.get('root_cause_id')} src={d.get('decision_source')} headline={d.get('headline')!r}")

    # G2) DELIVERY recipe: search once (blocks P4) + dwell 4 beats (42s covers both
    #     floors) -> P3 RC_PRICE -> EMI anchored to the CART item (never stale).
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    c.post(f"{BASE}/search", json={"query": "fujifilm"})
    c.get(f"{BASE}/products/SKU-CAM-003")
    time.sleep(10.5)
    beat(c, "SKU-CAM-003")
    time.sleep(10.5)
    beat(c, "SKU-CAM-003")
    time.sleep(10.5)
    beat(c, "SKU-CAM-003")
    time.sleep(10.5)
    beat(c, "SKU-CAM-003")
    d = wait_state(c, timeout=15)
    anchor = (d.get("anchor_product") or {}).get("sku_id")
    h = d.get("headline") or ""
    ok = (d.get("root_cause_id") == "RC_PRICE" and d.get("offer_type") == "emi"
          and "₹56,670" in h and anchor == "SKU-CAM-003"
          and "9,695" not in h and "Nike" not in (d.get("headline") or "") + (d.get("body") or ""))
    phase("G2) search + dwell -> EMI anchored to cart item (P3)", ok,
          f"offer={d.get('offer_type')} anchor={anchor} headline={h!r}")

    # G3) QUALITY recipe: 5 rapid PDP opens (5 views, well under 30s) + one beat ->
    #     RC_QUALITY (P4 has no dwell gate; both view coins satisfied).
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-MOB-001"})
    for _ in range(5):
        c.get(f"{BASE}/products/SKU-MOB-001")
        time.sleep(0.3)
    time.sleep(1.0)
    beat(c, "SKU-MOB-001")
    d = wait_state(c, timeout=15)
    ok = (d.get("root_cause_id") == "RC_QUALITY" and d.get("decision_source") == "taxonomy_rule")
    phase("G3) 5 quick PDP opens + beat -> RC_QUALITY (P4, no dwell gate)", ok,
          f"cause={d.get('root_cause_id')} src={d.get('decision_source')} headline={d.get('headline')!r}")

    # G4) OFFERS recipe: search (blocks P4) + view_offers on Bose (bucket 7) + 4
    #     beats -> deterministic_override RC_PRICE (conf >= 0.70).
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-AUD-002"})
    c.post(f"{BASE}/search", json={"query": "headphones"})
    c.get(f"{BASE}/products/SKU-AUD-002")
    c.post(f"{BASE}/products/SKU-AUD-002/view_offers")
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    d = wait_state(c, timeout=15)
    ok = (d.get("root_cause_id") == "RC_PRICE" and d.get("decision_source") == "deterministic_override"
          and d.get("confidence") is not None and d.get("confidence") >= 0.70)
    phase("G4) search + view_offers + dwell -> deterministic RC_PRICE override", ok,
          f"cause={d.get('root_cause_id')} src={d.get('decision_source')} conf={d.get('confidence')} offer={d.get('offer_type')}")

    # G5) quiet beats (search blocks P4, bucket 7 blocks P3) -> Model B fallback at close
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-AUD-002"})
    c.get(f"{BASE}/products/SKU-AUD-002")
    c.post(f"{BASE}/search", json={"query": "headphones"})
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    time.sleep(10.5)
    beat(c, "SKU-AUD-002")
    time.sleep(3)
    d = wait_state(c, timeout=5)
    iv_quiet = iv_count()
    beat_evals = db_all(
        "SELECT trigger_event, decision_source, root_cause_id FROM evaluation_log "
        "WHERE trigger_event='heartbeat' ORDER BY id DESC LIMIT 3")
    quiet_ok = (d.get("state") != "specific" and beat_evals
                and all(e["decision_source"] == "taxonomy_rule" and e["root_cause_id"] is None for e in beat_evals))
    phase("G5a) quiet beats: no widget, taxonomy checked, no rule fired", quiet_ok,
          f"state={d.get('state')} beats={beat_evals} interventions={iv_quiet}")
    time.sleep(100)
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    close_ok = (iv_count() == iv_quiet + 1 and tr["ev"]["trigger_event"] == "window_close"
                and tr["ev"]["decision_source"] == "model"
                and tr["iv"]["decision_source"] == "model")
    phase("G5b) window close -> Model B fallback decides (no rule fired)", close_ok,
          f"close_cause={tr.get('ev',{}).get('root_cause_id')} ev_src={tr.get('ev',{}).get('decision_source')} "
          f"iv_src={tr.get('iv',{}).get('decision_source')} state={d.get('state')}")

    # G6) DELIVERY recipe (multi-SKU): search + 2-SKU cart (different categories —
    #     same-category pairs would fire P2) + 4 beats -> FREE-DELIVERY widget (P3).
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-FAS-004"})
    c.post(f"{BASE}/search", json={"query": "camera"})
    c.get(f"{BASE}/products/SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    d = wait_state(c, timeout=15)
    ok = (d.get("root_cause_id") == "RC_PRICE" and d.get("offer_type") == "free_delivery"
          and d.get("headline") == "Free delivery on this order (today only)"
          and d.get("decision_source") == "taxonomy_rule")
    phase("G6) search + 2-SKU + dwell -> FreeDeliveryWidget (P3)", ok,
          f"cause={d.get('root_cause_id')} offer={d.get('offer_type')} src={d.get('decision_source')} headline={d.get('headline')!r}")

    # G7) THE ORIGINAL BUG REPRO: add Fujifilm -> open Asics -> MUST stay silent;
    #     search + dwell beats then fire EMI anchored to the CART item only
    #     (never the browsed Asics / stale Nike anchor).
    reset(c)
    iv_before = iv_count()
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    time.sleep(0.4)
    c.get(f"{BASE}/products/SKU-FAS-004")
    time.sleep(4)
    d = wait_state(c, timeout=8)
    silent_ok = (d.get("state") != "specific" and iv_count() == iv_before
                 and (d.get("headline") or "") == "")
    view_evals = db_all(
        "SELECT decision_source, root_cause_id FROM evaluation_log "
        "WHERE trigger_event='product_detail_view' ORDER BY id DESC LIMIT 3")
    silent_ok = silent_ok and all(e["root_cause_id"] is None for e in view_evals)
    phase("G7a) add Fujifilm + open Asics -> SILENT (old bug: instant EMI)", silent_ok,
          f"state={d.get('state')} interventions={iv_count()} view_evals={view_evals}")
    c.post(f"{BASE}/search", json={"query": "fujifilm"})
    time.sleep(6.5)
    beat(c, "SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    time.sleep(10.5)
    beat(c, "SKU-FAS-004")
    d = wait_state(c, timeout=15)
    anchor = (d.get("anchor_product") or {}).get("sku_id")
    h = d.get("headline") or ""
    emi_ok = (d.get("root_cause_id") == "RC_PRICE" and d.get("offer_type") == "emi"
              and anchor == "SKU-CAM-003" and "₹56,670" in h
              and "no longer in your cart" not in (d.get("body") or "")
              and "Nike" not in (d.get("headline") or "") + (d.get("body") or ""))
    phase("G7b) search + dwell -> EMI for cart item only (anchored, never stale)", emi_ok,
          f"offer={d.get('offer_type')} anchor={anchor} headline={h!r}")

    reset(c)
    c.close()

for i in (1, 2):
    run(i)
print("\nRESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAIL -> {FAILS}")
