# NovelOS · 中文小说运营工作台

本仓库是 NovelOS 本地优先 MVP 的源码。基于 Python 标准库 + SQLite，不需要安装第三方 Python 包。

## 功能
- 作品、章节管理，中文汉字数检查与 TXT 导出
- 基础规则预检（不等同于五轮文学审稿）
- AI 写作 API 接口（需自备 API Key，需联网，可能收费）
- 发布队列与已上传/已发布状态记录；记录真实状态前要求确认
- 番茄阅读、追更和收益数据手动录入

## Windows 快速启动
1. 安装 Python 3.10 或更新版本。
2. 下载仓库 ZIP，解压后双击 `start_windows.bat`。
3. 在浏览器打开 http://127.0.0.1:8765 。
4. 关闭命令行窗口即可停止本地服务。

启用 AI：复制 `ai_config.example.bat` 为 `ai_config.bat`，填入真实 API Key 和模型信息，双击 `start_windows_ai.bat`。不要把 API Key 发到聊天中，也不要上传到 GitHub。ChatGPT Plus 不包含 API 额度。

## 测试
在项目文件夹运行 `python -m unittest -v`，检查服务启动、章节审核和发布状态确认。CI 使用 GitHub Actions 执行相同测试。

## 手机端和平台发布
本地服务默认只监听 127.0.0.1，iPhone 还不能直接连接。以后需要身份验证、HTTPS 和 Tailscale 等私人网络方案。**不要把端口 8765 直接暴露到互联网。**

没有实现番茄自动发文、自动抓取数据，也没有宣称具有平台官方 API 权限。请遵守平台协议，仅记录真实数据。

## 安全
数据库保存在 `novelos.db`，请自行备份。仓库目前是公开的，请勿上传未发表正文、数据库、密钥、Cookies 或登录凭据。

## 进度
这是本地 MVP，不是完成的云端小说自动运营闭环。
