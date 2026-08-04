"""
One-off catalog enrichment: adds believable `specs_json` + `reviews_json` to
every product in storefront/store_backend/data/catalog.db so the PDP renders
a real Amazon/Flipkart-grade detail page (no images — those are wired manually).

Deterministic per SKU: re-running produces identical output.
"""

import hashlib
import json
import os
import random
import sqlite3

DB = os.path.join(os.path.dirname(__file__), "data", "catalog.db")

NAMES = [
    "Rahul Sharma", "Priya Patel", "Amit Verma", "Sneha Reddy", "Vikram Singh",
    "Ananya Iyer", "Rohan Mehta", "Divya Nair", "Karan Kapoor", "Meera Joshi",
    "Aditya Kulkarni", "Kavya Menon", "Nikhil Rao", "Shruti Agrawal", "Arjun Khanna",
    "Pooja Bhatia", "Siddharth Chopra", "Neha Tandon", "Ishaan Gupta", "Tanvi Desai",
]

REVIEW_TITLES = [
    "Exactly as described", "Worth every rupee", "Great buy, no regrets",
    "Exceeded my expectations", "Solid product for the price",
    "Happy with the purchase", "Would recommend to anyone",
    "Good quality, fast delivery", "Impressive performance",
    "Bang for the buck", "Minor issues but overall great",
    "Delivered on time, well packed",
]

REVIEW_TEXTS = [
    "Bought this {title} last week. Build quality feels premium and it works exactly as advertised. Packing was solid and delivery was quick.",
    "I compared this {title} with a few alternatives before buying. This one won on value — the {brand} service network was a plus too.",
    "Using the {title} daily for the past month. No issues so far, battery/performance has been consistent. Would recommend checking offers before buying.",
    "The {title} arrived in perfect condition. Setup was easy and the build feels solid. My family loves it.",
    "Been a {brand} user for years, so this was an easy choice. The {title} does not disappoint — great experience overall.",
    "Solid pick. The {title} does what it says and looks good doing it. Delivery was faster than the estimate.",
    "Great value at this price point. I was skeptical about the {title} but it exceeded expectations. Five stars.",
    "Purchased the {title} during a sale. The discount made it a no-brainer. Everything works perfectly out of the box.",
    "The {title} is exactly what I needed. Simple, reliable, and well built. Customer support responded quickly to my query.",
    "Second {brand} product I own. The {title} feels well engineered and the finish is great. Very satisfied.",
    "One small hiccup with the initial setup, but a quick chat with support fixed it. The {title} has been great since.",
    "Ordered the {title} for my parents. They found it easy to use, which says a lot. Very happy with the purchase.",
]

PROS_TEMPLATES = [
    "Premium build and finish", "Excellent performance for daily use",
    "Great value at this price", "Long-lasting battery",
    "Solid after-sales support", "Easy setup, works out of the box",
]

CONS_TEMPLATES = [
    "Slightly on the heavier side", "Average in-box accessories",
    "Could be quieter in use", "Price is a touch premium",
    "Manual could be more detailed", "Warranty registration takes effort",
]

