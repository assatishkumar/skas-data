"""Data validation and quality checking utilities."""

import pandas as pd
import logging
from datetime import date, datetime
from typing import List, Dict, Any, Tuple, Optional
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class ValidationSeverity(Enum):
    """Validation severity levels."""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class ValidationRule:
    """Data validation rule definition."""
    name: str
    description: str
    check_function: callable
    severity: ValidationSeverity
    enabled: bool = True


@dataclass
class ValidationResult:
    """Result of a validation check."""
    rule_name: str
    severity: ValidationSeverity
    passed: bool
    message: str
    affected_records: int = 0
    details: Optional[Dict[str, Any]] = None


@dataclass
class ValidationReport:
    """Comprehensive validation report."""
    symbol: str
    trade_date: date
    total_records: int
    validation_timestamp: datetime
    results: List[ValidationResult]
    overall_status: str
    quality_score: float
    
    @property
    def has_errors(self) -> bool:
        return any(not r.passed and r.severity in [ValidationSeverity.ERROR, ValidationSeverity.CRITICAL] 
                  for r in self.results)
    
    @property
    def has_warnings(self) -> bool:
        return any(not r.passed and r.severity == ValidationSeverity.WARNING for r in self.results)
    
    @property
    def error_count(self) -> int:
        return sum(1 for r in self.results if not r.passed and r.severity in [ValidationSeverity.ERROR, ValidationSeverity.CRITICAL])
    
    @property
    def warning_count(self) -> int:
        return sum(1 for r in self.results if not r.passed and r.severity == ValidationSeverity.WARNING)


