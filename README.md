# Ideaflow

## 简介

IdeaFlow  是一个基于 DeerFlow 改造的内容创作 Agent 项目。它保留 DeerFlow 原有的研究、规划、多工具调用和多 Agent 协作能力，并在此基础上增加图片生成、视频生成、视频编辑、资产库、媒体任务和知识库检索等能力，让 Agent 更适合短视频、图文内容、脚本策划和素材复用场景。

这个项目的核心目标是把“会调用工具的 Agent”进一步变成“能参与创作流程的 Agent”：它不仅能生成单个图片或视频，还能读取已有资产、检索创意资料、生成分镜素材、编辑已有视频，并把多个片段合并成完整内容。

## 环境要求

| 依赖 | 说明 |
| --- | --- |
| Python 3.12+ | DeerFlow 后端和 Agent Runtime 依赖 |
| Node.js 22+ | 前端开发环境依赖 |
| pnpm / Corepack | 前端包管理工具，推荐使用 `corepack pnpm` |
| uv | Python 依赖和虚拟环境管理工具 |
| ffmpeg | 用于本地视频合并、转码等媒体处理能力 |
| 大模型 API Key | 支持 OpenAI Compatible / OpenAI Responses / Anthropic Messages 协议 |
| ToApis API Key | 用于图片生成、视频生成、视频编辑和媒体上传 |
| FastGPT 配置 | 可选，用于外部知识库检索和文档入库 |


## 部署方式

这个项目不是纯 Python 项目，单独一个 `requirements.txt` 只能解决后端依赖，不能完整部署整个应用。完整运行需要同时准备后端、前端和外部服务配置。

| 部分 | 作用 | 依赖 |
| --- | --- | --- |
| 后端 | DeerFlow Gateway、Agent Runtime、工具调用、媒体任务 | Python 3.12+、uv 或 pip、ffmpeg |
| 前端 | 聊天界面、资产库、配置页、媒体任务卡片 | Node.js 22+、pnpm/Corepack |
| 外部服务 | 大模型、ToApis、FastGPT | 对应平台的 API Key 和配置 |

### 方式一：一键本地体验

适合第一次试用、本地演示和开源用户快速跑起来。克隆项目后，在项目根目录执行：

Windows PowerShell：

```powershell
.\setup.ps1
```

Linux / macOS：

```bash
bash setup.sh
```

脚本会自动完成：

| 步骤 | 说明 |
| --- | --- |
| 安装/检查 uv | 如果本机没有 `uv`，脚本会尝试通过 Python 安装 |
| 创建后端环境 | 在 `backend/.venv` 中创建独立 Python 环境 |
| 安装后端依赖 | 基于 `backend/pyproject.toml` 和 `backend/uv.lock` 安装 |
| 安装前端依赖 | 使用 `corepack pnpm install --frozen-lockfile` 安装 |
| 生成配置文件 | 从 `.env.example`、`config.example.yaml`、`frontend/.env.example` 复制本地配置 |
| 检查 ffmpeg | 如果本机没有 `ffmpeg`，会给出提示 |

安装完成后，先填写 `.env` 和 `config.yaml`，至少配置大模型和 ToApis。然后启动后端：

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload
```

启动前端：

```powershell
cd frontend
corepack pnpm dev
```

### 方式二：手动开发启动

如果你要二次开发，建议使用手动方式，方便分别调试后端工具和前端页面。

后端依赖安装：

```powershell
cd backend
uv sync
```

前端依赖安装：

```powershell
cd frontend
corepack pnpm install --frozen-lockfile
```

启动后端：

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload
```

启动前端：

```powershell
cd frontend
corepack pnpm dev
```


## 快速开始

如果你已经完成依赖安装和配置，可以分别启动后端和前端。

