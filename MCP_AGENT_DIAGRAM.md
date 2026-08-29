# MCP Agent Architecture Diagram

## System Overview

This diagram shows how `matching_agent.py` communicates with the file system through the MCP (Model Context Protocol) server instead of direct imports.

```mermaid
graph TB
    User["👤 User<br/>(CLI Input)"]
    Agent["🤖 matching_agent.py<br/>(LangGraph Agent)"]
    MCPClient["📡 mcp_client.py<br/>(MCP Client)"]
    MCPServer["🖥️ filesystem_mcp_server.py<br/>(MCP Server)"]
    FSTools["🔧 fs_tools.py<br/>(File Operations)"]
    FileSystem["📂 File System<br/>(Resumes, PDFs, etc.)"]
    
    User -->|Input| Agent
    Agent -->|Call read_file()| MCPClient
    Agent -->|Call list_files()| MCPClient
    Agent -->|Call rank_candidates()| MCPClient
    
    MCPClient -->|JSON-RPC 2.0 Request| MCPServer
    MCPServer -->|Tool Call| FSTools
    FSTools -->|Read/Write| FileSystem
    FileSystem -->|Response| FSTools
    FSTools -->|Tool Result| MCPServer
    MCPServer -->|JSON-RPC Response| MCPClient
    MCPClient -->|dict{success, content, ...}| Agent
    Agent -->|Output| User
    
    style Agent fill:#e1f5ff
    style MCPClient fill:#f3e5f5
    style MCPServer fill:#e8f5e9
    style FSTools fill:#fff3e0
    style FileSystem fill:#fce4ec
```

## Call Flow: Reading a Resume

```
1. Agent.rank_candidates_node() needs to read a resume file
   ↓
2. Calls: client.read_file("resumes/john_doe.txt")
   ↓
3. mcp_client.py creates JSON-RPC 2.0 request:
   {
     "jsonrpc": "2.0",
     "id": 1,
     "method": "tools/call",
     "params": {
       "name": "read_file",
       "arguments": {"filepath": "resumes/john_doe.txt"}
     }
   }
   ↓
4. Sends to filesystem_mcp_server via stdio
   ↓
5. MCP server receives request, routes to fs_tools.read_file()
   ↓
6. fs_tools handles PDF/DOCX/TXT parsing and error handling
   ↓
7. MCP server wraps result in ToolResult:
   {
     "content": [
       {"type": "text", "text": "File: resumes/john_doe.txt\nContent: ..."}
     ],
     "is_error": false
   }
   ↓
8. Sends JSON-RPC response back to client
   ↓
9. mcp_client unwraps and returns fs_tools-compatible dict:
   {
     "success": true,
     "filepath": "resumes/john_doe.txt",
     "content": "...",
     "metadata": {},
     "warning": null,
     "error": null
   }
   ↓
10. Agent continues with same dict interface as before
```

## Architecture Benefits

| Aspect | Without MCP | With MCP |
|--------|------------|----------|
| **Coupling** | Agent ↔ fs_tools direct import | Agent ↔ MCP protocol (decoupled) |
| **Deployment** | Agent & tools same process | Agent & server separate processes |
| **Composition** | Hard to add new tools | Plug in any MCP server |
| **Scale** | Single machine | Distributed (agent ↔ remote server) |
| **Standardization** | Custom tool interface | JSON-RPC 2.0 standard |

## New MCP-Specific Tools

Beyond wrapping the 4 original fs_tools, the MCP server adds:

### `watch_directory(directory, pattern, age_minutes)`
Monitors a folder for files added/modified within N minutes. Useful for detecting new resumes uploaded mid-session.

```python
# Example
result = client.watch_directory("resumes/", pattern="*.txt", age_minutes=5)
# Returns: list of files modified in last 5 minutes
```

### `batch_process(directory, operation)`
Batch operations on multiple files:
- `"list"` - list all files
- `"count_keywords"` - count Python, AWS, Docker, etc. across all resumes
- `"summarize"` - first line of each resume (quick overview)

```python
# Example
result = client.batch_process("resumes/", operation="count_keywords")
# Returns: {"Python": 28, "AWS": 15, "Docker": 12, ...}
```

## Enabling MCP in the Agent

By default, `matching_agent.py` uses direct `fs_tools` imports (no MCP). To use MCP:

```bash
# Start the MCP server in terminal 1
python filesystem_mcp_server.py

# Run the agent with MCP client in terminal 2 (Unix/Mac)
export USE_MCP_CLIENT=true
python matching_agent.py

# Or on Windows PowerShell
$env:USE_MCP_CLIENT = "true"
python matching_agent.py
```

The agent detects `USE_MCP_CLIENT` env var and switches between:
- Direct mode: `import fs_tools` (default, no overhead)
- MCP mode: `from mcp_client import FileSystemMCPClient` (standardized protocol)
