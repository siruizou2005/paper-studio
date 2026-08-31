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
| 访问限制 | **仅 IP 白名单**（token 已关闭） |

## 访问限制

站点只有一层保护：**Caddy 的 IP 白名单**。非白名单 IP 直接 403，连应用都碰不到。

当前放行的是本机的实际出口 IP（两个，见下）。

> 这台机子上有两个出口 IP —— 查 IP 的网站显示的和实际访问 `*.siruizou.com` 时用的
> 不是同一个（分流路由）。以 403 页面回显的 `Your IP:` 为准，别信 ipify。

改白名单（服务器上编辑 `/etc/caddy/Caddyfile` 的 `paper-studio.siruizou.com` 块）：

```caddy
@blocked not remote_ip 203.0.113.10 203.0.113.11 10.0.0.0/8
```

空格分隔，支持 CIDR。改完：

```bash
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy      # ← 必须 reload，不能 restart
```

⚠️ **一定用 `reload` 而不是 `restart`**。reload 是原子的：配置有问题会被拒绝，
旧配置继续服务；restart 会先停再起，配置一错整台机器上的所有站点一起下线。

⚠️ **出口 IP 变了就进不去了**（换网络、重拨、VPN 都会变）。
真被挡在外面时 SSH 进机器改白名单，或临时注释掉 `@blocked` 那两行。

## token（当前已关闭）

后端支持一个共享 token，现在留空 = 不校验。要重新打开（比如放开 IP 给评委看，
就该补回应用层这道锁）：

```bash
ssh <your-vm>
sudo sed -i "s/^PAPER_STUDIO_TOKEN=.*/PAPER_STUDIO_TOKEN=$(openssl rand -hex 16)/" /opt/paper-studio/.env
sudo grep PAPER_STUDIO_TOKEN /opt/paper-studio/.env      # 记下值
sudo systemctl restart paper-studio
```

然后用 `https://paper-studio.siruizou.com/?token=<值>` 打开一次即可 ——
前端会把它存进 localStorage 并从地址栏抹掉，之后直接访问域名就行。
换浏览器 / 换设备 / 清了站点数据都要重新用这条链接打开一次。

`/api/health` 永远不校验 token，留给监控和部署自检。

## ⚠️ 还差一步：模型凭据

**这台 VM 的默认服务账号 scope 里没有 `cloud-platform`**，所以调不了 Vertex AI：

```
现有 scope: devstorage.read_only, logging.write, monitoring.write,
            service.management.readonly, servicecontrol, trace.append
```

编辑 `/opt/paper-studio/.env`，三选一：

**A. 最省事 —— Gemini API key**（AI Studio 生成，全球可用）
```
GOOGLE_GENAI_USE_VERTEXAI=false
GOOGLE_API_KEY=<你的 key>
```

**B. Vertex AI + 服务账号密钥**（比赛材料里"Vertex AI 日志"这条证据更好拿）
```
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=<有 credits 的 project>
GOOGLE_CLOUD_LOCATION=global
GOOGLE_APPLICATION_CREDENTIALS=/opt/paper-studio/sa-key.json
```

**C. 给这台 VM 加 scope**（要停机重启，会中断上面跑着的其他服务，谨慎）
```bash
gcloud compute instances stop <实例名> --zone=asia-east2-c
gcloud compute instances set-service-account <实例名> --zone=asia-east2-c --scopes=cloud-platform
gcloud compute instances start <实例名> --zone=asia-east2-c
```

改完重启：`sudo systemctl restart paper-studio`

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

```bash
cd web && npm run build && cd ..
rsync -az --delete \
  --exclude .venv --exclude node_modules --exclude data --exclude __pycache__ \
  --exclude web/src --exclude web/node_modules --exclude .env --exclude .git \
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