启动后端：

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload
```

启动前端：

```powershell
cd frontend
corepack pnpm dev
```

前端访问地址以终端输出为准，通常是本地开发服务器地址。首次运行前，建议先完成下方部署步骤；原版 DeerFlow 文档已保留为 `README_deerflow_upstream.md`，可作为进阶参考。






## 基于 DeerFlow 的创作 Agent 工具扩展

本项目在 DeerFlow 的研究、规划、工具调用能力基础上，重点补充了面向内容创作的图片、视频、资产库和知识库工具。目标不是只把视频生成接口接进来，而是让 Agent 能围绕“素材管理 - 创意检索 - 图片生成 - 视频生成 - 视频编辑 - 分镜合并”形成一条更完整的创作工作流。

### 工具总览

| 工具 | 功能 | 适用场景 | 当前适配与说明 |
| --- | --- | --- | --- |
| 文生视频 (`generate_video`) | 纯文本提示词直接生成视频 | 全新场景创作、短视频分镜、概念视频草案 | 当前适配 ToApis 的 `seedance-2-mini`；支持秒数、清晰度、比例等参数校验 |
| 参考图生视频 (`generate_video_from_reference_image`) | 用一张图作为角色/风格/场景参考，不锁首帧 | 保持形象或场景一致性，但画面可以自由运镜 | 当前适配 ToApis 的 `seedance-2-mini`；支持资产库、本地文件或公网 URL 图片，非公网图片会自动上传到 ToApis |
| 首帧生视频 (`generate_video_from_first_frame`) | 锁定图片为视频的第一帧，从这张图开始动起来 | 静态图"活起来"，比如海报变动态画面 | 当前适配 ToApis 的 `seedance-2-mini`；首帧图支持资产库、本地文件或公网 URL，非公网图片会自动上传到 ToApis |
| 视频编辑 (`edit_video`) | 对已有视频做局部修改/重绘 | 修改某个镜头、换背景、改动作、基于已有视频做二创 | 当前适配 ToApis 的 `wan2.6-flash`；本地/资产库视频会自动上传到 ToApis 后再编辑 |
| 故事板合并 (`merge_storyboard_videos`) | 把多个分镜片段按顺序合并成一条完整视频（本地 ffmpeg） | 可以用来把分段的视频合成完整的视频 | 需要本地 ffmpeg；适合多个镜头生成后做粗剪和拼接 |
| 文生图 (`generate_image`) | 根据文本提示词生成图片，并保存为可预览的媒体文件 | 封面、海报、缩略图、角色概念图、场景图、分镜参考图 | 支持按项目配置接入图片生成接口；当提示词、数量、尺寸等信息不完整时，由 Agent 先向用户确认 |
| 资产参考图生图 (`generate_image_from_assets`) | 使用资产库里的图片作为参考，生成新的图片 | 基于已有角色、产品、场景做变体图、封面图或分镜图 | 需要先从资产库选择参考素材；参考素材不明确或生成参数存在风险时，由 Agent 先向用户确认 |
| 资产库列表 (`list_asset_library`) | 列出当前用户资产库里的图片/视频素材 | 用户说“用资产库素材”，但还没有指定具体素材时 | 支持按图片、视频、分类过滤，返回素材 ID、名称和描述摘要 |
| 资产库搜索 (`search_asset_library`) | 按关键词、类型、分类、标签搜索素材 | 查找角色图、场景图、产品素材、可编辑视频素材 | 返回资产元数据和描述，不直接加载大文件 |
| 资产库加载 (`load_asset_from_library`) | 加载指定资产的详细信息，图片可作为视觉参考注入上下文 | 已经确定要使用某个 `asset_id` 时 | 图片适合后续生图/生视频；视频适合后续视频编辑或分镜合并 |
| 媒体任务状态 (`check_media_job_status`) | 按需查询异步图片/视频生成任务的状态和结果 | 用户询问任务是否完成、为什么失败、生成结果在哪里时 | 工具只在需要回答状态问题时调用；前端媒体任务卡会直接轮询后端接口，不会消耗大模型 token |
| FastGPT 知识库列表 (`list_configured_knowledge_bases`) | 列出已配置的 FastGPT 知识库连接 | 不确定应该查询哪个知识库时 | 防止 Agent 乱填知识库 ID，适合多知识库项目 |
| FastGPT 知识库检索 (`search_fastgpt_knowledge`) | 从已连接的 FastGPT 知识库检索内容片段 | 查询创意案例、脚本库、爆款参考、项目资料、品牌规范 | 适合“先查资料再创作”的工作流 |
| FastGPT 文档入库 (`upload_fastgpt_knowledge`) | 将 `.md` / `.txt` 文档上传到 FastGPT 知识库 | 把拆解报告、脚本模板、案例总结沉淀为知识 | 需要用户确认；目前主要面向轻量文本资料入库 |

### 配套模块

| 模块 | 作用 | 适用场景 |
| --- | --- | --- |
| 资产库模块 | 按图片、视频分类管理创作素材，上传时只需要填写资产名称、分类、素材描述 | 统一沉淀角色图、产品图、场景图、参考视频和可二创素材 |
| 媒体任务系统 | 将图片/视频生成任务作为异步任务管理，并在完成后回填结果；前端卡片直接轮询后端状态接口，不需要大模型持续查询 | 视频生成耗时较长时，保持对话可继续推进，同时避免为了等待结果浪费 LLM token |
| 模型配置页 | 将已适配的视频/编辑模型做成下拉选择，避免填写未适配模型 | 降低配置错误，让开源用户更容易跑通项目 |
| 知识库集成 | 支持配置 FastGPT 知识库，供 Agent 检索和沉淀创意资料 | 做脚本策划、案例参考、账号风格复用、品牌资料查询 |

### 模型与知识库配置说明

- 大语言模型目前兼容 OpenAI Compatible / OpenAI Responses / Anthropic Messages 协议。
- 图片生成、视频生成、视频编辑目前主要针对 ToApis（https://toapis.com/）中转站平台做接口适配。

ToAPIs 文档：

图片上传：https://docs.toapis.com/docs/cn/api-reference/uploads/images  
图片生成：https://docs.toapis.com/docs/cn/api-reference/images  
视频生成：https://docs.toapis.com/docs/cn/api-reference/videos  


- 视频生成模型种类众多，细分功能和参数差异较大，所以项目只支持特定的模型。
- 当前已适配的视频能力：
  - 文生视频 / 首帧生视频 / 参考图生视频：`seedance-2-mini`
  - 视频编辑：`wan2.6-flash`
- 后续开发会继续扩展更多模型适配器，而不是让所有模型共用一套参数。
- 知识库配置支持fastgpt：https://cloud.fastgpt.cn/
- 进入前端页面


## 相比原版 DeerFlow 的扩展重点

| 扩展方向 | 说明 |
| --- | --- |
| 面向创作的多模态工具链 | 从文本、图片、视频到视频编辑和分镜合并，覆盖更完整的短视频创作链路 |
| 资产库记忆 | Agent 不只依赖一次性上传文件，而是可以复用长期保存的图片/视频素材 |
| 知识库辅助创作 | 支持把案例、脚本、账号经验、品牌资料沉淀到知识库，再由 Agent 检索使用 |
| 可控的模型适配 | 已适配模型通过下拉框选择，并在后端校验参数，减少开源部署时的接口踩坑 |


  

---
  
    
  
  
**以上内容由ai自动总结生成，如遇问题，请留言**