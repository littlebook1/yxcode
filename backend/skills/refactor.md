---
name: refactor
description: 识别代码坏味道并给出重构建议
---

请分析以下 Python 代码，识别代码坏味道（Code Smells）并给出重构建议：

**分析维度**：
1. **代码坏味道识别**：
   - 重复代码（Duplicated Code）
   - 过长函数/类（Long Method/Large Class）
   - 过多参数（Long Parameter List）
   - 数据泥团（Data Clumps）
   - 发散式变化（Divergent Change）
   - 霰弹式修改（Shotgun Surgery）
   - 依恋情结（Feature Envy）
   - 过度耦合（Tight Coupling）
   - 神秘命名（Mysterious Name）

2. **设计原则检查**：
   - SOLID 原则（单一职责、开闭原则、里氏替换、接口隔离、依赖倒置）
   - DRY 原则（Don't Repeat Yourself）
   - KISS 原则（Keep It Simple, Stupid）

3. **Python 特定问题**：
   - 未使用列表推导式/生成器表达式
   - 未使用上下文管理器（with 语句）
   - 未使用装饰器简化重复逻辑
   - 未使用类型注解（Type Hints）

{user_extra}

**当前文件**：`{current_file}`

**代码内容**：
```python
{file_content}
```

**输出要求**：
- 对每个问题给出：**问题类型** + **所在位置** + **重构方案**（包含重构后的代码示例）
- 说明重构的收益（可维护性提升、性能改进、可读性增强等）
- 按优先级排序（高优先级：影响可维护性和扩展性的问题）
- **注意**：仅给出建议，不直接修改代码（除非用户明确要求）

**重构示例格式**：
```
### 问题 1：过长函数（第 10-50 行）
**问题描述**：`process_data` 函数长达 40 行，包含多个职责（数据验证、转换、存储）

**重构方案**：拆分为多个小函数
```python
def validate_data(data):
    # 验证逻辑
    pass

def transform_data(data):
    # 转换逻辑
    pass

def process_data(data):
    validated = validate_data(data)
    transformed = transform_data(validated)
    return transformed
```

**收益**：提高可读性，便于单元测试，符合单一职责原则
```
