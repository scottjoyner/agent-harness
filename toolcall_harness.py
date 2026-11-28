#!/usr/bin/env python3
"""
ToolCall Harness for toolcall-v5-3b-combined-r2
Handles the XML-style <tool_call> format output by this model.
"""

import time
import re
import json
import os
import shlex
import subprocess
from datetime import datetime
from pathlib import Path

X1_370_URL = "http://100.64.43.123:1234/v1/chat/completions"

# System prompt that matches the model's training format
SYSTEM_PROMPT = """You are a helpful assistant with access to a bash tool. When you need to execute a command, use the bash tool.

Example:
<tool_call name="bash" call_id="call_123">
{"command": "ls -la"}
</tool_call>"""

def call_model(instruction, timeout=120, max_tokens=2000):
    """Call toolcall model and parse XML tool_call format.

    ``requests`` is optional and imported only for live model calls: the
    shell-safety helpers below are exercised by tests in a stdlib-only
    environment, so importing this module must not require a third-party HTTP
    client. Without it, this returns the import error like any other call
    failure.
    """
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": instruction}
    ]
    
    payload = {
        "model": "toolcall-v5-3b-combined-r2",
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "stream": False
    }
    
    start = time.time()
    try:
        import requests  # optional: needed only when actually calling a model
        response = requests.post(X1_370_URL, json=payload, timeout=timeout)
        elapsed = time.time() - start
        data = response.json()
        
        content = data["choices"][0]["message"]["content"]
        reasoning = data["choices"][0]["message"].get("reasoning_content", "")
        finish = data["choices"][0].get("finish_reason", "")
        usage = data.get("usage", {})
        
        # Parse XML tool_call from content
        command = extract_tool_call(content)
        
        return {
            "command": command,
            "content": content,
            "reasoning": reasoning,
            "finish_reason": finish,
            "time": elapsed,
            "usage": usage
        }
    except Exception as e:
        return {"error": str(e), "time": time.time() - start}

def extract_tool_call(text):
    """Extract command from XML <tool_call> format."""
    if not text:
        return None
    
    # Try multiple tool names
    for tool_name in ['bash', 'terminal', 'write_file', 'execute']:
        # Find the start of tool_call
        pattern = f'<tool_call\\s+name="{tool_name}"[^>]*>\\s*'
        start_match = re.search(pattern, text)
        if not start_match:
            continue
        
        # Get everything after the opening tag
        remaining = text[start_match.end():]
        
        # Find the end - look for </tool_call> or end of text
        end_match = re.search(r'\s*</tool_call>', remaining)
        if end_match:
            json_str = remaining[:end_match.start()]
        else:
            json_str = remaining
        
        # Try to parse as JSON with fixes
        try:
            # Fix unescaped newlines
            fixed_json = json_str.replace('\n', '\\n')
            args = json.loads(fixed_json)
            cmd = args.get("command", "")
            if cmd:
                cmd = cmd.replace('\\n', '\n').replace('\\"', '"')
                return cmd
        except json.JSONDecodeError:
            pass
        
        # Try to extract command from JSON-like text
        cmd_match = re.search(r'"command"\s*:\s*"((?:[^"\\]|\\.)*)"', json_str, re.DOTALL)
        if cmd_match:
            cmd = cmd_match.group(1)
            cmd = cmd.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')
            return cmd
    
    # Fallback: look for any <tool_call> and extract content
    start_match = re.search(r'<tool_call[^>]*>\s*', text)
    if start_match:
        remaining = text[start_match.end():]
        end_match = re.search(r'\s*</tool_call>', remaining)
        if end_match:
            json_str = remaining[:end_match.start()]
        else:
            json_str = remaining
        
        # Try to find command in any format
        cmd_match = re.search(r'"command"\s*:\s*"((?:[^"\\]|\\.)*)"', json_str, re.DOTALL)
        if cmd_match:
            cmd = cmd_match.group(1)
            cmd = cmd.replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')
            return cmd
    
    # Last resort: look for actual command in the text
    lines = text.split('\n')
    for line in lines:
        line = line.strip()
        if not line or line.startswith('<') or line.startswith('#') or line.startswith('{') or line.startswith('}') or line.startswith('"'):
            continue
        if any(line.startswith(p) for p in ['echo', 'cat', 'ls', 'find', 'grep', 'python', 'pip', 'sudo', 'cd', 'mkdir', 'rm', 'cp', 'mv', 'curl', 'wget', 'git', 'chmod', 'touch', 'head', 'tail', 'wc', 'sort', 'uniq', 'ps', 'free', 'df', 'du', 'uname', 'docker', 'bash', 'sh']):
            return line
    
    return None

