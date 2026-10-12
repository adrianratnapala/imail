import os
import sys
import time
from dataclasses import dataclass, field

import imail.local_mailbox as local_mailbox
import imail.summarize as summarize


@dataclass
class CostStats:
    input: float = 0.0
    output: float = 0.0
    cacheRead: float = 0.0
    total: float = 0.0


@dataclass
class UsageStats:
    input: int = 0
    output: int = 0
    cacheRead: int = 0
    totalTokens: int = 0
    cost: CostStats = field(default_factory=CostStats)

    def __add__(self, other: "UsageStats") -> "UsageStats":
        return UsageStats(
            input=self.input + other.input,
            output=self.output + other.output,
            cacheRead=self.cacheRead + other.cacheRead,
            totalTokens=self.totalTokens + other.totalTokens,
            cost=CostStats(
                input=self.cost.input + other.cost.input,
                output=self.cost.output + other.cost.output,
                cacheRead=self.cost.cacheRead + other.cost.cacheRead,
                total=self.cost.total + other.cost.total,
            )
        )

    def format_summary(self, indent: str = "") -> str:
        """Returns a multi-line formatted summary of tokens and cost."""
        lines = [
            f"{indent}Tokens: In={self.input}, Out={self.output}, CacheRead={self.cacheRead}",
            f"{indent}Cost:   ${self.cost.total:.5f} (In=${self.cost.input:.5f}, Out=${self.cost.output:.5f})"
        ]
        return "\n".join(lines)


def get_gemini_cost(usage_metadata: dict) -> UsageStats:
    """Calculate the estimated cost based on Gemini usage metadata."""
    prompt_tokens = usage_metadata.get("promptTokenCount", 0)
    candidate_tokens = usage_metadata.get("candidatesTokenCount", 0)
    cached_tokens = usage_metadata.get("cachedContentTokenCount", 0)
    total_tokens = usage_metadata.get("totalTokenCount", 0)

    # Note: These are example prices for Gemini 1.5 Flash (under 128k context)
    # as an approximation for the direct API call.
    input_cost = prompt_tokens * (0.075 / 1_000_000)
    output_cost = candidate_tokens * (0.30 / 1_000_000)
    total_cost = input_cost + output_cost

    return UsageStats(
        input=prompt_tokens,
        output=candidate_tokens,
        cacheRead=cached_tokens,
        totalTokens=total_tokens,
        cost=CostStats(
            input=input_cost,
            output=output_cost,
            cacheRead=0.0,
            total=total_cost
        )
    )


def run_experiment(items: list, batch_size: int, num_batches: int, summarizer) -> tuple[float, UsageStats]:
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
            
            usage = get_gemini_cost(summarizer.last_usage)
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
    
    # Using the new direct HTTPX Gemini summarizer
    summarizer = summarize.GeminiSummarizer()
   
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
