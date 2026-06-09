import unittest
from unittest.mock import MagicMock, patch
from datetime import date
import pandas as pd
from skas_data import SkasData
from skas_data.storage import StorageBackend

class TestSkasDataCacheOnly(unittest.TestCase):
    def setUp(self):
        # Mock StorageBackend
        self.mock_storage = MagicMock(spec=StorageBackend)
        # Initialize SkasData in cache_only mode with mocked storage
        self.data = SkasData(storage=self.mock_storage, cache_only=True)

    def test_init_cache_only(self):
        """Test initialization in cache_only mode."""
        self.assertTrue(self.data.cache_only)
        self.assertIsNone(self.data.provider)

    def test_login_raises_error(self):
        """Test login raises RuntimeError."""
        with self.assertRaisesRegex(RuntimeError, "Cannot login in cache_only mode"):
            self.data.login("token")

    def test_is_session_valid_false(self):
        """Test is_session_valid returns False."""
        self.assertFalse(self.data.is_session_valid())

    def test_get_prices_calls_storage(self):
        """Test get_prices calls storage and ignores use_cache=False."""
        # Setup mock return
        expected_df = pd.DataFrame({'date': [date(2024, 1, 1)], 'close': [100]})
        self.mock_storage.get_prices.return_value = expected_df

        # Call get_prices with use_cache=False (should be ignored)
        df = self.data.get_prices("RELIANCE", start_date=date(2024, 1, 1), end_date=date(2024, 1, 1), use_cache=False)

        # Verify storage was called
        self.mock_storage.get_prices.assert_called_once_with(
            "RELIANCE", date(2024, 1, 1), date(2024, 1, 1), asset_type="stock"
        )
        # Verify result
        pd.testing.assert_frame_equal(df, expected_df)

    def test_get_quote_raises_error(self):
        """Test get_quote raises RuntimeError."""
        with self.assertRaisesRegex(RuntimeError, "Live quotes not available in cache_only mode"):
            self.data.get_quote(["RELIANCE"])

    def test_search_instruments_raises_error(self):
        """Test search_instruments raises RuntimeError."""
        with self.assertRaisesRegex(RuntimeError, "Search not available in cache_only mode"):
            self.data.search_instruments("NIFTY")

    def test_get_coverage_stats(self):
        """Test get_coverage_stats calls storage."""
        self.mock_storage.get_coverage_stats.return_value = {'total': 100}
        
        stats = self.data.get_coverage_stats("RELIANCE")
        
        self.mock_storage.get_coverage_stats.assert_called_once_with("RELIANCE", "stock")
        self.assertEqual(stats, {'total': 100})

if __name__ == '__main__':
    unittest.main()
