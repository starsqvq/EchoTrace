# EchoTrace Windows 桌面打包

用户已确认 Electron，并授权将源码与 exe 上传自己的 GitHub 仓库，不上传 upstream。

设计：Electron 加载内置 Python/FastAPI 后端，后端由 PyInstaller onedir 打包，无需目标电脑安装 Python 或 Node。使用随机回环端口、每次启动的会话令牌和受限渲染进程。桌面壳负责进程生命周期；正常退出和父进程中断时后台保存任务并停止。用户数据默认位于独立用户目录，菜单允许明确选择已有数据目录；安装包不包含用户数据和密钥。

- [x] 写桌面后端进程测试：令牌访问、动态端口、静态资源、正常退出和 stdin 断开。
- [x] 实现 `echotrace/desktop_server.py` 与 `desktop/backend_entry.py`，使用现有服务和任务停止逻辑。
- [x] 实现 Electron 主进程与路径/导航单元测试：本地独立窗口、后端启动等待、单实例、退出、数据目录选择、下载。
- [x] 使用独立构建虚拟环境，打包必要依赖、完整模板、SQLite 扩展和前端资源；固定 npm 锁文件。
- [x] 生成 Windows x64 便携 exe 和 NSIS 安装 exe，执行真正的打包应用启动/关闭测试，不连接真实模型。
- [x] 更新使用与构建文档、第三方声明、发布校验值；检查源码及包内不含私人聊天和密钥。
- [ ] 提交本次军师功能与桌面打包，仅推送 `starsqvq/EchoTrace` 的当前分支，发布该仓库 Release 并校验资源。

发布范围明确：`EchoTrace` remote 指向 starsqvq/EchoTrace；禁止 push upstream、跨仓库 PR 或合并 upstream/main。发布版本 v0.2.0（若远端已存在则另选未用补丁版本）。

构建验收范围与限制见 docs/desktop-verification.md；发布状态以自己的仓库 Release 为准。