SPEC_TEMPLATES = {
    "Mobiles & Smartphones": [
        ("General", ["In The Box", "Model Number", "Model Name", "Color", "Sim Type",
                     "Hybrid Sim Slot", "Touchscreen", "OTG Compatible", "Upscaling"]),
        ("Display", ["Display Type", "Screen Size", "Resolution", "Resolution Type",
                     "Refresh Rate", "Peak Brightness"]),
        ("Camera", ["Rear Camera Setup", "Rear Camera Features", "Front Camera",
                    "Video Recording", "Optical Zoom"]),
        ("Battery & Charging", ["Battery Capacity", "Charging Speed", "Fast Charging",
                                "Wireless Charging"]),
        ("Connectivity", ["5G Support", "Wi-Fi", "Bluetooth", "USB Type", "NFC"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Laptops & Computers": [
        ("General", ["Model Number", "Series", "Suitable For", "Color", "Weight",
                     "Battery Backup", "OS Architecture"]),
        ("Processor & Memory", ["Processor Brand", "Processor Name", "Processor Variant",
                                "Core Count", "Clock Speed", "Cache", "Graphic Processor",
                                "RAM", "RAM Type", "SSD Capacity"]),
        ("Display & I/O", ["Display Size", "Display Resolution", "Display Type",
                           "Refresh Rate", "Keyboard", "Touchpad", "Ports"]),
        ("Connectivity", ["Wi-Fi", "Bluetooth", "USB Ports", "HDMI", "Headphone Jack"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Audio & Headphones": [
        ("General", ["Model Number", "Color", "Weight", "Type", "Fit", "Foldable"]),
        ("Sound", ["Driver Size", "Driver Type", "Active Noise Cancellation",
                   "Microphone", "Impedance", "Frequency Response"]),
        ("Battery & Charging", ["Battery Capacity", "Playback Time", "Charging Time",
                                "Fast Charging", "Standby Time"]),
        ("Connectivity", ["Bluetooth Version", "Wireless Range", "Multipoint Pairing",
                          "USB Type", "Aux Support"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Smartwatches & Wearables": [
        ("General", ["Model Number", "Dial Shape", "Dial Color", "Strap Color",
                     "Strap Material", "Display Size", "Weight"]),
        ("Features", ["Compatibility", "Water Resistance", "Battery Life",
                      "Charging Time", "Sensors", "Activity Tracking",
                      "Call & Message Alerts"]),
        ("Connectivity", ["Bluetooth Version", "GPS", "Wi-Fi", "NFC"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Cameras": [
        ("General", ["Model Number", "Type", "Body Material", "Weight"]),
        ("Imaging", ["Sensor Type", "Effective Pixels", "ISO Range", "Shutter Speed",
                     "Max Video Resolution", "Image Stabilization", "Autofocus Points"]),
        ("Features", ["Screen", "Viewfinder", "Storage Support", "Battery Life",
                      "Wireless Connectivity", "Microphone Input"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Gaming Consoles": [
        ("General", ["Model Number", "Platform", "Color", "Weight", "Power Supply"]),
        ("Performance", ["Processor", "GPU", "RAM", "Storage", "Ray Tracing"]),
        ("Display & Sound", ["Max Output Resolution", "HDR Support", "Audio Technology", "HDMI Standard"]),
        ("Controllers & Connectivity", ["Included Controller", "Haptic Feedback", "Wi-Fi", "Bluetooth", "USB Ports"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Home Electronics & TVs": [
        ("Display", ["Display Size", "Display Type", "Resolution", "Refresh Rate",
                     "HDR Support", "Viewing Angle", "Contrast Ratio"]),
        ("Smart Features", ["Operating System", "Voice Assistant", "Screen Mirroring",
                            "Apps & Streaming", "In-Built Memory"]),
        ("Sound & I/O", ["Audio Output", "Speaker Configuration", "HDMI Ports",
                         "USB Ports", "Bluetooth", "Wi-Fi"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Home & Kitchen Appliances": [
        ("General", ["Model Number", "Type", "Color", "Weight", "Power Source"]),
        ("Performance", ["Capacity", "Power Consumption", "Noise Level", "Speed Settings",
                         "Filter Type", "Energy Rating"]),
        ("Features", ["Smart Features", "Safety Features", "Maintenance", "Dust Capacity"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Fashion & Sneakers": [
        ("General", ["Model Number", "Sport Type", "Color", "Weight"]),
        ("Material & Build", ["Upper Material", "Sole Material", "Closure", "Cushioning",
                              "Insole", "Outsole"]),
        ("Fit", ["Size Range", "Width", "Occasion", "Care Instructions"]),
        ("Warranty", ["Warranty Summary"]),
    ],
    "Sports & Fitness": [
        ("General", ["Model Number", "Type", "Color", "Weight"]),
        ("Performance", ["Max Load Capacity", "Speed Settings", "Display Type",
                         "Resistance Level", "Foldable"]),
        ("Features", ["Safety Features", "App Connectivity", "Assembly", "Warranty"]),
        ("Warranty", ["Warranty Summary"]),
    ],
}

DISPLAY_TYPES = ["AMOLED", "LTPO AMOLED", "Super AMOLED", "IPS LCD", "Liquid Retina",
                 "OLED", "Mini LED", "QNED"]
RESOLUTIONS = ["FHD+ (2400 x 1080)", "QHD+ (3200 x 1440)", "4K (3840 x 2160)",
               "FHD (1920 x 1080)", "WQXGA (2880 x 1620)", "8K (7680 x 4320)",
               "2K (2560 x 1440)"]
CHARGING = ["67W", "100W", "120W", "45W", "25W", "33W", "18W", "15W"]
BATTERIES = ["5000 mAh", "4600 mAh", "5500 mAh", "4000 mAh", "3700 mAh", "5100 mAh",
             "6000 mAh", "4300 mAh"]
WARRANTY = ["1 Year Brand Warranty", "2 Year Brand Warranty",
            "1 Year Warranty + 1 Year Extended Protection", "6 Months Warranty"]


def seed_for(sku_id: str) -> random.Random:
    return random.Random(int(hashlib.md5(sku_id.encode()).hexdigest(), 16) % (2**32))


def build_specs(sku: dict) -> list:
    rng = seed_for(sku["sku_id"])
    cat = sku["category"]
    brand = sku["brand"]
    price = sku["price_inr"]
    groups = SPEC_TEMPLATES.get(cat, SPEC_TEMPLATES["Mobiles & Smartphones"])

    def pick(vals, bias=None):
        if bias and bias in vals:
            return bias
        return rng.choice(vals)

    lookup = {}
    for gname, labels in groups:
        for label in labels:
            val = None
            if "Model Number" in label:
                val = f"{brand.upper()}-{sku['sku_id'].split('-')[-1]}"
            elif "Model Name" in label:
                val = sku["title"].split("(")[0].strip()
            elif "Color" in label or "Dial Color" in label or "Strap Color" in label:
                val = pick(["Midnight Black", "Space Grey", "Titanium Silver", "Deep Blue",
                            "Arctic White", "Sage Green", "Graphite", "Slate", "Rose Gold"])
            elif "Display Type" in label:
                val = pick(DISPLAY_TYPES)
            elif "Resolution" in label or "Display Resolution" in label:
                val = pick(RESOLUTIONS)
            elif "Refresh Rate" in label:
                val = pick(["120 Hz", "144 Hz", "90 Hz", "60 Hz"])
            elif "Battery" in label:
                val = pick(BATTERIES)
            elif "Charging Speed" in label or "Fast Charging" in label:
                val = pick(CHARGING)
            elif "Warranty" in label:
                val = pick(WARRANTY)
            elif "Wi-Fi" in label:
                val = pick(["Wi-Fi 6 (802.11ax)", "Wi-Fi 7", "Wi-Fi 5 (802.11ac)"])
            elif "Bluetooth" in label:
                val = pick(["Bluetooth 5.3", "Bluetooth 5.2", "Bluetooth 5.0"])
            elif "RAM" in label and "Type" not in label:
                val = pick(["8 GB", "12 GB", "16 GB", "6 GB", "32 GB"])
            elif "Storage" in label or "SSD" in label:
                val = pick(["128 GB", "256 GB", "512 GB", "1 TB"])
            elif "Processor Brand" in label:
                val = brand if brand not in ("Amazon", "Decathlon") else "MediaTek"
            elif "Price" in label:
                val = f"Rs {int(price):,}"
            else:
                val = pick(["Yes", "No", "Standard", "Premium", "Included", "Not Required"])
            lookup[label] = val

    out = []
    for gname, labels in groups:
        out.append({"group": gname,
                    "items": [{"label": lb, "value": lookup.get(lb, "—")} for lb in labels]})
    return out


def build_reviews(sku: dict) -> list:
    rng = seed_for(sku["sku_id"] + ":reviews")
    n = rng.randint(4, 6)
    names = rng.sample(NAMES, n)
    reviews = []
    for i in range(n):
        rating = max(3, min(5, round(sku["rating"] + rng.choice([-1, 0, 0, 1]))))
        day = rng.randint(3, 60)
        reviews.append({
            "id": i + 1,
            "author": names[i],
            "rating": rating,
            "title": rng.choice(REVIEW_TITLES),
            "text": rng.choice(REVIEW_TEXTS).format(title=sku["title"], brand=sku["brand"]),
            "date": f"2026-{rng.randint(6, 7):02d}-{day:02d}",
            "verified": rng.random() < 0.85,
            "helpful": rng.randint(2, 40),
        })
    reviews.sort(key=lambda r: -r["rating"])
    return reviews


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cols = {r[1] for r in conn.execute("PRAGMA table_info(products)")}
    if "specs_json" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN specs_json TEXT")
    if "reviews_json" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN reviews_json TEXT")
    rows = conn.execute("SELECT * FROM products").fetchall()
    n_spec = n_rev = 0
    for sku in rows:
        specs = build_specs(sku)
        reviews = build_reviews(sku)
        conn.execute(
            "UPDATE products SET specs_json = ?, reviews_json = ? WHERE sku_id = ?",
            (json.dumps(specs, ensure_ascii=False),
             json.dumps(reviews, ensure_ascii=False), sku["sku_id"]),
        )
        n_spec += 1
        n_rev += len(reviews)
    conn.commit()
    conn.close()
    print(f"enriched {n_spec} products with specs + {n_rev} reviews → {DB}")


if __name__ == "__main__":
    main()
