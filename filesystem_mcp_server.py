"""
filesystem_mcp_server.py
------------------------
Standalone JSON-RPC 2.0 MCP server (no complex SDK dependencies).
Wraps fs_tools in a standardized protocol.

Run:
    python filesystem_mcp_server.py

Listens on stdin/stdout for JSON-RPC 2.0 requests from mcp_client.py
"""

import json
import sys
import os
import time
import logging

import fs_tools

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)


class MCPServer:
    """Simple JSON-RPC 2.0 server for file system tools."""
    
    def __init__(self):
        self.request_id = 0
    
    def list_tools(self):
        """Return available tools."""
        return {
            "tools": [
                {
                    "name": "read_file",
                    "description": "Read a file (PDF, DOCX, or TXT)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filepath": {"type": "string", "description": "Path to file"}
                        },
                        "required": ["filepath"]
                    }
                },
                {
                    "name": "list_files",
                    "description": "List files in a directory",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "directory": {"type": "string"},
                            "extension": {"type": "string"}
                        },
                        "required": ["directory"]
                    }
                },
                {
                    "name": "write_file",
                    "description": "Write content to a file",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filepath": {"type": "string"},
                            "content": {"type": "string"}
                        },
                        "required": ["filepath", "content"]
                    }
                },
                {
                    "name": "search_in_file",
                    "description": "Search for a keyword in a file",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filepath": {"type": "string"},
                            "keyword": {"type": "string"},
                            "context_chars": {"type": "integer"}
                        },
                        "required": ["filepath", "keyword"]
                    }
                },
                {
                    "name": "watch_directory",
                    "description": "Monitor directory for recent files",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "directory": {"type": "string"},
                            "pattern": {"type": "string"},
                            "age_minutes": {"type": "integer"}
                        },
                        "required": ["directory"]
                    }
                },
                {
                    "name": "batch_process",
                    "description": "Process multiple files",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "directory": {"type": "string"},
                            "operation": {"type": "string", "enum": ["list", "count_keywords"]}
                        },
                        "required": ["directory", "operation"]
                    }
                }
            ]
        }
    
    def call_read_file(self, filepath):
        """Wrap fs_tools.read_file()"""
        result = fs_tools.read_file(filepath)
        if result["success"]:
            return f"File: {filepath}\n\n{result['content']}"
        else:
            return f"Error: {result.get('error', 'Unknown error')}"
    
    def call_list_files(self, directory, extension=None):
        """Wrap fs_tools.list_files()"""
        result = fs_tools.list_files(directory, extension)
        if result["success"]:
            files_text = "\n".join(f"  - {f['path']} ({f['size']} bytes)" for f in result.get("files", []))
            return f"Directory: {directory}\nFound {result['count']} file(s):\n{files_text}"
        else:
            return f"Error: {result.get('error', 'Unknown error')}"
    
    def call_write_file(self, filepath, content):
        """Wrap fs_tools.write_file()"""
        result = fs_tools.write_file(filepath, content)
        if result["success"]:
            return f"Successfully wrote {result['bytes_written']} bytes to {filepath}"
        else:
            return f"Error: {result.get('error', 'Unknown error')}"
    
    def call_search_in_file(self, filepath, keyword, context_chars=60):
        """Wrap fs_tools.search_in_file()"""
        result = fs_tools.search_in_file(filepath, keyword, context_chars)
        if result["success"]:
            matches_text = "\n".join(f"  Match: {m['snippet']}" for m in result.get("matches", []))
            return f"File: {filepath}\nKeyword: '{keyword}'\nMatches: {result['match_count']}\n{matches_text}"
        else:
            return f"Error: {result.get('error', 'Unknown error')}"
    
    def call_watch_directory(self, directory, pattern="*.txt", age_minutes=5):
        """Monitor directory for recent files"""
        if not os.path.isdir(directory):
            return f"Error: {directory} is not a directory"
        
        now = time.time()
        cutoff = now - (age_minutes * 60)
        recent_files = []
        
        try:
            for filename in os.listdir(directory):
                filepath = os.path.join(directory, filename)
                if not os.path.isfile(filepath):
                    continue
                
                if pattern != "*":
                    ext = pattern.replace("*", "")
                    if not filename.endswith(ext):
                        continue
                
                mtime = os.path.getmtime(filepath)
                if mtime > cutoff:
                    age_secs = now - mtime
                    recent_files.append(f"  - {filename} ({os.path.getsize(filepath)} bytes, {round(age_secs)}s ago)")
            
            recent_files.sort()
            text = f"Found {len(recent_files)} recent file(s) in {directory}:\n" + "\n".join(recent_files)
            return text
        except Exception as e:
            return f"Error: {str(e)}"
    
    def call_batch_process(self, directory, operation="list"):
        """Batch operations on multiple files"""
        if operation == "list":
            result = fs_tools.list_files(directory)
            if result["success"]:
                files_text = "\n".join(f"  - {f['path']}" for f in result.get("files", []))
                return f"Found {result['count']} file(s):\n{files_text}"
            else:
                return f"Error: {result['error']}"
        
        elif operation == "count_keywords":
            keywords = ["Python", "Java", "JavaScript", "React", "AWS", "Docker",
                       "PostgreSQL", "SQL", "Redis", "Kubernetes", "Django", "FastAPI"]
            keyword_counts = {kw: 0 for kw in keywords}
            file_count = 0
            
            try:
                for filename in os.listdir(directory):
                    if filename.endswith((".txt", ".pdf", ".docx")):
                        filepath = os.path.join(directory, filename)
                        result = fs_tools.read_file(filepath)
                        if result["success"]:
                            content_lower = result["content"].lower()
                            file_count += 1
                            for kw in keywords:
                                keyword_counts[kw] += content_lower.count(kw.lower())
                
                sorted_kws = sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True)
                text = f"Keyword analysis across {file_count} file(s):\n"
                for kw, count in sorted_kws:
                    if count > 0:
                        text += f"  {kw}: {count}\n"
                return text
            except Exception as e:
                return f"Error: {str(e)}"
        
        else:
            return f"Unknown operation: {operation}"
    
    def handle_request(self, request_data):
        """Handle a JSON-RPC 2.0 request"""
        try:
            request = json.loads(request_data)
        except json.JSONDecodeError:
            return json.dumps({"jsonrpc": "2.0", "error": {"code": -32700, "message": "Parse error"}})
        
        method = request.get("method")
        params = request.get("params", {})
        req_id = request.get("id")
        
        # Handle different methods
        if method == "tools/list":
            result = self.list_tools()
            return json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result})
        
        elif method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments", {})
            
            # Route to appropriate tool
            try:
                if tool_name == "read_file":
                    content = self.call_read_file(tool_args.get("filepath"))
                elif tool_name == "list_files":
                    content = self.call_list_files(tool_args.get("directory"), tool_args.get("extension"))
                elif tool_name == "write_file":
                    content = self.call_write_file(tool_args.get("filepath"), tool_args.get("content"))
                elif tool_name == "search_in_file":
                    content = self.call_search_in_file(
                        tool_args.get("filepath"),
                        tool_args.get("keyword"),
                        tool_args.get("context_chars", 60)
                    )
                elif tool_name == "watch_directory":
                    content = self.call_watch_directory(
                        tool_args.get("directory"),
                        tool_args.get("pattern", "*.txt"),
                        tool_args.get("age_minutes", 5)
                    )
                elif tool_name == "batch_process":
                    content = self.call_batch_process(
                        tool_args.get("directory"),
                        tool_args.get("operation", "list")
                    )
                else:
                    return json.dumps({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}
                    })
                
                # Return success response
                return json.dumps({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": content}],
                        "is_error": False
                    }
                })
            except Exception as e:
                return json.dumps({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": f"Internal error: {str(e)}"}
                })
        
        else:
            return json.dumps({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown method: {method}"}
            })


def main():
    """Start the MCP server"""
    server = MCPServer()
    logger.info("Filesystem MCP server started. Waiting for connections on stdin...")
    
    try:
        while True:
            # Read JSON-RPC request from stdin
            line = sys.stdin.readline()
            if not line:
                break  # EOF
            
            # Process request and write response to stdout
            response = server.handle_request(line.strip())
            sys.stdout.write(response + "\n")
            sys.stdout.flush()
    except KeyboardInterrupt:
        logger.info("Server shutting down...")
    except Exception as e:
        logger.error(f"Server error: {e}")


if __name__ == "__main__":
    main()
