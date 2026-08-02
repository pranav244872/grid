"""
======================================================================
STAGE 1: REALISTIC CATALOG & USER DATABASE GENERATOR (data/catalog.db)
======================================================================
Generates 100+ realistic product items across 10 categories in INR (₹)
with mathematically aligned price_bucket values (1 to 10 scale).
Populates SQLite tables: 'products', 'users', and 'orders'.
"""

import os
import json
import sqlite3
import random

def calculate_price_bucket(price_inr: float) -> int:
    """
    Maps INR prices to price_bucket (1-10) matching the Coveo SIGIR ML model.
    """
    if price_inr < 1000:
        return 1
    elif price_inr < 2500:
        return 2
    elif price_inr < 5000:
        return 3
    elif price_inr < 10000:
        return 4
    elif price_inr < 20000:
        return 5
    elif price_inr < 35000:
        return 6
    elif price_inr < 50000:
        return 7
    elif price_inr < 75000:
        return 8
    elif price_inr < 100000:
        return 9
    else:
        return 10

def generate_catalog():
    db_path = os.path.join(os.path.dirname(__file__), "../../data/catalog.db")
    db_path = os.path.abspath(db_path)
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # 1. Create Products Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS products (
        sku_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        brand TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT NOT NULL,
        price_inr REAL NOT NULL,
        price_bucket INTEGER NOT NULL,
        rating REAL NOT NULL,
        review_count INTEGER NOT NULL,
        quality_score REAL NOT NULL,
        shipping_timeline TEXT NOT NULL,
        emi_available INTEGER NOT NULL,
        review_summary TEXT NOT NULL,
        similar_skus TEXT NOT NULL,
        image_url TEXT NOT NULL
    )
    """)

    # 2. Create Users Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        email TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'customer',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 3. Create Orders Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS orders (
        order_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        total_amount_inr REAL NOT NULL,
        payment_method TEXT NOT NULL,
        items_json TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'COMPLETED',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Base categories & products templates
    categories_data = {
        "Mobiles & Smartphones": [
            ("SKU-MOB-001", "Apple iPhone 15 Pro Max (256GB, Natural Titanium)", "Apple", 134999.0, 4.8, 2450, 0.98, "Free 1-Day Express Shipping", 1, "Top-tier camera system, lightweight titanium frame, battery lasts 2 days."),
            ("SKU-MOB-002", "Samsung Galaxy S24 Ultra 5G (Titanium Gray)", "Samsung", 129999.0, 4.7, 1890, 0.96, "Free 1-Day Express Shipping", 1, "Unmatched S-Pen features, 100x zoom, bright outdoor display."),
            ("SKU-MOB-003", "OnePlus 12 (5G, Silky Black 16GB RAM)", "OnePlus", 64999.0, 4.6, 3120, 0.93, "Free 2-Day Delivery", 1, "Blazing fast 100W charging, smooth Hasselblad color tuning."),
            ("SKU-MOB-004", "Google Pixel 8 Pro (128GB, Bay Blue)", "Google", 79999.0, 4.5, 1420, 0.91, "Free 2-Day Delivery", 1, "Best computational photography, clean stock Android experience."),
            ("SKU-MOB-005", "Xiaomi 14 Ultra (512GB, White)", "Xiaomi", 99999.0, 4.6, 850, 0.92, "Free 1-Day Express Shipping", 1, "Quad Leica camera lenses, ultra premium leather finish."),
            ("SKU-MOB-006", "Nothing Phone (2a) 5G (Dark Grey)", "Nothing", 23999.0, 4.4, 4500, 0.88, "Free 3-Day Delivery", 1, "Unique glyph interface LED design, solid battery life."),
            ("SKU-MOB-007", "Motorola Edge 50 Pro (Enchanted Luminate)", "Motorola", 31999.0, 4.3, 2100, 0.86, "Free 2-Day Delivery", 1, "125W fast charging, Pantone validated vivid display."),
            ("SKU-MOB-008", "Realme GT 6 5G (Fluid Silver)", "Realme", 40999.0, 4.4, 1670, 0.87, "Free 2-Day Delivery", 1, "Flagship Snapdragon 8s Gen 3, ultra bright 6000 nit screen."),
            ("SKU-MOB-009", "Poco X6 Pro 5G (Yellow, 256GB)", "Poco", 26999.0, 4.3, 3890, 0.85, "Free 3-Day Delivery", 1, "Best performance under ₹30,000 for mobile gaming."),
            ("SKU-MOB-010", "Redmi Note 13 Pro+ 5G (Fusion Purple)", "Redmi", 29999.0, 4.2, 5400, 0.84, "Free 3-Day Delivery", 1, "200MP camera with OIS, IP68 water resistance."),
            ("SKU-MOB-011", "Samsung Galaxy M15 5G (Celestial Blue)", "Samsung", 12999.0, 4.1, 8200, 0.80, "Standard 4-Day Delivery", 0, "6000mAh monster battery, super AMOLED display."),
            ("SKU-MOB-012", "iQOO Z9x 5G (Tornado Green)", "iQOO", 14499.0, 4.2, 6100, 0.82, "Standard 4-Day Delivery", 0, "Slim 7.99mm body with 6000mAh battery, dual stereo speakers.")
        ],
        "Laptops & Computers": [
            ("SKU-LAP-001", "Apple MacBook Air M3 (15-inch, 16GB Unified)", "Apple", 154900.0, 4.9, 1250, 0.99, "Free 1-Day Express Shipping", 1, "Silent fanless design, 18-hour battery, stunning Liquid Retina screen."),
            ("SKU-LAP-002", "Dell XPS 16 Laptop (Intel Core Ultra 9, RTX 4070)", "Dell", 249990.0, 4.7, 430, 0.95, "Free 1-Day Express Shipping", 1, "Futuristic OLED touch screen, sleek CNC aluminum chassis."),
            ("SKU-LAP-003", "ASUS ROG Zephyrus G16 Gaming Laptop", "ASUS", 189990.0, 4.8, 620, 0.97, "Free 1-Day Express Shipping", 1, "Ultra slim gaming powerhouse with 240Hz OLED display."),
            ("SKU-LAP-004", "Lenovo Legion Pro 5 Gen 9 (Ryzen 7, RTX 4060)", "Lenovo", 135990.0, 4.6, 980, 0.92, "Free 2-Day Delivery", 1, "Best thermal cooling system, high precision TrueStrike keyboard."),
            ("SKU-LAP-005", "HP Spectre x360 2-in-1 (Intel Core Ultra 7)", "HP", 144990.0, 4.7, 750, 0.94, "Free 2-Day Delivery", 1, "360-degree hinge, 9MP AI webcam, haptic touchpad."),
            ("SKU-LAP-006", "Acer Predator Helios Neo 16 (Core i7 14th Gen)", "Acer", 119990.0, 4.5, 1430, 0.89, "Free 2-Day Delivery", 1, "Liquid metal thermal cooling, RGB per-key lighting."),
            ("SKU-LAP-007", "Apple MacBook Air M2 (13.6-inch, 8GB RAM)", "Apple", 89900.0, 4.8, 8900, 0.97, "Free 1-Day Express Shipping", 1, "The ultraportable laptop king for students and creators."),
            ("SKU-LAP-008", "ASUS Vivobook S 15 OLED (Snapdragon X Plus)", "ASUS", 99990.0, 4.4, 520, 0.88, "Free 2-Day Delivery", 1, "Copilot+ PC with multi-day battery life and luminescent OLED."),
            ("SKU-LAP-009", "Lenovo IdeaPad Slim 3 (Core i5 12th Gen)", "Lenovo", 48990.0, 4.2, 3400, 0.83, "Free 3-Day Delivery", 1, "Reliable everyday workhorse for home and office tasks."),
            ("SKU-LAP-010", "HP Pavilion 15 (Ryzen 5 7530U, 16GB RAM)", "HP", 52990.0, 4.3, 2800, 0.85, "Free 3-Day Delivery", 1, "Fast B&O audio, compact aluminum cover design.")
        ],
        "Audio & Headphones": [
            ("SKU-AUD-001", "Sony WH-1000XM5 Wireless Noise Cancelling Headphones", "Sony", 29990.0, 4.7, 6500, 0.96, "Free 1-Day Express Shipping", 1, "Industry leading noise cancellation, crystal clear microphone call quality."),
            ("SKU-AUD-002", "Bose QuietComfort Ultra Headphones (Black)", "Bose", 35900.0, 4.8, 3200, 0.97, "Free 1-Day Express Shipping", 1, "Immersive spatial audio, unmatched comfort for long listening sessions."),
            ("SKU-AUD-003", "Apple AirPods Pro (2nd Generation USB-C)", "Apple", 24900.0, 4.8, 14200, 0.98, "Free 1-Day Express Shipping", 1, "Adaptive audio, active noise cancellation, MagSafe charging case."),
            ("SKU-AUD-004", "Sennheiser Momentum 4 Wireless Headphones", "Sennheiser", 27990.0, 4.6, 2100, 0.93, "Free 2-Day Delivery", 1, "Massive 60-hour battery life, audiophile grade soundstage."),
            ("SKU-AUD-005", "JBL Tour ONE M2 Wireless ANC Headphones", "JBL", 19999.0, 4.4, 1850, 0.88, "Free 2-Day Delivery", 1, "Smart ambient aware mode, punchy bass, spatial sound."),
            ("SKU-AUD-006", "Nothing Ear (2) True Wireless Earbuds", "Nothing", 9999.0, 4.3, 4100, 0.86, "Free 2-Day Delivery", 1, "Transparent casing, custom 11.6mm ceramic drivers, dual connection."),
            ("SKU-AUD-007", "OnePlus Buds Pro 2 (Obsidian Black)", "OnePlus", 11999.0, 4.4, 5300, 0.87, "Free 2-Day Delivery", 1, "Co-created with Dynaudio, MelodyBoost dual drivers."),
            ("SKU-AUD-008", "Realme Buds Air 6 Pro (ANC 50dB)", "Realme", 4999.0, 4.3, 8900, 0.84, "Free 3-Day Delivery", 0, "Hi-Res LDAC audio certification, deep 50dB noise cancellation."),
            ("SKU-AUD-009", "boAt Nirvana Ion True Wireless Earbuds", "boAt", 1999.0, 4.1, 19500, 0.79, "Free 3-Day Delivery", 0, "120-hour playback case, dual EQ modes, low latency gaming mode."),
            ("SKU-AUD-010", "Noise Two Wireless On-Ear Headphones", "Noise", 1499.0, 4.0, 11200, 0.76, "Standard 4-Day Delivery", 0, "50-hour battery life, low latency gaming mode, plush ear cushions.")
        ],
        "Smartwatches & Wearables": [
            ("SKU-WAT-001", "Apple Watch Series 9 (GPS 45mm Midnight)", "Apple", 44900.0, 4.8, 4800, 0.97, "Free 1-Day Express Shipping", 1, "Double tap gesture, brighter display, precision location finding."),
            ("SKU-WAT-002", "Samsung Galaxy Watch 6 Classic (47mm LTE)", "Samsung", 40999.0, 4.6, 2900, 0.94, "Free 1-Day Express Shipping", 1, "Rotating physical bezel, body composition analysis, ECG monitor."),
            ("SKU-WAT-003", "Garmin Forerunner 265 Running Smartwatch", "Garmin", 46990.0, 4.9, 870, 0.99, "Free 1-Day Express Shipping", 1, "AMOLED touch display, advanced training metrics, multi-band GPS."),
            ("SKU-WAT-004", "Amazfit Active Smartwatch (Petal Pink)", "Amazfit", 11999.0, 4.3, 3400, 0.86, "Free 2-Day Delivery", 1, "AI fitness coach, 14-day battery life, Bluetooth phone calling."),
            ("SKU-WAT-005", "OnePlus Watch 2 (Radiant Steel)", "OnePlus", 24999.0, 4.5, 1600, 0.90, "Free 2-Day Delivery", 1, "Dual engine architecture, 100-hour battery life in Smart Mode."),
            ("SKU-WAT-006", "Noise ColorFit Pro 5 Smartwatch (1.85\" AMOLED)", "Noise", 3499.0, 4.2, 14500, 0.82, "Free 3-Day Delivery", 0, "DIY watch face studio, functional crown, 100+ sports modes."),
            ("SKU-WAT-007", "boAt Wave Call 2 Smartwatch with BT Calling", "boAt", 1499.0, 4.0, 28900, 0.77, "Free 3-Day Delivery", 0, "HD curved display, 700+ active modes, custom watch face studio."),
            ("SKU-WAT-008", "Fire-Boltt Phoenix Pro Bluetooth Calling Watch", "Fire-Boltt", 1299.0, 3.9, 34200, 0.74, "Standard 4-Day Delivery", 0, "Metal body design, voice assistant support, IP67 water resistance."),
            ("SKU-WAT-009", "Titan Talk Premium Smartwatch with AMOLED", "Titan", 7995.0, 4.3, 2100, 0.85, "Free 2-Day Delivery", 1, "Premium metallic build, single sync Bluetooth calling."),
            ("SKU-WAT-010", "Fastrack FS1 Pro Smartwatch (1.96\" Super AMOLED)", "Fastrack", 2495.0, 4.1, 9800, 0.80, "Free 3-Day Delivery", 0, "100+ sports tracking modes, fast charging support.")
        ],
        "Home Electronics & TVs": [
            ("SKU-TVS-001", "LG 55 inch OLED EVO C3 4K Smart TV", "LG", 124990.0, 4.9, 1850, 0.99, "Free 1-Day Express Installation", 1, "Self-lit OLED pixels, α9 AI processor 4K Gen6, 120Hz Dolby Vision."),
            ("SKU-TVS-002", "Samsung 55 inch QN90C Neo QLED 4K Smart TV", "Samsung", 114990.0, 4.8, 1420, 0.96, "Free 1-Day Express Installation", 1, "Quantum Mini LEDs, anti-glare screen, Dolby Atmos sound."),
            ("SKU-TVS-003", "Sony Bravia 55 inch XR Full Array LED 4K TV", "Sony", 94990.0, 4.8, 2300, 0.97, "Free 1-Day Express Installation", 1, "Cognitive Processor XR, Acoustic Multi-Audio sound."),
            ("SKU-TVS-004", "TCL 55 inch C645 QLED 4K Google TV", "TCL", 39990.0, 4.3, 5600, 0.85, "Free 2-Day Delivery", 1, "120Hz Game Accelerator, Dolby Vision & Atmos support."),
            ("SKU-TVS-005", "Xiaomi 55 inch X Pro 4K Dolby Vision Smart Google TV", "Xiaomi", 34999.0, 4.3, 8900, 0.86, "Free 2-Day Delivery", 1, "Vivid Picture Engine 2, premium bezel-less aluminum body."),
            ("SKU-TVS-006", "Acer 43 inch Advanced I Series 4K Google TV", "Acer", 21999.0, 4.2, 7400, 0.82, "Free 3-Day Delivery", 1, "MEMC smooth motion engine, 30W Dolby Audio sound."),
            ("SKU-TVS-007", "Vu 55 inch GloLED 4K Smart Google TV", "Vu", 37990.0, 4.4, 4500, 0.87, "Free 2-Day Delivery", 1, "GloPanel 400 nits brightness, 104W DJ sound built-in subwoofer."),
            ("SKU-TVS-008", "Hisense 55 inch Tornado 3.0 Series 4K Google TV", "Hisense", 32990.0, 4.2, 3100, 0.83, "Free 3-Day Delivery", 1, "102W JBL 6-speaker system, Dolby Atmos sound bar quality."),
            ("SKU-TVS-009", "Samsung 43 inch Crystal 4K Vivid Pro Smart TV", "Samsung", 28990.0, 4.3, 12500, 0.86, "Free 2-Day Delivery", 1, "Crystal Processor 4K, Q-Symphony sound sync."),
            ("SKU-TVS-010", "LG 32 inch HD Ready Smart LED TV (LQ636B)", "LG", 13990.0, 4.2, 19400, 0.81, "Free 3-Day Delivery", 0, "WebOS smart platform, AI sound, active HDR picture.")
        ],
        "Fashion & Sneakers": [
            ("SKU-FAS-001", "Nike Air Force 1 '07 Triple White Sneakers", "Nike", 9695.0, 4.7, 8500, 0.94, "Free 2-Day Delivery", 1, "Classic stitched leather overlays, encapsulated Nike Air cushioning."),
            ("SKU-FAS-002", "Adidas Originals Samba OG Leather Sneakers", "Adidas", 10999.0, 4.8, 6200, 0.95, "Free 2-Day Delivery", 1, "Timeless low-profile silhouette, soft leather upper with suede T-toe."),
            ("SKU-FAS-003", "Puma Velocity Nitro 3 Running Shoes", "Puma", 11999.0, 4.6, 1400, 0.91, "Free 2-Day Delivery", 1, "Nitrofoam midsole for maximum responsiveness and comfort."),
            ("SKU-FAS-004", "Asics Gel-Kayano 30 Stability Running Shoes", "Asics", 15999.0, 4.9, 2100, 0.98, "Free 1-Day Express Shipping", 1, "4D Guidance system for revolutionary adaptive stability."),
            ("SKU-FAS-005", "New Balance 574 Core Icon Sneakers", "New Balance", 8999.0, 4.5, 4300, 0.89, "Free 2-Day Delivery", 1, "ENCAP midsole cushioning combines lightweight foam with a durable rim."),
            ("SKU-FAS-006", "Converse Chuck 70 Vintage Canvas High Top", "Converse", 5999.0, 4.6, 9200, 0.90, "Free 3-Day Delivery", 1, "Heavy-grade 12oz canvas, vintage stitching, cushioned OrthoLite insole."),
            ("SKU-FAS-007", "Vans Old Skool Core Classic Skate Shoes", "Vans", 4999.0, 4.5, 11400, 0.88, "Free 3-Day Delivery", 0, "Signature rubber waffle outsole, sturdy suede and canvas uppers."),
            ("SKU-FAS-008", "Woodland Men's Leather Casual Boots (Khaki)", "Woodland", 4295.0, 4.3, 14500, 0.84, "Free 3-Day Delivery", 0, "Heavy-duty nubuck leather, deep tread rubber lug sole."),
            ("SKU-FAS-009", "Red Tape Men's Lightweight Memory Foam Walking Shoes", "Red Tape", 1799.0, 4.2, 28900, 0.80, "Free 3-Day Delivery", 0, "Soft cushioned memory foam insole, breathable mesh upper."),
            ("SKU-FAS-010", "Campus Men's North Running Shoes (Black)", "Campus", 1299.0, 4.0, 35000, 0.76, "Standard 4-Day Delivery", 0, "Phylon sole for lightweight bounce, mesh upper.")
        ],
        "Cameras & Gaming": [
            ("SKU-CAM-001", "Sony Alpha ILCE-7M4 Full-Frame Mirrorless Camera (Body)", "Sony", 209990.0, 4.9, 920, 0.99, "Free 1-Day Express Shipping", 1, "33MP Exmor R CMOS sensor, 4K 60p 10-bit 4:2:2 recording."),
            ("SKU-CAM-002", "Canon EOS R6 Mark II Mirrorless Camera with 24-105mm", "Canon", 243995.0, 4.8, 640, 0.97, "Free 1-Day Express Shipping", 1, "24.2MP full-frame CMOS, up to 40fps high-speed shooting."),
            ("SKU-CAM-003", "Sony PlayStation 5 Console (Slim Disc Edition)", "Sony", 54990.0, 4.9, 14800, 0.98, "Free 1-Day Express Shipping", 1, "Ultra-high speed SSD, DualSense haptic feedback trigger controller."),
            ("SKU-CAM-004", "Microsoft Xbox Series X Console (1TB 4K)", "Microsoft", 49990.0, 4.7, 4500, 0.94, "Free 1-Day Express Shipping", 1, "12 Teraflops processing power, Quick Resume for multiple games."),
            ("SKU-CAM-005", "Nintendo Switch OLED Model Console (White)", "Nintendo", 29990.0, 4.8, 8900, 0.96, "Free 2-Day Delivery", 1, "Vibrant 7-inch OLED screen, wide adjustable stand, 64GB storage."),
            ("SKU-CAM-006", "GoPro HERO12 Black Action Camera", "GoPro", 37990.0, 4.6, 3200, 0.92, "Free 2-Day Delivery", 1, "5.3K60 video resolution, HyperSmooth 6.0 stabilization, waterproof to 33ft."),
            ("SKU-CAM-007", "DJI Mini 4 Pro Drone with Fly More Combo", "DJI", 94990.0, 4.9, 1100, 0.98, "Free 1-Day Express Shipping", 1, "Under 249g ultra-lightweight, 4K 60fps HDR video, omnidirectional sensing."),
            ("SKU-CAM-008", "Insta360 X4 8K 360 Action Camera", "Insta360", 44990.0, 4.7, 1890, 0.93, "Free 2-Day Delivery", 1, "Unstoppable 8K 360 video capture, invisible selfie stick effect."),
            ("SKU-CAM-009", "Logitech G502 X Plus Wireless RGB Gaming Mouse", "Logitech", 13995.0, 4.6, 2800, 0.91, "Free 2-Day Delivery", 1, "LIGHTFORCE hybrid switches, HERO 25K gaming optical sensor."),
            ("SKU-CAM-010", "SteelSeries Arctis Nova Pro Wireless Headset", "SteelSeries", 34999.0, 4.7, 1400, 0.93, "Free 2-Day Delivery", 1, "GameDAC Gen 2 high-res audio amplifier, active noise cancellation.")
        ],
        "Home & Kitchen Appliances": [
            ("SKU-APP-001", "Dyson V15 Detect Extra Cordless Vacuum Cleaner", "Dyson", 65900.0, 4.8, 1890, 0.97, "Free 1-Day Express Shipping", 1, "Laser reveals microscopic dust, Piezo sensor automatically adapts suction."),
            ("SKU-APP-002", "Philips Air Fryer HD9252/90 (4.1 Liter Digital)", "Philips", 8999.0, 4.5, 18900, 0.89, "Free 2-Day Delivery", 1, "Rapid Air technology with 90% less fat, touch screen with 7 presets."),
            ("SKU-APP-003", "Instant Pot Duo Plus 9-in-1 Electric Pressure Cooker", "Instant Pot", 11999.0, 4.7, 4500, 0.93, "Free 2-Day Delivery", 1, "Replaces 9 appliances: pressure cooker, slow cooker, rice cooker, yogurt maker."),
            ("SKU-APP-004", "DeLonghi Magnifica S Automatic Espresso Coffee Machine", "DeLonghi", 44990.0, 4.6, 920, 0.91, "Free 2-Day Delivery", 1, "Integrated silent bean grinder with 13 adjustable settings."),
            ("SKU-APP-005", "Dyson Purifier Cool Gen1 Air Purifier (TP10)", "Dyson", 32900.0, 4.6, 2100, 0.92, "Free 1-Day Express Shipping", 1, "HEPA H13 filter captures 99.95% of ultrafine pollutants."),
            ("SKU-APP-006", "IFB 8 Kg 5 Star Fully Automatic Front Load Washer", "IFB", 34990.0, 4.4, 6800, 0.87, "Free 2-Day Delivery", 1, "Power Steam technology, 2X power dual steam mode, 4-year warranty."),
            ("SKU-APP-007", "LG 343L 3 Star Frost Free Double Door Refrigerator", "LG", 38990.0, 4.5, 9400, 0.89, "Free 2-Day Delivery", 1, "Smart inverter compressor, Convertible 3-in-1 cooling mode."),
            ("SKU-APP-008", "Kent Grand Plus 9-Liter Mineral RO Water Purifier", "Kent", 16999.0, 4.3, 14200, 0.85, "Free 2-Day Delivery", 1, "RO + UV + UF + TDS control process, zero water wastage technology."),
            ("SKU-APP-009", "Panasonic 27L Convection Microwave Oven", "Panasonic", 11490.0, 4.3, 8500, 0.84, "Free 2-Day Delivery", 1, "Zero oil recipes feature, 360-degree heat wrap technology."),
            ("SKU-APP-010", "Bajaj GX 1 500W Mixer Grinder with 3 Jars", "Bajaj", 2199.0, 4.1, 32000, 0.78, "Free 3-Day Delivery", 0, "500W motor with 18000 RPM, stainless steel jars with overload protector.")
        ],
        "Books & Stationery": [
            ("SKU-BOK-001", "Kindle Paperwhite (16 GB 6.8\" Display with Warm Light)", "Amazon", 14999.0, 4.8, 12500, 0.96, "Free 2-Day Delivery", 1, "300 ppi glare-free screen, waterproof IPX8 design, 10-week battery life."),
            ("SKU-BOK-002", "Atomic Habits by James Clear (Hardcover Edition)", "Penguin", 799.0, 4.9, 85000, 0.98, "Free 3-Day Delivery", 0, "The definitive guide to breaking bad behaviors and adopting good habits."),
            ("SKU-BOK-003", "The Psychology of Money by Morgan Housel", "Jaico", 399.0, 4.8, 62000, 0.97, "Free 3-Day Delivery", 0, "Timeless lessons on wealth, greed, and happiness."),
            ("SKU-BOK-004", "Moleskine Classic Notebook (Hard Cover Large)", "Moleskine", 2495.0, 4.7, 4300, 0.92, "Free 3-Day Delivery", 0, "70 gsm acid-free paper, expandable inner pocket, ribbon bookmark."),
            ("SKU-BOK-005", "Parker Sonnet Black Lacquer Gold Trim Fountain Pen", "Parker", 8999.0, 4.6, 950, 0.90, "Free 2-Day Delivery", 1, "18K solid gold nib, handcrafted balance and weight distribution."),
            ("SKU-BOK-006", "Lamy Safari Charcoal Fountain Pen (Medium Nib)", "Lamy", 2850.0, 4.6, 5400, 0.91, "Free 3-Day Delivery", 0, "Sturdy ABS plastic casing, ergonomic wire clip and contoured grip section."),
            ("SKU-BOK-007", "Ikigai: The Japanese Secret to a Long and Happy Life", "Random House", 499.0, 4.6, 48000, 0.92, "Free 3-Day Delivery", 0, "Inspiring Japanese philosophy on discovering life purpose."),
            ("SKU-BOK-008", "Rich Dad Poor Dad by Robert T. Kiyosaki", "Plata", 350.0, 4.7, 95000, 0.95, "Free 3-Day Delivery", 0, "What the rich teach their kids about money that the poor do not."),
            ("SKU-BOK-009", "Faber-Castell Pitt Artist Pen Set (6 Black Pens)", "Faber-Castell", 1199.0, 4.5, 3200, 0.88, "Free 3-Day Delivery", 0, "Pigmented India ink, maximum lightfastness, waterproof, permanent."),
            ("SKU-BOK-010", "Doms Neon Rubber Tipped Graphite Pencils (Pack of 50)", "Doms", 299.0, 4.3, 14000, 0.81, "Standard 4-Day Delivery", 0, "High quality dark graphite lead, smooth writing experience.")
        ],
        "Sports & Fitness": [
            ("SKU-SPT-001", "Decathlon Domyos Motorized Treadmill Run100E", "Decathlon", 39999.0, 4.5, 1420, 0.89, "Free 2-Day Delivery", 1, "Compact folding design, 14 km/h max speed, 30 pre-set programs."),
            ("SKU-SPT-002", "Bowflex SelectTech 552 Adjustable Dumbbells (Pair)", "Bowflex", 34990.0, 4.8, 2800, 0.96, "Free 2-Day Delivery", 1, "Adjusts from 2.5kg to 24kg with selector dial system."),
            ("SKU-SPT-003", "Yonex Astrox 99 Pro Badminton Racket (4U G5)", "Yonex", 16490.0, 4.8, 3900, 0.95, "Free 2-Day Delivery", 1, "Rotational Generator System, Namd graphite shaft for explosive smashes."),
            ("SKU-SPT-004", "Cosco Rubber Hex Dumbbell Set (10kg x 2)", "Cosco", 3499.0, 4.3, 8900, 0.84, "Free 3-Day Delivery", 0, "Ergonomic chrome handle, durable anti-roll hexagonal rubber casing."),
            ("SKU-SPT-005", "Boldfit Heavy Resistance Bands for Workout (Set of 5)", "Boldfit", 999.0, 4.2, 24500, 0.81, "Free 3-Day Delivery", 0, "100% natural latex bands for pull-ups, strength training and stretching."),
            ("SKU-SPT-006", "Nivia Storm Football (Size 5, TPU Material)", "Nivia", 699.0, 4.1, 19800, 0.78, "Free 3-Day Delivery", 0, "32-panel hand stitched construction, suitable for hard ground."),
            ("SKU-SPT-007", "Stag Iconic Table Tennis Racket (4 Star)", "Stag", 1499.0, 4.2, 5400, 0.82, "Free 3-Day Delivery", 0, "ITTF approved rubber, ITTF certified speed and spin performance."),
            ("SKU-SPT-008", "Strauss Anti-Skid Yoga Mat 6mm with Carrying Strap", "Strauss", 799.0, 4.1, 31000, 0.79, "Free 3-Day Delivery", 0, "High density eco-friendly EVA foam, non-slip textured surface."),
            ("SKU-SPT-009", "Decathlon Kiprun GPS Distance Watch 500", "Decathlon", 6999.0, 4.3, 1100, 0.85, "Free 2-Day Delivery", 1, "Precision COROS technology GPS tracking, 7-hour active battery mode."),
            ("SKU-SPT-010", "Speedo Biofuse 2.0 Swimming Goggles", "Speedo", 1899.0, 4.5, 4200, 0.88, "Free 3-Day Delivery", 0, "Super soft flexible seal, anti-fog coated polycarbonate lenses.")
        ]
    }

    total_inserted = 0
    all_inserted_skus_by_cat = {}

    for category, products_list in categories_data.items():
        all_inserted_skus_by_cat[category] = [p[0] for p in products_list]

    for category, products_list in categories_data.items():
        cat_skus = all_inserted_skus_by_cat[category]
        for item in products_list:
            sku_id, title, brand, price_inr, rating, review_count, quality_score, shipping_timeline, emi_available, desc = item
            price_bucket = calculate_price_bucket(price_inr)
            
            # Select 3 similar SKUs in same category
            similar_candidates = [s for s in cat_skus if s != sku_id]
            similar_skus_json = json.dumps(similar_candidates[:3])

            review_summary_obj = {
                "pros": ["High performance build", "Excellent battery/durability", "Great value in tier"],
                "cons": ["Slightly premium price tag"],
                "overall": f"Rated {rating}/5 based on {review_count} verified buyers."
            }

            cat_images_map = {
                "Mobiles & Smartphones": [
                    "https://images.unsplash.com/photo-1511707171634-5f897ff02aa9?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1610945265064-0e34e5519bbf?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1598327105666-5b89351aff97?w=600&auto=format&fit=crop",
                ],
                "Laptops & Computers": [
                    "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1588872657578-7efd1f1555ed?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1603302576837-37561b2e2302?w=600&auto=format&fit=crop",
                ],
                "Audio & Headphones": [
                    "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1546435770-a3e426bf472b?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1590658268037-6bf12165a8df?w=600&auto=format&fit=crop",
                ],
                "Smartwatches & Wearables": [
                    "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1508685096489-7aacd43bd3b1?w=600&auto=format&fit=crop",
                ],
                "Home Electronics & TVs": [
                    "https://images.unsplash.com/photo-1593784991095-a205069470b6?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1509281373149-e957c6296406?w=600&auto=format&fit=crop",
                ],
                "Fashion & Sneakers": [
                    "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1595950653106-6c9ebd614d3a?w=600&auto=format&fit=crop",
                ],
                "Cameras & Gaming": [
                    "https://images.unsplash.com/photo-1606813907291-d86efa9b94db?w=600&auto=format&fit=crop",
                    "https://images.unsplash.com/photo-1516035069371-29a1b244cc32?w=600&auto=format&fit=crop",
                ],
            }
            img_pool = cat_images_map.get(category, ["https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&auto=format&fit=crop"])
            placeholder_img = img_pool[hash(sku_id) % len(img_pool)]

            cursor.execute("""
            INSERT INTO products (
                sku_id, title, brand, category, description, price_inr, price_bucket,
                rating, review_count, quality_score, shipping_timeline, emi_available,
                review_summary, similar_skus, image_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                sku_id, title, brand, category, desc, price_inr, price_bucket,
                rating, review_count, quality_score, shipping_timeline, emi_available,
                json.dumps(review_summary_obj), similar_skus_json, placeholder_img
            ))
            total_inserted += 1

    # Insert Pre-seeded Demo Users
    users_data = [
        ("demo_customer", "password123", "customer@cartflip.in", "customer"),
        ("judge_account", "grid2026", "judge@cartflip.in", "customer"),
        ("admin_grid", "adminpass123", "admin@cartflip.in", "admin")
    ]

    for uname, pword, email, role in users_data:
        cursor.execute("""
        INSERT OR REPLACE INTO users (username, password_hash, email, role)
        VALUES (?, ?, ?, ?)
        """, (uname, pword, email, role))

    conn.commit()
    conn.close()

    print(f"\n======================================================================")
    print(f"STAGE 1 CATALOG DB CREATED SUCCESSFULLY!")
    print(f"Database Path : {db_path}")
    print(f"Total SKUs    : {total_inserted} across 10 balanced categories")
    print(f"Users Created : {len(users_data)} (customer & admin demo accounts)")
    print(f"======================================================================\n")

if __name__ == "__main__":
    generate_catalog()
