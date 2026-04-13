#!/bin/bash
# ccmin 端到端综合测试脚本
# 运行前提：
#   conda activate ccmin
#   uvicorn backend.api.server:app --host 127.0.0.1 --port 8000
#
# 用法：
#   bash tests/step4/test_e2e.sh           # 全部
#   bash tests/step4/test_e2e.sh --group 3 # 只跑第3组

BASE_URL="http://127.0.0.1:8000"
PASS=0; FAIL=0

GREEN='\033[0;32m'; RED='\033[0;31m'; NC='\033[0m'

check() {
    local desc="$1" ok="$2" detail="${3:-}"
    if [ "$ok" = "true" ]; then
        ((PASS++)); printf "  ${GREEN}[PASS]${NC} %s\n" "$desc"
    else
        ((FAIL++)); printf "  ${RED}[FAIL]${NC} %s%s\n" "$desc" "${detail:+  → $detail}"
    fi
}

section() { printf "\n%s\n  %s\n%s\n" "$(printf '─%.0s' {1..60})" "$1" "$(printf '─%.0s' {1..60})"; }

# ── helpers ──────────────────────────────────────────────────────────────────

sse_data() { echo "$1" | grep "^data: " | sed 's/^data: //'; }

has_type() {
    echo "$1" | python3 -c "
import sys,json
types=[json.loads(l).get('type','') for l in sys.stdin if l.strip()]
print('true' if '$2' in types else 'false')
" 2>/dev/null || echo "false"
}

text_content() {
    echo "$1" | python3 -c "
import sys,json
out=''
for l in sys.stdin:
    l=l.strip()
    if not l: continue
    try:
        e=json.loads(l)
        if e.get('type')=='text': out+=e.get('content','')
    except: pass
print(out)
" 2>/dev/null
}

chat() {
    local session="$1" msg="$2" extra="${3:-}"
    curl -s -N -X POST "$BASE_URL/chat" \
        -H "Content-Type: application/json" \
        --max-time 90 \
        -d "{\"session_id\":\"$session\",\"message\":\"$msg\"$extra}"
}

chat_long() {
    local session="$1" msg="$2" extra="${3:-}"
    curl -s -N -X POST "$BASE_URL/chat" \
        -H "Content-Type: application/json" \
        --max-time 240 \
        -d "{\"session_id\":\"$session\",\"message\":\"$msg\"$extra}"
}

# ── setup ────────────────────────────────────────────────────────────────────

TMP_DIR=$(mktemp -d)
cat > "$TMP_DIR/hello.py" << 'EOF'
def hello():
    print("Hello, World!")

hello()
EOF

cat > "$TMP_DIR/buggy.py" << 'EOF'
def add(a, b):
    return a + b

def multiply(a, b)
    return a * b
EOF

cat > "$TMP_DIR/sample.py" << 'EOF'
x = 42
y = "hello"
z = x + len(y)
print(z)
EOF

# ════════════════════════════════════════════════════════════════════════════
# 第 1 组 — API 基础接口
# ════════════════════════════════════════════════════════════════════════════
group1() {
section "第 1 组 — API 基础接口（5个）"

# 1.1
resp=$(curl -s "$BASE_URL/health")
status=$(echo "$resp" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))" 2>/dev/null)
check "GET /health → {\"status\":\"ok\"}" "$([ "$status" = "ok" ] && echo true || echo false)"

# 1.2
resp=$(curl -s "$BASE_URL/skills")
skills=$(echo "$resp" | python3 -c "import sys,json; print(','.join(json.load(sys.stdin).get('skills',[])))" 2>/dev/null)
check "GET /skills → 包含 review/explain/test/refactor/reason" \
    "$(echo "$skills" | grep -q "review" && echo "$skills" | grep -q "explain" && echo true || echo false)" "$skills"

# 1.3
resp=$(curl -s -X POST "$BASE_URL/reset" -H "Content-Type: application/json" -d '{"session_id":"api_reset_1"}')
status=$(echo "$resp" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))" 2>/dev/null)
check "POST /reset → {\"status\":\"ok\"}" "$([ "$status" = "ok" ] && echo true || echo false)"

# 1.4
code=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE_URL/chat" \
    -H "Content-Type: application/json" -d '{"message":"no session"}')
check "POST /chat 缺少 session_id → 422" "$([ "$code" = "422" ] && echo true || echo false)" "got $code"

# 1.5
code=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE_URL/chat" \
    -H "Content-Type: application/json" -d '{"session_id":"s1"}')
