"""
mcp_client.py - MCP client wrapper for the filesystem MCP server
"""

import json
import subprocess
import sys
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


class FileSystemMCPClient:
    """Client for the filesystem MCP server."""

    def __init__(self, server_script: str = "filesystem_mcp_server.py"):
        self.server_script = server_script
        self.server_process: Optional[subprocess.Popen] = None
        self.request_id = 0

    def connect(self):
        """Start the MCP server process."""
        if self.server_process is not None:
            logger.warning("Server already connected")
            return

        try:
            self.server_process = subprocess.Popen(
                [sys.executable, self.server_script],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1
            )
            logger.info(f"Connected to MCP server: {self.server_script}")
        except Exception as e:
            logger.error(f"Failed to start MCP server: {e}")
            raise

    def disconnect(self):
        """Stop the MCP server process."""
        if self.server_process:
            try:
                self.server_process.terminate()
                self.server_process.wait(timeout=5)
                logger.info("Disconnected from MCP server")
            except subprocess.TimeoutExpired:
                self.server_process.kill()
            except Exception as e:
                logger.error(f"Error disconnecting: {e}")
            finally:
                self.server_process = None

    def _call_tool(self, tool_name: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
        """Call an MCP tool on the server via JSON-RPC 2.0."""
        if not self.server_process:
            return {
                "success": False,
                "error": "Not connected to MCP server. Call connect() first."
            }

        self.request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": tool_input
            }
        }

        try:
            request_json = json.dumps(request)
            self.server_process.stdin.write(request_json + "\n")
            self.server_process.stdin.flush()

            response_line = self.server_process.stdout.readline()
            if not response_line:
                return {"success": False, "error": "No response from server"}

            response = json.loads(response_line)

            if "error" in response:
                return {
                    "success": False,
                    "error": response["error"].get("message", "Unknown error")
                }

            result = response.get("result", {})
            content = result.get("content", [])
            text_content = ""
            if content and len(content) > 0:
                text_content = content[0].get("text", "")

            return {
                "success": not result.get("is_error", False),
                "content": text_content,
                "raw_response": result
            }

        except json.JSONDecodeError as e:
            return {"success": False, "error": f"JSON decode error: {e}"}
        except Exception as e:
            return {"success": False, "error": f"RPC error: {e}"}

    def read_file(self, filepath: str) -> Dict[str, Any]:
        """Read a file via MCP server."""
        result = self._call_tool("read_file", {"filepath": filepath})

        if result["success"]:
            return {
                "success": True,
                "filepath": filepath,
                "content": result["content"],
                "metadata": {},
                "warning": None,
                "error": None
            }
        else:
            return {
                "success": False,
                "filepath": filepath,
                "content": "",
                "error": result["error"]
            }

    def list_files(self, directory: str, extension: str = None) -> Dict[str, Any]:
        """List files via MCP server."""
        params = {"directory": directory}
        if extension:
            params["extension"] = extension

        result = self._call_tool("list_files", params)

        if result["success"]:
            files = []
            content = result["content"]
            for line in content.split("\n"):
                if line.strip().startswith("-"):
                    parts = line.split("(")
                    if len(parts) >= 2:
                        path = parts[0].replace("-", "").strip()
                        size_str = parts[1].split()[0]
                        try:
                            size = int(size_str)
                            files.append({"path": path, "size": size})
                        except ValueError:
                            pass

            return {
                "success": True,
                "directory": directory,
                "extension": extension,
                "files": files,
                "count": len(files),
                "message": None,
                "error": None
            }
        else:
            return {
                "success": False,
                "directory": directory,
                "error": result["error"]
            }

    def write_file(self, filepath: str, content: str) -> Dict[str, Any]:
        """Write file via MCP server."""
        result = self._call_tool("write_file", {"filepath": filepath, "content": content})

        if result["success"]:
            bytes_written = len(content)
            return {
                "success": True,
                "filepath": filepath,
                "bytes_written": bytes_written,
                "overwritten": False,
                "warning": None,
                "error": None
            }
        else:
            return {
                "success": False,
                "filepath": filepath,
                "error": result["error"]
            }

    def search_in_file(self, filepath: str, keyword: str, context_chars: int = 60) -> Dict[str, Any]:
        """Search in file via MCP server."""
        result = self._call_tool("search_in_file", {
            "filepath": filepath,
            "keyword": keyword,
            "context_chars": context_chars
        })

        if result["success"]:
            matches = []
            content = result["content"]
            for line in content.split("\n"):
                if "Match:" in line:
                    matches.append({
                        "line": 0,
                        "col": 0,
                        "snippet": line.strip()
                    })

            return {
                "success": True,
                "filepath": filepath,
                "keyword": keyword,
                "match_count": len(matches),
                "matches": matches,
                "message": None,
                "error": None
            }
        else:
            return {
                "success": False,
                "filepath": filepath,
                "keyword": keyword,
                "match_count": 0,
                "message": "No matches found",
                "error": None
            }

    def watch_directory(self, directory: str, pattern: str = "*.txt", age_minutes: int = 5) -> Dict[str, Any]:
        """Watch directory for recent files via MCP."""
        result = self._call_tool("watch_directory", {
            "directory": directory,
            "pattern": pattern,
            "age_minutes": age_minutes
        })

        return {
            "success": result["success"],
            "directory": directory,
            "pattern": pattern,
            "age_minutes": age_minutes,
            "content": result["content"],
            "error": result.get("error")
        }

    def batch_process(self, directory: str, operation: str = "list") -> Dict[str, Any]:
        """Batch process files via MCP."""
        result = self._call_tool("batch_process", {
            "directory": directory,
            "operation": operation
        })

        return {
            "success": result["success"],
            "directory": directory,
            "operation": operation,
            "content": result["content"],
            "error": result.get("error")
        }
