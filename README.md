# 飞书 AI回复 灵动岛

在 Mac 屏幕顶部查看飞书提问的答案、出处和可复制的回复草稿。

[快速开始](#快速开始) · [产品功能](#产品功能) · [AI 配置指南](AI配置指南.md)

<p align="center">
  <img src="assets/readme/01-overview.webp" width="520" alt="飞书私聊收到差旅报销问题后，Mac 灵动岛显示摘要、文档出处和复制回复按钮">
</p>

<details>
<summary>查看更多产品图：交互状态、回复出处和数据流</summary>

<p align="center">
  <img src="assets/readme/02-interaction.webp" width="640" alt="灵动岛的四种状态：收起、检索中、摘要卡片和完整问答">
</p>

<p align="center">
  <img src="assets/readme/03-reply-and-sources.webp" width="640" alt="差旅报销示例的详细结论、回复草稿，以及文档、飞书消息和本地文件出处">
</p>

<p align="center">
  <img src="assets/readme/04-data-flow.webp" width="640" alt="飞书聊天、云文档和可选本地目录经检索后，由所选模型生成摘要、回复草稿和出处">
</p>

</details>

## 快速开始

### 安装 macOS App

1. 从 [GitHub Releases](https://github.com/CHARLIEVA/feishu-ai-reply-island/releases) 下载适用于 Apple Silicon 的 DMG，需要 macOS 13 或更高版本。
2. 打开 DMG，把 `FeishuKnowledgeOverlay.app` 拖到「应用程序」，再双击打开。首次启动会显示设置窗口。
3. 在「模型与密钥」配置 OpenAI API 或本机 Codex CLI。要连接飞书，先安装并登录 `lark-cli`，再在「飞书监听」设置群聊和人员范围。

安装包包含运行所需的 Python 后端。飞书与 Codex 登录方式见 [AI 配置指南](AI配置指南.md)。关闭窗口后，可从 Mac 顶部菜单栏的 `✦` 重新打开设置。

### 从源码运行

在 macOS 13 或更高版本安装 Python 3.10+ 和 Xcode Command Line Tools，再运行：

```sh
git clone https://github.com/CHARLIEVA/feishu-ai-reply-island.git
cd feishu-ai-reply-island
./start.command
```

开发时从最新的 `main` 创建分支，验证后提交 PR 到 `main`。`v0.1.0` 标记首个安装包版本。

## 产品功能

- **自动弹出**　可指定或排除群聊与人员，单独管理私聊。符合条件的新提问或 `@你` 消息会触发检索。
- **带出处的草稿**　检索飞书消息、云文档和可选的本地目录。看完摘要后，可以打开原文核对，再复制回复草稿。
- **随时手动查**　在菜单栏的 `✦` 菜单打开桌面控制台，设置模型、监听范围和灵动岛显示方式。

| 快捷键 | 操作 |
| --- | --- |
| `⌥⇧K` | 查询剪贴板内容 |
| `⌥⇧J` | 展开或收起手动问答 |

## 数据与权限

飞书检索使用你自己的账号权限。本地目录由你显式配置，默认列表为空。生成回复时，提问和检索到的相关片段会交给所选模型服务处理。应用把查询记录保存在 `~/.config/feishu-knowledge-assistant/`，回复由你复制和发送。
