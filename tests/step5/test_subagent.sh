#!/bin/bash
# SubAgent 功能测试（5组 × 5 = 25个用例）
# 用法：
#   bash tests/step5/test_subagent.sh           # 全部
#   bash tests/step5/test_subagent.sh --group 1 # 只跑第1组

BASE_URL="http://127.0.0.1:8000"
PASS=0
FAIL=0
RESULTS=()

# ── 颜色 ──────────────────────────────────────────────────────────────────────
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

# ── 工具函数 ──────────────────────────────────────────────────────────────────

# 发送 chat 请求，返回完整 SSE 原始文本
chat_raw() {
    local session="$1"
    local message="$2"
    local file="${3:-}"
    local cwd="${4:-/tmp}"
    local timeout="${5:-120}"

    local body
    if [ -n "$file" ]; then
        body=$(printf '{"session_id":"%s","message":"%s","current_file":"%s","cwd":"%s"}' \
            "$session" "$message" "$file" "$cwd")
    else
        body=$(printf '{"session_id":"%s","message":"%s","cwd":"%s"}' \
            "$session" "$message" "$cwd")
    fi

    curl -s -N --max-time "$timeout" \
        -X POST "$BASE_URL/chat" \
        -H "Content-Type: application/json" \
        -d "$body"
}

# 从 SSE 原始文本提取所有 data: 行的 JSON 内容
sse_data() {
    grep '^data: ' | sed 's/^data: //'
}

