import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import imail.local_mailbox as local_mailbox
import imail.summarize as summarize


@dataclass
class CostStats:
    input: float = 0.0
    output: float = 0.0
    cacheRead: float = 0.0
    cacheWrite: float = 0.0
    total: float = 0.0


@dataclass
class UsageStats:
    input: int = 0
    output: int = 0
    cacheRead: int = 0
    cacheWrite: int = 0
    totalTokens: int = 0
    cost: CostStats = field(default_factory=CostStats)

    def __add__(self, other: "UsageStats") -> "UsageStats":
        return UsageStats(
            input=self.input + other.input,
            output=self.output + other.output,
            cacheRead=self.cacheRead + other.cacheRead,
            cacheWrite=self.cacheWrite + other.cacheWrite,
            totalTokens=self.totalTokens + other.totalTokens,
            cost=CostStats(
                input=self.cost.input + other.cost.input,
                output=self.cost.output + other.cost.output,
                cacheRead=self.cost.cacheRead + other.cost.cacheRead,
                cacheWrite=self.cost.cacheWrite + other.cost.cacheWrite,
                total=self.cost.total + other.cost.total,
            )
        )

    def format_summary(self, indent: str = "") -> str:
        """Returns a multi-line formatted summary of tokens and cost."""
        lines = [
            f"{indent}Tokens: In={self.input}, Out={self.output}, CacheRead={self.cacheRead}, CacheWrite={self.cacheWrite}",
            f"{indent}Cost:   ${self.cost.total:.5f} (In=${self.cost.input:.5f}, Out=${self.cost.output:.5f}, CacheRead=${self.cost.cacheRead:.5f})"
        ]
        return "\n".join(lines)


def _get_latest_session_usage() -> UsageStats:
    """Scrape the final usage stats from the most recently modified pi session file."""
    sessions_dir = Path.home() / ".pi" / "agent" / "sessions"
    if not sessions_dir.exists():
        return UsageStats()
    
    files = list(sessions_dir.rglob("*.jsonl"))
    if not files:
        return UsageStats()
    
    latest_file = max(files, key=lambda p: p.stat().st_mtime)
    
    usage_data = {}
    with open(latest_file, "r") as f:
        for line in f:
            try:
                event = json.loads(line.strip())
                # Final usage is logged inside the assistant's message block
                if event.get("type") == "message" and event.get("message", {}).get("role") == "assistant":
                    usage = event.get("message", {}).get("usage")
                    if usage:
                        usage_data = usage
            except json.JSONDecodeError:
                continue
                
    if not usage_data:
        return UsageStats()
        
    cost_data = usage_data.get("cost", {})
    return UsageStats(
        input=usage_data.get("input", 0),
        output=usage_data.get("output", 0),
        cacheRead=usage_data.get("cacheRead", 0),
        cacheWrite=usage_data.get("cacheWrite", 0),
        totalTokens=usage_data.get("totalTokens", 0),
        cost=CostStats(
            input=cost_data.get("input", 0.0),
            output=cost_data.get("output", 0.0),
            cacheRead=cost_data.get("cacheRead", 0.0),
            cacheWrite=cost_data.get("cacheWrite", 0.0),
            total=cost_data.get("total", 0.0)
        )
    )


def run_experiment(items: list, batch_size: int, num_batches: int, summarizer) -> tuple[float, UsageStats]:
    """
    Run the summarizer in chunks, parameterised by batch size and number of batches.
    Returns (wall_clock_time_seconds, combined_usage_stats).
    """
    print(f"=== EXPERIMENT: {num_batches}x BATCH SIZE {batch_size} ===")
    
    start_time = time.perf_counter()
    total_usage = UsageStats()
    
    for i in range(num_batches):
        start_idx = i * batch_size
        batch = items[start_idx : start_idx + batch_size]
        if not batch:
            break
            
        print(f"  Running batch {i+1}/{num_batches} (size: {len(batch)})...")
        try:
            summaries = summarizer.summarize(batch)
            for s in summaries:
                print(f"    - {s.id}: {s.summary[:50]}...")
            
            usage = _get_latest_session_usage()
            total_usage = total_usage + usage
                
        except Exception as e:
            print("    Failed:", e)
            
    elapsed = time.perf_counter() - start_time
    print(f"  -> Time: {elapsed:.2f}s")
    print(total_usage.format_summary(indent="     "))
    print()
    return elapsed, total_usage


def main():
    mailbox_dir = local_mailbox.local_mailbox_dir()
    item_ids = list(local_mailbox.list_mail_item_ids(mailbox_dir))[:5]
    if len(item_ids) < 5:
        print("Need at least 5 emails in local mailbox to test.")
        sys.exit(1)
        
    items = [local_mailbox.read_mail_item(item_id, mailbox_dir) for item_id in item_ids]
    summarizer = summarize.PiSummarizer()
   
    # Experiment 1: 1 batch of 5
    batch_time, batch_usage = run_experiment(items, batch_size=5, num_batches=1, summarizer=summarizer)
    
    # Experiment 2: 5 batches of 1
    indiv_time, indiv_usage = run_experiment(items, batch_size=1, num_batches=5, summarizer=summarizer)
    
    print("=== RESULT ===")
    print(f"Batch Array (1x5):  Time = {batch_time:.2f}s")
    print(batch_usage.format_summary(indent="                    "))
    print(f"Iterative (5x1):    Time = {indiv_time:.2f}s")
    print(indiv_usage.format_summary(indent="                    "))


if __name__ == "__main__":
    main()
    # print(_get_latest_session_usage().format_summary())