def _split_chained(command):
    """Split a shell command string on top-level `&&`, tokenized safely.

    No shell is invoked. Returns a list of argv lists. `&&` inside quotes
    is not treated as a separator; shell metacharacters inside arguments
    (`;`, `|`, `>`, `$()`, backticks, newlines, quotes) are passed literally.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars='&')
    lexer.whitespace_split = True
    lexer.commenters = ''
    segments = [[]]
    for token in lexer:
        if token == '&&':
            segments.append([])
        else:
            segments[-1].append(token)
    return [segment for segment in segments if segment]


def _run_chained(commands, timeout=30, cwd=None):
    """Run command strings sequentially with `&&` semantics, no shell.

    Stops at the first non-zero return code (like `a && b`). The timeout
    applies to the whole chained sequence, matching a single shell call.
    Output of executed commands is accumulated in order; stdin is DEVNULL.
    A bare `cd <dir>` segment changes the working directory for later
    segments in Python (no `cd` binary is invoked).
    """
    stdout_parts = []
    stderr_parts = []
    returncode = 0
    argv_chain = []
    for command in commands:
        argv_chain.extend(_split_chained(command))
    deadline = time.monotonic() + timeout
    for argv in argv_chain:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(argv, timeout)
        if argv[0] == 'cd':
            target = argv[1] if len(argv) > 1 else '~'
            newdir = os.path.expanduser(target)
            if not os.path.isabs(newdir):
                newdir = os.path.join(cwd or os.getcwd(), newdir)
            newdir = os.path.normpath(newdir)
            if os.path.isdir(newdir):
                cwd = newdir
                returncode = 0
            else:
                stderr_parts.append(f"cd: {target}: No such file or directory\n")
                returncode = 1
            if returncode != 0:
                break
            continue
        completed = subprocess.run(
            argv, shell=False, capture_output=True, text=True,
            timeout=remaining, stdin=subprocess.DEVNULL, cwd=cwd
        )
        stdout_parts.append(completed.stdout)
        stderr_parts.append(completed.stderr)
        returncode = completed.returncode
        if returncode != 0:
            break
    return subprocess.CompletedProcess(
        commands, returncode, "".join(stdout_parts), "".join(stderr_parts)
    )


def run_command(cmd, timeout=30):
    """Run a command safely without invoking a shell.

    The string is split with shlex; metacharacters inside arguments are
    passed literally and cannot inject extra commands. `a && b` chaining
    is preserved by running segments sequentially in Python with
    short-circuit; `;`, `|`, `>`, `$()`, backticks and newlines are NOT
    interpreted. stdin is DEVNULL and a timeout (for the whole chain) is
    always enforced. Output shape `(stdout + stderr, returncode)` is
    unchanged; malformed quoting yields `(error, -1)`, timeout yields
    `("TIMEOUT", -1)`, other errors yield `(error, -1)`.
    """
    try:
        result = _run_chained([cmd], timeout=timeout)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", -1
    except Exception as e:
        return str(e), -1
    return result.stdout + result.stderr, result.returncode

def verify_task(task, output, returncode):
    """Verify if task was completed successfully."""
    verification = task.get("verification", {})
    v_type = verification.get("type", "file_exists")
    
    if v_type == "file_exists":
        path = Path(verification["path"])
        if not path.exists():
            return False, f"File {path} does not exist"
        if "min_size_bytes" in verification:
            if path.stat().st_size < verification["min_size_bytes"]:
                return False, f"File too small: {path.stat().st_size} < {verification['min_size_bytes']} bytes"
        return True, "PASS"
    
    elif v_type == "directory_exists":
        path = Path(verification["path"])
        if not path.exists():
            return False, f"Directory {path} does not exist"
        if "min_files" in verification:
            file_count = len(list(path.iterdir()))
            if file_count < verification["min_files"]:
                return False, f"Too few files: {file_count} < {verification['min_files']}"
        return True, "PASS"
    
    return True, "No verification"

def run_benchmark(tasks=None, max_tasks=None):
    """Run benchmark with toolcall model."""
    # Load tasks
    task_file = Path(__file__).parent / "benchmarks" / "baremetal" / "tasks.json"
    with open(task_file) as f:
        all_tasks = json.load(f)["tasks"]
    
    if tasks:
        all_tasks = [t for t in all_tasks if t["id"] in tasks]
    if max_tasks:
        all_tasks = all_tasks[:max_tasks]
    
    print("=" * 60)
    print("TOOLCALL-V5-3B-COMBINED-R2 HARNESS")
    print("=" * 60)
    print(f"Time: {datetime.now().isoformat()}")
    print(f"Tasks: {len(all_tasks)}")
    print("=" * 60)
    
    results = []
    passed = 0
    
    for task in all_tasks:
        print(f"\n{'='*60}")
        print(f"TASK: {task['id']} - {task['name']}")
        print(f"Instruction: {task['instruction'][:80]}...")
        print(f"{'='*60}")
        
        # Clean up previous artifacts
        verification = task.get("verification", {})
        if "path" in verification:
            path = Path(verification["path"])
            if path.exists():
                if path.is_file():
                    path.unlink()
                elif path.is_dir():
                    import shutil
                    shutil.rmtree(path)
        
        # Call model
        result = call_model(task["instruction"])
        cmd = result.get("command")
        
        if cmd:
            print(f"Command: {cmd[:80]}...")
            output, returncode = run_command(cmd, timeout=task.get("timeout_sec", 60))
            success, message = verify_task(task, output, returncode)
            print(f"Result: {'PASS' if success else 'FAIL'} - {message}")
            
            if success:
                passed += 1
        else:
            print(f"No command extracted")
            print(f"Content: {result.get('content', '')[:200]}")
            success = False
            message = "No command extracted"
            cmd = ""
            output = result.get("content", "")[:500]
        
        results.append({
            "task_id": task["id"],
            "task_name": task["name"],
            "success": success,
            "message": message,
            "model_time": result.get("time", 0),
            "command": cmd[:200] if cmd else "",
            "output": output[:500] if output else ""
        })
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Passed: {passed}/{len(all_tasks)} ({100*passed/len(all_tasks):.1f}%)")
    print(f"Avg time: {sum(r['model_time'] for r in results)/len(results):.1f}s")
    print("=" * 60)
    
    # Save results
    output_file = f"toolcall_harness_{datetime.now().strftime('%H%M%S')}.json"
    with open(output_file, 'w') as f:
        json.dump({
            "model": "toolcall-v5-3b-combined-r2",
            "timestamp": datetime.now().isoformat(),
            "tasks_total": len(all_tasks),
            "tasks_passed": passed,
            "results": results
        }, f, indent=2)
    
    print(f"\nResults saved to {output_file}")
    return passed, len(all_tasks)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", nargs="+", help="Specific task IDs to run")
    parser.add_argument("--max", type=int, help="Max number of tasks")
    args = parser.parse_args()
    
    run_benchmark(tasks=args.tasks, max_tasks=args.max)
