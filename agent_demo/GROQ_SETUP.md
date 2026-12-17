# Groq Agent 与聊天入口

所有代码为新增文件；原数据、流水线、原 README 及依赖文件保持不变。
查询工具使用本地数据，模型由 Groq 的 OpenAI 兼容接口提供。
SYSTEM_PROMPT 为英文；默认按用户提问的语言回答。

## 启动

在项目根目录的 PowerShell 中运行。若虚拟环境尚不存在，先创建；已有环境则跳过第一行：

```powershell
py -3.11 -m venv agent_demo/.venv
.\agent_demo\.venv\Scripts\python.exe -m pip install -r agent_demo/requirements-groq.txt
```

将固定 Groq 密钥保存在本目录的 `apikey.txt`。可以只放一行密钥，也可以放包含同一个密钥的 curl 示例。
文件必须保存为 UTF-8，且只包含一个唯一的 Groq 密钥；文件内容仅作为数据读取，命令和说明不会执行。
应用优先读取该文件，文件不存在时才回退到 GROQ_API_KEY 环境变量；文件存在但格式错误时会提示修正。
默认模型为 `openai/gpt-oss-120b`，可通过 GROQ_MODEL 环境变量修改。

启动聊天应用：

```powershell
.\agent_demo\.venv\Scripts\python.exe -m streamlit run agent_demo/chat_app.py --server.port 8502 --server.address 127.0.0.1
```

打开 http://localhost:8502。应用启动时不会发送模型请求，提交问题或点击示例后才请求。

## 合并后的研究工作台

同一入口中，左侧为研究数据面板，右侧为 Agent 聊天。两边使用独立 Streamlit fragment、状态和数据缓存：

- 左侧包含 Employer、Overview、Forecast、Wage levels、Validation 五个视图，支持职位筛选、证据分页及 CSV 下载。
- 切换公司、视图或筛选不会触发模型调用，也不会向对话注入页面上下文；提问不会改变左侧选择。
- Refresh data 只重新加载左侧数据；Clear conversation 只清空右侧对话。
- 数据源仍是项目根目录 data/。两边分别检测文件版本变化并在下次交互时重建自己的缓存；聊天数据版本变化时清除旧对话，避免混用历史数字。
- 模型密钥不可用时仍可浏览全部研究视图；某一数据视图出错不会阻止聊天输入。

页面不再提供密钥输入框。刷新网页、清空对话或重新启动服务后都会自动读取固定配置。
修改密钥文件后刷新网页即可重建客户端。应用不将密钥写入模型消息、回答或查询证据区。
`apikey.txt` 已列入本目录的 .gitignore，避免后续提交代码时包含凭证。

也可以用命令行验证整个工具调用流程：

```powershell
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
.\agent_demo\.venv\Scripts\python.exe -m agent_demo.groq_agent "Does Airbnb sponsor? Show job-post evidence and filing history."
```

与只发一句话的连通测试不同，该命令会进行多次模型请求并执行本地查询。
Groq 免费层可能受到请求数和 token 速率限制；限流时等待后重试。

## Demo 问题

- Does Airbnb sponsor? Show the evidence.
- What about its filings in previous fiscal years?
- Which employers have posts saying no sponsorship but still file LCAs?
- How reliable is the filing forecast compared with the baseline?
- How many human-labeled posts explicitly say yes or no?
- What does the dataset say about a company that is not covered?

证据展开区展示工具实际返回的职位、原句、招聘链接和数据来源；查询过程展示工具名、参数和结果。
这些记录不是模型生成的思考过程。公司层面的申报记录不代表某个岗位一定提供赞助。

## 运行边界

- 最多三轮查询加一轮最终回答；如模型直接给出无查询回答，会要求重新查询一次，仍不查询则报错。
- 每轮最多接受六个工具请求，通过现有白名单调度执行。
- 最多保留最近四个完整对话轮次，并在超出字符预算时丢弃最旧的完整轮次，避免残留孤立的工具消息。
- 查询失败不改写上一轮有效历史；页面支持重试和清空对话。
- 无逐条人工标注、无原始数据的部分仍然不能通过聊天查询出来。
- 这里是本机课堂 demo，尚未实现公开部署、用户登录、持久化历史或自动抓取新数据。

## 测试

```powershell
.\agent_demo\.venv\Scripts\python.exe -m pip install pytest
.\agent_demo\.venv\Scripts\python.exe -m pytest agent_demo/tests -q
```

Agent 测试使用模拟 Groq 响应配合真实或临时数据，测试时不发送 API 请求。
运行实际命令行或浏览器问题，才能检验当前账号的真实模型响应和工具调用表现。

参考：[Groq 工具调用](https://console.groq.com/docs/tool-use/local-tool-calling)、[OpenAI 兼容接口](https://console.groq.com/docs/openai)。
