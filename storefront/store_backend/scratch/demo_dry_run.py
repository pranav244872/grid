import time, json, subprocess, httpx
BASE = "http://localhost:5000/api"
FAILS = []

def db_trail_last():
    code = ("import sqlite3, json\n"
            "conn=sqlite3.connect('/app/data/catalog.db')\n"
            "conn.row_factory=sqlite3.Row\n"
            "e=conn.execute(\"SELECT trigger_event, at_risk, risk_score, root_cause_id, confidence, guardrail_applied, decision_source FROM evaluation_log ORDER BY id DESC LIMIT 1\").fetchone()\n"
            "i=conn.execute(\"SELECT root_cause_id, decision_source, headline FROM intervention_log ORDER BY id DESC LIMIT 1\").fetchone()\n"
            "print(json.dumps({'ev': dict(e) if e else None, 'iv': dict(i) if i else None}))")
    out = subprocess.run(["docker", "exec", "-i", "cartflip_storefront", "python3", "-"],
                         input=code, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(out.stdout.strip())
    except ValueError:
        return {"ev": None, "iv": None}

def db_max_eval_id():
    code = ("import sqlite3, json\n"
            "conn=sqlite3.connect('/app/data/catalog.db')\n"
            "e=conn.execute('SELECT COALESCE(MAX(id),0) AS m FROM evaluation_log').fetchone()\n"
            "print(json.dumps({'max': e['m']}))")
    out = subprocess.run(["docker", "exec", "-i", "cartflip_storefront", "python3", "-"],
                         input=code, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(out.stdout.strip())["max"]
    except ValueError:
        return -1

def wait_state(c, timeout=30):
    d = None
    for _ in range(int(timeout / 0.5)):
        d = c.get(f"{BASE}/session/current").json()
        if d.get("state") not in ("none", "evaluating"):
            return d
        time.sleep(0.5)
    return d

def reset(c, secs=0.8):
    c.post(f"{BASE}/cart/reset")
    time.sleep(secs)

def phase(tag, ok, detail):
    print(f"  [{'PASS' if ok else 'FAIL'}] {tag}: {detail}")
    if not ok:
        FAILS.append(tag)

def run(pass_no):
    print(f"\n===== DRY RUN #{pass_no} =====")
    c = httpx.Client(timeout=30.0)
    r = c.post(f"{BASE}/auth/login", json={"username": "arjun.mehta", "password": "password123"})
    c.headers.update({"Authorization": f"Bearer {r.json()['token']}"})

    # A) FAST native RC_PRICE: add PS5 then REMOVE (decisive, ~2s)
    reset(c)
    t0 = time.time()
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-CAM-003"})
    time.sleep(0.4)
    c.post(f"{BASE}/cart/remove", json={"sku_id": "SKU-CAM-003"})
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    dt = time.time() - t0
    ok = (d.get("root_cause_id") == "RC_PRICE" and d.get("confidence") and d["confidence"] > 0.9
          and tr["ev"]["decision_source"] == "model" and tr["ev"]["guardrail_applied"] == 0)
    phase("A) FAST RC_PRICE via remove", ok,
          f"state={d['state']} cause={d.get('root_cause_id')} conf={d.get('confidence')} src=model elapsed={dt:.1f}s")

    # B) delivery override (immediate, deterministic, conf none)
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-BOK-002"})
    t0 = time.time()
    c.post(f"{BASE}/products/SKU-BOK-002/delivery_info")
    dt = time.time() - t0
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    ok = (d.get("root_cause_id") == "RC_DELIVERY" and d.get("confidence") is None
          and tr["iv"] and tr["iv"]["decision_source"] == "deterministic_override")
    phase("B) RC_DELIVERY override", ok,
          f"state={d['state']} cause={d.get('root_cause_id')} conf={d.get('confidence')} iv_src={tr.get('iv',{}).get('decision_source')} elapsed={dt:.1f}s")

    # C) delivery native: add cheap, wait 50s, one PDP touch, wait to 120s close
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-BOK-002"})
    time.sleep(50)
    c.get(f"{BASE}/products/SKU-BOK-002")
    time.sleep(66)
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    ok = (tr["ev"] and tr["ev"]["root_cause_id"] == "RC_DELIVERY" and tr["ev"]["decision_source"] == "model"
          and tr["ev"]["guardrail_applied"] == 0)
    phase("C) DELIVERY native (spread 50s + idle to 120s close)", ok,
          f"state={d.get('state')} ev_cause={tr.get('ev',{}).get('root_cause_id')} src={tr.get('ev',{}).get('decision_source')} conf={tr.get('ev',{}).get('confidence')}")

    # D) comparison native: add book, open a same-category product (recommended/similar card click)
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-BOK-002"})
    time.sleep(0.4)
    c.get(f"{BASE}/products/SKU-BOK-003")
    d = wait_state(c, timeout=15)
    tr = db_trail_last()
    cur = c.get(f"{BASE}/session/current").json()
    ok = (tr["ev"] and tr["ev"]["root_cause_id"] == "RC_COMPARISON" and tr["ev"]["decision_source"] == "model")
    sim_titles = [s.get("title", "") for s in cur.get("similar_products", [])]
    ok = ok and any("Atomic Habits" in t for t in sim_titles)
    phase("D) COMPARISON native (similar-product click)", ok,
          f"state={d.get('state')} cause={tr.get('ev',{}).get('root_cause_id')} src={tr.get('ev',{}).get('decision_source')} conf={tr.get('ev',{}).get('confidence')} similar={sim_titles[:2]}")

    # D2) negative: a bare search must NOT trigger the comparison widget
    reset(c)
    c.post(f"{BASE}/cart/add", json={"sku_id": "SKU-BOK-002"})
    baseline_id = db_max_eval_id()
    c.post(f"{BASE}/search", json={"query": "playstation"})
    time.sleep(6)
    d = wait_state(c, timeout=5)
    new_max = db_max_eval_id()
    ok = (d.get("state") == "none" and new_max == baseline_id)
    phase("D2) search alone stays quiet (no comparison)", ok,
          f"state={d.get('state')} new_evals={new_max - baseline_id}")

    # E) reset lifecycle clean
    reset(c)
    d = wait_state(c, timeout=5)
    ok = d.get("state") == "none"
    phase("E) reset lifecycle clean", ok, f"state={d.get('state')} headline={d.get('headline')!r}")
    c.close()

for i in (1, 2):
    run(i)
print("\nRESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAIL -> {FAILS}")