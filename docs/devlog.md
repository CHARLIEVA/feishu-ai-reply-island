# 开发记录

## 2026-12-09

- 将桌面控制台、名单筛选和灵动岛交互同步到公开仓库的 `main` 基线。沿用公开版本的测试示例和本地目录默认值。
- `build_macos_dmg.sh` 生成带 Python 后端的 macOS DMG。`VERSION` 同时用于安装文件名与 App 版本。
- `python3 -m unittest discover -s tests -v` 通过 8 项测试。使用 Developer ID 签名并校验 DMG 和 App。
- 安装验证从 DMG 复制 App 到独立目录并直接启动，使用内置后端保存和回读测试名单。App 入口最低系统版本为 macOS 13，随包 Python 支持 macOS 11 或以上。
- 在灵动岛的模型标签右侧新增设置齿轮，点击会打开桌面设置窗口。通过 macOS 构建、原生点击、键盘激活及长模型名布局检查。
