# Perihelion · 面向大模型 Agent 的程序化星球生成管线

> **AI-ready Procedural Planet Generation Pipeline** — 输入参数化的世界设计，输出确定、可复现、可验证的星球地形、海洋、材质与关卡资产。  
> 一套可被 LLM / 多模态 Agent 编排、评测和迭代的 PCG（Procedural Content Generation）引擎。

Perihelion 是一套运行在 Unreal Engine 5.8 上的写实太阳系探索沙盒。本仓库只保留其中**生成星球的构建管线**：
从离线地形合成（立方球网格、梯度噪声、河流侵蚀、海洋波浪谱），到 Unreal 编辑器侧的 Python 构建脚本
（把高度场变成地形分块、行星材质、海洋、云层、天体资产和关卡）。

与“文生图 / 文生 3D”的端到端黑盒生成不同，这条管线由显式的几何与物理求解器驱动：输入是一份参数化的世界
规格（世界尺寸、地质、气候、轨道、随机种子），输出是可检查的高度场、地貌掩码、地形网格、材质、海洋与关卡。
每一步都可复现、可局部重生成、可被数值校验——这使它适合作为大模型在游戏内容生成场景中的**可调用工具**与
**可验证环境**。

> **仓库范围**：包含星球生成管线脚本，以及这些脚本在 Unreal Engine 中依赖的最小 C++ 模块与项目配置
> （`unreal/Source/` 下的 `Perihelion` / `PerihelionEditor` / `PerihelionShaders` 模块、`unreal/Shaders/`、
> `unreal/Config/`、`unreal/Perihelion.uproject`）。Unreal 工程中的 Content 资产、第三方插件与引擎二进制不包含在仓库中。
> 当前仓库**不包含 LLM 训练/推理代码**，下文“大模型相关”部分明确区分已有能力与研究/接口方向。

## 为什么这是一个 AI / 大模型相关项目

| 视角 | 本项目的对应实现 | 与 LLM / 大模型的关系 |
|---|---|---|
| **可控生成（Conditioned Generation）** | 用 `WORLDS`、地质参数、气候参数与 seed 控制地形和行星外观（`world.py`、`solar.py`、`build_solar.py`） | 类似扩散模型的条件输入，但条件是显式、可解释、可单独干预的参数，而不是隐空间向量；便于 LLM 生成/修改世界规格 |
| **由粗到细的多尺度生成** | 地形从 256 分辨率开始，逐级细化到 512 / 1024 / 2048（`bake.py`、`solar.py`） | 与多尺度扩散 / 由粗到细自回归生成的思想一致：先确定大尺度结构，再逐层叠加细节 |
| **可验证奖励（Verifiable Reward）** | 求解器直接产出坡度、汇水面积、河网、海平面、冰盖与植被掩码等物理/几何量（`erode.py`、`.ephf` 掩码） | 可作为 LLM Agent 或强化学习（RLHF / RLAIF）中的**程序化 verifier**，无需人工打分即可判断地形是否物理合理 |
| **视觉反馈闭环** | 离线渲染光照地球预览图（`preview.py`），并自动挑选取景机位（`scout.py`） | 可把预览图交给 VLM 做美学/合理性 Critic，把“生成 → 视觉评价 → 参数修正”闭合成 Agent 迭代循环 |
| **Agent 工具编排（Tool Use）** | 管线脚本是确定性 CLI / Python 模块，接口清晰、可重复执行 | 可被 LLM Planner 通过工具调用编排：理解需求 → 生成世界规格 → 调用生成器 → 读取预览与指标 → 修正参数 |
| **世界模型 / 多模态数据引擎** | 可批量生成配对的（世界参数、高度场、掩码、渲染预览）数据 | 可用于训练或评测多模态大模型的空间推理、物理一致性与程序化内容生成能力，构建可控的 world-model benchmark |

## 与大模型结合的方向（Roadmap）

以下是基于现有管线可以自然延伸的研究方向，**属于规划/设想，并非本仓库已经实现的功能**：

- **自然语言 → 世界规格**：让 LLM 把“生成一颗类地行星 / 火星风格荒漠 / 多山群岛世界”翻译成结构化的
  `world spec`（尺寸、地质特征、气候、海平面、seed），再交给确定性管线生成。
- **LLM Planner + Tool Use**：把 `terrain/` 与 `build_*.py` 包装成 Agent 工具集，让大模型自动拆解并执行
  离线烘焙、预览、取景、编辑器构建等步骤。
- **VLM Critic 闭环**：利用 `preview.py` 的离线渲染图和 `.ephf` / `.npz` 指标，让多模态模型评价地形是否
  “像真实星球”，并把评价反馈给参数搜索或 LLM，形成可验证的自我修正循环。
- **程序化数据生成与评测**：把管线作为数据引擎，批量产出带真值标签（高度、坡度、流域、气候掩码）的星球数据，
  用于研究大模型的世界模型一致性、空间推理与可控内容生成。