check "POST /chat 缺少 message → 422" "$([ "$code" = "422" ] && echo true || echo false)" "got $code"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 2 组 — SSE 流格式
# ════════════════════════════════════════════════════════════════════════════
group2() {
section "第 2 组 — SSE 流格式（5个）"

raw=$(chat "sse_fmt_1" "1+1等于几？只回答数字。")
events=$(sse_data "$raw")

# 2.1
ct=$(curl -s -D - -o /dev/null -X POST "$BASE_URL/chat" \
    -H "Content-Type: application/json" \
    -d '{"session_id":"ct_chk","message":"hi"}' --max-time 30 | grep -i "content-type")
check "Content-Type 包含 text/event-stream" \
    "$(echo "$ct" | grep -qi "text/event-stream" && echo true || echo false)" "$ct"

# 2.2
cnt=$(echo "$raw" | grep -c "^data: ")
check "SSE 响应包含 data: 行" "$([ "${cnt:-0}" -gt 0 ] && echo true || echo false)" "count=$cnt"

# 2.3
check "包含 type=done 事件" "$(has_type "$events" "done")"

# 2.4
check "包含 type=text 事件" "$(has_type "$events" "text")"

# 2.5
bad=$(echo "$events" | python3 -c "
import sys,json
bad=0
for l in sys.stdin:
    l=l.strip()
    if not l: continue
    try: json.loads(l)
    except: bad+=1
print(bad)
" 2>/dev/null)
check "所有 SSE 事件均为合法 JSON" "$([ "${bad:-0}" = "0" ] && echo true || echo false)" "invalid=$bad"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 3 组 — 基础对话
# ════════════════════════════════════════════════════════════════════════════
group3() {
section "第 3 组 — 基础对话（5个）"

# 3.1
raw=$(chat "g3_1" "1+1等于几？只回答数字。")
content=$(text_content "$(sse_data "$raw")")
check "简单问答：回复含 '2'" "$(echo "$content" | grep -q "2" && echo true || echo false)" "${content:0:50}"

# 3.2
raw=$(chat "g3_2" "写一个 Python 函数计算两数之和，只给代码。")
content=$(text_content "$(sse_data "$raw")")
check "代码生成：回复含 'def'" "$(echo "$content" | grep -q "def" && echo true || echo false)" "${content:0:80}"

# 3.3
raw=$(chat "g3_3" "解释这段代码：x = [i**2 for i in range(5)]")
content=$(text_content "$(sse_data "$raw")")
check "代码解释：回复含关键词" \
    "$(echo "$content" | grep -qiE "列表|list|平方|square|range|推导" && echo true || echo false)" "${content:0:80}"

# 3.4 多轮
chat "g3_multi" "记住数字 9527" > /dev/null
raw=$(chat "g3_multi" "我让你记住的数字是什么？")
content=$(text_content "$(sse_data "$raw")")
check "多轮对话：第二轮能引用上下文" "$(echo "$content" | grep -q "9527" && echo true || echo false)" "${content:0:60}"

# 3.5
raw=$(chat "g3_5" "用一句话解释什么是递归。")
content=$(text_content "$(sse_data "$raw")")
check "概念解释：回复非空" "$([ -n "$content" ] && echo true || echo false)" "${content:0:60}"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 4 组 — 文件操作
# ════════════════════════════════════════════════════════════════════════════
group4() {
section "第 4 组 — 文件操作（5个）"

# 4.1 read_file
raw=$(chat "g4_1" "请用 read_file 工具读取文件 $TMP_DIR/hello.py 并告诉我内容。")
events=$(sse_data "$raw")
check "read_file：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 4.2 list_dir
raw=$(chat "g4_2" "请用 list_dir 工具列出目录 $TMP_DIR 下的文件。")
events=$(sse_data "$raw")
check "list_dir：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 4.3 write_file
raw=$(chat "g4_3" "请用 write_file 工具在 $TMP_DIR/agent_created.py 写入：print('created by agent')")
events=$(sse_data "$raw")
file_ok=$([ -f "$TMP_DIR/agent_created.py" ] && echo true || echo false)
check "write_file：触发 tool_call 且文件已创建" \
    "$([ "$(has_type "$events" "tool_call")" = "true" ] && [ "$file_ok" = "true" ] && echo true || echo false)" \
    "tool_call=$(has_type "$events" "tool_call"), file=$file_ok"

# 4.4 search_code
raw=$(chat "g4_4" "请用 search_code 工具在 $TMP_DIR 目录搜索包含 'def' 的行。")
events=$(sse_data "$raw")
check "search_code：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 4.5 find_files
raw=$(chat "g4_5" "请用 find_files 工具在 $TMP_DIR 目录查找所有 .py 文件。")
events=$(sse_data "$raw")
check "find_files：触发 tool_call 事件" "$(has_type "$events" "tool_call")"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 5 组 — 代码执行 & Shell
# ════════════════════════════════════════════════════════════════════════════
group5() {
section "第 5 组 — 代码执行 & Shell（5个）"

# 5.1 execute_python inline
raw=$(chat "g5_1" "请用 execute_python 工具执行代码：print(2 ** 10)")
events=$(sse_data "$raw")
check "execute_python（内联代码）：触发 tool_call" "$(has_type "$events" "tool_call")"

# 5.2 execute_python file
raw=$(chat "g5_2" "请用 execute_python 工具执行文件 $TMP_DIR/hello.py")
events=$(sse_data "$raw")
check "execute_python（执行文件）：触发 tool_call" "$(has_type "$events" "tool_call")"

# 5.3 shell_exec
raw=$(chat "g5_3" "请用 shell_exec 工具执行命令：echo 'hello from shell'")
events=$(sse_data "$raw")
check "shell_exec：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 5.4 conda_ops
raw=$(chat "g5_4" "请用 conda_ops 工具列出所有 conda 环境。")
events=$(sse_data "$raw")
check "conda_ops：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 5.5 run_tests
raw=$(chat "g5_5" "请用 run_tests 工具在目录 $TMP_DIR 运行 pytest。")
events=$(sse_data "$raw")
check "run_tests：触发 tool_call 事件" "$(has_type "$events" "tool_call")"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 6 组 — 会话管理
# ════════════════════════════════════════════════════════════════════════════
group6() {
section "第 6 组 — 会话管理（5个）"

# 6.1 持久化
chat "g6_persist" "记住这个暗号：CCMIN2026" > /dev/null
raw=$(chat "g6_persist" "我刚才说的暗号是什么？")
content=$(text_content "$(sse_data "$raw")")
check "会话持久化：第二轮能引用上下文" \
    "$(echo "$content" | grep -q "CCMIN2026" && echo true || echo false)" "${content:0:60}"

# 6.2 session 隔离
chat "g6_iso_a" "我的代号是 ALPHA_ONLY" > /dev/null
raw=$(chat "g6_iso_b" "我的代号是什么？")
content=$(text_content "$(sse_data "$raw")")
check "多 session 隔离：session_b 不知道 session_a 内容" \
    "$(echo "$content" | grep -q "ALPHA_ONLY" && echo false || echo true)" "${content:0:60}"

# 6.3 reset 清空
chat "g6_reset" "记住密码：SECRET_XYZ" > /dev/null
curl -s -X POST "$BASE_URL/reset" -H "Content-Type: application/json" \
    -d '{"session_id":"g6_reset"}' > /dev/null
raw=$(chat "g6_reset" "我之前说的密码是什么？")
content=$(text_content "$(sse_data "$raw")")
check "POST /reset 后历史清空" \
    "$(echo "$content" | grep -q "SECRET_XYZ" && echo false || echo true)" "${content:0:60}"

# 6.4 current_file 注入
raw=$(chat "g6_cf" "这个文件是做什么的？" ",\"current_file\":\"$TMP_DIR/hello.py\",\"cwd\":\"$TMP_DIR\"")
events=$(sse_data "$raw")
check "current_file 参数注入：请求正常完成" "$(has_type "$events" "done")"

# 6.5 cwd 参数
raw=$(chat "g6_cwd" "当前工作目录是什么？" ",\"cwd\":\"/tmp\"")
events=$(sse_data "$raw")
check "cwd 参数注入：请求正常完成" "$(has_type "$events" "done")"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 7 组 — Skills 命令
# ════════════════════════════════════════════════════════════════════════════
group7() {
section "第 7 组 — Skills 命令（5个）"

# 7.1 /review
raw=$(chat "g7_review" "/review" ",\"current_file\":\"$TMP_DIR/hello.py\"")
events=$(sse_data "$raw")
check "/review：请求正常完成（type=done）" "$(has_type "$events" "done")"

# 7.2 /explain
raw=$(chat "g7_explain" "/explain" ",\"current_file\":\"$TMP_DIR/hello.py\"")
events=$(sse_data "$raw")
check "/explain：请求正常完成（type=done）" "$(has_type "$events" "done")"

# 7.3 /test（耗时较长，允许超时但需有 tool_call 或 done）
raw=$(chat_long "g7_test" "/test" ",\"current_file\":\"$TMP_DIR/hello.py\"")
events=$(sse_data "$raw")
check "/test：请求正常完成（type=done 或有 tool_call）" \
    "$([ "$(has_type "$events" "done")" = "true" ] || [ "$(has_type "$events" "tool_call")" = "true" ] && echo true || echo false)"

# 7.4 /refactor
raw=$(chat_long "g7_refactor" "/refactor" ",\"current_file\":\"$TMP_DIR/hello.py\"")
events=$(sse_data "$raw")
check "/refactor：请求正常完成（type=done）" "$(has_type "$events" "done")"

# 7.5 /reason（深度推理）
raw=$(chat "g7_reason" "/reason 为什么 Python 的 GIL 会影响多线程性能？")
events=$(sse_data "$raw")
_reason_ok="false"
if [ "$(has_type "$events" "done")" = "true" ] || [ -n "$(text_content "$events")" ]; then _reason_ok="true"; fi
check "/reason：请求正常完成（type=done 或有文本输出）" "$_reason_ok"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 8 组 — 代码修改能力
# ════════════════════════════════════════════════════════════════════════════
group8() {
section "第 8 组 — 代码修改能力（5个）"

# 8.1 edit_file
raw=$(chat "g8_1" "请用 edit_file 工具修改文件 $TMP_DIR/sample.py，把 x = 42 改为 x = 100")
events=$(sse_data "$raw")
check "edit_file：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 8.2 修复 bug（先读后写）
raw=$(chat "g8_2" "请读取 $TMP_DIR/buggy.py，找出语法错误并修复它（用 write_file 写回）。")
events=$(sse_data "$raw")
check "修复 bug：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 8.3 添加注释
raw=$(chat "g8_3" "请读取 $TMP_DIR/hello.py，然后用 write_file 写一个添加了 docstring 的版本到 $TMP_DIR/hello_doc.py")
events=$(sse_data "$raw")
check "添加注释：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 8.4 get_file_tree
raw=$(chat "g8_4" "请用 get_file_tree 工具显示 $TMP_DIR 的目录树。")
events=$(sse_data "$raw")
check "get_file_tree：触发 tool_call 事件" "$(has_type "$events" "tool_call")"

# 8.5 多步骤：读取 + 执行
raw=$(chat "g8_5" "请先读取 $TMP_DIR/sample.py，然后用 execute_python 执行它，告诉我输出结果。")
events=$(sse_data "$raw")
tc_count=$(echo "$events" | python3 -c "
import sys,json
cnt=sum(1 for l in sys.stdin if l.strip() and json.loads(l).get('type')=='tool_call')
print(cnt)
" 2>/dev/null)
check "多步骤（读取+执行）：触发多个 tool_call" \
    "$([ "${tc_count:-0}" -ge 2 ] && echo true || echo false)" "tool_calls=$tc_count"
}

# ════════════════════════════════════════════════════════════════════════════
# main
# ════════════════════════════════════════════════════════════════════════════

# Check server is up
if ! curl -s --max-time 3 "$BASE_URL/health" > /dev/null 2>&1; then
    echo "错误：Backend 未启动，请先运行："
    echo "  conda activate ccmin"
    echo "  uvicorn backend.api.server:app --host 127.0.0.1 --port 8000"
    exit 1
fi

printf "\n%s\n  ccmin 端到端综合测试（8组 × 5 = 40个用例）\n%s\n" \
    "$(printf '═%.0s' {1..60})" "$(printf '═%.0s' {1..60})"

# Parse --group argument
GROUP=""
while [[ $# -gt 0 ]]; do
    case "$1" in --group) GROUP="$2"; shift 2;; *) shift;; esac
done

if [ -n "$GROUP" ]; then
    "group$GROUP" 2>/dev/null || echo "未知组号: $GROUP"
else
    group1; group2; group3; group4
    group5; group6; group7; group8
fi

# Cleanup
rm -rf "$TMP_DIR"

# Summary
TOTAL=$((PASS + FAIL))
printf "\n%s\n  测试结果：%d/%d 通过\n%s\n" \
    "$(printf '═%.0s' {1..60})" "$PASS" "$TOTAL" "$(printf '═%.0s' {1..60})"

[ "$FAIL" -gt 0 ] && exit 1 || exit 0
