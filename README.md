## 🚀 Enzonic 自动保活（GitHub Actions + CloakBrowser）

定时登录 [Enzonic 面板](https://panel.enzonic.com)，服务器休眠中则点「启动」，
在线则点「保持唤醒」，完成免费档 7 天保活。流程照搬
[Auto-Renew-Bothosting](https://github.com/kimgogo/Auto-Renew-Bothosting)，
浏览器换成 [CloakBrowser](https://github.com/CloakHQ/CloakBrowser)
（源码级指纹补丁的 Chromium，Playwright API，`humanize=True`）。

每 3 天运行一次（UTC 22:30），失败自动换住宅落地 IP 重试 3 次，
代理设置失败走 WARP 兜底，TG 通知结果。

### 🔐 Secrets 配置说明

| Secret 名称 | 是否必填 | 说明 |
|---|---|---|
| EMAIL | ✅ 必填 | Enzonic 登录邮箱 |
| PASSWORD | ✅ 必填 | Enzonic 登录密码 |
| CLOAKBROWSER_LICENSE_KEY | ❌ 可选 | 当前用免费无 key 版 cloakbrowser 0.6.5（v146 二进制）；key 批下来后填入并把 workflow 里版本改回最新版 |
| SERVER_ID | ❌ 可选 | 服务器 ID，默认 79149971 |
| PROXY_SUB_URL | ❌ 可选 | 住宅代理订阅链接（mihomo），不填走 WARP |
| IMAP_HOST / IMAP_USER / IMAP_PASS | ❌ 可选 | 邮箱 IMAP，用于自动读登录验证码 |
| TG_BOT_TOKEN / TG_CHAT_ID | ❌ 可选 | Telegram 通知 |

### ⚠️ 邮箱验证码（OTP）

Enzonic 新会话登录可能要求邮箱验证码。脚本两种应对可叠加：

1. **持久化 profile**：Actions cache 保存 `.profile`，cookie 复用后免 OTP；
   但 cache 7 天不用会被清，本工作流每 3 天跑一次可保活 cache。
   首次运行若卡在 OTP，先配 IMAP 跑通一次，之后靠 profile。
2. **IMAP 读码**：配置 `IMAP_*`（建议用邮箱应用专用密码），
   脚本自动读最新 Enzonic 验证码填入。

### 部署步骤

1. fork/克隆本项目，在 Actions 菜单允许工作流
2. Settings → Secrets and variables → Actions 添加上方 Secrets
3. Actions 菜单手动试运行一次，确认 TG 收到保活成功

## ⚠️ 免责声明

本程序仅供学习了解，非盈利目的。使用须遵守部署服务器所在地及用户所在国家法律法规，
并自行确认符合 Enzonic 服务条款。
