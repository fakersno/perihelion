# Perihelion · 程序化星球生成管线（PCG）

> 输入参数化的世界设计，输出确定、可复现、可检查的星球地形、海洋、材质与关卡资产。  
> 一套面向 AI / 大模型 Agent 工作流的**确定性 PCG（Procedural Content Generation）管线**。

Perihelion 是一套运行在 Unreal Engine 5.8 上的写实太阳系探索沙盒。本仓库保留其中**生成星球的构建管线**：
从离线地形合成（立方球网格、梯度噪声、河流侵蚀、海洋波浪谱），到 Unreal 编辑器侧的 Python 构建脚本
（把高度场变成地形分块、行星材质、海洋、云层、天体资产和关卡），以及这些脚本实际调用的最小 UE C++ 模块源码。

与“文生图 / 文生 3D”的端到端黑盒生成不同，这条管线由显式的几何与物理求解器驱动：输入是一份参数化的世界
规格（世界尺寸、地质、气候、轨道、随机种子），输出是可检查的高度场、地貌掩码、地形网格、材质、海洋与关卡。
每一步都可复现、可局部重生成、可被数值校验。

> **仓库范围**：包含星球生成管线脚本，以及这些脚本在 Unreal Engine 中依赖的最小 C++ 模块与项目配置
> （`unreal/Source/` 下的 `Perihelion` / `PerihelionEditor` / `PerihelionShaders` 模块、`unreal/Shaders/`、
> `unreal/Config/`、`unreal/Perihelion.uproject`）。Unreal 工程中的 Content 资产、第三方插件与引擎二进制不包含在仓库中。
>
> [星球表现](#星球表现) · [自由探索](docs/PLANET_LAB_ZH.md#自由探索) · [Planet Lab 使用说明](docs/PLANET_LAB_ZH.md) · [Codex 美术指导技能](.agents/skills/planet-art-director/SKILL.md) · [星球配方库](unreal/Tools/planet_lab/examples/)
>
> 由当前对话里的多模态 AI 负责理解描述、看图选稿和修改设计。生成器在本地校验 JSON、烘焙地形、生成预览并可调用 UE 拍摄。仓库不含模型权重、推理服务或训练代码。

## 星球表现

### 霜脊湾与赭金潮汐

两颗岩质星球使用同一套 Planet Lab 管线生成。左侧是冰川切开的峡湾，右侧是断崖与沉积浅滩。下图均为 Unreal Engine 5.8.3 独立游戏进程的实机截图，点击可查看 1440 × 1080 原图。

| [霜脊湾 · Skael](unreal/Tools/planet_lab/examples/skael.json)　种子 47313 | [赭金潮汐 · Ambara](unreal/Tools/planet_lab/examples/ambara.json)　种子 95087 |
| :---: | :---: |
| [![霜脊湾的冰雪山脊与深蓝色水道](media/planet-lab/skael_orbit.png)](media/planet-lab/skael_orbit.png)<br><sub><b>轨道</b> · 冰雪山脊与深蓝色水道</sub> | [![赭金潮汐的赭色台地与青绿色内海](media/planet-lab/ambara_orbit.png)](media/planet-lab/ambara_orbit.png)<br><sub><b>轨道</b> · 赭色台地与青绿色内海</sub> |
| [![霜脊湾的两侧山脊夹出的狭长峡湾](media/planet-lab/skael_flight.png)](media/planet-lab/skael_flight.png)<br><sub><b>低空</b> · 两侧山脊夹出的狭长峡湾</sub> | [![赭金潮汐的海面逆光与离岸岩岛](media/planet-lab/ambara_flight.png)](media/planet-lab/ambara_flight.png)<br><sub><b>低空</b> · 海面逆光与离岸岩岛</sub> |
| [![霜脊湾的波浪拍上灰黑碎石滩](media/planet-lab/skael_shore.png)](media/planet-lab/skael_shore.png)<br><sub><b>海岸</b> · 波浪拍上灰黑碎石滩</sub> | [![赭金潮汐的浅滩上的湿沙与红褐色砾石](media/planet-lab/ambara_shore.png)](media/planet-lab/ambara_shore.png)<br><sub><b>海岸</b> · 浅滩上的湿沙与红褐色砾石</sub> |
| [![霜脊湾的碎石之间的海草](media/planet-lab/skael_seabed.png)](media/planet-lab/skael_seabed.png)<br><sub><b>水下</b> · 碎石之间的海草</sub> | [![赭金潮汐的沙地上的水波焦散与海草床](media/planet-lab/ambara_seabed.png)](media/planet-lab/ambara_seabed.png)<br><sub><b>水下</b> · 沙地上的水波焦散与海草床</sub> |
| [![霜脊湾的暗色山脊下的冷蓝海湾](media/planet-lab/skael_twilight.png)](media/planet-lab/skael_twilight.png)<br><sub><b>日落后</b> · 暗色山脊下的冷蓝海湾</sub> | [![赭金潮汐的远岸剪影与海面余晖](media/planet-lab/ambara_twilight.png)](media/planet-lab/ambara_twilight.png)<br><sub><b>日落后</b> · 远岸剪影与海面余晖</sub> |

### Cinnabar、Hush、Mercury、Vesper 与 Alabaster

以下为 Unreal Engine 5.8 中通过 `PerihelionCapture` 自由相机拍摄的 1600 × 900 实机画面。

<table>
<tr>
<td width="33%" align="center"><img src="media/cinnabar_orbit.jpg" width="100%" alt="Cinnabar from orbit"><br><sub><b>Cinnabar · 轨道视角</b> — 干涸峡谷世界与赭色尘霾大气</sub></td>
<td width="33%" align="center"><img src="media/hush_orbit.jpg" width="100%" alt="Hush from orbit"><br><sub><b>Hush · 轨道视角</b> — 无大气卫星、环形山与晨昏线</sub></td>
<td width="33%" align="center"><img src="media/mercury_terminator.jpg" width="100%" alt="Mercury terminator"><br><sub><b>Mercury · 晨昏线</b> — 密集撞击坑与挤压脊</sub></td>
</tr>
<tr>
<td align="center"><img src="media/cinnabar_canyon.jpg" width="100%" alt="Cinnabar canyon horizon"><br><sub><b>Cinnabar · 低空峡谷</b> — 逆光下的峡谷边缘与尘霾地平线</sub></td>
<td align="center"><img src="media/hush_craters.jpg" width="100%" alt="Hush craters"><br><sub><b>Hush · 环形山近景</b> — 低角度光照下的撞击坑细节</sub></td>
<td align="center"><img src="media/mercury_basin.jpg" width="100%" alt="Mercury basin"><br><sub><b>Mercury · 撞击盆地</b> — Caloris 盆地边缘的斜视特写</sub></td>
</tr>
<tr>
<td align="center"><img src="media/vesper_ring_orbit.jpg" width="100%" alt="Vesper ring continent"><br><sub><b>Vesper · 环形大陆</b> — The Crown 环陆环抱内海 The Basin，两道海峡通向大洋</sub></td>
<td align="center"><img src="media/vesper_blade_vigil.jpg" width="100%" alt="Vesper The Blade and Vigil"><br><sub><b>Vesper · 新月长岛 The Blade</b> — 单面雪脊与卫星 Vigil</sub></td>
<td align="center"><img src="media/vesper_heart_shore.jpg" width="100%" alt="Vesper The Heart from the inner shore"><br><sub><b>Vesper · 内海岸边</b> — 从 The Basin 岸边远眺中心火山岛 The Heart</sub></td>
</tr>
<tr>
<td align="center"><img src="media/alabaster_canyon_orbit.jpg" width="100%" alt="Alabaster Slab and Scar"><br><sub><b>Alabaster · 高原与大峡谷</b> — The Slab 桌状高原被 The Scar 横切，低处为盐原 The Pan</sub></td>
<td align="center"><img src="media/alabaster_canyon_floor.jpg" width="100%" alt="Alabaster canyon floor"><br><sub><b>Alabaster · 峡谷谷底</b> — 层状岩壁之间的碧绿浅水与沙洲</sub></td>
<td align="center"><img src="media/alabaster_atolls.jpg" width="100%" alt="Alabaster Lace atolls"><br><sub><b>Alabaster · The Lace 环礁群</b> — 浅海台地上的七个环礁与泻湖</sub></td>
</tr>
</table>

## Planet Lab · 自由探索

霜脊湾用冰川支谷、岩层节理和碎石滩塑造海岸，赭金潮汐用河流侵蚀与沉积塑造缓坡和浅海。两份配方分别控制云团分布、退浪时露出的湿沙、水下焦散和海草密度。改变天气或浪花时可以[复用地形网格](docs/PLANET_LAB_ZH.md#复用岩质地形)。

在 `unreal/` 目录运行以下命令。查看参数和生成候选只需 Python 与仓库根目录的依赖。构建和游玩还需要已编译的 UE 工程与本地基础资产。

```powershell
python Tools/planet_lab schema
python Tools/planet_lab draft Tools/planet_lab/examples/skael.json --count 3
$world = python Tools/planet_lab build Tools/planet_lab/examples/skael.json --size 1024 --coast | ConvertFrom-Json
python Tools/planet_lab play $world.key --shore day
```

将 `skael.json` 换成 `ambara.json` 可生成赭金潮汐。每份配方构建独立关卡，保留原有 System 地图。把 `day` 换成 `sunset`、`night` 或 `midnight` 可以从同一片海岸的不同时间出发。用 **WASD** 移动，**Shift** 加速，**V** 切换自由飞行，**空格 / 左 Ctrl** 控制上浮和下潜。

[峡湾与沉积海岸](docs/PLANET_LAB_ZH.md#峡湾与沉积海岸) · [局地天气](docs/PLANET_LAB_ZH.md#用相同地形比较云层) · [水下光影与海草床](docs/PLANET_LAB_ZH.md#水下光影与海草床) · [五星回归测试](docs/ALABASTER_QA.md#五颗岩质星的回归)

<details>
<summary>澜针海与绛翼浮屿的历史性能记录</summary>

[澜针海](unreal/Tools/planet_lab/examples/koru.json) 的潟湖与 [绛翼浮屿](unreal/Tools/planet_lab/examples/soryn.json) 的高地使用工程中的扫描岩石和植被。两版测试保持高度场和出生方向一致，复用相同的角色输入。详见[写实海岸与高地](docs/PLANET_LAB_ZH.md#写实海岸与高地)。

UE 5.8 独立游戏进程，RTX 5070 Laptop GPU，1440 × 1080，关闭光线追踪。测试时关闭截图回读。下列数字是两次无截图测试各自的平均 FPS。陆地包含步行和起飞，海岸往返包含步行、潜水、上浮、飞行和着陆。潜水段取自同一轮海岸往返。短时测量会受本机负载影响。

| 线路 | 旧版 FPS | 新版 FPS |
| --- | ---: | ---: |
| 澜针海 · 陆地 | 92.7 / 80.8（均值 86.8） | 111.9 / 110.6（均值 111.3） |
| 澜针海 · 海岸往返 | 91.7 / 81.0（均值 86.4） | 98.4 / 103.8（均值 101.1） |
| 澜针海 · 潜水段 | 103.4 / 91.2（均值 97.3） | 113.8 / 114.8（均值 114.3） |
| 绛翼浮屿 · 陆地 | 99.4 / 95.6（均值 97.5） | 117.1 / 123.0（均值 120.1） |
| 绛翼浮屿 · 海岸往返 | 124.3 / 122.6（均值 123.5） | 126.1 / 120.3（均值 123.2） |
| 绛翼浮屿 · 潜水段 | 129.5 / 129.2（均值 129.4） | 133.7 / 128.9（均值 131.3） |

[查看帧数、计时区间、出生坐标和输入序列](media/exploration/performance.json)

</details>

## 与大模型 / AI 的关系（定位与边界）

Planet Lab 已提供结构化设计与迭代入口。在 `unreal/` 目录运行 `python Tools/planet_lab draft Tools/planet_lab/examples/brine.json --count 3` 即可查看同一美术方向下的三种地貌。下面列出基础能力及其可扩展方向。

| 视角 | 本项目的已有实现 | 与 LLM / 大模型的可结合方式 |
|---|---|---|
| **参数化可控生成** | 用 `WORLDS`、地质参数、气候参数与 seed 控制地形和行星外观（`world.py`、`solar.py`、`build_solar.py`） | 条件来自显式、可解释、可单独干预的参数而非隐空间；可作为 LLM 输出结构化世界规格后的确定性执行后端 |
| **由粗到细的多尺度生成** | 地形从 256 分辨率开始，逐级细化到 512 / 1024 / 2048（`bake.py`、`solar.py`） | 思路与多尺度扩散 / 由粗到细自回归生成相似，但这里是确定性数值求解，不包含学习模型 |
| **可验证的中间产物** | 求解器直接产出坡度、汇水面积、河网、海平面、冰盖与植被掩码等物理/几何量（`erode.py`、`.ephf` 掩码） | 可作为程序化 verifier 或奖励信号，用于检查 LLM 生成的世界参数是否物理合理 |
| **视觉预览** | 离线渲染光照地球预览图（`preview.py`），并自动挑选取景机位（`scout.py`） | 可把预览图交给 VLM 做视觉评价，形成“生成 → 评价 → 调参”的循环（需自行接入模型与 Agent 层） |
| **工具化接口** | 管线脚本是确定性 CLI / Python 模块，可重复执行 | 可被 LLM Planner 通过工具调用编排：生成世界规格 → 调用生成器 → 读取预览与指标 → 修正参数 |
| **配对数据生成** | 可批量生成（世界参数、高度场、掩码、渲染预览）配对数据 | 可作为多模态模型空间推理、物理一致性评测的数据来源（需额外搭建训练/评测流程） |

### 后续研究方向

- **自动评审**　通过外部模型服务批量评估候选、排序并进行多轮搜索。当前由有视觉能力的 Agent 查看图片后决定是否调整配方。
- **程序化数据生成与评测**：把管线作为数据引擎，批量产出带真值标签（高度、坡度、流域、气候掩码）的星球数据，
  用于大模型世界模型一致性、空间推理与可控内容生成研究。

## 使用的 Unreal Engine 技术

以下只列出当前代码与配置中实际使用到的引擎能力；标为“可选/声明未用”的项目单独注明。

### 渲染与光照

- **Lumen**：全动态全局光照与反射（`r.DynamicGlobalIlluminationMethod=1`、`r.ReflectionMethod=1`，
  `r.AllowStaticLighting=False` 不使用烘焙光照）；Windows 平台配置启用硬件光追加速 Lumen
  （`r.Lumen.HardwareRayTracing=True`）。
- **Nanite**：地形分块、草丛等静态网格以 Nanite 构建（`UStaticMesh::SetNaniteSettings`）；
  配置开启 Nanite Tessellation 支持（`r.Nanite.AllowTessellation=1`），运行时默认关闭细分
  （`r.Nanite.Tessellation=0`），由质量/材质路径按需切换。
- **Virtual Shadow Maps**：`r.Shadow.Virtual.Enable=1`，配合大尺度场景调整了 clipmap 参数。
- **TSR 与可选 DLSS**：默认使用 TSR（`r.AntiAliasingMethod=4`）；DLSS 通过 `r.NGX.DLSS.*` 配置接入，
  插件本身不随仓库分发。
- **虚拟纹理**：`r.VirtualTextures=True`，用于高分辨率表面扫描贴图。
- **大气与天空**：`USkyAtmosphereComponent`（物理天空/大气散射）、`UVolumetricCloudComponent`（体积云）、
  `UExponentialHeightFogComponent`（高度雾），以及 `UDirectionalLightComponent` / `USkyLightComponent`
  组成的单太阳光照设置。
- **后处理与物理光照**：`UPostProcessComponent`、自动曝光与扩展亮度范围（EV100 物理光照单位）。

### 材质与着色器

- **Python 程序化材质图**：编辑器脚本通过 `unreal.MaterialEditingLibrary` 创建和连接材质表达式、
  设置 `MaterialUsage`（Nanite / InstancedStaticMeshes）、重编译材质。
- **自定义 HLSL 节点**：行星表面、海洋、气体巨行星与太阳使用 `MaterialExpressionCustom` 编写着色逻辑；
  部分材质为 Unlit 自发光模型。
- **Material Parameter Collection / Material Instance**：全局参数集合（`MPC_World`）驱动多材质共享参数；
  运行时通过 `UMaterialInstanceDynamic` 更新方向光、海洋与天空参数。
- **自定义全局计算着色器**：`PerihelionShaders` 模块（`PostConfigInit`）注册 `/PerihelionShaders` 虚拟目录，
  使用 `IMPLEMENT_GLOBAL_SHADER` 加载 `Shaders/PerihelionOcean.usf`；海面 FFT 频谱、逆变换与组装 pass
  每帧写入 `UTextureRenderTarget2D`（RGBA16F）。

### 网格与编辑器构建

- **编辑器侧静态网格生成**：`PerihelionPlanetBuilder` 用 `FMeshDescription` / `FStaticMeshAttributes`
  构建地形分块、海洋网格、碰撞分块、草丛与云片，再调用 `UStaticMesh::BatchBuild` 批量构建并保存；
  碰撞分块使用复杂碰撞作为简单碰撞（`CTF_UseComplexAsSimple`），与可视分块分离。
- **数据资产与反射类型**：`UPrimaryDataAsset` / `UDataAsset`（天体定义 `UPerihelionBodyDefinition`、高度场
  `UPerihelionHeightField`、输入与音频配置）以及 `USTRUCT` / `UENUM` 反射类型，由 Python 脚本直接创建和赋值。
- **编辑器脚本接口**：`PythonScriptPlugin` + `EditorScriptingUtilities`，配合 `EditorAssetSubsystem`、
  `LevelEditorSubsystem`、`EditorActorSubsystem`、`AssetTools` 在无头编辑器中生成资产、摆放 Actor 与保存关卡。
- **自动化测试**：使用 `IMPLEMENT_SIMPLE_AUTOMATION_TEST` 编写 `Perihelion.Planet.*` 测试（海洋参数、
  高度场接缝、地质特征等）以及迁移坐标/内容校验。

### 运行时框架与组件

- **World Subsystem**：`UTickableWorldSubsystem` 实现参考系/天体运动、就绪状态与截图子系统；
  `UPerihelionGroundCoverComponent`、`UPerihelionGroundSurfaceComponent`、`UPerihelionSeaSurfaceComponent`
  等组件按天体挂载。
- **组件**：`UStaticMeshComponent`、`UInstancedStaticMeshComponent`（地表散布/植被批处理）、
  `UProceduralMeshComponent` 子类（近地补丁）、`USceneCaptureComponent2D`（游戏内拍照）。
- **角色移动与重力**：自定义 `UCharacterMovementComponent` 子类 `UPlanetMovementComponent`，使用 UE 5.8 的
  `SetGravityDirection` 实现球面重力下的行走、跳跃与喷气背包。
- **输入**：Enhanced Input（`UInputAction`、`UInputMappingContext`、`UEnhancedInputComponent`）。
- **UI**：Slate `SCompoundWidget` 绘制 HUD（`UPerihelionHUD : UUserWidget` 作为入口）。
- **设置与存档**：`UDeveloperSettings` / `UPerihelionUserSettings` 管理项目与玩家设置；存档使用
  `FJsonSerializer` 写入 `Saved/SaveGames/perihelion.json`，未使用 `USaveGame`。
- **音频**：`UAudioComponent` + `USoundWave` / `USoundBase` 的简单播放与切换，没有使用 MetaSounds。

### 插件说明

- **引擎自带插件**：EnhancedInput、ProceduralMeshComponent、PythonScriptPlugin、EditorScriptingUtilities、
  InterchangeEditor（`.uproject` 已声明）；Niagara 在 `Perihelion.Build.cs` 与 `.uproject` 中声明，
  但当前源码没有直接使用 Niagara 系统。
- **可选插件**：DLSS、VoxelWorlds、ModelContextProtocol、VibeUE 在 `.uproject` 中标为 Optional；
  当前源码未引用 VoxelWorlds，DLSS 仅通过 CVar 与可用性检查接入。这些第三方插件与二进制不在本仓库内。
- **未使用的方案**：地形没有使用 UE 的 Landscape，而是自建 Cube-Sphere 分块网格与碰撞分块。

## 管线实现要点

- **Cube-Sphere 星球网格**：六个面通过正切变换映射到球面，网格面积近似均匀；跨面顶点焊接成一张全星球图，
  河流与高度场可以无缝跨越立方体接缝（`cube.py`）。
- **全星球水文侵蚀**：先 Priority-Flood 填洼保证每个点都有下坡，再用 D8 汇流计算汇水面积，最后用隐式
  stream-power 方程从海岸向上逐点求解下切量，得到河谷、山脊与阶地（`erode.py`）。
- **多分辨率逐级烘焙**：从 256 分辨率的大河谷开始，逐级加密到 1024/2048 叠加支流细节（`bake.py`），
  输出自定义 `.ephf` 高度场与 flow / ice / cover 等地貌掩码。
- **程序化地质 + 材质**：行星表面由撞击坑场、山脊、裂谷、盾状火山与多层噪声组合生成；引擎侧用
  Python 在 Unreal Editor 中程序化搭建材质图、地形分块、海洋网格、天体 DataAsset 与关卡（`build_slice.py`、`build_solar.py`）。
- **FFT 海洋**：基于 Tessendorf 风浪谱的逆傅里叶变换生成可循环的海面位移与坡度，并提供离线烘焙的
  法线/波浪贴图（`water.py`、`ocean_fft.py`）。
- **离线可验证**：离线地形工具不依赖 Unreal Engine，直接生成高度场、光照地球预览图和取景机位，便于快速迭代与自动化测试。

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
- LLM 训练与推理服务

材质使用的表面扫描来自 [Poly Haven](https://polyhaven.com)（CC0），由 `fetch_polyhaven*.py` 重新下载。

## License

MIT，见 [`LICENSE`](LICENSE)。
