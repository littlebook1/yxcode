---
name: test
description: 为代码生成 pytest 单元测试
---

请为以下 Python 代码生成完整的 pytest 单元测试：

**测试要求**：
1. **覆盖主要功能**：为每个公开函数/方法编写测试用例
2. **边界条件测试**：包含空值、边界值、异常输入的测试
3. **正常流程测试**：覆盖典型使用场景的正常执行路径
4. **异常处理测试**：验证错误处理逻辑是否正确（使用 `pytest.raises`）
5. **Mock 外部依赖**：对文件 I/O、网络请求、数据库操作等使用 mock（`unittest.mock` 或 `pytest-mock`）
6. **测试数据准备**：使用 pytest fixtures 管理测试数据和环境设置

{user_extra}

**当前文件**：`{current_file}`

**代码内容**：
```python
{file_content}
```

**输出格式**：
- 生成完整可运行的测试文件（包含必要的 import）
- 测试函数命名清晰（`test_function_name_scenario`）
- 每个测试用例添加 docstring 说明测试目的
- 使用 `assert` 进行断言，附加清晰的错误信息
- 如果需要 fixtures，在文件开头定义

**示例结构**：
```python
import pytest
from unittest.mock import Mock, patch
from module import function_to_test

@pytest.fixture
def sample_data():
    return {"key": "value"}

def test_function_normal_case(sample_data):
    """测试正常输入情况"""
    result = function_to_test(sample_data)
    assert result == expected, "结果不符合预期"

def test_function_edge_case():
    """测试边界条件：空输入"""
    with pytest.raises(ValueError):
        function_to_test(None)
```
