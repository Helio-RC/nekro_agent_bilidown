# Bilibili 下载插件 (nekro_agent_bilidown)

**作者:** Github: Helio-RC  
**版本:** 1.0.0

## 声明

软件均仅用于学习交流，请勿用于任何商业用途！
用户需自行承担使用本项目可能带来的所有风险，项目开发者不对因使用本项目所引发的任何法律纠纷、版权问题或其他损害承担责任。

## 简介

本插件为 Nekro Agent 提供 Bilibili 视频资源解析与下载能力。当 Agent 需要获取 Bilibili 视频内容、分析视频信息或下载视频文件时，可以调用此插件。插件支持多种视频格式（DASH、FLV、MP4）和清晰度选择（然而还没实现cookies登录，auto已经是最高画质了），并内置下载限流机制。
建议搭配:

- **[nekro_plugin_mcp_connect](https://github.com/zxjwzn/nekro_plugin_mcp_connect/)**：MCP 工具插件，对mcp服务进行转换。
- **[mcp-server-bilibili-js](https://github.com/iflow-mcp/acuvity-mcp-servers-registry/tree/main/mcp-server-bilibili-js/docker/)**：这是一个基于 Model Context Protocol (MCP) 的 B站视频搜索服务器。该服务器提供了简单的 API 接口，允许用户搜索 B站 的视频内容。。

## 何意谓

这个插件看似多此一举，但是如果学校只给用QQ，墙了B站，那也许就体现出价值了😁

## 功能

插件提供两个核心的沙箱方法，分别用于资源探测和视频下载。

### 沙箱方法: `probe`

- **类型**: `TOOL`
- **描述**: 探测B站资源信息，返回结构化媒体信息。
- **参数**:
  - `url` (str): B站视频/番剧/短链等URL
- **返回**: `dict`
  - 结构化媒体信息，包含资源类型、分集信息、可用清晰度等
  - 出错时返回：`{"error": str}`

### 沙箱方法: `download_video`

- **类型**: `TOOL`
- **描述**: 下载B站视频并自动发送到当前频道，支持音视频分片。所有下载文件存储在沙盒安全目录。
- **参数**:
  - `url` (str): B站视频/番剧/短链等URL(仅支持BV号)
  - `episode` (str, optional): 分集选择(current/all/1,2,3)，默认为"current"
  - `video_quality` (str, optional): 视频质量(auto/具体id)，默认为配置值
  - `audio_quality` (str, optional): 音频质量(auto/具体id)，默认为配置值
  - `video_codec` (str, optional): 视频编码(auto/具体id)，默认为配置值
  - `filename_template` (str, optional): 文件名模板，默认为配置值
- **返回**: `dict`
  - `{"success": bool, "file": str, "msg": str}` 或包含更多文件信息的字典

## 配置项

插件提供丰富的配置选项，可通过 Nekro Agent 管理界面进行配置：

| 配置项 | 类型 | 默认值 | 描述 |
| -------- | ------ | -------- | ------ |
| `filename_template` | str | `"{title}"` | 下载文件的命名模板，可用变量如`{title}`、`{bvid}`、`{index}`等 |
| `video_quality` | str | `"auto"` | 默认视频清晰度ID，如auto、127、120等 |
| `audio_quality` | str | `"auto"` | 默认音频清晰度ID，如auto、30280等 |
| `video_codec` | str | `"auto"` | 默认视频编码，如auto、avc、hevc、av1等 |
| `enable_limit` | bool | `true` | 是否启用下载次数限制 |
| `limit_mode` | str | `"both"` | 限流方式：仅每日('daily')、仅每时('hourly')、每日+每时('both') |
| `max_daily_downloads` | int | `10` | 每个频道每日允许的最大下载次数 |
| `max_hourly_downloads` | int | `3` | 每个频道每小时允许的最大下载次数 |
| `enable_merge_streams` | bool | `false` | 是否使用ffmpeg将DASH流的视频和音频合并为一个MP4文件再发送 |
| `enable_cleanup` | bool | `true` | 是否在下载完成后自动清理临时文件（m4a、m4s、mp4等） |

## 实现细节

该插件基于 Bilibili 官方 API 和 WBI 签名机制实现，支持以下功能：

### 支持的URL类型

- 普通视频：BV号、av号
- 番剧：ep号、ss号
- 短链：b23.tv、bili2233.cn

### 支持的流类型

1. **DASH流**：高质量音视频分离，支持多种清晰度和编码
   - 视频：H.264/AVC、H.265/HEVC、AV1
   - 音频：普通音频、杜比音效、FLAC无损
2. **FLV流**：传统流媒体格式
3. **MP4流**：直接下载的MP4文件

### 限流机制

- 基于频道的下载次数限制
- 支持每日和每小时限流
- 自动重置计数周期
- 使用KV存储持久化计数

### 文件处理

- 自动创建安全的下载目录
- 支持音视频合并（需要ffmpeg）
- 自动清理临时文件
- 安全的沙盒文件转发

### 错误处理

- 详细的日志记录
- 友好的错误信息返回
- 镜像下载失败自动重试
- 网络超时和API错误处理

## 可选技术依赖

- ffmpeg: 音视频合并（仅在启用合并时需要）

## 潜在风险

1. **自动清理风险**：插件默认启用自动清理功能（`enable_cleanup: true`），会在下载完成后自动删除临时文件（m4a、m4s、mp4等）。如需保留这些文件，请在配置中禁用此功能。请注意，清理操作不可逆，重要文件请及时备份。切勿将重要文件放入 `{nekro-agent数据文件夹}/sandboxes/{聊天频道}/downloads` 文件夹内，以免发生意外删除。
2. **账号被盗风险**：配置文件中`{B站登录凭证 SESSDATA}`字段内容泄露可能导致账号被盗！

## 注意事项

1. **API限制**：插件使用Bilibili公开API，可能受B站API频率限制
2. **版权保护**：仅限个人学习和研究使用，请遵守相关法律法规
3. **存储空间**：下载的文件存储在插件共享目录，请注意磁盘空间
4. **网络要求**：需要稳定的网络连接以下载视频文件
5. **自动清理风险**：插件默认启用自动清理功能（`enable_cleanup: true`），会在下载完成后自动删除临时文件（m4a、m4s、mp4等）。如需保留这些文件，请在配置中禁用此功能。请注意，清理操作不可逆，重要文件请及时备份。切勿将重要文件放入 `{nekro-agent数据文件夹}/sandboxes/{聊天频道}/downloads` 文件夹内，以免发生意外删除。
6. **ffmpeg依赖**：如需合并音视频流，需使用项目中Dockerfile构建带有ffmpeg的nekro-agent镜像（注意不是sandbox镜像！）

   ### Docker 镜像构建

    项目提供了 Dockerfile 用于构建包含 ffmpeg 的 Nekro Agent 镜像。构建命令如下：

    ```bash
    cd /Dockerfile/所在/位置
    docker build -t nekro-agent-ffmpeg:latest .
    ```

    **使用步骤：**
    1. 首先按照官方文档完成 Nekro Agent 的安装和配置
    2. 使用上述命令构建自定义镜像
    3. 修改 `docker-compose.yml` 文件，将镜像名称替换为 `nekro-agent-ffmpeg:latest`
    4. 重启容器使更改生效

    **示例 docker-compose.yml 修改：**

    ```yaml
    services:
      nekro-agent:
        # 修改前: image: kromiose/nekro-agent:latest
        image: nekro-agent-ffmpeg:latest  # 修改后
        # ... 其他配置保持不变
    ```

## 灵感来源

本插件的开发受到了该项目的启发：

- **[bili-downloader-agent](https://github.com/tiderzheng/bili-downloader-agent/)**：一个面向 Codex 的 B 站下载技能仓库，提供稳定的命令行工作流。

## 使用Vibe_Coding！且不保证长期更新

## 许可证

本项目基于 MIT 许可证开源。
