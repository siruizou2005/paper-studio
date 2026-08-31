# 部署（已完成）

后端跑在 **Google Compute Engine · asia-east2-c（香港）** 上。

| 项 | 值 |
|---|---|
| 访问地址 | https://paper-studio.siruizou.com |
| GCP project | `gen-lang-client-0072780516` |
| Zone | asia-east2-c（香港） |
| 应用目录 | `/opt/paper-studio` |
| 数据目录 | `/var/lib/paper-studio` |
| 服务 | `systemctl status paper-studio`（127.0.0.1:8788） |
| 反向代理 | Caddy，自动 HTTPS |
| 访问限制 | 应用层共享 token（`PAPER_STUDIO_TOKEN`），无 IP 限制 |

## 访问控制

站点对全网开放，保护是**应用层的共享 token**（`/opt/paper-studio/.env` 里的
`PAPER_STUDIO_TOKEN`）。后端中间件校验所有 `/api/*` 请求，唯独 `/api/health` 放行，
留给监控和部署自检。前端 HTML/JS 本身不需要 token（里面没有数据）。

评委 / 协作者用带 token 的链接打开一次：

```
https://paper-studio.siruizou.com/?token=<值>
```

前端会把 token 存进 localStorage 并从地址栏抹掉，之后直接访问域名即可。
换浏览器 / 换设备 / 清了站点数据都要重新用这条链接打开一次。

token 值存在服务器 `/root/paper-studio-access-token.txt`，也填进了 Devpost 的
Testing Instructions。

### 轮换 token

```bash
ssh <your-vm>
NEW=$(openssl rand -hex 16)
sudo sed -i "s|^PAPER_STUDIO_TOKEN=.*|PAPER_STUDIO_TOKEN=$NEW|" /opt/paper-studio/.env
echo "$NEW" | sudo tee /root/paper-studio-access-token.txt
sudo systemctl restart paper-studio
```

### 曾经的 IP 白名单

早期版本在 Caddy 里用 `@blocked not remote_ip ...` 做 IP 白名单。2026-08-31 为了让评委
访问，移除了它、改用上面的 token。改 `/etc/caddy/Caddyfile` 后**必须**先
`sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile` 再
`sudo systemctl reload caddy` —— 不能 `restart`：reload 是原子的（配置错了拒绝加载、
旧配置继续服务），restart 会先停再起，配置一错整台机器上的所有站点一起下线。

## 模型凭据（已配置）

Vertex AI，通过**用户 ADC**：`/home/siruizou/.config/gcloud/application_default_credentials.json`
（`gcloud auth application-default login --no-browser` 生成）。systemd 单元以
`User=siruizou` 运行，`HOME` 指向该用户，google-genai 自动发现这个文件，不用在
`.env` 里指路径。

```
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=gen-lang-client-0072780516
GOOGLE_CLOUD_LOCATION=global
```

已实测可用 —— `journalctl -u paper-studio` 里能看到 `backend: GoogleLLMVariant.VERTEX_AI`
的成功流式请求。

⚠️ 这台 VM 默认服务账号的 scope 里没有 `cloud-platform`，所以不能靠 VM 自带身份调
Vertex，走的是上面的用户 ADC。用户 ADC 的刷新令牌可能过期或被撤销；真过期了 Vertex
调用会 401 —— 重新 `gcloud auth application-default login --no-browser`，再
`sudo systemctl restart paper-studio` 即可。要换成不会过期的方式：放一份服务账号
密钥到 VM，`.env` 里加 `GOOGLE_APPLICATION_CREDENTIALS=/opt/paper-studio/sa-key.json`，
重启服务。

## 装了什么

```
TeX Live  latex-recommended / latex-extra / fonts-recommended / science
          bibtex-extra + biber / xetex / luatex
          lang-chinese · japanese · korean · cyrillic · arabic · european
          fonts-noto-cjk · fonts-nanum          （合计约 2GB）
其他      poppler-utils（PDF 栅格化）· python3-venv · build-essential
Python    /opt/paper-studio/.venv（google-adk 2.8 + FastAPI + PyMuPDF …）
前端      本地构建后 rsync dist/，服务器上不装 Node
```

