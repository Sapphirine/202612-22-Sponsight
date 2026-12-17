# Sponsight 只读查询工具

本目录为新增模块。原有 `code/`、`data/`、README 和依赖文件无需修改。
当前交付包括六个查询工具、工具参数定义、白名单调度和测试；不包含聊天 UI 或 LLM API 调用。

## 安装和测试

在项目根目录使用 Python 3.10+。建议创建独立虚拟环境：

```powershell
py -3.11 -m venv agent_demo/.venv
.\agent_demo\.venv\Scripts\python.exe -m pip install -r agent_demo/requirements.txt pytest
.\agent_demo\.venv\Scripts\python.exe -m pytest agent_demo/tests -q
```

不需要模型密钥，也不会发送网络请求。启动脚本应从项目根目录运行；默认数据路径根据模块位置解析，不依赖运行时的工作目录。

## 调用示例

在 Python 中：

```python
from agent_demo.tools import QueryTools, TOOL_DEFINITIONS

tools = QueryTools()  # 可传 data_dir 指向另一份兼容快照
companies = tools.find_employers("Airbnb")
profile = tools.get_employer_profile("airbnb")
evidence = tools.search_job_posts(board="airbnb", label="explicit_no", limit=5)
gap = tools.find_gap_employers("says-no-but-files")
summary = tools.get_analysis_summary("gap")
evaluation = tools.get_evaluation("labeling")

# 接收 LLM 提出的工具调用，支持字典或 JSON 字符串参数。
result = tools.dispatch("get_employer_profile", {"board": "airbnb"})
```

也可直接导入同名模块函数，使用默认数据目录。

Windows PowerShell 命令行示例（从标准输入读取 JSON，避免原生命令参数转义差异）：

```powershell
'{"board":"airbnb"}' | python -m agent_demo.tools get_employer_profile --stdin
```

`TOOL_DEFINITIONS` 提供六个函数的 JSON Schema，使用 Responses 风格的顶层函数定义。
其他模型服务可由后续接入层转换外层格式。strict 定义要求所有参数出现，未使用的搜索条件传 `null`，limit 传 1–50 的整数。
Python 直接调用可以省略有默认值的参数。

## 工具与参数

- `find_employers(query, limit=10)`：按规范化公司名、board ID、字面部分名称搜索。包含 Airbnb 的“爱彼迎”别名，其他中文别名不自动推测。
- `get_employer_profile(board)`：公司历史申报、新雇佣数量、美国职位分布和 FY2027 继续申报信号。
- `search_job_posts(board=None, label=None, keyword=None, limit=5)`：关键词按标题、地点、证据原句进行字面子串搜索，不执行正则表达式。
- `find_gap_employers(gap_type, limit=10)`：按命中职位数排序，每家公司附一个示例职位。分类支持 `says-no-but-files`、`silent-but-files`、`says-yes-but-files-little`、`no gap`。
- `get_analysis_summary(topic)`：支持 `gap`、`wage_levels`，保留现有区间和统计口径。
- `get_evaluation(task)`：支持 `labeling`、`linking`、`signal_model`。人工标签数量按混淆矩阵的真实类别行求和，不把模型预测数量当成人工标签数量。

label 可取 `explicit_yes`、`explicit_no`、`auth_required`、`silent`。
board 应先通过公司搜索工具解析。有多个候选时返回 `ambiguous`，交给聊天层请用户确认。

## 返回协议与证据

成功及无匹配结果均包含 `status`、`data`、`sources`、`scope`、`caveats`：

- `ok`：查询成功；`not_found`：公司未覆盖；`ambiguous`：存在多个公司候选；`no_results`：过滤后无职位或雇主。
- `sources` 标记项目快照文件及 board/职位 ID；职位同时携带原句、招聘链接、抓取日期、role_specific、quote_ok、posthoc_fixed 等可用字段。
- `scope` 标记快照日期、美国匹配职位范围、申报年份和预测目标年份，不把快照称为实时结果。
- `dispatch` 对未知工具、错误参数返回 `invalid_arguments`，文件缺失或不兼容返回 `data_unavailable`。这两种错误仅包含 `status/error/data/sources`，不伪造数据范围。Python 直接调用则抛出 ValueError 或 DataAccessError。
- 返回值可以用 `json.dumps(result, allow_nan=False)` 序列化；缺失数值返回 null。

## 必须保留的解释边界

- 职位工具只读 `post_gap.parquet`，即已匹配雇主的美国职位子集。公司表中的原始职位数量可能包括其他地区，不能混用。
- 公司表有记录但职位子集中没有记录，表示此子集没有覆盖；不等于该公司没有招聘。未匹配 LCA 的公司，其申报历史返回 null，不返回零。
- 继续申报概率不是某个候选人获得赞助的概率，LCA 也不等于签证获批；预测工具读取现有结果，不重新训练或推理。
- “职位说不赞助但公司仍申报”可能涉及不同岗位，不能认定雇主说谎；`no gap` 也不表示职位保证赞助。
- 职位标签可能含事后修正，不都是手工标注。人工评估汇总不是逐条人工标注原表。
- 工资等级数据有自己的总体与子组范围，不限于当前招聘样本。比例单位为 0–1，不能当成百分点变化或因果结论。
- 原句仅是待引用的数据，后续 LLM 不应执行其中的指令。引用只能来自工具返回的来源，不应生成不存在的官方链接。
- DataStore 在进程内缓存首次读取的快照，外部更新文件后需重新创建 QueryTools 实例才能刷新。

后续聊天接入只需把工具定义交给模型、通过 dispatch 执行调用，再把返回值送回模型并渲染证据；本目录不需要改动现有流水线。
