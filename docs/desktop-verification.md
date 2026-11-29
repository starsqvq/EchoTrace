# Windows 桌面版 v0.2.0 验收记录

构建时间：2026-11-28。系统：Windows 11 x64，Python 3.14.0、Node.js 24.14.0、Electron 45.5.0、electron-builder 26.18.0、PyInstaller 6.21.0。Python 构建依赖固定于 desktop/requirements-build.txt，npm 依赖固定于各自 package-lock.json。

## 已验证

- 独立构建环境运行完整 Python 测试：138 passed，2 条第三方弃用警告；桌面 Node 单元测试：4 passed。
- TypeScript 检查和 Vite 生产构建通过。恋爱军师与完整浏览器流程已用虚构消息、模拟模型验证，不调用真实模型。
- 冻结后的后端进程可独立启动，health 正常、sqlite-vec 加载成功、收到 shutdown 后退出。
- 解包版与免安装 exe 在独立空数据目录完成诊断启动：React 首页渲染、健康接口、空人物列表、sqlite-vec、关闭后的后台进程回收均通过。
- 生成 NSIS 安装版及免安装版，安装包未执行安装/卸载交互验收。
- 包含女娲模板与固定提交的军师 Skill/知识文档，逐文件 SHA256 与 manifest 一致；Python、Electron/Chromium 许可及收集到的依赖许可随包附带。
- 检查了包内 500 个文件，无数据库、运行时人物目录、聊天记录目录、.env 或 .secrets.json。构建使用资源白名单，不读取或复制现有用户数据目录。

## 验证限制

当前自动化宿主通过子进程直接启动 Chromium 时，在主进程代码运行前以 0x80000003 退出；加 `--no-sandbox` 的隔离诊断运行成功。桌面启动工具按完整路径启动也返回 ShellExecuteW 错误 5。因此未验证普通用户环境的默认沙箱启动，不能据此宣称所有 Windows 机器可正常运行。

`scripts/verify_desktop.py --diagnostic-no-sandbox` 仅用于这次受限宿主诊断；该选项不写入程序、快捷方式或安装包。发行程序保留 `sandbox: true`、`contextIsolation: true`、`nodeIntegration: false`。请勿将诊断参数作为日常启动方法。本版作为预发布测试版提供；后续应补做普通 Windows 10/11 环境启动、安装、升级和卸载测试。

程序未签名，可能显示未知发布者。用户数据默认在 AppData，免安装 exe 并不把数据保存在 exe 所在目录。可选 SentenceTransformer/PyTorch 未打包；默认本地哈希检索可用。关闭超时会强制结束后台，重启后用户可手动恢复中断任务。

## 本次构建说明

宿主系统缓存目录写入受限，构建临时目录与缓存改到项目 build/、web/.build-tmp/。Electron 运行时从官方 GitHub 下载，并比对官方 SHASUMS256.txt：

`electron-v45.5.0-win32-x64.zip`: `20155c8b8aa5b1f575f3757bdf21490e0bac2f19a65a26ce9ba99bcf9f2c69bd`

此次 electron-builder 使用 `--config.electronDist=../build/electron-v45.5.0-win32-x64.zip` 复用已验证的本地压缩包。其他机器正常构建时由 electron-builder 自动下载并验证运行时。

最终 exe 校验值见 GitHub Release 的 SHA256SUMS.txt。仅发布到 starsqvq/EchoTrace，未向 upstream 推送或创建合并请求。
