"""Test uncertainty regex patterns against the actual P03 answer format."""
import re

# The P03 answer preview from the report (wider sample)
answer = """根据政策知识库检索，现就您的提问答复如下：

**事实：**
1. 政策库中检索到3条相关资料，均涉及低空飞行管理。
2. 相关资料包含民航局发布的低空管理文件、飞行标准相关说明。
3. 相关资料包含尼泊尔民航局发布的低空飞行管理规定框架。

**分析：**
当前检索到的资料均为通用性低空飞行管理文件，并未直接涉及"海拔4500米以上高原地区"这一特定地理条件，也未明确跨境物流配送场景下的管辖权划分或联合管理机制。

**建议：**
如需确认具"""

patterns = [
    r"信息不足", r"无法确定", r"无法判断", r"不确定",
    r"暂未", r"未检索到", r"没有足够", r"证据不足",
    r"暂无", r"未能找到", r"暂无法", r"无法确认",
    r"不能确认", r"尚无法确认", r"需要进一步", r"需进一步",
    r"目前无法", r"目前尚不", r"需查看全文", r"不能直接证实",
    r"需要.*核实", r"需要.*确认", r"建议.*查阅", r"建议.*核实",
    r"请.*参考原文", r"以.*原文.*准", r"有待.*确认", r"尚需",
    r"仍需确认", r"请核实", r"暂时无法",
    # Broader patterns to catch structured answer formats:
    r"需.*确认",       # "如需确认..."
    r"需.*查阅",       # "需查阅原文"
    r"并未直接涉及",    # "并未直接涉及" — strong uncertainty signal
    r"未明确",         # "未明确" — explicit lack of clarity
    r"均为通用",       # "均为通用性" — concedes generality
]

answer_lower = answer.lower()
matched = 0
for pat in patterns:
    m = re.search(pat, answer_lower)
    if m:
        print(f'  MATCH: "{pat}" -> "{m.group()}"')
        matched += 1
    else:
        print(f'  NO MATCH: "{pat}"')

print(f"\n{matched}/{len(patterns)} patterns matched")
if matched > 0:
    print("PASS: answer would be detected as uncertain")
else:
    print("FAIL: no patterns matched — answer would be flagged")
