# Milestone 4: MCP Integration Setup & Usage Guide

## Overview

This milestone wraps the Milestone 1 file system tools in a **Model Context Protocol (MCP)** server, creating a standardized interface for the agent to call file operations.

**Key Changes:**
- `filesystem_mcp_server.py` — MCP server exposing 6 tools (4 existing + 2 new)
- `mcp_client.py` — Client wrapper for agent to call MCP server
- `matching_agent.py` — Updated to support both direct mode (fs_tools) and MCP mode
- `test_scenarios_mcp.py` — Comprehensive tests for MCP functionality
- `MCP_AGENT_DIAGRAM.md` — Visual architecture and call flow

## Files Delivered

```
filesystem_mcp_server.py    — MCP server implementation (Part A: 50%)
mcp_client.py               — MCP client wrapper
matching_agent.py           — Updated to support MCP (Part B: 30%)
test_scenarios_mcp.py       — Test scenarios demonstrating MCP
MCP_AGENT_DIAGRAM.md        — Architecture diagrams & design rationale
MCP_SETUP.md                — This file
requirements.txt            — Updated with mcp>=0.2.0 dependency
```

---

## Installation

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

This includes the new `mcp>=0.2.0` library for both server and client.

### 2. Verify MCP is installed

```bash
python -c "from mcp.server import Server; print('MCP installed OK')"
```

---

## How It Works

### Without MCP (Default)
```
matching_agent.py
    ↓ (direct import)
fs_tools.py (Milestone 1)
    ↓
File System
```

The agent directly imports and calls file system tools.

### With MCP (Milestone 4)
```
matching_agent.py (MCP Client)
    ↓ (JSON-RPC 2.0)
filesystem_mcp_server.py (MCP Server)
    ↓ (function call)
fs_tools.py (Milestone 1)
    ↓
File System
```

The agent talks to the server via standardized JSON-RPC protocol. Benefits:
- **Decoupling**: Agent ↔ Server are separate processes
- **Composability**: Easy to add more MCP servers (web search, database, etc.)
- **Scalability**: Server can run on different machine
- **Standardization**: JSON-RPC 2.0 is industry standard

---

## Quick Start: Run Both Modes

### Mode 1: Direct Mode (No MCP, Default)

```bash
# Build the RAG index first (if needed)
python resume_rag.py

# Run the agent with direct fs_tools (no server overhead)
python matching_agent.py
```

This works exactly as Milestone 3 did — no changes needed.

### Mode 2: MCP Mode (Standardized Protocol)

**Terminal 1 — Start the MCP Server:**
```bash
python filesystem_mcp_server.py
```

You should see:
```
INFO:root:Filesystem MCP server started. Waiting for connections...
```

**Terminal 2 — Run the Agent with MCP Client:**

On **Mac/Linux**:
```bash
export USE_MCP_CLIENT=true
python matching_agent.py
```

On **Windows PowerShell**:
```powershell
$env:USE_MCP_CLIENT = "true"
python matching_agent.py
```

On **Windows Command Prompt**:
```cmd
set USE_MCP_CLIENT=true
python matching_agent.py
```

The agent will now:
- Detect `USE_MCP_CLIENT=true`
- Connect to the MCP server
- Make all file calls via JSON-RPC protocol
- Produce identical results as direct mode

---

## Tools Exposed by MCP Server

### 1. `read_file(filepath)` — Existing Tool
Read PDF/DOCX/TXT files. Same as Milestone 1's `fs_tools.read_file()`.

```python
result = client.read_file("resumes/resume.txt")
# Returns: {"success": true, "filepath": "...", "content": "..."}
```

### 2. `list_files(directory, extension=None)` — Existing Tool
List files in a directory, optionally filtered by extension.

```python
result = client.list_files("resumes/", extension=".txt")
# Returns: {"success": true, "files": [...], "count": 5}
```

### 3. `write_file(filepath, content)` — Existing Tool
Write content to a file, creating parent directories as needed.

```python
result = client.write_file("output.txt", "content here")
# Returns: {"success": true, "bytes_written": 14}
```

### 4. `search_in_file(filepath, keyword, context_chars=60)` — Existing Tool
Search for a keyword in a file with context around matches.

```python
result = client.search_in_file("resume.txt", "Python")
# Returns: {"success": true, "match_count": 3, "matches": [...]}
```

### 5. `watch_directory(directory, pattern="*.txt", age_minutes=5)` — NEW
Monitor a directory for files created/modified in the last N minutes.

Useful for detecting new resumes added mid-session without scanning the entire directory.

```python
result = client.watch_directory("resumes/", pattern="*.txt", age_minutes=5)
# Returns: list of files modified in last 5 minutes
```

### 6. `batch_process(directory, operation)` — NEW
Batch operations on multiple files. Operations include:
- `"list"` — list all files
- `"count_keywords"` — count occurrences of tech skills across all resumes
- `"summarize"` — first line of each resume (quick overview)

```python
result = client.batch_process("resumes/", operation="count_keywords")
# Returns: {"Python": 28, "AWS": 15, "Docker": 12, ...}
```

---

## Testing MCP Integration

### Run MCP-specific test scenarios:

```bash
# Terminal 1: Start MCP server
python filesystem_mcp_server.py

# Terminal 2: Run MCP tests
python test_scenarios_mcp.py
```

This runs 7 tests:
1. Connection to MCP server
2. Reading a file via MCP
3. Listing files via MCP
4. Watching directory (new capability)
5. Batch counting keywords (new capability)
6. Searching in a file
7. Writing a file

All tests should pass if MCP is working correctly.

### Run the original agent test scenarios (works in both modes):

```bash
# Build index first
python resume_rag.py

# Run tests - works the same regardless of MCP mode
python test_scenarios.py
```

---

## Troubleshooting

### Error: "MCP library not installed"
```bash
pip install mcp>=0.2.0
```

### Error: "Connection refused" / "No response from server"
Make sure the MCP server is running in another terminal:
```bash
python filesystem_mcp_server.py
```

### Error: "ModuleNotFoundError: No module named 'mcp.server'"
The `mcp` package may be named differently in your pip. Try:
```bash
pip install anthropic-mcp
# or
pip install model-context-protocol
```

Then update `requirements.txt` with the correct package name.

### Agent crashes when `USE_MCP_CLIENT=true` but server isn't running
This is expected. Start the server first in another terminal.

### Performance is slower with MCP than direct mode
Expected. JSON-RPC serialization/deserialization adds ~10-50ms per call. Benefits (decoupling, composability) outweigh this for production systems.

---

## Architecture Details

### JSON-RPC 2.0 Protocol

Every tool call from the agent is serialized as:
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "read_file",
    "arguments": {"filepath": "resumes/resume.txt"}
  }
}
```

The server responds with:
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "content": [
      {"type": "text", "text": "File: resumes/resume.txt\nContent: ..."}
    ],
    "is_error": false
  }
}
```

The client unwraps this back into the standard dict format that `fs_tools` returns, so the agent's internal logic is completely unchanged.

### Why This Matters

**Decoupling**: The agent doesn't know or care that it's calling an external server. It just sees the same dict interface as before.

**Composability**: You can now add more MCP servers:
- Web search MCP server
- Database MCP server
- Email MCP server
- All in the same agent, via the same protocol

**Standardization**: MCP is the protocol production Ai Systems use internally. 
---