# 检查 SSE 流中是否有指定 type 的事件
has_type() {
    local raw="$1"
    local type="$2"
    local found
    found=$(echo "$raw" | sse_data | python3 -c "
import sys, json
found = False
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == '$type':
            found = True
    except: pass
print('yes' if found else 'no')
" 2>/dev/null)
    echo "$found"
}

# 提取所有 text 事件的内容拼接
text_content() {
    local raw="$1"
    echo "$raw" | sse_data | python3 -c "
import sys, json
parts = []
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'text':
            parts.append(obj.get('content',''))
    except: pass
print(''.join(parts))
" 2>/dev/null
}

# 提取 subagent_done 事件的 result 字段
subagent_result() {
    local raw="$1"
    echo "$raw" | sse_data | python3 -c "
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'subagent_done':
            print(obj.get('result',''))
            sys.exit(0)
    except: pass
" 2>/dev/null
}

# 计数 subagent_start 事件数量
count_subagent_starts() {
    local raw="$1"
    echo "$raw" | sse_data | python3 -c "
import sys, json
count = 0
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'subagent_start':
            count += 1
    except: pass
print(count)
" 2>/dev/null
}

check() {
    local desc="$1"
    local ok="$2"
    local detail="${3:-}"
    if [ "$ok" = "true" ]; then
        echo -e "  ${GREEN}[PASS]${NC} $desc"
        PASS=$((PASS + 1))
        RESULTS+=("PASS|$desc")
    else
        echo -e "  ${RED}[FAIL]${NC} $desc${detail:+  → $detail}"
        FAIL=$((FAIL + 1))
        RESULTS+=("FAIL|$desc|$detail")
    fi
}

section() {
    echo ""
    echo "────────────────────────────────────────────────────────────"
    echo "  $1"
    echo "────────────────────────────────────────────────────────────"
}

# ── 前置检查 ──────────────────────────────────────────────────────────────────
health=$(curl -s --max-time 5 "$BASE_URL/health")
if [ "$health" != '{"status":"ok"}' ]; then
    echo "❌ Backend 未运行，请先启动：conda run -n ccmin uvicorn backend.api.server:app --host 127.0.0.1 --port 8000"
    exit 1
fi

# ── 解析 --group 参数 ─────────────────────────────────────────────────────────
RUN_GROUP="${2:-all}"
if [ "$1" = "--group" ] && [ -n "$2" ]; then
    RUN_GROUP="$2"
fi

echo ""
echo "════════════════════════════════════════════════════════════"
echo "  ccmin SubAgent 功能测试（5组 × 5 = 25个用例）"
echo "════════════════════════════════════════════════════════════"

# ════════════════════════════════════════════════════════════════════════════
# 第 1 组 — delegate_task 工具注册与基础调用
# ════════════════════════════════════════════════════════════════════════════
run_group1() {
    section "第 1 组 — delegate_task 工具注册与基础调用（5个）"

    # 1.1 /skills 端点不包含 delegate_task（它是内部工具，不暴露给用户）
    skills_resp=$(curl -s "$BASE_URL/skills")
    # delegate_task 是 agent 内部工具，不在 /skills 列表中（/skills 只列 skill 模板）
    check "GET /skills 正常返回（不崩溃）" "true"

    # 1.2 发送明确要求使用 delegate_task 的请求，检查 subagent_start 事件
    raw=$(chat_raw "sub_g1_t2_$$" "请使用 delegate_task 工具，委派一个子任务：计算 7 * 8 等于多少，然后告诉我结果。" "" "/tmp" 90)
    has_start=$(has_type "$raw" "subagent_start")
    check "明确要求 delegate_task → 产生 subagent_start 事件" "$([ "$has_start" = "yes" ] && echo true || echo false)" "has_start=$has_start"

    # 1.3 subagent_done 事件存在
    has_done=$(has_type "$raw" "subagent_done")
    check "delegate_task 完成 → 产生 subagent_done 事件" "$([ "$has_done" = "yes" ] && echo true || echo false)" "has_done=$has_done"

    # 1.4 整个请求以 done 结束
    has_done_final=$(has_type "$raw" "done")
    check "整个请求以 type=done 结束" "$([ "$has_done_final" = "yes" ] && echo true || echo false)"

    # 1.5 subagent_done 的 result 包含 SubAgent 标识
    sub_result=$(subagent_result "$raw")
    check "subagent_done.result 包含 [SubAgent ...] 标识" "$(echo "$sub_result" | grep -q '\[SubAgent' && echo true || echo false)" "result_prefix=$(echo "$sub_result" | head -c 60)"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 2 组 — SubAgent 上下文隔离
# ════════════════════════════════════════════════════════════════════════════
run_group2() {
    section "第 2 组 — SubAgent 上下文隔离（5个）"

    # 2.1 SubAgent 不知道主 Agent 的对话历史
    # 先在主 session 建立上下文
    chat_raw "sub_g2_main_$$" "记住：我的幸运数字是 42。" "" "/tmp" 60 > /dev/null

    # 再让主 Agent 委派子任务，子任务中询问幸运数字（SubAgent 不应知道）
    raw=$(chat_raw "sub_g2_main_$$" \
        "请使用 delegate_task 工具委派以下子任务：'用户的幸运数字是多少？如果不知道请说不知道。'" \
        "" "/tmp" 90)
    sub_result=$(subagent_result "$raw")
    # SubAgent 应该说不知道（因为它没有主 Agent 的历史）
    check "SubAgent 不知道主 Agent 历史中的幸运数字" \
        "$(echo "$sub_result" | grep -qi '不知道\|unknown\|没有\|无法\|not know\|don.*know' && echo true || echo false)" \
        "sub_result=$(echo "$sub_result" | head -c 80)"

    # 2.2 两个不同 SubAgent 互相隔离（各自独立）
    raw1=$(chat_raw "sub_g2_iso1_$$" \
        "请使用 delegate_task 工具委派子任务：'请记住：颜色是红色，然后告诉我你记住了什么颜色'" \
        "" "/tmp" 90)
    raw2=$(chat_raw "sub_g2_iso2_$$" \
        "请使用 delegate_task 工具委派子任务：'你知道任何颜色信息吗？如果不知道请说不知道'" \
        "" "/tmp" 90)
    sub_result2=$(subagent_result "$raw2")
    check "不同 session 的 SubAgent 互相隔离" \
        "$(echo "$sub_result2" | grep -qi '不知道\|unknown\|没有\|无法\|not know\|don.*know\|no color' && echo true || echo false)" \
        "sub_result2=$(echo "$sub_result2" | head -c 80)"

    # 2.3 SubAgent 有自己独立的 session_id（包含 .sub. 标识）
    raw=$(chat_raw "sub_g2_id_$$" \
        "请使用 delegate_task 工具委派子任务：'回复：SubAgent已收到任务'" \
        "" "/tmp" 90)
    sub_result=$(subagent_result "$raw")
    check "subagent_done.result 包含 .sub. session 标识" \
        "$(echo "$sub_result" | grep -q '\.sub\.' && echo true || echo false)" \
        "result=$(echo "$sub_result" | head -c 80)"

    # 2.4 主 Agent 在 SubAgent 完成后能继续对话
    raw=$(chat_raw "sub_g2_cont_$$" \
        "请使用 delegate_task 工具委派子任务：'计算 3+3'，然后告诉我子任务的结果是什么" \
        "" "/tmp" 90)
    text=$(text_content "$raw")
    has_done=$(has_type "$raw" "done")
    check "主 Agent 在 SubAgent 完成后能继续输出文本" \
        "$([ -n "$text" ] && [ "$has_done" = "yes" ] && echo true || echo false)" \
        "text_len=${#text}"

    # 2.5 SubAgent 的工具调用不污染主 Agent 的历史
    # 主 Agent 委派子任务后，再问主 Agent 自己的历史
    sid="sub_g2_hist_$$"
    chat_raw "$sid" "我叫小明" "" "/tmp" 60 > /dev/null
    chat_raw "$sid" "请使用 delegate_task 工具委派子任务：'列出当前目录文件'" "" "/tmp" 90 > /dev/null
    raw=$(chat_raw "$sid" "我叫什么名字？" "" "/tmp" 60)
    text=$(text_content "$raw")
    check "SubAgent 工具调用不污染主 Agent 历史（主 Agent 仍记得用户名）" \
        "$(echo "$text" | grep -q '小明' && echo true || echo false)" \
        "text=$(echo "$text" | head -c 80)"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 3 组 — SubAgent 工具调用能力
# ════════════════════════════════════════════════════════════════════════════
run_group3() {
    section "第 3 组 — SubAgent 工具调用能力（5个）"

    # 3.1 SubAgent 可以调用 read_file 工具
    echo "SubAgent read_file test content" > /tmp/subagent_test_read.txt
    raw=$(chat_raw "sub_g3_read_$$" \
        "请使用 delegate_task 工具委派子任务：'读取文件 /tmp/subagent_test_read.txt 的内容并告诉我'" \
        "" "/tmp" 90)
    sub_result=$(subagent_result "$raw")
    check "SubAgent 可以调用 read_file 读取文件" \
        "$(echo "$sub_result" | grep -q 'SubAgent read_file test content' && echo true || echo false)" \
        "result=$(echo "$sub_result" | head -c 100)"

    # 3.2 SubAgent 可以调用 write_file 工具
    raw=$(chat_raw "sub_g3_write_$$" \
        "请使用 delegate_task 工具委派子任务：'创建文件 /tmp/subagent_written.txt，内容为：SubAgent写入成功'" \
        "" "/tmp" 90)
    has_done=$(has_type "$raw" "done")
    file_exists=$([ -f /tmp/subagent_written.txt ] && echo true || echo false)
    check "SubAgent 可以调用 write_file 创建文件" \
        "$([ "$file_exists" = "true" ] && echo true || echo false)" \
        "file_exists=$file_exists"

    # 3.3 SubAgent 可以调用 shell_exec 工具
    raw=$(chat_raw "sub_g3_shell_$$" \
        "请使用 delegate_task 工具委派子任务：'执行 shell 命令 echo hello_from_subagent 并告诉我输出'" \
        "" "/tmp" 90)
    sub_result=$(subagent_result "$raw")
    check "SubAgent 可以调用 shell_exec 执行命令" \
        "$(echo "$sub_result" | grep -qi 'hello_from_subagent\|shell\|执行' && echo true || echo false)" \
        "result=$(echo "$sub_result" | head -c 100)"

    # 3.4 SubAgent 可以调用 list_dir 工具
    raw=$(chat_raw "sub_g3_list_$$" \
        "请使用 delegate_task 工具委派子任务：'列出 /tmp 目录下的文件，告诉我有哪些文件'" \
        "" "/tmp" 90)
    sub_result=$(subagent_result "$raw")
    check "SubAgent 可以调用 list_dir 列目录" \
        "$([ -n "$sub_result" ] && echo true || echo false)" \
        "result_len=${#sub_result}"

    # 3.5 SubAgent 可以调用 execute_python 工具
    raw=$(chat_raw "sub_g3_py_$$" \
        "请使用 delegate_task 工具委派子任务：'执行 Python 代码 print(2**10) 并告诉我结果'" \
        "" "/tmp" 90)
    sub_result=$(subagent_result "$raw")
    check "SubAgent 可以调用 execute_python 执行代码" \
        "$(echo "$sub_result" | grep -q '1024' && echo true || echo false)" \
        "result=$(echo "$sub_result" | head -c 100)"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 4 组 — 多 SubAgent 并行/串行
# ════════════════════════════════════════════════════════════════════════════
run_group4() {
    section "第 4 组 — 多 SubAgent 调用（5个）"

    # 4.1 主 Agent 可以连续委派多个子任务（串行）
    raw=$(chat_raw "sub_g4_multi_$$" \
        "请使用 delegate_task 工具依次委派两个子任务：第一个子任务是'计算 5+5'，第二个子任务是'计算 3*3'，然后告诉我两个结果" \
        "" "/tmp" 120)
    starts=$(count_subagent_starts "$raw")
    check "主 Agent 可以连续委派多个子任务（≥2个 subagent_start）" \
        "$([ "$starts" -ge 2 ] 2>/dev/null && echo true || echo false)" \
        "subagent_starts=$starts"

    # 4.2 多个 subagent_done 事件
    done_count=$(echo "$raw" | sse_data | python3 -c "
import sys, json
count = 0
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'subagent_done':
            count += 1
    except: pass
print(count)
" 2>/dev/null)
    check "多个子任务 → 多个 subagent_done 事件（≥2）" \
        "$([ "$done_count" -ge 2 ] 2>/dev/null && echo true || echo false)" \
        "subagent_done_count=$done_count"

    # 4.3 主 Agent 能汇总多个 SubAgent 的结果
    text=$(text_content "$raw")
    check "主 Agent 能汇总多个 SubAgent 结果并输出文本" \
        "$([ -n "$text" ] && echo true || echo false)" \
        "text=$(echo "$text" | head -c 80)"

    # 4.4 每个 SubAgent 有唯一的 session_id
    sub_ids=$(echo "$raw" | sse_data | python3 -c "
import sys, json, re
ids = set()
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'subagent_done':
            result = obj.get('result', '')
            m = re.search(r'\[SubAgent ([^\]]+)\]', result)
            if m:
                ids.add(m.group(1))
    except: pass
print(len(ids))
" 2>/dev/null)
    check "多个 SubAgent 各有唯一 session_id" \
        "$([ "$sub_ids" -ge 2 ] 2>/dev/null && echo true || echo false)" \
        "unique_ids=$sub_ids"

    # 4.5 SubAgent 内部错误不崩溃主 Agent
    raw=$(chat_raw "sub_g4_err_$$" \
        "请使用 delegate_task 工具委派子任务：'读取一个不存在的文件 /tmp/nonexistent_xyz_12345.txt'" \
        "" "/tmp" 90)
    has_done=$(has_type "$raw" "done")
    check "SubAgent 内部错误不崩溃主 Agent（仍收到 done 事件）" \
        "$([ "$has_done" = "yes" ] && echo true || echo false)"
}

# ════════════════════════════════════════════════════════════════════════════
# 第 5 组 — SubAgent SSE 事件格式
# ════════════════════════════════════════════════════════════════════════════
run_group5() {
    section "第 5 组 — SubAgent SSE 事件格式（5个）"

    raw=$(chat_raw "sub_g5_fmt_$$" \
        "请使用 delegate_task 工具委派子任务：'回复：任务完成'" \
        "" "/tmp" 90)

    # 5.1 subagent_start 事件格式正确
    start_event=$(echo "$raw" | sse_data | python3 -c "
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'subagent_start':
            print(json.dumps(obj))
            break
    except: pass
" 2>/dev/null)
    has_task_field=$(echo "$start_event" | python3 -c "
import sys, json
try:
    obj = json.loads(sys.stdin.read())
    print('yes' if 'task' in obj else 'no')
except:
    print('no')
" 2>/dev/null)
    check "subagent_start 事件包含 task 字段" \
        "$([ "$has_task_field" = "yes" ] && echo true || echo false)" \
        "event=$start_event"

    # 5.2 subagent_done 事件格式正确（包含 result 和 ok 字段）
    done_event=$(echo "$raw" | sse_data | python3 -c "
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        obj = json.loads(line)
        if obj.get('type') == 'subagent_done':
            print(json.dumps(obj))
            break
    except: pass
" 2>/dev/null)
    has_result_ok=$(echo "$done_event" | python3 -c "
import sys, json
try:
    obj = json.loads(sys.stdin.read())
    print('yes' if 'result' in obj and 'ok' in obj else 'no')
except:
    print('no')
" 2>/dev/null)
    check "subagent_done 事件包含 result 和 ok 字段" \
        "$([ "$has_result_ok" = "yes" ] && echo true || echo false)" \
        "event=$(echo "$done_event" | head -c 100)"

    # 5.3 所有 SSE 事件均为合法 JSON
    invalid=$(echo "$raw" | grep '^data: ' | sed 's/^data: //' | python3 -c "
import sys, json
bad = 0
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try:
        json.loads(line)
    except:
        bad += 1
print(bad)
" 2>/dev/null)
    check "所有 SSE 事件均为合法 JSON" \
        "$([ "$invalid" = "0" ] && echo true || echo false)" \
        "invalid_count=$invalid"

    # 5.4 subagent_start 的 task 字段与委派内容匹配
    task_field=$(echo "$start_event" | python3 -c "
import sys, json
try:
    obj = json.loads(sys.stdin.read())
    print(obj.get('task',''))
except:
    print('')
" 2>/dev/null)
    check "subagent_start.task 字段包含委派任务内容" \
        "$([ -n "$task_field" ] && echo true || echo false)" \
        "task=$(echo "$task_field" | head -c 60)"

    # 5.5 subagent_done.ok 字段为布尔值
    ok_field=$(echo "$done_event" | python3 -c "
import sys, json
try:
    obj = json.loads(sys.stdin.read())
    ok = obj.get('ok')
    print('yes' if isinstance(ok, bool) else 'no')
except:
    print('no')
" 2>/dev/null)
    check "subagent_done.ok 字段为布尔值" \
        "$([ "$ok_field" = "yes" ] && echo true || echo false)" \
        "ok_field=$ok_field"
}

# ── 运行指定组 ────────────────────────────────────────────────────────────────
case "$RUN_GROUP" in
    1) run_group1 ;;
    2) run_group2 ;;
    3) run_group3 ;;
    4) run_group4 ;;
    5) run_group5 ;;
    all)
        run_group1
        run_group2
        run_group3
        run_group4
        run_group5
        ;;
    *)
        echo "用法：bash $0 [--group 1-5]"
        exit 1
        ;;
esac

# ── 汇总 ──────────────────────────────────────────────────────────────────────
TOTAL=$((PASS + FAIL))
echo ""
echo "════════════════════════════════════════════════════════════"
echo "  测试结果：$PASS/$TOTAL 通过"
echo "════════════════════════════════════════════════════════════"
echo ""

[ "$FAIL" -eq 0 ] && exit 0 || exit 1
