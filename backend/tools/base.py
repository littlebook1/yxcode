"""
Tool 基类 + JSON Schema 注册机制
所有具体工具继承 BaseTool，实现 execute() 和提供 schema。
ToolRegistry 在 execute() 前自动做 cast_params + validate_params。
"""
from abc import ABC, abstractmethod
from typing import Any, Optional


class BaseTool(ABC):
    """所有 ccmin 工具的抽象基类。"""

    # JSON Schema type → Python type 映射
    _TYPE_MAP: dict = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "array": list,
        "object": dict,
    }

    @staticmethod
    def _resolve_type(t: Any) -> Optional[str]:
        """解析 JSON Schema type（支持 ["string", "null"] 联合类型）。"""
        if isinstance(t, list):
            for item in t:
                if item != "null":
                    return item
            return None
        return t

    @property
    @abstractmethod
    def name(self) -> str:
        """工具名称，与 JSON Schema 中的 name 一致。"""
        ...

    @property
    @abstractmethod
    def schema(self) -> dict:
        """
        OpenAI function-calling 格式的工具描述：
        {
          "type": "function",
          "function": {
            "name": "...",
            "description": "...",
            "parameters": { ... }
          }
        }
        """
        ...

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """
        执行工具，返回结果（字符串或可序列化对象）。
        出错时抛出异常，由 Agent Core 捕获并转为 tool result。
        """
        ...

    def _get_parameters_schema(self) -> dict:
        """从 schema 中提取 parameters 字段。"""
        return self.schema.get("function", {}).get("parameters", {})

    def cast_params(self, params: dict[str, Any]) -> dict[str, Any]:
        """根据 JSON Schema 做类型转换（str→int 等），返回转换后的参数字典。"""
        schema = self._get_parameters_schema()
        if schema.get("type", "object") != "object":
            return params
        return self._cast_object(params, schema)

    def _cast_object(self, obj: Any, schema: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(obj, dict):
            return obj
        props = schema.get("properties", {})
        result = {}
        for key, value in obj.items():
            if key in props:
                result[key] = self._cast_value(value, props[key])
            else:
                result[key] = value
        return result

    def _cast_value(self, val: Any, schema: dict[str, Any]) -> Any:
        target_type = self._resolve_type(schema.get("type"))

        if target_type == "boolean" and isinstance(val, bool):
            return val
        if target_type == "integer" and isinstance(val, int) and not isinstance(val, bool):
            return val
        if target_type in self._TYPE_MAP and target_type not in ("boolean", "integer", "array", "object"):
            expected = self._TYPE_MAP[target_type]
            if isinstance(val, expected):
                return val

        if target_type == "integer" and isinstance(val, str):
            try:
                return int(val)
            except ValueError:
                return val

        if target_type == "number" and isinstance(val, str):
            try:
                return float(val)
            except ValueError:
                return val

        if target_type == "string":
            return val if val is None else str(val)

        if target_type == "boolean" and isinstance(val, str):
            val_lower = val.lower()
            if val_lower in ("true", "1", "yes"):
                return True
            if val_lower in ("false", "0", "no"):
                return False
            return val

        if target_type == "array" and isinstance(val, list):
            item_schema = schema.get("items")
            return [self._cast_value(item, item_schema) for item in val] if item_schema else val

        if target_type == "object" and isinstance(val, dict):
            return self._cast_object(val, schema)

        return val

    def validate_params(self, params: dict[str, Any]) -> list[str]:
        """校验参数，返回错误列表（空列表表示通过）。"""
        if not isinstance(params, dict):
            return [f"参数必须是 object 类型，实际得到 {type(params).__name__}"]
        schema = self._get_parameters_schema()
        if schema.get("type", "object") != "object":
            return []
        return self._validate(params, {**schema, "type": "object"}, "")

    def _validate(self, val: Any, schema: dict[str, Any], path: str) -> list[str]:
        raw_type = schema.get("type")
        nullable = (isinstance(raw_type, list) and "null" in raw_type) or schema.get("nullable", False)
        t = self._resolve_type(raw_type)
        label = path or "parameter"

        if nullable and val is None:
            return []

        if t == "integer" and (not isinstance(val, int) or isinstance(val, bool)):
            return [f"{label} 应为整数（integer）"]
        if t == "number" and (not isinstance(val, (int, float)) or isinstance(val, bool)):
            return [f"{label} 应为数字（number）"]
        if t in self._TYPE_MAP and t not in ("integer", "number") and not isinstance(val, self._TYPE_MAP[t]):
            return [f"{label} 应为 {t} 类型"]

        errors = []
        if "enum" in schema and val not in schema["enum"]:
            errors.append(f"{label} 必须是以下之一：{schema['enum']}")
        if t in ("integer", "number"):
            if "minimum" in schema and val < schema["minimum"]:
                errors.append(f"{label} 必须 >= {schema['minimum']}")
            if "maximum" in schema and val > schema["maximum"]:
                errors.append(f"{label} 必须 <= {schema['maximum']}")
        if t == "string":
            if "minLength" in schema and len(val) < schema["minLength"]:
                errors.append(f"{label} 长度至少 {schema['minLength']} 字符")
            if "maxLength" in schema and len(val) > schema["maxLength"]:
                errors.append(f"{label} 长度至多 {schema['maxLength']} 字符")
        if t == "object":
            props = schema.get("properties", {})
            for k in schema.get("required", []):
                if k not in val:
                    errors.append(f"缺少必填参数：{path + '.' + k if path else k}")
            for k, v in val.items():
                if k in props:
                    errors.extend(self._validate(v, props[k], f"{path}.{k}" if path else k))
        if t == "array" and "items" in schema:
            for i, item in enumerate(val):
                errors.extend(self._validate(item, schema["items"], f"{path}[{i}]" if path else f"[{i}]"))
        return errors


class ToolRegistry:
    """工具注册表，供 Agent Core 查询所有可用工具。"""

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool:
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not found. Available: {list(self._tools.keys())}")
        return self._tools[name]

    async def execute(self, name: str, params: dict[str, Any]) -> Any:
        """
        带参数校验的执行入口：
        1. cast_params() — 类型转换
        2. validate_params() — 缺失/类型错误校验
        3. tool.execute(**params)
        """
        tool = self.get(name)
        params = tool.cast_params(params)
        errors = tool.validate_params(params)
        if errors:
            err_msg = "；".join(errors)
            return (
                f"工具调用参数错误（{name}）：{err_msg}。\n"
                f"请检查参数类型和必填字段，然后重新调用。"
            )
        return await tool.execute(**params)

    def all_schemas(self) -> list[dict]:
        """返回所有工具的 JSON Schema 列表，直接传给 LLM。"""
        return [t.schema for t in self._tools.values()]

    def names(self) -> list[str]:
        return list(self._tools.keys())


def build_registry() -> ToolRegistry:
    """构建并返回包含所有工具的注册表。"""
    from .filesystem import (
        ReadFileTool, WriteFileTool, EditFileTool,
        ListDirTool, FindFilesTool, GetFileTreeTool,
    )
    from .search import SearchCodeTool
    from .python_exec import ExecutePythonTool, RunTestsTool
    from .shell_exec import ShellExecTool
    from .conda_ops import CondaOpsTool
    from .web_search import WebSearchTool
    from .web_fetch import WebFetchTool

    registry = ToolRegistry()
    for tool in [
        ReadFileTool(),
        WriteFileTool(),
        EditFileTool(),
        ListDirTool(),
        FindFilesTool(),
        GetFileTreeTool(),
        SearchCodeTool(),
        ExecutePythonTool(),
        RunTestsTool(),
        ShellExecTool(),
        CondaOpsTool(),
        WebSearchTool(),
        WebFetchTool(),
    ]:
        registry.register(tool)
    return registry
