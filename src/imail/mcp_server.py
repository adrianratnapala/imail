"""MCP Server for imail.

Exposes imail's deterministic orchestration (FETCHING and PROCESSING)
as tools to an external Agent Harness. This ensures the Agent cannot
arbitrarily poke at the Local Mailbox, but can trigger the pipeline
and retrieve results securely.
"""
import sys
import logging
from mcp.server.mcpserver import MCPServer

from imail.config import load_config
from imail.jmap import JMAPClient
from imail.fetch import run as run_fetch
from imail.process import run as run_process
from imail.summarize import DummySummarizer, PiSummarizer, GeminiSummarizer
from imail.local_mailbox import list_mail_item_ids
from imail.item_summary import item_summary_path, list_item_summary_ids

logger = logging.getLogger("imail.mcp")

mcp = MCPServer("imail")

def _read_item_summary(item_id: str) -> dict:
    path = item_summary_path(item_id)
    if not path.exists():
        return {}
    import json
    with open(path, "r") as f:
        data = json.load(f)
    return {"id": item_id, "summary": data.get("summary", ""), "labels": data.get("labels", [])}

@mcp.tool()
def trigger_pipeline(run_real_summarization: bool = False) -> str:
    """Runs the imail pipeline: fetching new emails and summarizing them.
    
    Args:
        run_real_summarization: If True, shells out to Pi for real LLM summarization. 
                                If False, uses the DummySummarizer (zero cost, for testing).
    """
    config = load_config()
    client = JMAPClient.connect(session_url=config.jmap_session_url, token=config.token)
    
    # 1. FETCHING (pull from Fastmail to local mirror)
    fetch_result = run_fetch(client, label=config.whitelist_label)
    
    # 2. PROCESSING (loop over local mirror and summarize)
    if run_real_summarization:
        summarizer = GeminiSummarizer()
    else:
        summarizer = DummySummarizer()
        
    process_result = run_process(summarizer)
    
    return f"Pipeline completed. Fetched {fetch_result.fetched} new items. Processed {process_result.processed} summaries."

@mcp.tool()
def get_summarized_inbox(limit: int = 20) -> list[dict]:
    """Retrieves the latest processed Item Summaries from the local store.
    
    This is how the Digest Agent reads what has been processed.
    """
    summary_ids = list(list_item_summary_ids())
    
    results = []
    # Grab the most recent (or just the first `limit` for now)
    for sid in summary_ids[:limit]:
        summary = _read_item_summary(sid)
        if summary:
            results.append(summary)
        
    return results

def main():
    # Run the MCP server over stdio
    mcp.run()

if __name__ == "__main__":
    main()