实测三种引擎都能出 PDF：

| 变体 | 引擎 | 耗时 | 结果 |
|---|---|---|---|
| 英文原文 | pdflatex | 1.8s | ✅ |
| 中文对照版 | xelatex + ctex | 2.0s | ✅ 字形校验通过 |
| 日文对照版 | lualatex + luatexja | 11.9s | ✅（首次建字体缓存较慢） |

## 更新部署

在本机项目目录执行：

改动小的时候只同步动过的东西，别整树推：

```bash
cd web && npm run build && cd ..
rsync -az server/ <your-vm>:/opt/paper-studio/server/
rsync -az --delete web/dist/ <your-vm>:/opt/paper-studio/web/dist/
ssh <your-vm> 'sudo systemctl restart paper-studio'   # 依赖变了才 pip install -e .
```

整树推的话，`--exclude` 必须带上 `analysis-venv`（agent 算数据用的独立 venv，
不在版本库里），否则 `--delete` 会把它删掉：

```bash
rsync -az --delete \
  --exclude .venv --exclude analysis-venv --exclude node_modules --exclude data \
  --exclude __pycache__ --exclude web/src --exclude web/node_modules \
  --exclude .env --exclude .git \
  ./ <your-vm>:/opt/paper-studio/
ssh <your-vm> 'cd /opt/paper-studio && ./.venv/bin/pip install -q -e . && sudo systemctl restart paper-studio'
```

## 运维

```bash
ssh <your-vm> 'sudo journalctl -u paper-studio -f'      # 实时日志
ssh <your-vm> 'systemctl status paper-studio'
ssh <your-vm> 'du -sh /var/lib/paper-studio/data'       # 数据占用
curl https://paper-studio.siruizou.com/api/health       # 探活（永远不校验 token）
```

## 比赛合规对照

| 要求 | 满足方式 | 视频里怎么证明 |
|---|---|---|
| Gemini 3.5 或更新 | `gemini-3.7-flash` | 设置面板的模型字段 |
| Google Agent 框架 | Google ADK Python 2.8（`LlmAgent` / `Runner` / `SkillToolset` / `EnvironmentToolset` / `SessionService`） | 架构图 + 代码 |
| Google Cloud 基础设施 | **Compute Engine**（asia-east2-c 香港） | 控制台截图 |
| backend 跑在 Google Cloud | 整个后端在这台 VM 上 | 控制台 + `journalctl -u paper-studio -f` 实时日志 + 自有域名 + 自动 HTTPS |

## 分析环境（agent 算数据用）

`/opt/paper-studio/analysis-venv` —— 跟应用自己的 `.venv` 分开，装坏了不影响服务。
里面有 numpy / pandas / scipy / matplotlib / statsmodels。系统提示里告诉 agent
用这个解释器，并要求把脚本写成项目里的 `.py` 文件再执行（不要 `python -c`），
这样用户能看见它算了什么、下次能改了重跑。

加库：

```bash
sudo -u <service-user> /opt/paper-studio/analysis-venv/bin/pip install <包>
```

覆盖路径（本地开发时）：环境变量 `PAPER_ANALYSIS_PYTHON`。

⚠️ 分析脚本是 paper-studio 服务的子进程，继承 systemd 的 `CPUQuota=150%` /
`MemoryMax=1800M`。跑爆内存的脚本会被 OOM kill 掉而不是拖垮整机 —— 这是有意的。

## 终端权限档位（每个项目独立）

`project.json` 的 `shellPolicy`，界面在对话输入框下面那一行：

| 档位 | 行为 |
|---|---|
| `ask`（默认） | 每条命令在对话里问一次。批准卡还有「本轮都允许」，只在当前这一轮生效 |
| `auto` | 沙箱内直接执行，不再询问 |
| `off` | 完全不给终端 |

**三档的沙箱边界完全一样**：写入只能落在该项目的 `files/` 里，引用目录只读，
资源受 systemd 配额约束。`auto` 免掉的只是询问这一步，不是隔离。