class DataValidator:
    """Data validator with configurable rules."""
    
    def __init__(self):
        self.rules: List[ValidationRule] = []
        self._setup_default_rules()
    
    def _setup_default_rules(self):
        """Setup default validation rules."""
        
        # Basic data presence rules
        self.add_rule(ValidationRule(
            name="non_empty_dataset",
            description="Dataset should not be empty",
            check_function=self._check_non_empty,
            severity=ValidationSeverity.CRITICAL
        ))
        
        # Strike price validation
        self.add_rule(ValidationRule(
            name="positive_strike_prices",
            description="Strike prices should be positive",
            check_function=self._check_positive_strikes,
            severity=ValidationSeverity.ERROR
        ))
        
        # Option type validation
        self.add_rule(ValidationRule(
            name="valid_option_types",
            description="Option types should be CE or PE",
            check_function=self._check_valid_option_types,
            severity=ValidationSeverity.ERROR
        ))
        
        # Date validation
        self.add_rule(ValidationRule(
            name="valid_expiry_dates",
            description="Expiry dates should be after trade date",
            check_function=self._check_expiry_dates,
            severity=ValidationSeverity.ERROR
        ))
        
        # Price validation
        self.add_rule(ValidationRule(
            name="non_negative_prices",
            description="Prices should not be negative",
            check_function=self._check_non_negative_prices,
            severity=ValidationSeverity.WARNING
        ))
        
        # Volume validation
        self.add_rule(ValidationRule(
            name="non_negative_volumes",
            description="Volumes and OI should not be negative",
            check_function=self._check_non_negative_volumes,
            severity=ValidationSeverity.WARNING
        ))
        
        # OHLC consistency
        self.add_rule(ValidationRule(
            name="ohlc_consistency",
            description="OHLC prices should be consistent (L <= O,C <= H)",
            check_function=self._check_ohlc_consistency,
            severity=ValidationSeverity.WARNING
        ))
        
        # Missing data checks
        self.add_rule(ValidationRule(
            name="critical_fields_present",
            description="Critical fields should not be missing",
            check_function=self._check_critical_fields,
            severity=ValidationSeverity.ERROR
        ))
        
        # Symbol consistency
        self.add_rule(ValidationRule(
            name="symbol_consistency",
            description="All records should have the same symbol",
            check_function=self._check_symbol_consistency,
            severity=ValidationSeverity.ERROR
        ))
        
        # Reasonable value ranges
        self.add_rule(ValidationRule(
            name="reasonable_strike_range",
            description="Strike prices should be within reasonable range",
            check_function=self._check_reasonable_strikes,
            severity=ValidationSeverity.WARNING
        ))
        
        # Duplicate detection
        self.add_rule(ValidationRule(
            name="no_duplicates",
            description="No duplicate contracts should exist",
            check_function=self._check_duplicates,
            severity=ValidationSeverity.ERROR
        ))
    
    def add_rule(self, rule: ValidationRule):
        """Add a validation rule."""
        self.rules.append(rule)
    
    def remove_rule(self, rule_name: str):
        """Remove a validation rule by name."""
        self.rules = [r for r in self.rules if r.name != rule_name]
    
    def enable_rule(self, rule_name: str):
        """Enable a validation rule."""
        for rule in self.rules:
            if rule.name == rule_name:
                rule.enabled = True
                break
    
    def disable_rule(self, rule_name: str):
        """Disable a validation rule."""
        for rule in self.rules:
            if rule.name == rule_name:
                rule.enabled = False
                break
    
    def validate(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationReport:
        """Validate data and return comprehensive report."""
        logger.info(f"Starting validation for {symbol} on {trade_date}")
        
        results = []
        
        # Run each enabled rule
        for rule in self.rules:
            if not rule.enabled:
                continue
            
            try:
                result = rule.check_function(df, symbol, trade_date)
                results.append(result)
                
                if not result.passed:
                    logger.warning(f"Validation rule '{rule.name}' failed: {result.message}")
            
            except Exception as e:
                logger.error(f"Error running validation rule '{rule.name}': {e}")
                results.append(ValidationResult(
                    rule_name=rule.name,
                    severity=ValidationSeverity.ERROR,
                    passed=False,
                    message=f"Validation rule failed with error: {str(e)}"
                ))
        
        # Calculate overall status and quality score
        overall_status = self._calculate_overall_status(results)
        quality_score = self._calculate_quality_score(results, len(df))
        
        report = ValidationReport(
            symbol=symbol,
            trade_date=trade_date,
            total_records=len(df),
            validation_timestamp=datetime.now(),
            results=results,
            overall_status=overall_status,
            quality_score=quality_score
        )
        
        logger.info(f"Validation completed for {symbol}: {overall_status} (score: {quality_score:.2f})")
        
        return report
    
    def _calculate_overall_status(self, results: List[ValidationResult]) -> str:
        """Calculate overall validation status."""
        error_count = sum(1 for r in results if not r.passed and r.severity in [ValidationSeverity.ERROR, ValidationSeverity.CRITICAL])
        warning_count = sum(1 for r in results if not r.passed and r.severity == ValidationSeverity.WARNING)
        
        if error_count > 0:
            return "invalid"
        elif warning_count > 0:
            return "warning"
        else:
            return "valid"
    
    def _calculate_quality_score(self, results: List[ValidationResult], total_records: int) -> float:
        """Calculate data quality score (0-1)."""
        if not results:
            return 0.0
        
        # Weight by severity
        severity_weights = {
            ValidationSeverity.CRITICAL: 1.0,
            ValidationSeverity.ERROR: 0.8,
            ValidationSeverity.WARNING: 0.3,
            ValidationSeverity.INFO: 0.1
        }
        
        total_weight = 0
        penalty = 0
        
        for result in results:
            weight = severity_weights.get(result.severity, 0.1)
            total_weight += weight
            
            if not result.passed:
                # Penalty based on affected records ratio
                if total_records > 0 and result.affected_records > 0:
                    affected_ratio = result.affected_records / total_records
                    penalty += weight * affected_ratio
                else:
                    penalty += weight * 0.1  # Default penalty
        
        if total_weight == 0:
            return 1.0
        
        score = max(0.0, 1.0 - (penalty / total_weight))
        return score
    
    # Validation rule implementations
    def _check_non_empty(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check if dataset is non-empty."""
        passed = len(df) > 0
        return ValidationResult(
            rule_name="non_empty_dataset",
            severity=ValidationSeverity.CRITICAL,
            passed=passed,
            message="Dataset is empty" if not passed else "Dataset is non-empty",
            affected_records=0 if passed else 1
        )
    
    def _check_positive_strikes(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check for positive strike prices."""
        if df.empty:
            return ValidationResult("positive_strike_prices", ValidationSeverity.ERROR, True, "No data to check")
        
        invalid_strikes = df[df['strike_price'] <= 0]
        passed = len(invalid_strikes) == 0
        
        return ValidationResult(
            rule_name="positive_strike_prices",
            severity=ValidationSeverity.ERROR,
            passed=passed,
            message=f"Found {len(invalid_strikes)} records with non-positive strike prices" if not passed else "All strike prices are positive",
            affected_records=len(invalid_strikes)
        )
    
    def _check_valid_option_types(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check for valid option types."""
        if df.empty:
            return ValidationResult("valid_option_types", ValidationSeverity.ERROR, True, "No data to check")
        
        valid_types = {'CE', 'PE'}
        invalid_types = df[~df['option_type'].isin(valid_types)]
        passed = len(invalid_types) == 0
        
        return ValidationResult(
            rule_name="valid_option_types",
            severity=ValidationSeverity.ERROR,
            passed=passed,
            message=f"Found {len(invalid_types)} records with invalid option types" if not passed else "All option types are valid",
            affected_records=len(invalid_types)
        )
    
    def _check_expiry_dates(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check that expiry dates are after trade date."""
        if df.empty:
            return ValidationResult("valid_expiry_dates", ValidationSeverity.ERROR, True, "No data to check")
        
        invalid_expiry = df[df['expiry_date'] <= trade_date]
        passed = len(invalid_expiry) == 0
        
        return ValidationResult(
            rule_name="valid_expiry_dates",
            severity=ValidationSeverity.ERROR,
            passed=passed,
            message=f"Found {len(invalid_expiry)} records with expiry <= trade date" if not passed else "All expiry dates are valid",
            affected_records=len(invalid_expiry)
        )
    
    def _check_non_negative_prices(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check for non-negative prices."""
        if df.empty:
            return ValidationResult("non_negative_prices", ValidationSeverity.WARNING, True, "No data to check")
        
        price_columns = ['open', 'high', 'low', 'close', 'ltp', 'settle_price']
        negative_prices = df[(df[price_columns] < 0).any(axis=1)]
        passed = len(negative_prices) == 0
        
        return ValidationResult(
            rule_name="non_negative_prices",
            severity=ValidationSeverity.WARNING,
            passed=passed,
            message=f"Found {len(negative_prices)} records with negative prices" if not passed else "All prices are non-negative",
            affected_records=len(negative_prices)
        )
    
    def _check_non_negative_volumes(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check for non-negative volumes and OI."""
        if df.empty:
            return ValidationResult("non_negative_volumes", ValidationSeverity.WARNING, True, "No data to check")
        
        volume_columns = ['contracts', 'open_interest']
        negative_volumes = df[(df[volume_columns] < 0).any(axis=1)]
        passed = len(negative_volumes) == 0
        
        return ValidationResult(
            rule_name="non_negative_volumes",
            severity=ValidationSeverity.WARNING,
            passed=passed,
            message=f"Found {len(negative_volumes)} records with negative volumes/OI" if not passed else "All volumes are non-negative",
            affected_records=len(negative_volumes)
        )
    
    def _check_ohlc_consistency(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check OHLC price consistency."""
        if df.empty:
            return ValidationResult("ohlc_consistency", ValidationSeverity.WARNING, True, "No data to check")
        
        # Filter out rows with missing OHLC data
        ohlc_df = df.dropna(subset=['open', 'high', 'low', 'close'])
        
        if ohlc_df.empty:
            return ValidationResult("ohlc_consistency", ValidationSeverity.WARNING, True, "No OHLC data to check")
        
        # Check L <= O,C <= H
        inconsistent = ohlc_df[
            (ohlc_df['low'] > ohlc_df['open']) |
            (ohlc_df['low'] > ohlc_df['close']) |
            (ohlc_df['open'] > ohlc_df['high']) |
            (ohlc_df['close'] > ohlc_df['high'])
        ]
        
        passed = len(inconsistent) == 0
        
        return ValidationResult(
            rule_name="ohlc_consistency",
            severity=ValidationSeverity.WARNING,
            passed=passed,
            message=f"Found {len(inconsistent)} records with inconsistent OHLC prices" if not passed else "OHLC prices are consistent",
            affected_records=len(inconsistent)
        )
    
    def _check_critical_fields(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check that critical fields are not missing."""
        if df.empty:
            return ValidationResult("critical_fields_present", ValidationSeverity.ERROR, True, "No data to check")
        
        critical_fields = ['symbol', 'expiry_date', 'strike_price', 'option_type']
        missing_critical = df[df[critical_fields].isnull().any(axis=1)]
        passed = len(missing_critical) == 0
        
        return ValidationResult(
            rule_name="critical_fields_present",
            severity=ValidationSeverity.ERROR,
            passed=passed,
            message=f"Found {len(missing_critical)} records with missing critical fields" if not passed else "All critical fields are present",
            affected_records=len(missing_critical)
        )
    
    def _check_symbol_consistency(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check that all records have the expected symbol."""
        if df.empty:
            return ValidationResult("symbol_consistency", ValidationSeverity.ERROR, True, "No data to check")
        
        wrong_symbol = df[df['symbol'] != symbol]
        passed = len(wrong_symbol) == 0
        
        return ValidationResult(
            rule_name="symbol_consistency",
            severity=ValidationSeverity.ERROR,
            passed=passed,
            message=f"Found {len(wrong_symbol)} records with wrong symbol" if not passed else "All symbols are consistent",
            affected_records=len(wrong_symbol)
        )
    
    def _check_reasonable_strikes(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check for reasonable strike price ranges."""
        if df.empty:
            return ValidationResult("reasonable_strike_range", ValidationSeverity.WARNING, True, "No data to check")
        
        # Define reasonable ranges by symbol type
        if symbol in ['NIFTY', 'BANKNIFTY']:
            min_reasonable = 1000
            max_reasonable = 100000
        else:
            min_reasonable = 1
            max_reasonable = 50000
        
        unreasonable = df[(df['strike_price'] < min_reasonable) | (df['strike_price'] > max_reasonable)]
        passed = len(unreasonable) == 0
        
        return ValidationResult(
            rule_name="reasonable_strike_range",
            severity=ValidationSeverity.WARNING,
            passed=passed,
            message=f"Found {len(unreasonable)} records with unreasonable strike prices" if not passed else "All strike prices are reasonable",
            affected_records=len(unreasonable)
        )
    
    def _check_duplicates(self, df: pd.DataFrame, symbol: str, trade_date: date) -> ValidationResult:
        """Check for duplicate contracts."""
        if df.empty:
            return ValidationResult("no_duplicates", ValidationSeverity.ERROR, True, "No data to check")
        
        # Define unique contract identifier
        contract_columns = ['symbol', 'expiry_date', 'strike_price', 'option_type', 'trade_date']
        
        # Find duplicates
        duplicates = df[df.duplicated(subset=contract_columns, keep=False)]
        passed = len(duplicates) == 0
        
        return ValidationResult(
            rule_name="no_duplicates",
            severity=ValidationSeverity.ERROR,
            passed=passed,
            message=f"Found {len(duplicates)} duplicate contracts" if not passed else "No duplicate contracts found",
            affected_records=len(duplicates)
        )