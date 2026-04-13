#!/bin/bash
# 自动测试 MANUAL_TEST_GUIDE.md 中的所有示例

BASE_URL="http://localhost:8000"
TEST_DIR="/tmp/ccmin_test_$$"
mkdir -p "$TEST_DIR"

echo "=========================================="
echo "  MANUAL_TEST_GUIDE.md 自动化测试"
echo "=========================================="

# 颜色输出
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

pass_count=0
fail_count=0

test_case() {
    local name="$1"
    local cmd="$2"
    local expect="$3"

    echo -e "\n${YELLOW}[测试] $name${NC}"

    if eval "$cmd" > /tmp/test_output_$$ 2>&1; then
        if [ -n "$expect" ]; then
            if grep -q "$expect" /tmp/test_output_$$ 2>/dev/null; then
                echo -e "${GREEN}✓ PASS${NC}"
                ((pass_count++))
            else
                echo -e "${RED}✗ FAIL (未找到预期内容: $expect)${NC}"
                cat /tmp/test_output_$$
                ((fail_count++))
            fi
        else
            echo -e "${GREEN}✓ PASS${NC}"
            ((pass_count++))
        fi
    else
        echo -e "${RED}✗ FAIL (命令执行失败)${NC}"
        cat /tmp/test_output_$$
        ((fail_count++))
    fi
    rm -f /tmp/test_output_$$
}

# ==================== 一、基础功能测试 ====================

echo -e "\n========== 一、基础功能测试 =========="

# 1.1 代码生成
test_case "1.1 代码生成（自动识别 Python）" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_codegen\",\"message\":\"写一个函数，计算斐波那契数列第n项\",\"cwd\":\"/tmp\"}' | head -20" \
    "def fibonacci"

# 1.2 文件读取与修改
cat > "$TEST_DIR/test_calc.py" << 'EOF'
def add(a, b):
    return a + b

def subtract(a, b):
    return a - b
EOF

test_case "1.2 文件读取与修改" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_edit\",\"message\":\"给 $TEST_DIR/test_calc.py 添加一个 multiply 函数\",\"cwd\":\"$TEST_DIR\"}' | head -30" \
    "multiply"

sleep 2
if grep -q "multiply" "$TEST_DIR/test_calc.py" 2>/dev/null; then
    echo -e "${GREEN}✓ 文件已成功修改${NC}"
    ((pass_count++))
else
    echo -e "${RED}✗ 文件未修改${NC}"
    ((fail_count++))
fi

# 1.3 代码搜索
test_case "1.3 代码搜索（ToolRegistry）" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_search\",\"message\":\"在当前项目中搜索所有包含 ToolRegistry 的文件\",\"cwd\":\"/work/yxzhang26_private/projects/cc_minimalist\"}' | head -30" \
    "ToolRegistry"

# 1.4 Python 代码执行
test_case "1.4 Python 代码执行" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_exec\",\"message\":\"执行这段代码：print([x**2 for x in range(5)])\",\"cwd\":\"/tmp\"}' | grep -o '\\[0, 1, 4, 9, 16\\]'" \
    "[0, 1, 4, 9, 16]"

# ==================== 二、高级功能测试 ====================

echo -e "\n========== 二、高级功能测试 =========="

# 2.1 联网搜索
test_case "2.1 联网搜索（web_search）" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_websearch\",\"message\":\"搜索 Python asyncio 的最新用法\",\"cwd\":\"/tmp\"}' | head -50" \
    "asyncio"

# 2.3 Skills 显式调用
cat > "$TEST_DIR/test_review.py" << 'EOF'
def process_data(data):
    result = []
    for i in range(len(data)):
        result.append(data[i] * 2)
    return result
EOF

test_case "2.3 Skills 显式调用（/review）" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_skill\",\"message\":\"/review $TEST_DIR/test_review.py\",\"cwd\":\"$TEST_DIR\"}' | head -50" \
    "review"

# 2.4 Skills 隐式调用
test_case "2.4 Skills 隐式调用（帮我 review）" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_implicit\",\"message\":\"帮我 review 一下 $TEST_DIR/test_review.py\",\"cwd\":\"$TEST_DIR\"}' | head -50" \
    "review"

# 2.6 外部 Skills 隐式调用
test_case "2.6 外部 Skills 隐式调用（张轶鑫）" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_external_implicit2\",\"message\":\"张轶鑫的 kjwx_es 项目怎么部署？\",\"cwd\":\"/tmp\"}' | head -50" \
    "张轶鑫"

# 2.7 Conda 环境操作
test_case "2.7 Conda 环境操作" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_conda\",\"message\":\"列出所有 conda 环境\",\"cwd\":\"/tmp\"}' | head -30" \
    "conda"

# 2.8 CC 风格工具标签
test_case "2.8 CC 风格工具标签" \
    "curl -s -X POST $BASE_URL/chat -H 'Content-Type: application/json' -d '{\"session_id\":\"test_label\",\"message\":\"读取 backend/agent/core.py 的前 20 行\",\"cwd\":\"/work/yxzhang26_private/projects/cc_minimalist\"}' | grep 'tool_label'" \
    "tool_label"

# ==================== 汇总 ====================

echo -e "\n=========================================="
echo -e "  测试结果汇总"
echo -e "=========================================="
echo -e "通过: ${GREEN}$pass_count${NC}"
echo -e "失败: ${RED}$fail_count${NC}"
echo -e "总计: $((pass_count + fail_count))"

# 清理
rm -rf "$TEST_DIR"

if [ $fail_count -eq 0 ]; then
    echo -e "\n${GREEN}所有测试通过！${NC}"
    exit 0
else
    echo -e "\n${RED}部分测试失败${NC}"
    exit 1
fi
