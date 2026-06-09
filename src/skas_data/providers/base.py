from abc import ABC, abstractmethod
from datetime import date
from typing import List, Dict, Any, Optional
import pandas as pd

class DataProvider(ABC):
    """
    Abstract base class for data providers.
    """
    
    @abstractmethod
    def fetch_historical(self, symbol: str, start_date: date, end_date: date, 
                        interval: str = "day", asset_type: str = "stock") -> pd.DataFrame:
        """Fetch historical data for a symbol."""
        pass

    @abstractmethod
    def get_quote(self, symbols: List[str]) -> Dict[str, Any]:
        """Get live quotes for a list of symbols."""
        pass

    @abstractmethod
    def search_instruments(self, query: str, exchange: str = "NSE") -> List[Dict[str, Any]]:
        """Search for instruments matching the query."""
        pass
