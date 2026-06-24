# Agent Memory Migrate

一个 CLI 工具，用于在项目之间迁移 Claude Code 的 agent 记忆、对话历史和会话转录数据。

当你将项目从一个目录移动到另一个目录时，Claude Code 在 `~/.claude/projects/` 下的内部数据仍然引用旧路径。本工具会重命名项目目录并**全面替换** JSONL 转录文件中的所有路径引用（包括子 agent 和 history.jsonl），确保 `claude -c` 在新位置无缝恢复所有会话。

## 特性

- **同时替换三种路径格式**：JSON 转义双反斜杠（`D:\\path`）、正斜杠（`D:/path`）、Claude 项目目录名（`D--path`）
- **覆盖子 Agent 转录**：递归扫描所有 `subagents/agent-*.jsonl` 文件
- **更新 history.jsonl**：同步更新会话历史记录
- **自动检测路径**：从 JSONL 转录的 `cwd` 字段提取真实项目路径
- **字节级替换**：完全避开编码和 shell 转义问题
- **预览模式**：执行前预览所有变更
- **备份支持**：迁移前创建带时间戳的备份
- **验证步骤**：迁移后扫描残留的旧路径引用
- **零依赖**：仅使用 Python 标准库，Python 3.8+ 即可运行

## 安装

### 预编译 EXE（Windows）
从 [releases 页面](../../releases) 下载 `agent-memory-migrate.exe`，直接运行 — 无需安装 Python。

### 从源码运行
```bash
git clone https://github.com/<your-username>/agent-memory-migrate.git
cd agent-memory-migrate
# 无需 pip install — 仅使用标准库
python migrate.py --help
```

### 自行打包 EXE
```bash
pip install pyinstaller
python build_exe.py
```

## 快速开始

```bash
# 列出所有可用项目
agent-memory-migrate --list

# 预览迁移（始终先执行此步骤）
agent-memory-migrate -s "D:\Old-Project" -t "E:\New-Project" --dry-run

# 执行迁移并备份
agent-memory-migrate -s "D:\Old-Project" -t "E:\New-Project" --backup --force
```

## 参数说明

```
agent-memory-migrate [-h] -s SOURCE -t TARGET [--dry-run] [--backup] [--force] [-v]

选项：
  -s, --source        源项目文件系统路径
  -t, --target        目标项目文件系统路径
  --source-name       直接指定源 Claude 项目名（如 D--Old-Project）
  --target-name       直接指定目标 Claude 项目名（如 E--New-Project）
  --list              列出所有 Claude 项目并退出
  --dry-run           预览变更，不实际执行
  --backup            迁移前备份源项目数据
  --force             强制覆盖已存在的目标项目
  --no-verify         跳过最终验证步骤
  -v, --verbose       详细输出
```

### 使用示例

```bash
# 通过文件系统路径
agent-memory-migrate -s "D:\GIS-Project\ChatShuangHu" -t "E:\Backup\ChatShuangHu" --dry-run

# 直接通过项目名
agent-memory-migrate --source-name "D--GIS-Project-ChatShuangHu" --target-name "E--Backup-ChatShuangHu" --force

# 迁移当前目录
agent-memory-migrate -s . -t "E:\New-Location" --backup --force
```

## 执行流程（按顺序）

1. **备份**（可选）：将源项目复制到 `~/.claude/backups/`
2. **重命名目录**：`projects/<旧名称>` → `projects/<新名称>`
3. **替换路径**：在所有 JSONL 文件中替换（主会话 + 子 agent）
4. **更新** `history.jsonl`
5. **验证**：确认无残留旧路径引用

## 三种被替换的路径格式

| 格式 | 示例 | 出现位置 |
|------|------|----------|
| 双反斜杠（JSON 转义） | `D:\\Projects\\foo` → `E:\\New\\bar` | `cwd` 字段 |
| 正斜杠 | `D:/Projects/foo` → `E:/New/bar` | 用户消息内容 |
| 项目目录名 | `D--Projects-foo` → `E--New-bar` | 压缩摘要引用 |

## 常见踩坑点

- **路径不匹配**：用户提供的路径可能与 JSONL 中记录的路径不完全一致（如大小写、尾斜杠差异）。工具会自动从转录的 `cwd` 字段检测真实路径
- **源项目未找到**：如果 `--source` 无法解析到已有项目目录，先用 `--list` 找到正确名称，再用 `--source-name` 指定
- **目标已存在**：使用 `--force` 覆盖，否则工具会报错退出
- **目录名必须先改**：必须在替换文件内容**之前**重命名项目目录，否则路径拼接会出错

## 迁移后

在目标项目目录中运行 `claude -c`，验证所有会话是否正常恢复。

## 许可证

MIT
