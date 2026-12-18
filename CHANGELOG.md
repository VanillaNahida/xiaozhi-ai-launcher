# 更新日志

## [v0.3.5] (最新版本)

feat: 重构 MySQL 初始化流程并新增向导界面

- 新增 MySQL 初始化向导，支持备份现有实例后重新初始化，更新工具描述和按钮逻辑。重构初始化核心逻辑，分离配置检查、数据
库创建和文件备份发布步骤，添加初始化状态判断函数。更新启动流程和迁移逻辑，处理新的初始化标记和配置路径，完善文档说明，补充相关测试用例。

## [v0.3.4]

### 改进

- 废弃旧版终端「更新一键包」流程及原一键包仓库的单独更新。「更新一键包」改为手动操作：从设置中选择的下载源获取当前仓库 `main` 分支完整 ZIP，使用与桌面端更新相同的进度窗口热更新替换仓库跟踪的全部文件（含 `scripts/`、文档、测试与打包脚本），保留 `runtime/`、`src/`、`data/` 等本地目录与用户数据，并重启控制端。桌面端「检查更新」保持原有标签检查和桌面文件更新方式不变。

## [v0.3.3] - 2026-12-16

### 新增

- 新增 AI 分析页面，提供一键复制排障提示语功能，支持选择排查范围，关联日志目录与排障指南。同时新增日志管理模块，实现服务日志的收集、脱敏、轮转保存，将日志事件与错误信息关联到启动器，完善进程管理的日志输出绑定，更新 .gitignore 排除日志目录，在 README 中补充 AI 分析功能说明与排障指引。

- 设置中新增「管理前端」板块，提供「修复依赖」按钮。前端依赖损坏或缺失时，可停止管理前端后一键重新安装 `src/main/manager-web/node_modules`。修复时会检查内置 Node.js 和 npm，进度显示在终端，完成后提示可以启动管理前端。

### 改进

- 管理前端运行或一键启动进行中时不允许修复依赖，并给出提示。

## [v0.3.2] - 2026-12-16

### 新增

- 终端重构为独立的 Console 组件，支持彩色日志输出、点击直接输入、回车提交、上下键浏览历史，并保留标签拖动排序与每页 5000 个文本块的上限。
- 新增「关于」页面，可查看版本、内嵌字体与作者信息，并检查更新；作者头像与签名缓存在 `data` 目录。
- 设置中新增关闭窗口时退出确认的选项。
- 设置中新增创建 Windows 快捷方式功能。
- 优化小智服务端更新流程与交互。

### 修复

- 修复终端输入与历史浏览中的若干问题。

## [v0.3.1] - 2026-12-16

### 新增

- 迁移向导支持选择 `archive/legacy-*` 与 `backup/legacy-*` 归档进行迁移，不再局限于旧包根目录。

## [v0.3.0] - 2026-12-16

### 新增

- 可视化更新器流程：替换程序就绪后通知主程序退出，再执行文件替换。
- 更新进度界面新增文件替换进度展示。

### 改进

- 重构更新进度显示，进度与日志展示更清晰。

## [v0.2.0] - 2026-12-16

### 新增

- 首个正式版本：基于 PySide6 与 QFluentWidgets 的 Windows 桌面端，提供一键启停服务、多标签终端、配置与工具、设置与更新、迁移向导等能力。
- 终端字号支持在 9–28 px 之间调整，默认 12 px。
- 启动时默认静默检查 CNB 更新，也可切换为 GitHub 源。
- 发布流程支持校验版本与归档后，将更新发布至 GitHub Releases 与 CNB OCI。

### 移除

- 移除旧的 `version.json` 版本号文件，统一使用 `VERSION`。

[Unreleased]: https://github.com/VanillaNahida/xiaozhi-ai-launcher/compare/v0.3.3...HEAD
[v0.3.3]: https://github.com/VanillaNahida/xiaozhi-ai-launcher/releases/tag/v0.3.3
[v0.3.2]: https://github.com/VanillaNahida/xiaozhi-ai-launcher/releases/tag/v0.3.2
[v0.3.1]: https://github.com/VanillaNahida/xiaozhi-ai-launcher/releases/tag/v0.3.1
[v0.3.0]: https://github.com/VanillaNahida/xiaozhi-ai-launcher/releases/tag/v0.3.0
[v0.2.0]: https://github.com/VanillaNahida/xiaozhi-ai-launcher/releases/tag/v0.2.0
