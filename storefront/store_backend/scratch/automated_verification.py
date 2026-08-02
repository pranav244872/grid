import time
import httpx

BASE_URL = "http://localhost:5000/api"
# Dedicated test account — the demo account (priya.sharma) may have a live
# browser tab firing heartbeats, which pollutes the shared session's window.
CREDENTIALS = {"username": "arjun.mehta", "password": "password123"}

def run_tests():
    print("=" * 60)
    print("RUNNING LIVE API SCENARIOS VERIFICATION")
    print("=" * 60)
    
    # 1. Login to retrieve token
    client = httpx.Client(timeout=30.0)
    r = client.post(f"{BASE_URL}/auth/login", json=CREDENTIALS)
    r.raise_for_status()
    token = r.json()["token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    print("✅ Authenticated successfully.")

    def reset_state():
        client.post(f"{BASE_URL}/cart/reset")
        time.sleep(0.5)

    def wait_decision():
        """Poll /session/current until the evaluation settles (state is never
        the transient 'evaluating'), up to 20s, then return the decision."""
        for _ in range(40):
            dec = client.get(f"{BASE_URL}/session/current").json()
            if dec.get("state") != "evaluating":
                return dec
            time.sleep(0.5)
        return dec

    # --- Scenario 1: Comparison shopping (2 similar products in same category) ---
    print("\n--- Testing Scenario 1: RC_COMPARISON (2 similar products) ---")
    reset_state()
    # Add product A (Books category)
    client.post(f"{BASE_URL}/cart/add", json={"sku_id": "SKU-BOK-002"})
    # View product B (same category: Books & Stationery)
    client.get(f"{BASE_URL}/products/SKU-BOK-001")
    time.sleep(1)
    
    dec = wait_decision()
    print(f"Decision State: state={dec.get('state')}, cause={dec.get('root_cause_id')}, at_risk={dec.get('at_risk')}")
    assert dec.get("at_risk") == 1, "Expected user to be at risk"
    assert dec.get("root_cause_id") == "RC_COMPARISON", "Expected root cause to be RC_COMPARISON"
    print("✅ Scenario 1 (Comparison) passed successfully.")

    # --- Scenario 2: Quality scrutiny (2+ views on same SKU, dwell >= 15s) ---
    print("\n--- Testing Scenario 2: RC_QUALITY (PDP dwell >= 15s) ---")
    reset_state()
    # Add product A
    client.post(f"{BASE_URL}/cart/add", json={"sku_id": "SKU-BOK-002"})
    
    # Simulate dwell by posting heartbeats
    print("Simulating 15-second dwell with heartbeats...")
    client.post(f"{BASE_URL}/products/SKU-BOK-002/heartbeat") # at 0s
    time.sleep(5)
    client.post(f"{BASE_URL}/products/SKU-BOK-002/heartbeat") # at 5s
    time.sleep(11) # crosses 15s limit
    
    # View detail once more to trigger evaluation
    client.get(f"{BASE_URL}/products/SKU-BOK-002")
    time.sleep(1)

    dec = wait_decision()
    print(f"Decision State: state={dec.get('state')}, cause={dec.get('root_cause_id')}, at_risk={dec.get('at_risk')}")
    assert dec.get("at_risk") == 1, "Expected user to be at risk"
    assert dec.get("root_cause_id") == "RC_QUALITY", "Expected root cause to be RC_QUALITY"
    print("✅ Scenario 2 (Quality) passed successfully.")

    # --- Scenario 3: Price sensitivity (removal) ---
    print("\n--- Testing Scenario 3: RC_PRICE (cart removal) ---")
    reset_state()
    # Add product A
    client.post(f"{BASE_URL}/cart/add", json={"sku_id": "SKU-BOK-002"})
    # Remove product A
    client.post(f"{BASE_URL}/cart/remove", json={"sku_id": "SKU-BOK-002"})
    time.sleep(1)

    dec = wait_decision()
    print(f"Decision State: state={dec.get('state')}, cause={dec.get('root_cause_id')}, at_risk={dec.get('at_risk')}")
    assert dec.get("at_risk") == 1, "Expected user to be at risk"
    assert dec.get("root_cause_id") == "RC_PRICE", "Expected root cause to be RC_PRICE"
    print("✅ Scenario 3 (Price) passed successfully.")

    # --- Scenario 4: Delivery trigger (manual click) ---
    print("\n--- Testing Scenario 4: RC_DELIVERY (manual click) ---")
    reset_state()
    # Add product A
    client.post(f"{BASE_URL}/cart/add", json={"sku_id": "SKU-BOK-002"})
    # Trigger delivery manually
    client.post(f"{BASE_URL}/products/SKU-BOK-002/delivery_info")
    time.sleep(1)

    dec = wait_decision()
    print(f"Decision State: state={dec.get('state')}, cause={dec.get('root_cause_id')}, at_risk={dec.get('at_risk')}")
    assert dec.get("at_risk") == 1, "Expected user to be at risk"
    assert dec.get("root_cause_id") == "RC_DELIVERY", "Expected root cause to be RC_DELIVERY"
    print("✅ Scenario 4 (Delivery) passed successfully.")

    print("\n" + "=" * 60)
    print("ALL API SCENARIOS VERIFIED SUCCESSFULLY!")
    print("=" * 60)

if __name__ == "__main__":
    run_tests()
