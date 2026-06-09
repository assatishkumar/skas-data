import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), "src"))

from skas_data import SkasData
from datetime import date
import logging
import pandas as pd

# Configure logging
logging.basicConfig(level=logging.INFO)

print("--- Testing Cache Only Mode for ITC ---")

# Initialize in cache_only mode
data = SkasData(cache_only=True)
print("1. Initialized SkasData(cache_only=True)")

symbol = "ITC"

# 1. Test get_prices
print(f"\n2. Testing get_prices('{symbol}')...")
try:
    # Fetch recent data
    start_date = date(2024, 1, 1)
    end_date = date(2024, 1, 10)
    df = data.get_prices(symbol, start_date=start_date, end_date=end_date)
    
    if not df.empty:
        print(f"✅ Success: Retrieved {len(df)} records.")
        print(df.head())
    else:
        print("⚠️  Warning: Retrieved empty DataFrame (Data might be missing in cache).")
except Exception as e:
    print(f"❌ Failed: {e}")

# 2. Test get_coverage_stats
print(f"\n3. Testing get_coverage_stats('{symbol}')...")
try:
    stats = data.get_coverage_stats(symbol)
    print(f"✅ Success: Total records: {stats.get('total_records')}")
    print(f"   Range: {stats.get('start_date')} to {stats.get('end_date')}")
except Exception as e:
    print(f"❌ Failed: {e}")

# 3. Test restricted methods (should fail)
print("\n4. Testing restricted methods (should fail)...")

try:
    data.get_quote([symbol])
    print("❌ get_quote SUCCEEDED (Unexpected)")
except RuntimeError as e:
    print(f"✅ get_quote FAILED as expected: {e}")

try:
    data.search_instruments(symbol)
    print("❌ search_instruments SUCCEEDED (Unexpected)")
except RuntimeError as e:
    print(f"✅ search_instruments FAILED as expected: {e}")

try:
    data.login("token")
    print("❌ login SUCCEEDED (Unexpected)")
except RuntimeError as e:
    print(f"✅ login FAILED as expected: {e}")

print("\n--- Test Complete ---")