## 技术亮点

- **Cube-Sphere 星球网格**：六个面通过正切变换映射到球面，网格面积近似均匀；跨面顶点焊接成一张全星球图，
  河流与高度场可以无缝跨越立方体接缝（`cube.py`）。
- **全星球水文侵蚀**：先 Priority-Flood 填洼保证每个点都有下坡，再用 D8 汇流计算汇水面积，最后用隐式
  stream-power 方程从海岸向上逐点求解下切量，得到真实的河谷、山脊与阶地（`erode.py`）。
- **多分辨率逐级烘焙**：从 256 分辨率的大河谷开始，逐级加密到 1024/2048 叠加支流细节（`bake.py`），
  输出自定义 `.ephf` 高度场与 flow / ice / cover 等地貌掩码。
- **程序化地质 + 材质**：行星表面由撞击坑场、山脊、裂谷、盾状火山与多层噪声组合生成；引擎侧用
  Python 在 Unreal Editor 中程序化搭建材质图、地形分块、海洋网格、天体 DataAsset 与关卡（`build_slice.py`、`build_solar.py`）。
- **FFT 海洋**：基于 Tessendorf 风浪谱的逆傅里叶变换生成可循环的海面位移与坡度，并提供离线烘焙的
  法线/波浪贴图（`water.py`、`ocean_fft.py`）。
- **可独立验证**：离线地形工具不依赖 Unreal Engine，直接生成高度场、光照地球预览图和取景机位，便于快速迭代算法，
  也便于接入自动化评测与 Agent 循环。

## 管线结构

```text
离线阶段（独立 Python，不需要 Unreal Engine）
unreal/Tools/terrain/
  cube.py        立方球网格：方向、面积、焊接与采样
  noise.py       3D 梯度噪声（numba）
  world.py       Dawnhollow 的设计地形：海陆、山脉、岩石硬度、火山与峭壁分区
  erode.py       全星球水流侵蚀：填洼、D8 汇流、stream-power 隐式求解、河流与阶地
  bake.py        多分辨率逐级烘焙（256 → 512 → 1024 → 2048），输出 .ephf 高度场与 .npz
  solar.py       地球高度场：噪声地形 → 侵蚀 → 气候/冰盖/植被/径流掩码 → earth.ephf
  preview.py     离线渲染光照地球预览图，不启动引擎也能检查地形
  water.py       风浪谱 → 海面法线/波浪贴图（Tessendorf FFT）
  ocean_fft.py   海面位移与坡度烘焙：FBM 频谱、逆傅里叶变换、循环波浪参数
  place.py       查询烘焙后高度场上某方向的海拔与地貌
  scout.py       从地形中自动挑选适合取景的机位
        │  写出 unreal/SourceAssets/ 下的生成数据（已在 .gitignore 中忽略）
        ▼
Unreal Editor 构建阶段（编辑器内 Python + 本仓库的 UE C++ 模块）
unreal/Tools/
  fetch_polyhaven*.py  下载 CC0 Poly Haven 表面扫描贴图与模型（行星材质素材）
  build_slice.py       基础星球切片：材质图、地形分块、海洋、云、地表覆盖、天体资产与基础关卡
  build_solar.py       太阳系生成器：太阳、八大行星、月球/木卫一/木卫二/土卫六、轨道与关卡
  build_nacre.py       Nacre / NacreShard 星球构建
  SolarSystem.md       太阳系管线说明
unreal/Source/         UE C++ 模块源码（脚本实际调用）
  Perihelion/          运行时：天体/参考系/高度场/近地面/海洋/天空/玩家/HUD
  PerihelionEditor/    编辑器构建器：PlanetBuilder（地形/海洋/高度图/属性图）、Input/Cloud/MaterialBuilder
  PerihelionShaders/   GPU 海洋 FFT 全局着色器模块
unreal/Shaders/        PerihelionOcean.usf
unreal/Config/、unreal/Perihelion.uproject   项目设置与模块声明
```

## 快速开始：离线地形工具

依赖 Python 3.11+（已在 3.13 上验证）以及 `numpy`、`numba`、`scipy`、`pillow`（见 `requirements.txt`）。
脚本推荐通过 `uv` 运行（`run.sh` 会自动准备依赖，缓存放在仓库 `.scratch/` 下）。

```sh
# 生成地球高度场 → unreal/SourceAssets/Solar/earth.ephf（约 9 MB）
unreal/Tools/terrain/run.sh solar.py

# 烘焙 Dawnhollow 的 1024 分辨率高度场与预览图 → unreal/SourceAssets/terrain/
cd unreal/Tools/terrain
./run.sh bake.py 1024 ../../SourceAssets/terrain

# 海面法线/波浪贴图 + FFT 海面位移/坡度 → unreal/SourceAssets/water/
./run.sh water.py ../../SourceAssets/water
./run.sh ocean_fft.py ../../SourceAssets/water

# 查询某方向的海拔，或为烘焙结果自动挑选取景机位
./run.sh place.py ../../SourceAssets/terrain/dawnhollow_1024.npz
./run.sh scout.py ../../SourceAssets/terrain/dawnhollow_1024.npz spots.json
```

