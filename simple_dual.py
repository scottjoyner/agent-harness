#!/usr/bin/env python3
"""
Simple Dual-Model Agent
======================

Quick test of VibeThinker + MiniCPM5 LoRA synergy.
"""

import json
import time
import urllib.request
import subprocess
import shlex

VIBETHINKER = "http://localhost:1234"
MINICPM5 = "http://localhost:1235"

def call(url, messages, max_tokens=300, tools=False):
    body = {"model": "test", "messages": messages, "max_tokens": max_tokens, "temperature": 0.1}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": "bash", "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}}]
    
    data = json.dumps(body).encode()
    req = urllib.request.Request(f"{url}/v1/chat/completions", data=data, headers={"Content-Type": "application/json"})
    
    try:
        resp = urllib.request.urlopen(req, timeout=120)
        result = json.loads(resp.read())
        msg = result["choices"][0]["message"]
        return {
            "content": msg.get("content", ""),
            "reasoning": msg.get("reasoning_content", ""),
            "tool_calls": msg.get("tool_calls", []),
            "tokens": result["usage"]["completion_tokens"]
        }
    except Exception as e:
        return {"content": f"Error: {e}", "reasoning": "", "tool_calls": [], "tokens": 0}

# XML protocol markers. Kept as named constants so offsets are derived from
# the actual prefix length instead of a magic number.
FUNCTION_TAG = "<function"
PARAM_COMMAND_PREFIX = '<param name="command">'
PARAM_CLOSE = "</param>"

def extract_bash(content):
    """Extract bash command from <function> XML.

    Returns the command string, or None when no ``<function`` tag, no
    ``<param name="command">`` prefix, or no closing ``</param>`` is present.
    A miss must never yield a garbage slice of unrelated content.
    """
    if FUNCTION_TAG not in content:
        return None
    start = content.find(PARAM_COMMAND_PREFIX)
    if start == -1:
        return None
    start += len(PARAM_COMMAND_PREFIX)
    end = content.find(PARAM_CLOSE, start)
    if end == -1:
        return None
    return content[start:end]

def _run_shell_free(cmd, timeout=10):
    """Run a command string without invoking a shell.

    The string is split with shlex; metacharacters inside arguments are
    passed literally and cannot inject extra commands. stdin is DEVNULL
    and a timeout is always enforced.
    """
    try:
        argv = shlex.split(cmd, posix=True)
    except ValueError as exc:
        # Unbalanced quotes: never invoke a shell; report a failed run.
        return subprocess.CompletedProcess([], 1, "", str(exc))
    if not argv:
        return subprocess.CompletedProcess(argv, 0, "", "")
    return subprocess.run(
        argv, shell=False, capture_output=True, text=True, timeout=timeout,
        stdin=subprocess.DEVNULL
    )

def run(task):
    print(f"\n{'='*50}")
    print(f"TASK: {task}")
    print(f"{'='*50}")
    
    # Step 1: VibeThinker plans
    print("\n[PLAN]")
    plan = call(VIBETHINKER, [
        {"role": "system", "content": "You are a planning assistant. Respond with a JSON object: {\"steps\": [\"step1\", \"step2\", ...]}"},
        {"role": "user", "content": task}
    ], max_tokens=400)
    
    try:
        steps = json.loads(plan['content'])['steps']
    except:
        steps = [task]
    
    for i, s in enumerate(steps[:3]):
        print(f"  {i+1}. {s}")
    
    # Step 2: MiniCPM5 executes
    print("\n[EXECUTE]")
    for i, step in enumerate(steps[:3]):
        print(f"\n  Step {i+1}: {step[:40]}...")
        
        result = call(MINICPM5, [
            {"role": "system", "content": "You are a tool-calling assistant. Always use <function> tags for tools."},
            {"role": "user", "content": step}
        ], tools=True)
        
        # Check for tool call
        cmd = extract_bash(result['content'])
        if cmd:
            print(f"    Tool: bash({cmd})")
            try:
                output = _run_shell_free(cmd, timeout=10)
                print(f"    Result: {output.stdout[:100]}")
            except subprocess.TimeoutExpired:
                print("    Result: (timeout)")
            except ValueError:
                print("    Result: (error)")
        elif result['tool_calls']:
            tc = result['tool_calls'][0]
            cmd = json.loads(tc['function']['arguments']).get('command', '')
            print(f"    Tool: bash({cmd})")
            try:
                output = _run_shell_free(cmd, timeout=10)
                print(f"    Result: {output.stdout[:100]}")
            except:
                print("    Result: (error)")
        else:
            print(f"    Output: {result['content'][:100]}")
    
    print(f"\n[DONE] Tokens: {plan['tokens'] + result['tokens']}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        run(" ".join(sys.argv[1:]))
    else:
        run("List files in current directory")
        run("Check system memory")
        run("Show running processes")
