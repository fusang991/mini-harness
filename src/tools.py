"""Repository tools exposed to the model through Chat Completions."""

import json
import os
import tempfile
from pathlib import Path

from .bash_tool import bash


def read(path: Path, offset: int = 0) -> str:
    text = path.read_bytes().decode("utf-8")
    end = offset + 16_000
    result = text[offset:end]
    if end < len(text):
        result += f"\n[Output truncated. Call read again with offset={end}.]"
    return result


def write(path: Path, content: str) -> str:
    data = content.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replace only after the full file is written; keep existing executable bits.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            if path.exists():
                temp_path.chmod(path.stat().st_mode & 0o777)
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)
    return "File written."


def edit(path: Path, old_text: str, new_text: str) -> str:
    text = path.read_bytes().decode("utf-8")
    if not old_text:
        raise ValueError("old_text must be nonempty.")
    start = text.find(old_text)
    if start == -1:
        raise ValueError("old_text was not found.")
    if text.find(old_text, start + 1) != -1:
        raise ValueError("old_text matches multiple locations. Include more context.")
    write(path, text[:start] + new_text + text[start + len(old_text):])
    return "Replacement applied."


PATH = {"type": "string", "description": "File path relative to the working directory."}
TOOLS = {
    "bash": {
        "description": "Run a Bash command in the repository. Use ls, find, or grep to locate source files, and run project tests. Returns the exit status and combined output.",
        "properties": {"command": {"type": "string", "description": "The shell command to execute."}},
        "required": ["command"],
        "handler": bash,
    },
    "read": {
        "description": "Read a UTF-8 text file. Continue long results using the returned offset.",
        "properties": {
            "path": PATH,
            "offset": {"type": "integer", "minimum": 0, "description": "Starting character index (default 0)."},
        },
        "required": ["path"],
        "handler": read,
    },
    "edit": {
        "description": "Replace exactly one occurrence of old_text in an existing UTF-8 file.",
        "properties": {"path": PATH, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
        "required": ["path", "old_text", "new_text"],
        "handler": edit,
    },
    "write": {
        "description": "Create or overwrite an entire UTF-8 file, creating parent directories as needed.",
        "properties": {"path": PATH, "content": {"type": "string"}},
        "required": ["path", "content"],
        "handler": write,
    },
}


def tool_schemas() -> list:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": tool["description"],
                "parameters": {
                    "type": "object",
                    "properties": tool["properties"],
                    "required": tool["required"],
                    "additionalProperties": False,
                },
            },
        }
        for name, tool in TOOLS.items()
    ]


def execute_tool(name: str, arguments: str, workdir: Path) -> str:
    try:
        if name not in TOOLS:
            raise ValueError(f"Unknown tool: {name}")
        tool = TOOLS[name]
        args = json.loads(arguments)
        if not isinstance(args, dict):
            raise ValueError("Expected a JSON object.")
        if not set(tool["required"]).issubset(args) or args.keys() - tool["properties"].keys():
            raise ValueError(f"Expected parameters: {', '.join(tool['properties'])}.")
        for key, value in args.items():
            if tool["properties"][key]["type"] == "string" and not isinstance(value, str):
                raise ValueError(f"{key} must be a string.")
        if "offset" in args and (type(args["offset"]) is not int or args["offset"] < 0):
            raise ValueError("offset must be a nonnegative integer.")
        if name == "bash":
            return tool["handler"](workdir, **args)
        relative = Path(args["path"])
        if relative.is_absolute() or not args["path"]:
            raise ValueError("Expected a relative file path.")
        root = workdir.resolve()
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            raise ValueError("Path is outside the working directory.")
        if target.exists() and not target.is_file():
            raise ValueError("Path must refer to a regular file.")
        args["path"] = target
        return tool["handler"](**args)
    except (ValueError, OSError, RuntimeError) as exc:
        return f"Error: {exc}"