核心格式：`.ephf` 是自定义高度场（`EPHF` 头 + 分辨率 + 高度范围 + 量化高度 + flow/young/ice/cover 四张掩码），
`.npz` 保留侵蚀后的高度、岩石、流量、阶地等地貌场，供预览与调试使用。

## Unreal Editor 构建（UE 5.8.3）

这一阶段把离线数据变成引擎内的星球。仓库已包含所需的 UE C++ 模块源码（`unreal/Source/`）、
`unreal/Shaders/`、项目配置与 `Perihelion.uproject`；Content 资产、第三方插件和引擎二进制需要在本机准备。

### UE 模块与插件依赖

| 模块 / 依赖 | 职责 | 管线中的作用 |
|---|---|---|
| `Perihelion`（Runtime） | 天体定义与参考系、地形高度场、近地面/地表覆盖、海洋、天空与玩家 | 运行时与 DataAsset 类型定义 |
| `PerihelionEditor`（Editor） | `PerihelionPlanetBuilder`、`PerihelionInputBuilder`、`PerihelionCloudBuilder`、`PerihelionMaterialBuilder` | `build_slice.py` / `build_solar.py` / `build_nacre.py` 直接调用：地形分块、海洋网格、高度场、属性图、水深图等 |
| `PerihelionShaders`（Runtime，PostConfigInit） | 注册 `/PerihelionShaders` 虚拟目录与 GPU 海洋 FFT 计算着色器 | 海洋材质依赖 `Shaders/PerihelionOcean.usf` |

- **引擎自带插件**：EnhancedInput、Niagara、ProceduralMeshComponent、PythonScriptPlugin、EditorScriptingUtilities、InterchangeEditor（`.uproject` 已声明）。
- **可选插件**：DLSS、VoxelWorlds、ModelContextProtocol、VibeUE 在 `.uproject` 中标为 Optional，不安装也能运行星球构建管线；
  其中 DLSS / StreamlineNGX / VoxelWorlds 属于第三方二进制或独立插件，不在本仓库内。

### 运行步骤

```bat
:: 在 unreal/ 工程目录下执行（先编译 PerihelionEditor 目标，并完成离线地形烘焙与 Poly Haven 扫描下载）
:: 基础星球切片：材质、地形分块、海洋、云、天体与基础关卡
UnrealEditor-Cmd.exe Perihelion.uproject -Unattended -NullRHI -NoSound -NoSplash -nop4 -NoHotReload ^
    -ExecutePythonScript=Tools/build_slice.py

:: 太阳系：太阳 + 八大行星 + 三颗卫星的材质、地形、轨道与 SolarSystem 关卡
UnrealEditor-Cmd.exe Perihelion.uproject -Unattended -NullRHI -NoSound -NoSplash -nop4 -NoHotReload ^
    -ExecutePythonScript=Tools/build_solar.py
```

具体参数、天体列表与重建顺序见 [`unreal/Tools/SolarSystem.md`](unreal/Tools/SolarSystem.md)。

## 文档

- [`docs/WORLD_BUILD_ZH.md`](docs/WORLD_BUILD_ZH.md)：世界构建深度解析——地形、材质、海洋、天空与光、地表覆盖
- [`docs/SCENE_BUILD_ZH.md`](docs/SCENE_BUILD_ZH.md)：场景搭建全流程解析——从离线高度场到运行时装配
- [`docs/research/`](docs/research)：地形设计、侵蚀、月球地貌、高空视角、海洋与体积云的研究笔记
- [`unreal/Tools/SolarSystem.md`](unreal/Tools/SolarSystem.md)：太阳系生成管线的参数与重建步骤

> 两篇中文深度文档会引用完整工程中的运行时/材质实现作为说明，部分引擎侧文件不在本仓库内。

## 仓库不包含的内容

- Unreal 工程中的 Content 资产（导入的扫描贴图、网格、音频、生成的地形分块与关卡）；这些由管线脚本重新生成
- 第三方插件（DLSS / VoxelWorlds / StreamlineNGX）与引擎二进制、打包产物
- 生成的中间数据：`unreal/SourceAssets/`、`unreal/Saved/`、`unreal/Intermediate/` 等
- LLM 训练 / 推理代码（大模型相关部分为接口设计与研究路线，见上文 Roadmap）

材质使用的表面扫描来自 [Poly Haven](https://polyhaven.com)（CC0），由 `fetch_polyhaven*.py` 重新下载。

## License

MIT，见 [`LICENSE`](LICENSE)。
