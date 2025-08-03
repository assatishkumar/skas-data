"""Progress tracking utilities for CLI operations."""

import time
import sys
from datetime import datetime
from typing import Optional, Dict, Any
from dataclasses import dataclass
from ..core.async_collector import DownloadResult, DownloadStats, DateRangeAnalysis, DateCoverage


@dataclass
class ProgressState:
    """Track progress state for CLI operations."""
    start_time: float
    total_items: int
    completed_items: int = 0
    failed_items: int = 0
    skipped_items: int = 0
    current_item: str = ""
    
    @property
    def elapsed_time(self) -> float:
        return time.time() - self.start_time
    
    @property
    def items_per_second(self) -> float:
        if self.elapsed_time == 0:
            return 0
        return (self.completed_items + self.failed_items + self.skipped_items) / self.elapsed_time
    
    @property
    def eta_seconds(self) -> float:
        if self.items_per_second == 0:
            return 0
        remaining = self.total_items - (self.completed_items + self.failed_items + self.skipped_items)
        return remaining / self.items_per_second
    
    @property
    def progress_percent(self) -> float:
        if self.total_items == 0:
            return 0
        return ((self.completed_items + self.failed_items + self.skipped_items) / self.total_items) * 100


class ProgressBar:
    """Simple CLI progress bar."""
    
    def __init__(self, width: int = 50, show_eta: bool = True):
        self.width = width
        self.show_eta = show_eta
        self.state: Optional[ProgressState] = None
    
    def start(self, total_items: int, description: str = "Processing"):
        """Start progress tracking."""
        self.state = ProgressState(
            start_time=time.time(),
            total_items=total_items
        )
        print(f"\n{description}...")
        self._update_display()
    
    def update(self, completed: int = None, failed: int = None, skipped: int = None, 
               current_item: str = ""):
        """Update progress."""
        if not self.state:
            return
        
        if completed is not None:
            self.state.completed_items = completed
        if failed is not None:
            self.state.failed_items = failed
        if skipped is not None:
            self.state.skipped_items = skipped
        if current_item:
            self.state.current_item = current_item
        
        self._update_display()
    
    def increment(self, completed: bool = True, failed: bool = False, 
                  skipped: bool = False, current_item: str = ""):
        """Increment progress counters."""
        if not self.state:
            return
        
        if completed:
            self.state.completed_items += 1
        elif failed:
            self.state.failed_items += 1
        elif skipped:
            self.state.skipped_items += 1
        
        if current_item:
            self.state.current_item = current_item
        
        self._update_display()
    
    def _update_display(self):
        """Update the progress bar display."""
        if not self.state:
            return
        
        # Calculate progress
        progress = self.state.progress_percent / 100
        filled_width = int(self.width * progress)
        
        # Create progress bar
        bar = "█" * filled_width + "░" * (self.width - filled_width)
        
        # Format statistics
        stats = f"✅{self.state.completed_items} ❌{self.state.failed_items} ⏭️{self.state.skipped_items}"
        
        # Format time info
        elapsed = self._format_time(self.state.elapsed_time)
        speed = f"{self.state.items_per_second:.1f}/s"
        
        eta_str = ""
        if self.show_eta and self.state.eta_seconds > 0:
            eta = self._format_time(self.state.eta_seconds)
            eta_str = f" ETA: {eta}"
        
        # Current item info
        current_str = ""
        if self.state.current_item:
            current_str = f" | {self.state.current_item}"
        
        # Combine everything
        line = f"\r[{bar}] {self.state.progress_percent:5.1f}% | {stats} | {speed} | {elapsed}{eta_str}{current_str}"
        
        # Truncate if too long
        if len(line) > 120:
            line = line[:117] + "..."
        
        sys.stdout.write(line)
        sys.stdout.flush()
    
    def finish(self, message: str = "Complete"):
        """Finish progress tracking."""
        if self.state:
            self._update_display()
            print(f"\n{message}")
            self.state = None
    
    @staticmethod
    def _format_time(seconds: float) -> str:
        """Format time duration."""
        if seconds < 60:
            return f"{seconds:.0f}s"
        elif seconds < 3600:
            minutes = seconds / 60
            return f"{minutes:.1f}m"
        else:
            hours = seconds / 3600
            return f"{hours:.1f}h"


