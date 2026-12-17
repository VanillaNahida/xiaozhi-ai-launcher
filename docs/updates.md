# 桌面端更新

桌面端从 [CNB](https://cnb.cool/VanillaNahida/xiaozhi-ai-launcher) 或 [GitHub](https://github.com/VanillaNahida/xiaozhi-ai-launcher) 拉取公开标签，默认使用 CNB。更新仅管理项目根目录的 `main.py`、`app/`、`updates/`、`VERSION`、`requirements.txt` 和 `Start.bat`。其中两个目录会整体替换，开发时请先保存本地修改。

`runtime/`、`src/`、`scripts/`、`data/` 和一键包的 `version.json` 保留原样。桌面端更新不会自动升级 Python 依赖、服务端源码或数据库。

「更新一键包」是单独的手动操作，不会由自动检查或桌面端更新触发：它从设置中选择的下载源获取当前仓库 `main` 分支完整 ZIP，使用与桌面端更新相同的进度窗口热替换仓库跟踪的全部文件（含 `scripts/`、`docs/`、`tests/`、`packaging/` 等），并保留 `runtime/`、`src/`、`data/`、`logs/`、`backup/`、`archive/` 等本地目录与用户数据。旧版终端维护流程及原一键包仓库的单独更新已废弃。

## 配置 GitHub Actions

在 CNB 创建空的公开仓库 `VanillaNahida/xiaozhi-ai-launcher`，不要初始化 README。在 [GitHub Actions Secrets](https://github.com/VanillaNahida/xiaozhi-ai-launcher/settings/secrets/actions) 添加可推送代码和管理 Release 的 `CNB_TOKEN`。Git 用户名不是 `cnb` 时再设置 `CNB_USERNAME`。

进入 [Sync to CNB](https://github.com/VanillaNahida/xiaozhi-ai-launcher/actions/workflows/sync-to-cnb.yml) 手动运行一次。留空标签同步分支、标签并生成 GitHub 构件。填写已存在的正式版标签还会发布对应 CNB Release。未设置令牌时仅打包，不会访问 CNB。

每次推送和每天北京时间 11:17 同步所有分支和标签。同步不强推、不删除 CNB 独有的引用。如两端历史分叉，请先合并处理。普通推送的仓库 ZIP 在 GitHub Actions 保留 14 天。正式标签推送、发布或编辑 GitHub Release 时，会在 CNB 创建或更新版本说明，覆盖同名 ZIP 和 SHA-256 文件。ZIP 包含该提交的全部 Git 跟踪文件，不含被忽略的本地运行环境、服务端源码及用户数据。

## 发布新版本

在 [Release 工作流](https://github.com/VanillaNahida/xiaozhi-ai-launcher/actions/workflows/release.yml) 点击 **Run workflow**，选择 main，填写与该提交的 VERSION 一致的标签，例如 v0.2.1。可填写更新说明，也可提交根目录 CHANGELOG.md。两者都没有时，新版本使用 GitHub 自动生成的说明。

工作流打包该提交的所有跟踪文件，通过桌面端解压校验后创建 GitHub Release，并上传 ZIP、SHA-256 和 CHANGELOG.md。标签已存在时必须指向同一提交。若同步失败，可在原运行记录中重跑失败的任务。请勿移动已经发布的版本标签。

工作流复用现有 CNB 同步任务。请确保 CNB_TOKEN 还具有推送和拉取 OCI 制品的权限。可在 CNB 仓库的「制品 → OCI」查看 launcher，各版本使用独立标签。上传后工作流会拉回 ZIP 和校验文件，与 GitHub 发布的原文件逐字节比对。也可以使用 ORAS 下载，例如：

```sh
oras pull oci.cnb.cool/vanillanahida/xiaozhi-ai-launcher/launcher:v0.2.1
```

默认每次启动在后台检查。仅当远端正式版本更高时提示。发布时可将更新说明写入对应标签的 GitHub Release 正文或仓库根目录的 `CHANGELOG.md`。客户端按所选源依次读取同标签的 CHANGELOG.md 附件、Release 正文和仓库文件，无法获取时尝试另一来源。下载始终使用所选源的对应标签 ZIP。

确认更新后，控制端先启动独立更新窗口，收到窗口就绪信号才停止服务并退出。更新器预先将替换和回滚代码、字体及图标加载到内存。下载时显示网络速度和进度，若没有 Content-Length 则显示已下载大小和动态进度条。校验通过后，第二条进度条显示六个更新目标的替换进度，直到新版启动确认。下载失败可以返回当前版本。

1. 将根目录 `VERSION` 改为三段数字，例如 `0.2.1`。保持桌面端兼容已发布的 Python 运行环境。
2. 在项目根目录运行 `.\runtime\conda_env\python.exe -m unittest discover -s tests -p test_updates.py -v`，并验证 `Start.bat` 能打开主窗口。
3. 将修改推送至 GitHub 的 main 分支，再手动运行 Release 工作流。请勿将本地配置、数据库、密钥或大型运行环境提交到源码仓库。
4. 用旧版本在设置页分别选择两个来源检查更新。确认重启后的版本号与发布标签一致。

两个平台均直接使用标签对应的源码 ZIP，无需额外上传 Release 附件。下载通过 HTTPS 完成，依赖仓库及其标签的可信度，没有单独的发布签名。请限制仓库写入和标签管理权限。

## 代码职责

- `updates/sources.py` 通过 Git Smart HTTP 读取公开标签。对 `v1.2.3` 或 `1.2.3` 逐段按数字比较，选择大于本地版本的最大正式版，忽略预发布标签、分支和附注标签的解引用记录。
- `updates/install.py` 将源码 ZIP 下载到与程序同一磁盘的 `.xiaozhi-update-*/` 临时目录。兼容 CNB 平铺文件与 GitHub 多一层目录的归档，校验 ZIP、路径、文件大小、必需文件、Python 语法和 `VERSION`。桌面端更新只解压六个目标；手动「更新一键包」的完整模式会解压仓库全部文件并跳过受保护的本地目录。下载上限为 512 MiB，解压出的仓库文件上限为 256 MiB。
- `updates/progress.py` 使用已载入的 `updates/replacer.py`，不执行下载包中的替换脚本。最多等待旧进程退出 60 秒，随后逐项将原文件移入 `previous/`，将新文件从 `candidate/` 移入根目录，再用内置 Python 重启 `main.py`。手动整仓库更新会替换仓库跟踪的全部顶层文件，并在新窗口确认启动后清理备份。
- 新窗口调用 `updates.confirm_startup()` 后，更新器清理临时目录。若替换出错或新进程在确认前退出，更新器会尝试还原原文件并重启旧版。旧版可通过 `updates.RECOVERED` 判断已发生回滚。

## 故障处理

如果检查时出现 HTTP 401、403 或 404，请确认仓库可匿名访问，且目标标签已同步。下载阶段失败不会替换当前文件。

安装记录位于项目根目录的 `desktop-update.log`。如果新进程运行 90 秒仍未确认启动，更新器会保留备份，避免覆盖运行中的程序。遇到此类超时、异常断电或还原失败时，先退出全部桌面端进程，再按日志找到临时目录。将 `previous/` 中仍保留的项目逐一恢复到根目录同名位置，保留其他目录和数据，随后重新打开 `Start.bat`。
