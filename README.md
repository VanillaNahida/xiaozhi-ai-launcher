# 小智 AI Desktop

全模块一键包的 Windows 桌面端。基于 PySide6 和 QFluentWidgets，直接使用随包提供的 Python 3.10 运行。原全模块一键包已停止维护，服务端来自 [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)。

服务列表及终端中的 MySQL、Redis、Vue 和 Java 图标来自 [Devicon v2.17.0](https://github.com/devicons/devicon/tree/v2.17.0/icons)，随包附带[许可文件](app/assets/devicon-LICENSE.txt)。

## 首次启动

1. 将完整一键包解压到可写的英文路径，例如 `D:\Xiaozhi`。原运行环境的 asyncio 模块会检查路径，含中文的路径可能导致服务提前退出。
2. 双击带小智图标的 **XiaozhiDesktop.exe**。它调用同目录的 `Start.bat`，使用 `runtime\conda_env\pythonw.exe` 运行源码。缺少依赖时会尝试联网安装。遇到问题可直接运行 `Start.bat` 查看输出。
3. 首次打开时可选择旧版全模块一键包根目录迁移，或点击「全新使用」。稍后也可在「配置与工具」重新迁移。
4. 在「服务概览」点击 **一键启动**。首次初始化 MySQL 会先请求确认。生成的连接凭据写入本地 `MySQL密码.txt` 和管理 API 配置，请勿分享。首次启动不会自动覆盖已有实例。若要重建，请停止所有服务和终端，在「配置与工具 → 初始化 MySQL」核对目录并勾选确认。旧实例内的**全部数据库**和相关配置会移到 `backup/mysql-*`，新库需重新注册账号并配置服务器密钥。
5. 等待管理服务启动。每次启动管理前端都会先运行 `npm install`，安装成功后再启动智控台。首次安装、补齐缺失的依赖和获取 Maven 依赖需要联网。若尚未设置密钥，应用会打开智控台和密钥向导。注册或登录后，在智控台获取 `server.secret`，完成向导并关闭它，应用会继续启动小智 AI。

如果管理前端报告找不到 `npm-cli.js`，启动时会自动尝试下载并校验内置 Node.js 和 npm。若前端依赖损坏，请停止管理前端，在「设置与更新 → 管理前端」点击 **修复依赖**。工具会重新安装 `src/main/manager-web/node_modules`，进度显示在终端。修复完成后再启动管理前端即可。

## 从命令行版迁移

先关闭旧版服务、命令行和本机 MySQL、Redis，选择旧包根目录或完整的 `archive/legacy-*`、`backup/legacy-*` 归档，核对向导摘要再开始。仅选择可信来源。原目录保留，目标同名文件和数据目录会整体替换，迁移前的配置副本放在 `archive/migration-*`。配置副本不含完整运行环境。备份可能包含凭据，请妥善保管。

向导会检查旧包根目录 `data/` 的初始化标记、数据库文件和 Redis 持久化文件，并核对管理 API 连接和语音服务密钥配置。无需保留旧版启动脚本。向导迁移语音配置和数据、服务密钥、智控台配置、Redis 快照及同版本 MySQL 8.4.7 的 `data/mysql`。MySQL 的 datadir 会改指新位置。没有数据库时只迁移配置，不会恢复智控台账号与历史数据。外置数据库、自定义绝对路径、模型、音乐和插件代码需要单独处理。

如果依赖下载超过等待时间，正在运行的进程会保留。查看终端，待依赖就绪后再次点击一键启动即可。首页的运行数量表示本应用管理的服务进程数，端口开始监听后仍可能需要等待应用初始化。

默认关闭主窗口会保留后台进程。在「设置与更新」关闭「关闭时最小化到托盘」后，关闭窗口时确认即可停止服务并退出。再次双击启动入口会恢复已有窗口，也可点击托盘图标。完全退出时使用托盘菜单「停止服务并退出」。数据库尝试正常关停，超时后会强制结束本应用启动的进程树。请避免在写入数据或维护时中断操作。

## 操作入口

| 页面 | 用途 |
| --- | --- |
| 服务概览 | 一键启停、单独控制、打开 [智控台](http://127.0.0.1:8001) |
| 终端 | 查看彩色日志，点击终端直接输入，回车发送，上下键浏览历史，拖动标签排序。Ctrl+W 关闭，Ctrl+Tab 切换。每页最多保留 5000 个文本块，不支持全屏交互程序 |
| AI 分析 | [复制排障提示语](#用-ai-排查报错)，让 AI 工具查看本机日志并定位故障 |
| 配置与工具 | [原 10 个 BAT 的入口与维护说明](docs/tools.md)，包括服务器密钥、数据库、测试、环境和依赖更新 |
| 关于 | 查看版本、内嵌字体和作者信息，检查更新。作者头像和签名缓存在 data 目录。 |
| 设置与更新 | 默认启动时静默检查 CNB，也可选 GitHub。发现新版后显示[更新说明](docs/updates.md)，确认才下载安装。终端字号可在 9–28 px 之间调整，默认 12 px |

## 用 AI 排查报错

在左侧「AI 分析」复制一键包路径，用 Codex、Claude Code、TRAE 或 WorkBuddy 打开这个文件夹。保留「自动定位」或选择出错的服务，点击「一键复制提示语」，粘贴到 AI 对话框发送。Agent 会按项目内的 [排障 Skill](app/skills/xiaozhi-diagnose/SKILL.md) 查找日志，给出原因和验证步骤。无需单独安装 Skill。

启动器在根目录 `logs/` 下追加启动时间线、五个服务及初始化、密钥向导和前端修复的终端输出。每个文件约 5 MiB 后轮转，保留上一份 `.log.1`。提示语只包含目录路径、版本和排查指引。日志会遮盖部分常见凭据，仍可能包含个人信息。请使用信任的 AI 工具，分发一键包时排除 `logs/`。

## 目录与分发

| 路径 | 作用 |
| --- | --- |
| Start.bat、main.py | Windows 启动入口和 Qt 主事件循环 |
| XiaozhiDesktop.exe、app/assets/ | 轻量启动器和图标。更换原图后运行 `packaging\build_launcher.ps1` 重建 ICO 和启动器 |
| app/instance.py | 单实例锁及窗口唤醒 |
| app/ui/ | 首页、终端、配置、设置和托盘 |
| app/services/ | 命令定义、环境变量、进程生命周期、启动顺序、维护脚本 |
| updates/、VERSION | 桌面端标签检查、源码包验证、独立替换程序和版本号 |
| scripts/、version.json | 全模块一键包的配置向导、资源和原包版本 |
| src/main/ | 智控台、管理 API、小智服务端、数字人测试页等服务源码 |
| runtime/ | 内置 Python、MySQL、Redis、JDK、Maven、Node.js、Git、FFmpeg |
| data/、backup/ | 本机数据库、初始化状态和维护备份 |
| tests/、docs/、packaging/ | 测试、说明和生成桌面源码归档的工具 |

**首次分发**使用干净的完整目录，包含桌面源码、`scripts/`、`version.json`、`runtime/`、`src/`。桌面端会自动建立 `data/`。请使用未配置个人凭据的服务端，勿打包运行过的数据库、配置密钥、密码文件、缓存或备份。Git 仓库和桌面源码 ZIP 均不包含 `runtime/`、`src/`。单独下载桌面源码时，需在根目录配齐这两个文件夹。

**后续桌面更新**直接从 CNB 或 GitHub 获取正式 Tag 的仓库 ZIP，只替换桌面代码、启动文件、依赖清单和 VERSION。服务端更新位于「配置与工具」。不要在应用的 `app/` 或 `updates/` 中保存个人数据。

手动「更新一键包」位于「配置与工具」，会从设置中选择的下载源获取当前仓库 `main` 分支完整 ZIP 并热替换仓库跟踪的全部文件，保留 `runtime/`、`src/`、`data/` 等本地目录与用户数据并重启控制端。旧版终端更新入口及原一键包仓库的单独更新已废弃，自动检查和桌面端更新不会触发整仓库替换。

## 开发和验证

在项目根目录运行以下 PowerShell 命令。原包内置 asyncio 的署名横幅可能出现在测试输出中。

```powershell
.\runtime\conda_env\python.exe main.py
.\runtime\conda_env\python.exe -m unittest discover -s tests
.\runtime\conda_env\python.exe -m tests.smoke_window
.\runtime\conda_env\python.exe packaging\source_zip.py
```

窗口测试会短暂显示应用，验证第二个进程能唤醒已有窗口，并在 `.preview/` 中生成页面截图。最后一条命令生成供本地交付使用的桌面源码归档，在线更新无需上传这个文件。