class DownloadProgressTracker:
    """Progress tracker specifically for download operations."""
    
    def __init__(self, show_details: bool = True):
        self.show_details = show_details
        self.progress_bar = ProgressBar()
        self.stats = {
            'completed': 0,
            'failed': 0,
            'skipped': 0,
            'total_records': 0,
            'start_time': None
        }
    
    def start(self, total_dates: int):
        """Start tracking download progress."""
        self.stats['start_time'] = time.time()
        self.progress_bar.start(total_dates, "Downloading NSE data")
    
    def on_download_result(self, result: DownloadResult):
        """Handle download result callback."""
        if result.success:
            if result.records_count > 0:
                self.stats['completed'] += 1
                self.stats['total_records'] += result.records_count
                status = "✅"
            else:
                self.stats['skipped'] += 1
                status = "⏭️"
        else:
            self.stats['failed'] += 1
            status = "❌"
        
        current_item = f"{result.trade_date} {status}"
        if result.records_count > 0:
            current_item += f" ({result.records_count} records)"
        
        self.progress_bar.update(
            completed=self.stats['completed'],
            failed=self.stats['failed'],
            skipped=self.stats['skipped'],
            current_item=current_item
        )
        
        # Show detailed error messages
        if self.show_details and not result.success and result.error_message:
            print(f"\n  Error for {result.trade_date}: {result.error_message}")
    
    def finish(self, final_stats: DownloadStats):
        """Finish download progress tracking."""
        elapsed = time.time() - self.stats['start_time']
        
        self.progress_bar.finish("Download completed")
        
        # Print summary
        print("\n" + "="*60)
        print("DOWNLOAD SUMMARY")
        print("="*60)
        print(f"Total dates processed: {final_stats.total_dates}")
        print(f"Successfully completed: {final_stats.completed_dates}")
        print(f"Failed: {final_stats.failed_dates}")
        print(f"Skipped (no data): {final_stats.skipped_dates}")
        print(f"Total records saved: {final_stats.total_records:,}")
        print(f"Success rate: {final_stats.success_rate:.1f}%")
        print(f"Total time: {self._format_duration(elapsed)}")
        print(f"Average time per date: {final_stats.average_time_per_date:.2f}s")
        if final_stats.total_records > 0:
            records_per_second = final_stats.total_records / elapsed
            print(f"Records per second: {records_per_second:.0f}")
        print("="*60)
    
    @staticmethod
    def _format_duration(seconds: float) -> str:
        """Format duration in human readable format."""
        if seconds < 60:
            return f"{seconds:.1f} seconds"
        elif seconds < 3600:
            minutes = seconds / 60
            return f"{minutes:.1f} minutes"
        else:
            hours = seconds / 3600
            minutes = (seconds % 3600) / 60
            return f"{hours:.0f}h {minutes:.0f}m"


def format_coverage_report(report, show_gaps: bool = True) -> str:
    """Format coverage report for CLI display."""
    lines = []
    lines.append(f"\n{'='*60}")
    lines.append(f"COVERAGE REPORT: {report.symbol}")
    lines.append(f"{'='*60}")
    
    if not report.has_data:
        lines.append("❌ No data available")
        if report.gaps:
            lines.append(f"\nMissing data ranges:")
            for gap in report.gaps:
                gap_days = gap.weekdays_count
                lines.append(f"  📅 {gap.start_date} to {gap.end_date} ({gap_days} trading days)")
        return "\n".join(lines)
    
    # Basic stats
    lines.append(f"📊 Total records: {report.total_records:,}")
    lines.append(f"📅 Date range: {report.earliest_date} to {report.latest_date}")
    lines.append(f"📈 Coverage: {report.coverage_percentage:.1f}%")
    lines.append(f"🔗 Continuous ranges: {len(report.coverage_ranges)}")
    lines.append(f"📆 Last updated: {report.last_updated.strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Coverage ranges
    if report.coverage_ranges:
        lines.append(f"\nData available for:")
        for i, range_info in enumerate(report.coverage_ranges[:5], 1):  # Show first 5 ranges
            days = range_info.weekdays_count()
            lines.append(f"  {i}. {range_info.start_date} to {range_info.end_date} ({days} trading days)")
        
        if len(report.coverage_ranges) > 5:
            lines.append(f"  ... and {len(report.coverage_ranges) - 5} more ranges")
    
    # Gaps
    if show_gaps and report.gaps:
        lines.append(f"\n⚠️  Found {len(report.gaps)} gap(s):")
        for gap in report.gaps[:10]:  # Show first 10 gaps
            gap_days = gap.weekdays_count
            priority_emoji = "🔴" if gap.priority == 1 else "🟡" if gap.priority == 2 else "🟢"
            lines.append(f"  {priority_emoji} {gap.start_date} to {gap.end_date} ({gap_days} days) - {gap.gap_type}")
        
        if len(report.gaps) > 10:
            lines.append(f"  ... and {len(report.gaps) - 10} more gaps")
    
    return "\n".join(lines)


def print_table(headers: list, rows: list, title: str = None):
    """Print data in a formatted table."""
    if title:
        print(f"\n{title}")
        print("=" * len(title))
    
    if not rows:
        print("No data to display")
        return
    
    # Calculate column widths
    col_widths = [len(str(header)) for header in headers]
    for row in rows:
        for i, cell in enumerate(row):
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(str(cell)))
    
    # Print header
    header_line = " | ".join(str(headers[i]).ljust(col_widths[i]) for i in range(len(headers)))
    print(header_line)
    print("-" * len(header_line))
    
    # Print rows
    for row in rows:
        row_line = " | ".join(str(row[i]).ljust(col_widths[i]) for i in range(len(row)))
        print(row_line)
    
    print()  # Empty line after table


