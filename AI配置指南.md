# 配置飞书 AI回复 灵动岛

## 1. 检查本机依赖

DMG 安装的 App 自带 Python。使用飞书功能需要安装 `lark-cli`，从源码运行时还需检查 Python 和 Swift。

```sh
python3 --version
command -v swiftc
command -v lark-cli
```

从源码运行需要 Python 3.10 或以上版本。找不到 `swiftc` 时，运行 `xcode-select --install` 并完成安装。

## 2. 登录自己的飞书账号

使用 `lark-cli auth status` 检查个人身份。需要登录时先运行 `lark-cli auth login --help` 查看本机版本的登录参数，再由使用者在飞书授权页面完成登录。仅授权会话和消息读取、消息与云文档搜索、文档正文读取。

最小读取检查可以用：

```sh
lark-cli im +chat-list --as user --types p2p,group --sort active_time --page-size 1 --format json
```

确认命令返回成功和个人身份。授权信息与会话列表留在使用者的终端。

## 3. 选择模型

在桌面控制台打开「模型与密钥」。

- **OpenAI API** 输入 API 地址、模型 ID 和 Key，测试通过后保存。Key 保存在 macOS 钥匙串。自定义端点需支持 Responses API 和 JSON Schema。
- **Codex CLI** 使用已安装并登录的本机 Codex。需要时指定模型，留空使用 CLI 默认值。

## 4. 启动并试用

在「应用程序」双击已安装的 App。从源码运行时执行 `./start.command`，再从菜单栏的 ✦ 打开控制台。

在控制台或按 `⌥⇧J` 输入一条你已有权限查询的测试问题。找到资料后，卡片会显示摘要、出处和可复制的回复。也可以复制一条消息，再按 `⌥⇧K` 查询。

自动监听可从菜单栏开关。要检查监听，先确认它已启动，再给自己发送一条测试问题。

## 5. 可选配置

配置文件为 `~/.config/feishu-knowledge-assistant/config.json`。按需要在现有配置中加入键值：

| 键 | 用途 |
| --- | --- |
| `local_roots` | 可检索的本地目录列表，默认 `[]` |
| `custom_synonyms` | 搜索同义词，例如 `{"报销": ["费用报销", "差旅报销"]}` |
| `poll_interval_seconds` | 飞书消息轮询间隔，默认 3 秒 |
| `exclude_chat_ids` | 跳过的飞书会话 ID 列表 |
