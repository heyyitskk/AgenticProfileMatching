"""
test_scenarios_mcp.py
---------------------
Test scenarios for the MCP server and client integration.

Demonstrates:
1. MCP server startup and basic tool calls
2. File reading through MCP
3. Directory watching (new MCP capability)
4. Batch processing (new MCP capability)
5. Error handling

Run:
    python test_scenarios_mcp.py
"""

from mcp_client import FileSystemMCPClient
import time


def test_basic_mcp_connection():
    """Test 1: Connect to MCP server"""
    print("\n" + "="*70)
    print("TEST 1: MCP Server Connection")
    print("="*70)
    
    client = FileSystemMCPClient()
    try:
        client.connect()
        print("✓ Successfully connected to MCP server")
    except Exception as e:
        print(f"✗ Failed to connect: {e}")
        return False
    finally:
        client.disconnect()
    
    return True


def test_read_file_via_mcp():
    """Test 2: Read a file through MCP"""
    print("\n" + "="*70)
    print("TEST 2: Read File via MCP")
    print("="*70)
    
    client = FileSystemMCPClient()
    client.connect()
    
    try:
        result = client.read_file("resumes/resume_john_doe.txt")
        if result["success"]:
            print(f"✓ Successfully read file: {result['filepath']}")
            print(f"  Content length: {len(result['content'])} characters")
            print(f"  Preview: {result['content'][:100]}...")
        else:
            print(f"✗ Failed to read file: {result['error']}")
            return False
    finally:
        client.disconnect()
    
    return True


def test_list_files_via_mcp():
    """Test 3: List files through MCP"""
    print("\n" + "="*70)
    print("TEST 3: List Files via MCP")
    print("="*70)
    
    client = FileSystemMCPClient()
    client.connect()
    
    try:
        result = client.list_files("resumes/")
        if result["success"]:
            print(f"✓ Successfully listed files in 'resumes/'")
            print(f"  Found {result['count']} file(s)")
            for f in result['files'][:3]:  # Show first 3
                print(f"    - {f['path']} ({f['size']} bytes)")
            if len(result['files']) > 3:
                print(f"    ... and {len(result['files']) - 3} more")
        else:
            print(f"✗ Failed to list files: {result['error']}")
            return False
    finally:
        client.disconnect()
    
    return True


def test_watch_directory():
    """Test 4: Watch directory for recent files"""
    print("\n" + "="*70)
    print("TEST 4: Watch Directory (New MCP Capability)")
    print("="*70)
    
    client = FileSystemMCPClient()
    client.connect()
    
    try:
        # Look for files modified in the last hour
        result = client.watch_directory("resumes/", pattern="*.txt", age_minutes=60)
        if result["success"]:
            print(f"✓ Successfully scanned directory for recent files")
            print(f"  Content:\n{result['content']}")
        else:
            print(f"✗ Failed to watch directory: {result['error']}")
            return False
    finally:
        client.disconnect()
    
    return True


def test_batch_process_keywords():
    """Test 5: Batch process - count keywords"""
    print("\n" + "="*70)
    print("TEST 5: Batch Process - Count Keywords (New MCP Capability)")
    print("="*70)
    
    client = FileSystemMCPClient()
    client.connect()
    
    try:
        result = client.batch_process("resumes/", operation="count_keywords")
        if result["success"]:
            print(f"✓ Successfully counted keywords across resumes")
            print(f"  Results:\n{result['content']}")
        else:
            print(f"✗ Failed to batch process: {result['error']}")
            return False
    finally:
        client.disconnect()
    
    return True


def test_search_in_file():
    """Test 6: Search in file through MCP"""
    print("\n" + "="*70)
    print("TEST 6: Search in File via MCP")
    print("="*70)
    
    client = FileSystemMCPClient()
    client.connect()
    
    try:
        result = client.search_in_file("resumes/resume_john_doe.txt", keyword="Python")
        if result["success"]:
            print(f"✓ Successfully searched in file")
            print(f"  Keyword: '{result['keyword']}'")
            print(f"  Matches: {result['match_count']}")
            if result['matches']:
                for match in result['matches'][:2]:
                    print(f"    - {match['snippet']}")
        else:
            print(f"✗ Failed to search: {result['error']}")
            return False
    finally:
        client.disconnect()
    
    return True


def test_write_file_via_mcp():
    """Test 7: Write file through MCP"""
    print("\n" + "="*70)
    print("TEST 7: Write File via MCP")
    print("="*70)
    
    client = FileSystemMCPClient()
    client.connect()
    
    try:
        test_content = "Test file created via MCP\nThis demonstrates write capability"
        result = client.write_file("test_output.txt", test_content)
        if result["success"]:
            print(f"✓ Successfully wrote file via MCP")
            print(f"  File: {result['filepath']}")
            print(f"  Bytes written: {result['bytes_written']}")
        else:
            print(f"✗ Failed to write file: {result['error']}")
            return False
    finally:
        client.disconnect()
    
    return True


def main():
    """Run all tests"""
    print("\n" + "="*70)
    print("MCP SERVER & CLIENT TEST SUITE")
    print("="*70)
    print("\nThis tests the new MCP integration for Milestone 4.")
    print("Prerequisites: filesystem_mcp_server.py should be runnable")
    
    tests = [
        ("Connection", test_basic_mcp_connection),
        ("Read File", test_read_file_via_mcp),
        ("List Files", test_list_files_via_mcp),
        ("Watch Directory", test_watch_directory),
        ("Batch Keywords", test_batch_process_keywords),
        ("Search in File", test_search_in_file),
        ("Write File", test_write_file_via_mcp),
    ]
    
    results = {}
    for name, test_func in tests:
        try:
            results[name] = test_func()
        except Exception as e:
            print(f"\n✗ Test '{name}' raised exception: {e}")
            results[name] = False
        time.sleep(0.5)  # Small delay between tests
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    print(f"\nPassed: {passed}/{total}")
    for name, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"  {status}: {name}")
    
    print("\n" + "="*70)
    if passed == total:
        print("All tests passed! MCP integration is working.")
    else:
        print(f"{total - passed} test(s) failed. Check the output above.")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