def format_analysis_report(analysis: DateRangeAnalysis, show_details: bool = True) -> str:
    """Format a date range analysis report."""
    lines = []
    
    # Header
    lines.append("="*60)
    lines.append("📊 DATE RANGE ANALYSIS")
    lines.append("="*60)
    
    # Summary
    lines.append(f"Date Range: {analysis.start_date} to {analysis.end_date}")
    if analysis.symbols:
        symbols_str = ", ".join(analysis.symbols[:5])
        if len(analysis.symbols) > 5:
            symbols_str += f" (and {len(analysis.symbols) - 5} more)"
        lines.append(f"Symbols: {symbols_str}")
    
    lines.append("")
    lines.append("📈 Coverage Summary:")
    lines.append(f"  Total trading days: {analysis.total_trading_days}")
    lines.append(f"  Days with data: {analysis.days_with_data} ({analysis.coverage_percentage:.1f}%)")
    lines.append(f"  Days missing data: {analysis.days_missing_data}")
    
    if analysis.days_missing_data > 0:
        lines.append(f"  Estimated download time: {analysis.estimated_download_time:.1f} seconds")
    
    # Details
    if show_details and analysis.coverage_details:
        lines.append("")
        if analysis.missing_dates:
            lines.append("📅 Missing dates:")
            missing_dates_str = ", ".join(d.strftime("%Y-%m-%d") for d in analysis.missing_dates[:10])
            if len(analysis.missing_dates) > 10:
                missing_dates_str += f" (and {len(analysis.missing_dates) - 10} more)"
            lines.append(f"  {missing_dates_str}")
        
        if analysis.existing_dates:
            lines.append("")
            lines.append("✅ Existing dates:")
            existing_dates_str = ", ".join(d.strftime("%Y-%m-%d") for d in analysis.existing_dates[:10])
            if len(analysis.existing_dates) > 10:
                existing_dates_str += f" (and {len(analysis.existing_dates) - 10} more)"
            lines.append(f"  {existing_dates_str}")
    
    lines.append("="*60)
    
    return "\n".join(lines)


def print_analysis_summary(analysis: DateRangeAnalysis):
    """Print a concise analysis summary."""
    print(f"\n📊 Analysis: {analysis.days_with_data}/{analysis.total_trading_days} days have data "
          f"({analysis.coverage_percentage:.1f}% coverage)")
    
    if analysis.days_missing_data > 0:
        print(f"📥 Need to download: {analysis.days_missing_data} dates "
              f"(~{analysis.estimated_download_time:.0f}s estimated)")
    else:
        print("✅ All data already exists")


def print_analysis_table(analysis: DateRangeAnalysis, max_rows: int = 20):
    """Print analysis results in table format."""
    if not analysis.coverage_details:
        print("No coverage details available")
        return
    
    headers = ["Date", "Day", "Status", "Records"]
    if analysis.symbols:
        headers.append("Symbol Coverage")
    
    rows = []
    for coverage in analysis.coverage_details[:max_rows]:
        day_name = coverage.trade_date.strftime("%a")
        status = "✅ Has Data" if coverage.has_data else "❌ Missing"
        
        row = [
            coverage.trade_date.strftime("%Y-%m-%d"),
            day_name,
            status,
            str(coverage.record_count) if coverage.has_data else "0"
        ]
        
        if analysis.symbols and coverage.symbol_coverage:
            symbol_status = []
            for symbol in analysis.symbols[:3]:  # Show first 3 symbols
                has_symbol = coverage.symbol_coverage.get(symbol, False)
                symbol_status.append(f"{symbol}:{'✓' if has_symbol else '✗'}")
            row.append(" ".join(symbol_status))
        
        rows.append(row)
    
    print_table(headers, rows)
    
    if len(analysis.coverage_details) > max_rows:
        print(f"... and {len(analysis.coverage_details) - max_rows} more dates")


def prompt_download_confirmation(analysis: DateRangeAnalysis, show_summary: bool = True) -> bool:
    """Prompt user for download confirmation based on analysis."""
    if analysis.days_missing_data == 0:
        print("✅ All data already exists, nothing to download.")
        return False
    
    if show_summary:
        print_analysis_summary(analysis)
    
    if analysis.days_missing_data <= 5:
        # Show specific missing dates
        missing_str = ", ".join(d.strftime("%Y-%m-%d") for d in analysis.missing_dates)
        print(f"📅 Missing dates: {missing_str}")
    
    response = input(f"\nProceed with downloading {analysis.days_missing_data} missing dates? [y/N]: ")
    return response.lower().startswith('y')