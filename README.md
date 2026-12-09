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

**环境要求**　macOS 13+、Python 3.10+、Xcode Command Line Tools。飞书使用已登录个人账号的 `lark-cli`，模型可选 OpenAI API 或已登录的 Codex CLI。

```sh
git clone https://github.com/CHARLIEVA/feishu-ai-reply-island.git
cd feishu-ai-reply-island
```

第一次安装可以把目录交给 Codex、Claude Code 或其他 AI 编程工具，并告诉它：

> 请按《AI 配置指南》检查本机依赖，帮我用自己的飞书账号和模型配置并启动灵动岛。

依赖和账号就绪后，运行：

```sh
./start.command
```

首次启动会在当前 Mac 上编译 Swift 应用。也可以按 [AI 配置指南](AI配置指南.md) 手动设置。

## 产品功能

- **自动弹出**　轮询最近活跃的私聊和群聊。符合条件的新提问或 `@你` 消息会触发检索。
- **带出处的草稿**　检索飞书消息、云文档和可选的本地目录。看完摘要后，可以打开原文核对，再复制回复草稿。
- **随时手动查**　在菜单栏的 `✦` 菜单切换模型、开关自动监听，或打开本机控制台。

| 快捷键 | 操作 |
| --- | --- |
| `⌥⇧K` | 查询剪贴板内容 |
| `⌥⇧J` | 展开或收起手动问答 |

## 数据与权限

飞书检索使用你自己的账号权限。本地目录由你显式配置，默认列表为空。生成回复时，提问和检索到的相关片段会交给所选模型服务处理。应用把查询记录保存在 `~/.config/feishu-knowledge-assistant/`，回复由你复制和发送。
