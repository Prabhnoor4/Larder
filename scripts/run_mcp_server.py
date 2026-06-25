"""Entry point for the career-memory MCP server in stdio mode.

This is the mode Claude Desktop uses. Run from the project root with:
    python -m scripts.run_mcp_server
"""

from app.mcp.server import mcp

if __name__ == "__main__":
    # stdio is the transport Claude Desktop launches the server with.
    mcp.run(transport="stdio")
