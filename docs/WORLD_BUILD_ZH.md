# Perihelion 世界构建深度解析

> 面向想读懂这套代码的人：它如何从一堆 Python 数字，长成一个 5 公里半径、有海有雾有极光、能站着走路的星球。
> 全部结论来自源码与构建脚本，关键处标注了文件与行号，方便你跳过去看原文。
> 说明：本仓库包含星球生成管线（`unreal/Tools/`）及其依赖的最小 UE C++ 模块源码（`unreal/Source/`）；完整 Unreal 工程的 Content 资产、第三方插件与引擎二进制不在开源仓库内。

---

## 目录

1. [一句话概括](#1-一句话概括)
2. [三层结构：世界不是“加载”出来的，是“造”出来的](#2-三层结构世界不是加载出来的而是造出来的)
3. [底座：单位、坐标与参考系](#3-底座单位坐标与参考系)
4. [设计图：`UPerihelionBodyDefinition`](#4-设计图uperihelionbodydefinition)
5. [地形：从设计稿到能站的地面](#5-地形从设计稿到能站的地面)
6. [材质：用 Python 画出来的材质图](#6-材质用-python-画出来的材质图)
7. [海洋：三处必须一致的波高](#7-海洋三处必须一致的波高)
8. [天空与光：一盏太阳撑起整个世界](#8-天空与光一盏太阳撑起整个世界)
9. [地表覆盖：104 条规则长出一片草原](#9-地表覆盖104-条规则长出一片草原)
10. [运行时装配：一个关卡如何变成世界](#10-运行时装配一个关卡如何变成世界)
11. [内容流水线：如何从零复现这个世界](#11-内容流水线如何从零复现这个世界)
12. [关键数字总表](#12-关键数字总表)
13. [设计取舍：为什么不用 Landscape、不烘碰撞](#13-设计取舍为什么不用-landscape不烘碰撞)
14. [读代码的三个陷阱](#14-读代码的三个陷阱)
15. [文件索引](#15-文件索引)

---

## 1. 一句话概括

Perihelion 的世界 = **一份离线烘焙的地形数据（`.ephf`）** + **一套由 Python 生成的材质图** + **一个每帧把天体摆到玩家参考系里的 C++ 子系统**。

三者的分工非常干脆：

| 谁 | 什么时候 | 产出什么 |
|---|---|---|
| `Tools/build_slice.py`（约 4900 行 Python，在编辑器里跑） | 构建期，一次 | 材质、纹理、地形静态网格、海面网格、天体定义资产、地图形 |
| `Tools/terrain/*.py`（numpy + numba） | 构建期，离线 | 侵蚀过的地形高度场、波浪谱、法线贴图 |
| `Source/Perihelion/*`（C++，运行时） | 每帧 | 天体姿态、引力、近地面与近海的跟随网格、地表明暗 |

**关键决定**：世界不是 `BeginPlay` 时从 JSON 里 spawn 出来的（那是它上一代 Godot 移植版的做法，见 `PerihelionWorld.cpp`，现在只剩兼容路径）。地形是**真正的 Nanite 静态网格资产**，风、雾、光都是材质与后处理参数。这样 Lumen、虚拟阴影图、Nanite 才能正常工作——运行时拼出来的网格会把它们的缓存每帧打废。

---

## 2. 三层结构：世界不是“加载”出来的，是“造”出来的

```
┌──────────────────────────────────────────────────────────────────────┐
│ 第 1 层  离线地形设计（Python，纯 CPU，不需要引擎）                    │
│   Tools/terrain/world.py    设计基底：大陆、山脊、台地、火山口          │
│   Tools/terrain/erode.py    水力侵蚀：水往低处流，切出河谷              │
│   Tools/terrain/bake.py     多分辨率细化 256→512→1024，写出 .ephf       │
└───────────────────────────────┬──────────────────────────────────────┘
                                │  dawnhollow_1024.ephf（高度 + 4 张图）
┌───────────────────────────────▼──────────────────────────────────────┐
│ 第 2 层  资产构建（编辑器内 Python，调用 C++ 构建器）                  │
│   build_slice.py                                                     │
│     ├─ 导入 12 组扫描表面（diff / nor_dx / arm / disp）               │
│     ├─ PerihelionPlanetBuilder.BuildTerrain  → 864 个 Nanite 地形块      │
│     ├─ 建材质图（Custom 节点里塞 HLSL）                                │
│     ├─ 建近地面网格、近海网格、玄武岩柱、草簇                         │
│     ├─ 写天体定义资产 DA_Aubade / DA_Dawnhollow / DA_Hush             │
│     └─ 建地图 /Game/Perihelion/Maps/System                              │
└───────────────────────────────┬──────────────────────────────────────┘
                                │  Content/（1.4 GB 资产）
┌───────────────────────────────▼──────────────────────────────────────┐
│ 第 3 层  运行时（C++，每帧）                                          │
│   UPerihelionFrameSubsystem  把天体按轨道摆好，参考天体固定在原点        │
│   APerihelionBody::Rebuild   从定义资产组装可见部件                      │
│   UPerihelionGroundSurface   近地面细网格跟着相机跑                      │
│   UPerihelionSeaSurface      近海波形网格跟着相机跑                      │
│   APerihelionSkyRig          一盏太阳 + 大气 + 雾 + 星空 + 分级          │
└──────────────────────────────────────────────────────────────────────┘
```

为什么分三层？因为它们的“成本结构”完全不同：侵蚀要跑几分钟 CPU，必须在编辑器之外离线做；建资产要开引擎，得跑几分钟；运行时只有数学和跟随网格，必须压在每帧几毫秒内。

**类比**：第 1 层是“捏地形泥稿”，第 2 层是“翻模、上色、装灯”，第 3 层是“舞台换景”——演员（玩家）不动，是布景（天体）在转。

---

## 3. 底座：单位、坐标与参考系

### 3.1 单位：定义用米，引擎用厘米

`PerihelionBodyDefinition.h` 里所有长度都是**米**、加速度是 **m/s²**，注释写得很明确：

```cpp
// Lengths are metres and accelerations m/s² so the numbers match the design docs;
// code converts to Unreal centimetres at the edges.
```

这条约定非常重要——它意味着你读 `DA_Dawnhollow` 时看到 `RadiusM = 5000`，但在世界坐标里它是 `500000` 厘米。**跨层看数字时先问一句“这是哪一层”**，否则会差 100 倍。

### 3.2 大世界坐标（LWC）

引擎开着 Large World Coordinates，全部用 double。轨道半径 400 km = 4×10⁷ 厘米，float 在这个量级上精度只剩几厘米，走一步会抖。所以：

- 位置计算用 `FVector`（double）
- 距离、高度、引力用 `double`
- **不要手动 rebase 原点**（`DIRECTION.md` 明令禁止）

### 3.3 参考系：整套设计的心脏

这是整个工程最值得学的一段。问题很朴素：

> 行星在公转、在自转，玩家站在上面。如果每帧真的把行星挪到它该在的地方，那玩家脚下的地面每帧都在动——Lumen 的表面缓存、虚拟阴影图的缓存全部失效，角色移动组件（它假设地面是静止的）也会崩。

解法：**把“玩家所在的天体”钉死在原点**，让其它东西动。

`UPerihelionFrameSubsystem`（`Source/Perihelion/Public/Frame/PerihelionFrameSubsystem.h`）的注释说得很直白：

```
Every body's pose is a pure function of time (orbit + spin). Each tick the subsystem picks the
reference body (the one whose sphere of influence contains the observer) and places every body
relative to it, so the reference body rests at the world origin and never moves: its lighting,
shadow and physics caches stay valid, and standard character movement works on it.
```

具体机制：

1. **姿态是时间的纯函数**。`SimulationMath.h` 里的 `Orbit::Position(t)` 用开普勒方程算位置（含偏心率、倾角、近点角），自转是 `angle = phase + 2πt/period`。没有积分、没有误差累积——**任意时刻可以直接求值**，这让“时间跳跃”“读档”“快进”都变成一次函数调用。
2. **每帧选参考天体**：谁的引力影响球（`InfluenceRadiusM`）包含观察者，谁就是参考。在太空里参考是恒星惯性系（`GetReference()` 返回 null）。
3. **换参考系（hand-over）**：跨越影响球边界的那一帧，所有“骑在参考系上”的东西（玩家、飞船、侦察机，都实现 `IPerihelionFrameRider`）按 `OldToNew` 变换重算位置与速度，保证画面不跳。
4. **旋转系是诚实的**：站在行星上，飞在空中的东西会受科里奥利力和离心力（`FictitiousAcceleration`），所以抛出去的石头会像在地面上看到的那样偏。
5. **引力是查询**，不是物理场：`GravityAt(WorldPos)` 逐天体求和，球内线性、球外平方反比（`SimulationMath.h:63`）。角色用 `SetGravityDirection()`（`PerihelionPlayer.cpp:841`）——UE5.8 原生支持“重力朝任意方向”，这是这套设计能成立的前提。
6. **星空跟着转**：`SkyRotation()` 返回当前系的恒星旋转，所以你在自转的星球上看星星会移动。

**类比**：像拍电影时的转盘。你以为摄影机在绕演员转，其实是演员站在转盘上、摄影机不动——但为了省渲染，导演让**转盘不转**，改成把整个布景（星空、太阳、月亮）反着转。观众看不出区别，显卡省了一半力气。

### 3.4 三个天体的真实参数

| | Aubade（恒星） | Dawnhollow（主行星） | Hush（卫星） |
|---|---|---|---|
| 半径 | 15 km | 5 km | 1.4 km |
| 表面重力 | 110 m/s² | 10.5 m/s² | 3.2 m/s² |
| 影响球半径 | 10⁹ m（整个系统） | 60 km | 5.5 km |
| 轨道 | 系统中心 | 距恒星 400 km / 6600 s | 距行星 24 km / 880 s |
| 自转 | — | 1650 s（一天 22 分钟） | 880 s（潮汐锁定） |
| 大气高度 | — | 1400 m | 0（真空） |

这些数字全部写在 `Tools/build_slice.py:4588` 起的 `build_bodies()` 里，编译进 `DA_Dawnhollow` 等资产。

注意 Dawnhollow 的 `InfluenceRadiusM = 60000`：它必须**大于 Hush 的轨道半径 24 km**，否则两者之间会出现一段“恒星参考系”的空隙——那里两个世界都以 380 m/s 掠过，跳过去的人会被两个世界同时甩下。这种“参数必须满足的物理约束”在代码注释里写得很清楚，是理解这套系统的关键样本。

---

## 4. 设计图：`UPerihelionBodyDefinition`

一个天体的一切——物理、轨道、地形生成参数、建好的内容——都在一个 Data Asset 里（`Source/Perihelion/Public/Frame/PerihelionBodyDefinition.h`）。分成几组：

| 分组 | 关键字段 | 说明 |
|---|---|---|
| Body | `BodyId` `RadiusM` `SurfaceGravity` `MaxGravity` `InfluenceRadiusM` `bBreathable` | 物理身份 |
| Orbit | `ParentId` `OrbitRadiusM` `OrbitPeriodS` `OrbitPhaseRad` `OrbitEccentricity` `OrbitTiltRad` `SpinPeriodS` | 轨道与自转，全部是时间函数的参数 |
| Atmosphere | `AtmosphereHeightM` `RayleighScattering` `MieScale` `Absorption` | 大气散射的物理量（Dawnhollow 的天是青绿色，因为瑞利系数偏绿） |
| Terrain | `HeightField` `FaceResolution` `RenderChunksPerFace` `CollisionChunksPerFace` `Layers` `Features` `Craters` | 地形怎么生成 |
| Sea | `SeaBands` `SeaCharts` `TideAmplitudeM` | 海浪与潮汐 |
| Content | `TerrainMesh` `TerrainMaterial` `OceanMesh` `OceanMaterial` `OceanFarMaterial` `GroundGrid*` `Scatter[]` `GroundCover[]` | 构建器写进来的成品引用 |

**两个世界的分野**在这里体现得最清楚：

- **Dawnhollow** 用 `HeightField` 指向烘焙的 `.ephf`，一旦设了它，下面的 `Layers / Features / Craters / Continents` 全部失效（注释明说 "nothing below is used"）——因为这块地是**设计+侵蚀**出来的，不是噪声堆出来的。
- **Hush** 没有高度场，用的是 `Layers + Craters`：一层 2.2 m 的大起伏 + 一层 30 m 的细节，再加程序化陨石坑（`FPerihelionCraterSettings`，按尺寸分级、哈希决定每格有没有坑）。月球表面本来就是“坑摞坑”，噪声堆不出来。

---

## 5. 地形：从设计稿到能站的地面

地形这块是整个工程最复杂的部分，分五个阶段。

### 5.1 阶段一：离线设计 + 侵蚀（`Tools/terrain/`）

`bake.py` 的算法（读它的 docstring 比读代码快）：

1. **先设计形状**（`world.py`）：七个区域——破火山口 The Hollow、峡湾海岸、冰盖与冰水沉积平原、裂谷 The Rift、苔原高地、桌状山、潮滩。每个区域给不同的噪声参数与“硬岩层”分布。
2. **再让水去雕刻**（`erode.py`）：模拟水流从上往下冲，带走泥沙、切出河谷、在崖下堆出碎石坡。**这是“看起来像真地形”的关键**——纯噪声做出的是“捏橡皮泥”的均匀起伏，侵蚀过的是“谷底平缓、山脊陡峭”的真实分布。
3. **逐级细化**：256 → 512 → 1024，每一级把上一级上采样，再在细节尺度上加一点点扰动让新的支流能长出来。每级都跑若干步侵蚀，海平面在过程中先低 60 m（让河谷切到今天的海底）再涨回今天的位置——这样才有峡湾、溺谷和潮滩水道。

产出 `dawnhollow_1024.ephf`，约 2 分钟（16 核）。文件格式极简（`bake.py` 末尾）：

```
"EPHF" | int32 resolution | float32 low | float32 high
| uint16 heights[6*(N+1)²]   ← 0..65535 映射到 [low, high] 米
| uint8 flow[]  uint8 young[]  uint8 ice[]  uint8 cover[]
```

四张附带图各有用途：

| 图 | 含义 | 谁在用 |
|---|---|---|
| `flow` | 水流强度 0..255 | 地面材质（湿痕、河床色）、溪流网格 |
| `young` | 新熔岩/火山渣 | 材质（黑色玄武岩 vs 苔藓） |
| `ice` | 冰川冰 | 材质（雪线以上的冰面） |
| `cover` | 覆盖度：0 裸沙石 .. 128 地衣熔岩 .. 255 深苔藓 | 材质配色、草的密度规则 |

### 5.2 阶段二：把它变成可采样的资产

`UPerihelionHeightField`（`Source/Perihelion/Public/Frame/PerihelionHeightField.h`）持有这些数组，并提供：

```cpp
double HeightM(const FVector& UnitDirection) const;   // 沿方向的米数
double Sample(const TArray<uint8>& Map, const FVector& UnitDirection) const;
```

采样用的是 **Catmull-Rom 三次插值**，不是双线性。注释解释得很具体：双线性会让每个格子边缘出现折线状棱边，在 0.25 m 的近地面网格上能直接看到“8 米晶格”。而 GPU 那边的近地面顶点着色器用的是**同一个三次公式**（`NEAR_GROUND_CODE`），两边必须一起改——这是这个工程里“CPU/GPU 一致性”的第一个例子。

### 5.3 阶段三：切成 Nanite 块（`PerihelionPlanetBuilder::BuildTerrain`）

为什么不用一整块球？代码注释回答（`PerihelionPlanetBuilder.cpp:264`）：

> One mesh for the whole globe would be seamless, but Lumen lights a mesh through a handful of flat cards and one coarse distance field: a planet-sized mesh gets no usable bounce light or shadow detail.

也就是说：**Lumen 给每个网格生成少量“光照卡片”和一个粗糙的距离场**。如果整个星球是一个网格，那么这几张卡片要覆盖 5000 米半径的地表——相当于用几张扑克牌给地球打光。切成小块，每块都有自己的卡片和距离场，光照才有细节。

> 源码注释写的是 "about 100 m each"，那是 500 米半径时代的旧值。按现在 5 km 半径算：一个立方体面跨 90° 弧长 7854 m，切 12 段，**每块约 650 米见方**，格点间距 (π/2 × 5000) / 1024 ≈ **7.7 米**。数字以代码为准，别信注释里的量级。

于是 Dawnhollow 被切成 **6 面 × 12×12 = 864 块**（`FaceResolution 1024`，`RenderChunksPerFace 12`），Hush 是 **6 × 8×8 = 384 块**。

每块网格的构建有三个精妙之处：

1. **裙边（skirt）**：每块边缘向下拉一圈，深度 `max(200 cm, 半径的 1.4%)`。因为 Nanite 会对每块独立简化，远处两块边缘不再严丝合缝，会露出背后的天空——裙边堵住这条发丝缝。
2. **围裙（apron = 2 格）**：每块还向外多长两格，压在邻居的同一表面上。注释解释了为什么光有裙边不够：裙边很薄，也会被简化掉；多长两格是“互相叠盖”，谁缩了另一个还在。
3. **顶点色打包四个量**（`PerihelionPlanetBuilder.cpp:52`）：

```
R = 坡度    G = 湿度（或水流）    B = 新熔岩/喷出物    A = 高度（或冰）
```

这样材质不需要额外的贴图就能知道“这个像素在什么坡上、多湿、是不是新岩”。

### 5.4 阶段四：近地面细网格（最反直觉的一步）

问题：864 块拼起来的球，格点间距约 7.7 米。你站在地上，脚下 8 米才有一个顶点——石头会像积木。

但做一张 0.25 米分辨率的全球网格是不可能的（几亿顶点）。解法是**只在你脚下铺一张细网**：

- `GROUND_GRID = {rings: 6, half_cells: 96, spacing_m: 0.25}`（`build_slice.py:1075`）
- 6 圈同心网格，每向外一圈格距翻倍（0.25 m → 8 m），最外圈铺到约 770 米
- 网格本身是平的，**顶点着色器按同一个高度函数把它抬起来**（`NEAR_GROUND_CODE`）
- 同时，864 块地形在材质里“挖一个洞”（`GROUND_HOLE_CODE`），让细网格不被粗网格顶穿

为什么不用 Nanite 的虚拟几何或 LOD？因为高度场是**解析的**：顶点着色器现场算比流送几何便宜得多，而且永远和 CPU 的高度函数一致（草、石头、玩家、相机都站在同一个函数上）。

代价：洞里洞外的接缝必须严丝合缝。代码里 `NEAR_GROUND_CODE` 和 `HeightM()` 用同一个 Catmull-Rom，就是为了这个。

### 5.5 阶段五：岩石浮雕与“站得住”

- **浮雕**：地形块有 7 米的可位移幅度（`RELIEF_MAX_M = 7.0`），由材质在 Nanite 细分阶段把顶点往外推（`PLANET_RELIEF`，`DISPLACE_CODE`）。熔岩层像千层饼一样一层层凸出成台阶，裂缝把它们切成方块。
- **微起伏**：`MicroReliefM` 在 C++ 里重复同样的数学，所以草、石头、玩家、相机都站在被位移过的地面上，而不是平面。
- **碰撞**：`CollisionChunksPerFace = 0`——**一块碰撞都不烘**。取而代之的是 `UPerihelionGroundPatchComponent`（`SizeM = 96`）：一块 96 米的隐形碰撞片，跟着玩家跑，用它下面的高度场实时生成碰撞。

这是很清醒的取舍：全球碰撞网格要几百 MB 且无法流送；96 米的跟随片只覆盖你走得到的范围，代价是**它只带微起伏、不带岩石浮雕**，所以站在峭壁上脚会陷进石块里（`DIRECTION.md` 明确承认这个缺陷）。

---

## 6. 材质：用 Python 画出来的材质图

### 6.1 材质不是手连的，是代码生成的

`build_slice.py` 通过 `unreal.MaterialEditingLibrary` 一块块创建节点、连线：

```python
def connect(source, output, target, pin):
    """Wires two material nodes. A wrong pin name fails quietly in Unreal and leaves the input at
    its default, which renders as something plausible and wrong; here it stops the build."""
    if not EDIT.connect_material_expressions(source, output, target, pin):
        raise RuntimeError(...)
```

注释点出了要害：**Unreal 里连错引脚不会报错**，会安静地给你一张“看起来合理但其实错”的图。所以作者给连线加了断言——构建期就炸，而不是等美术发现“怎么颜色不对”。

### 6.2 真正的着色逻辑写在 HLSL 字符串里

复杂的光照/混合不适合用节点表达，所以材质里塞的是 **Custom 节点 + HLSL 源码字符串**，定义在脚本顶部：

| 常量 | 作用 |
|---|---|
| `TERRAIN_CODE` | 早期地形材质（三平面混合扫描表面） |
| `PLANET_CELLS` | 立方体网格的单元噪声（用于区域划分） |
| `PLANET_WEIGHTS` | 按坡度/高度/湿度算五种地表的权重 |
| `PLANET_RELIEF` | 位移阶段：熔岩层台阶、裂缝、微起伏 |
| `PLANET_CODE` | 着色阶段：近/中/远三个尺度混合、湿痕、雪线 |
| `NEAR_GROUND_CODE` | 近地面网格的顶点抬升 + 像素法线 |
| `GROUND_HOLE_CODE` | 在粗地形上挖出近地面的洞 |
| `OCEAN_CODE` | 海水：浅滩光学、泡沫、水下 |
| `MOON_CODE` | 月面：高地/月海两套反照率 |
| `STARS_CODE` | 星空：约 4000 颗 + 银河带 |
| `DISPLACE_CODE` | 距离淡出，避免远处位移闪烁 |

**同一个 HLSL 片段被编译进两个阶段**（位移阶段和着色阶段），保证“凸出来的石头”和“看到的石头”是同一个形状。这是这套地形能看的前提。

### 6.3 三种材质变体解决“洞”

| 材质 | 用在哪 | 特殊之处 |
|---|---|---|
| `M_Planet_Dawnhollow` | 864 个地形块（远处） | 完整地表着色 |
| `M_Planet_Dawnhollow_Far` | 同上，但带洞 | `GROUND_HOLE_CODE` 把近地面范围挖空 |
| `M_Ground_Dawnhollow_Near` | 近地面网格 | `NEAR_GROUND_CODE`：顶点抬升 + 更细的尺度混合 |

`make_planet_material()` 用一个 `variant` 参数生成这三者，`stamp` 里包含 `land=terrain_heights()`，所以高度场一变，材质会跟着重建。

### 6.4 十二条“美术规则”，每条都是修过的 bug

`DIRECTION.md` 的"The look"一节记录了这些规则，它们直接体现在 `PLANET_CODE` 里：

- 苔藓和地衣熔岩有**粗糙度下限**（0.92 / 0.84），不管扫描图的粗糙度贴图说什么——否则地面会像刷了清漆
- 反照率用**实测值**（干玄武岩 5%，苔藓草地 5–8%）——调暗了，天空反射就会盖过地面本色
- 草叶法线**三分之二偏向“上”**，让草主要被它脚下的地面照亮，避免“一万根白线”
- 湿是“一处地方”而不是“一种状态”：只有渗水处和溪边岩石变暗发亮，沙滩只在浪线上

这些不是审美偏好，是量化过的：注释里写着“实测地面像素中比周围亮 12 L* 的占 5–18%，参考图里是 1–2%；现在是 1–3%”。

---

## 7. 海洋：三处必须一致的波高

海在这套系统里是“三份实现、一个真相”的典型。

### 7.1 远景：一个球 + 一张深度图

- `PerihelionPlanetBuilder::BuildOcean` 生成比星球略大的球
- `BuildDepthMap` 把“海底到海面”的深度烘成 **cube map**（2048/面）
- `OCEAN_CODE` 用深度做**浅滩光学**：浅处透出沙色、深处近黑、岸边泡沫、水下有 Snell 窗

这样从轨道上看，海的颜色、浅滩、礁石都对得上地形。

### 7.2 近景：相机跟随的波形网格

`SEA_GRID = {rings: 6, half_cells: 64, spacing_m: 0.5}`，6 圈、中心 0.5 米一格，同样跟着相机跑。它和地形块的关系也是“挖洞”——远海球体在近海网格范围内被材质挖空（`OceanFarMaterial` 的实例参数每帧更新）。

### 7.3 波浪本身：两带 FFT

`Tools/terrain/ocean_fft.py` 按 Tessendorf 方法烘两带波：

| 带 | 空间周期 | 时间周期 | 内容 |
|---|---|---|---|
| swell（涌浪） | 512 m | 64 s | 远海传来的长涌，波长 100 m、高 1.2 m |
| wind（风浪） | 96 m | 24 s | 本地风在 8 km 水面上吹出的浪（JONSWAP，11 m 波长、0.44 m 高） |

两带的周期**故意互质**（64 与 24 的最小公倍数 192 s），所以合起来要 192 秒才重复一次——看不出循环。

产出：每带两张 `.raw`（位移/坡度，128³ 体积纹理，第三维是时间）+ `sea_waves.json`（每带最强的若干条波的参数）。

### 7.4 三处一致

| 位置 | 实现 | 用途 |
|---|---|---|
| 烘焙 | `ocean_fft.py`（numpy，离线） | 生成频谱与最强波表 |
| GPU | `Shaders/PerihelionOcean.usf` + `UPerihelionOceanSim` | 每帧算 FFT，写进材质读的贴图 |
| CPU | `UPerihelionSeaSurfaceComponent::WaveHeightM` | 浮力、涉水判定、水下切换 |

CPU 侧不跑 FFT，而是**把这几十条最强波直接求和**（`FPerihelionSeaBand::Waves`：每波给波数、角频率、复振幅）。参数来自烘焙，所以和 GPU 画出来的一致到厘米级。

**类比**：像录音棚里的三套监听——母带（烘焙数据）只有一份，监听音箱（GPU 绘制）、耳机（CPU 物理）各自还放，但都对着同一份母带校准。

### 7.5 潮汐：给月亮留的“呼吸”

Dawnhollow 的 `TideAmplitudeM = 5`，由 Hush 引起：`APerihelionBody::SetTide()` 每帧把“指向 Hush 的方向”传给材质，材质按这个方向把海面抬起 5 米。同时通过 `MPC_World` 的 `MoonTide` 参数**一次性告诉所有地面材质**——所以潮水退去时，沙滩会同时变湿、变镜面。

---

## 8. 天空与光：一盏太阳撑起整个世界

`APerihelionSkyRig`（`Source/Perihelion/Public/Frame/PerihelionSkyRig.h`）是一个“装配好的摄影棚”，全系统只有一盏真实光源。

### 8.1 组件清单

| 组件 | 作用 | 关键参数 |
|---|---|---|
| `Sun`（DirectionalLight） | 恒星直射 | 95000 lux、色温偏暖、视直径 4.3° |
| `Shine`（DirectionalLight） | 邻星反照（Hush 照亮 Dawnhollow 的夜面） | 上限 2 lux |
| `NightFill`（DirectionalLight） | 星光 + 气辉 | 0.45 lux，自上而下 |
| `Atmosphere`（SkyAtmosphere） | 大气散射 | 属于参考行星，天体中心模式 |
| `SkyLight` | 天空间接光 | 实时捕获，夜间压到 1/40 |
| `Clouds`（VolumetricCloud） | 体积云 | 云底 280 m、厚 130 m |
| `Stars`（StaticMesh 球） | 星空 | `STARS_CODE`，约 4000 颗 + 银河 |
| `Fog` + `MistVolume` | 能看到层次的雾 | 材质按“海面以上高度”给密度 |
| `PostProcess` | 分级 | 测光 35–90% 直方图、biasing +0.3 |

### 8.2 三盏灯的接力

物理上，夜面唯一的真实光源是“别的星球反射的太阳光”。但算出来是“适应后的眼睛看等于白天”——所以压到最多 2 lux。再加 0.45 lux 的星光照底，夜才是“黑但有形”。

`DIRECTION.md` 记录了这条是怎么被用户骂出来的：早期版本夜面亮得像白天，月亮“像他妈的白色太阳”。三个原因逐个修：云的夜间光照（引擎在夜面仍用太阳照云，现在 `M_Clouds` 自己判断“到太阳的连线是否穿过行星”）、SkyLight 的实时捕获把邻星的全日照也捕进去了（夜里压到 1/40）、测光表允许开到 EV -2（现在夜里停在 -1）。

### 8.3 太阳的视直径决定了影子

`SunAngleDeg = 4.3`——这不是美术数字，是**Dawnhollow 在 400 km 外看 15 km 恒星的真实张角**。它同时决定了影子边缘的软硬：4.3° 的太阳做出来的影子，走开一步之后还认得出来是那块石头的影子。

### 8.4 星空：为什么白天看不见、太空里却看得见

物理正确的曝光会让“太阳旁边看不见星星”，但用户明确要求太空里随时能看到星空。所以星空的亮度是**分级里单独控制的**：在大气内被日光淹没，出了大气就显出来。这是有意违反物理的地方，代码里也标了出处。

---

## 9. 地表覆盖：104 条规则长出一片草原

`FPerihelionGroundCoverRule`（`PerihelionBodyDefinition.h`）是一个“生长规则”：

```cpp
Mesh, DensityPerM2, ScaleMin/Max, ScalePower,
MaxSlopeDeg, MinSlopeDeg,             // 坡度窗口
MoistureMin/Max,                      // 湿度窗口
CoverMin/Max,                         // 地面覆盖度窗口（裸石 -1 .. 深苔 1）
AltitudeMinM/MaxM,                    // 海拔窗口（潮线以下不长草）
PatchFrequency, PatchCoverage,        // 成片生长（噪声斑块）
SinkCm, SinkFraction, AlignToGround,  // 埋进地里多少、贴地多少
bFar, CullDistanceM                   // 近圈 / 远圈
```

Dawnhollow 有 **104 条**这样的规则（构建日志 `ground cover dawnhollow: 104 rules`），分两个组件：

- `GroundCover`（近圈）：草、莎草、石南、苔藓垫、拳头大的石头
- `GroundCoverFar`（远圈，`bFar = true`）：巨石、露头、碎石坡，覆盖到 650 米

生成是**运行时**做的：`UPerihelionGroundCoverComponent` 在相机周围按格子撒点，每个点问一遍“这里坡多陡、多湿、什么覆盖、海拔多少”，符合规则就种一棵。所以草不会长在悬崖上，也不会长在潮线以下。

**类比**：不是“画一片草地”，而是“写一份植物图鉴 + 一份土壤报告”，然后让引擎按图鉴去种。

石头也遵守同一条“一种地质”的原则：所有石头都是这块地自己的玄武岩（`make_stone_material`），只是苔藓程度不同（`MI_Stone_Bare` / `MI_Stone` / `MI_Stone_Moss`）；尺寸按真实坡面的分选规律分三档（少量巨石、一些岩块、大量碎石），`ScalePower = 2.2` 让大部分偏小、少数极大。

另外还有专门的“布景石”（`stand_rocks`）：浅水里的玄武岩柱堆、平原上的立石、缓坡上的露头墙。玄武岩柱是 `BuildBasaltColumns` 程序化生成的（`SM_Basalt_Massif` / `SM_Basalt_Causeway`），六棱柱一根根挤在一起。

---

## 10. 运行时装配：一个关卡如何变成世界

### 10.1 地图里只有 5 个 Actor

`build_slice.py::build_map()` 造出的 `/Game/Perihelion/Maps/System` 极其干净：

| Actor | 数量 | 说明 |
|---|---|---|
| `APerihelionBody` | 3 | Aubade / Dawnhollow / Hush，各自挂一个定义资产 |
| `APerihelionSkyRig` | 1 | 太阳、大气、星空、雾、分级、微粒 |
| `PlayerStart` | 1 | 高度 600 m，实际落点由代码算 |

地图的 World Settings 里把 GameMode 设成 `APerihelionSliceGameMode`（默认 Pawn 是 `APerihelionPlayer`）。全局默认 GameMode 仍是旧的 `PerihelionGameMode`（那条会 spawn `APerihelionWorld` 的兼容路径），但这个地图会覆盖它——运行时日志里能看到 `Game class is 'PerihelionSliceGameMode'`。

### 10.2 天体自我组装：`APerihelionBody::Rebuild()`

`Rebuild()`（`PerihelionBody.cpp:60`）是一个“照单装配”的过程：清掉所有 `GeneratedTag` 组件，然后按定义资产里有什么就建什么。

| 定义里有 | 建出什么 | 说明 |
|---|---|---|
| `TerrainMesh` | `UStaticMeshComponent` | 不参与碰撞（`NoCollision`），参与距离场光照；恒星不投影 |
| `OceanMesh` + 近海 | 远海球 + 动态材质实例 | 材质每帧被告知“洞在哪” |
| `OceanMesh` 无近海 | 远海球 + 潮汐实例 | 旧路径 |
| `GroundCover[]` | 两个 `UPerihelionGroundCoverComponent` | 近圈/远圈 |
| `GroundGridMesh` | `UPerihelionGroundSurfaceComponent` | 近地面，跟着相机 |
| 无碰撞块 | `UPerihelionGroundPatchComponent` | 96 m 跟随碰撞片 |
| `SeaBands` | `UPerihelionSeaSurfaceComponent` | 近海波形 |

**天体本身没有逻辑**——头文件第一句就写了：

> It owns no logic of its own: the frame subsystem moves it, and its visible parts are assembled from what the planet builder wrote into its definition.

### 10.3 每帧的流水线

```
UperihelionFrameSubsystem::Tick
  ├─ 求每个天体的轨道/自转姿态（纯函数，SimulationMath）
  ├─ 选参考天体（观察者在谁的影响球里）
  ├─ 把所有天体摆成"相对参考天体"的位姿
  ├─ 若参考变了 → 通知所有 IPerihelionFrameRider 重算位姿与速度
  └─ 更新 SkyRig 的太阳方向、天空大气归属、星空旋转

APerihelionSkyRig::Tick
  ├─ UpdateSky：太阳方向、日色脚本、云、雾、星空亮度
  ├─ UpdateNight：是否进入夜面 → 切换 Shine / NightFill / 曝光
  └─ ApplyGrade / ApplyTuning：分级参数

UPerihelionGroundSurfaceComponent / SeaSurfaceComponent
  └─ 网格吸附到相机脚下，参数（洞的位置、波的相位）推给材质

APerihelionPlayer
  ├─ GravityAt → SetGravityDirection
  ├─ 喷气/燃料/落地/涉水
  └─ UpdateLoading：世界没准备好就不抬加载条
```

### 10.4 加载门控

`APerihelionPlayer::UpdateLoading` 分阶段放行：引擎编译完 → 玩家落位 → **视距内的植被全部长完** → 隐藏状态下慢慢转一整圈（把每个方向的纹理、细几何、着色器管线都“点”一遍）→ 连续两秒没有流送。然后才抬加载条。

这一条是为了“不许玩家看见东西长出来”——比任何加载动画都有效。

---

## 11. 内容流水线：如何从零复现这个世界

完整顺序（Windows 上是 `unreal\play_win.bat`，Mac 上是 `Tools/unreal.py`）：

```bash
# 0. 素材：Poly Haven CC0 纹理与扫描件（约 2.9 GB）
python .scratch/fetch_subset.py fetch

# 1. 地形设计 + 侵蚀（约 2 分钟，需要 numpy/numba/scipy）
python Tools/terrain/bake.py 1024 SourceAssets/terrain

# 2. 水面法线图（chop / swell）
python Tools/terrain/water.py SourceAssets/water

# 3. 海浪 FFT 两带
python Tools/terrain/ocean_fft.py SourceAssets/water

# 4. 第一遍：天体与高度场（材质还建不了，因为要先有高度场）
UnrealEditor-Cmd Perihelion.uproject -ExecutePythonScript=.scratch/bootstrap_slice.py

# 5. 第二遍：材质、覆盖、地图
UnrealEditor-Cmd Perihelion.uproject -ExecutePythonScript=Tools/build_slice.py
```

### 为什么必须两遍？

`build_slice.py::main()` 的第一件事是 `terrain_attributes()`——把高度场烘成属性纹理数组给材质用。但高度场是**后面** `build_bodies()` 才导入到 `DA_Dawnhollow` 里的。所以第一次跑必然在这里抛：

```
RuntimeError: Dawnhollow has no imported height field yet: run the slice once without terrain attributes
```

而“不带属性跑一遍”又不成立——材质强制要求属性非空。于是引导脚本先只做“导入表面 + 建天体”（材质参数传 `None` 的字典），让高度场落地；第二遍才有属性可用。

这是**构建顺序上的循环依赖**，不是 bug。要复现这个世界，绕不开这两步。

### 幂等：为什么改一点东西不用等半小时

每个资产生成函数都带“戳记”：

```python
stamp = stamp_of("planet-v26", PLANET_CODE, layers, far_layers, ..., attributes, ...)
kept = unchanged(path, stamp)
if kept:
    return kept
```

戳记是“所有输入”的指纹（含 HLSL 源码字符串本身）。**改了什么就只重建什么**：改 `PLANET_CODE` 会重建所有行星材质；只改某个天体的半径，地形会重建但材质不会。这套机制让迭代从“半小时”降到“几十秒”。

---

## 12. 关键数字总表

| 项 | 值 | 出处 |
|---|---|---|
| Dawnhollow 半径 / 重力 / 影响球 | 5000 m / 10.5 m/s² / 60 km | `build_slice.py:4601` |
| Dawnhollow 轨道 / 自转 | 400 km / 6600 s，自转 1650 s | 同上 |
| Hush 半径 / 轨道 / 影响球 | 1400 m / 24 km / 5.5 km | `build_slice.py:4644` |
| Aubade 半径 / 重力 | 15 km / 110 m/s² | `build_slice.py:4573` |
| 太阳照度 / 视直径 | 95000 lux / 4.3° | `PerihelionSkyRig.h:30` |
| 地形面分辨率 | 1024（Dawnhollow）/ 512（Hush） | `build_slice.py:4588,4639` |
| 地形块数 | 864 / 384 | 6 × 12² / 6 × 8² |
| 地形块尺寸 / 格点间距 | 约 650 m / 约 7.7 m | 7854 m ÷ 12；面弧长 ÷ 1024 |
| 地形块裙边 | max(200 cm, 半径 1.4%) | `PerihelionPlanetBuilder.cpp:272` |
| 近地面网格 | 6 圈 × 96 半格，0.25 m 起每圈翻倍，铺到约 770 m | `build_slice.py:1075` |
| 近海网格 | 6 圈 × 64 半格 × 0.5 m | `build_slice.py:2156` |
| 海浪带 | 512 m/64 s + 96 m/24 s | `ocean_fft.py` |
| 岩石位移上限 | 7 m | `build_slice.py:697` |
| 跟随碰撞片 | 96 m | `PerihelionGroundPatch.h:23` |
| 扫描表面组数 | 12 组 × 4 张图 | `build_slice.py:37` |
| 地面覆盖规则 | 104 条 | 构建日志 |
| 生成材质资产 | 29 个 | 校验脚本输出 |
| 地形最高点 | -344 .. 432 m（烘焙统计） | `bake.log` |

---

## 13. 设计取舍：为什么不用 Landscape、不烘碰撞

| 选择 | 常见做法 | 这里为什么不同 |
|---|---|---|
| 球面地形 | UE Landscape（平面 + 高度图） | Landscape 是方形平面；这里要 5 km 的球，且要“绕一圈”走路 |
| 地形几何 | 一整块网格 / 虚拟高度场 | Lumen 的光照卡片按网格分配，整块球=全星球共用几张卡片，没有反弹光细节 |
| 近地面细节 | 全球高分辨率 LOD | 全球 0.25 m 要几亿顶点；相机跟随的细网 + 解析高度函数便宜得多 |
| 碰撞 | 烘焙碰撞网格 | 全球碰撞几百 MB 且不能流送；96 m 跟随片只覆盖你走得到的范围 |
| 世界来源 | BeginPlay 从 JSON spawn | 运行时 spawn 会每帧打废 Lumen/阴影缓存；现在的做法是“资产 + 时间函数” |
| 天空 | 每个行星一套 SkyAtmosphere | 只有参考行星有真实大气；远处行星用便宜的壳层材质 |
| 单位 | 统一用厘米 | 定义资产用米（对齐设计文档），边缘转换；混用是这个工程最容易踩的坑 |

### 已知缺陷（作者自己写在文档里）

- 站在峭壁上脚会陷进岩石浮雕（碰撞片只带微起伏）
- 河流很弱：侵蚀切出的是 V 形沟，不是能拍照的平底河谷
- 云从轨道上看还不够好，所以默认不开（要 `-PerihelionWeather` 指定）
- 冰川（裂缝、蓝冰、冰碛）还没做

---

## 14. 读代码的三个陷阱

### 陷阱一：仓库里有两代世界实现

| 代 | 入口 | 状态 |
|---|---|---|
| 第一代（Godot 移植） | `APerihelionWorld` + `ACelestialBody` + `PerihelionWorld.cpp`（`Build()` 从 JSON 造世界） | 兼容路径，`GlobalDefaultGameMode` 还指着它 |
| 第二代（当前） | `APerihelionBody` + `UPerihelionFrameSubsystem` + `APerihelionSliceGameMode` | `Maps/System` 用的是这套 |

看到 `PerihelionWorld.cpp` 里“每帧把行星摆到位置”的代码不要当成现在的做法——那正是 `DIRECTION.md` 里被否掉的方案。

### 陷阱二：米和厘米混在两套 API 里

- `PerihelionBodyDefinition`：米、m/s²
- `APerihelionBody::RadiusCm()`、`AltitudeCm()`、`GravityAt()`：厘米、cm/s²
- 材质 HLSL：**厘米**（`P = 世界坐标厘米`），所以 `pm = P * 0.01` 才是米

一个典型的 bug 形态：在 C++ 里用米去调厘米接口，得到的结果小了 100 倍，看起来像“地形太扁”。

### 陷阱三：CPU 和 GPU 必须用同一份数学

至少三处：

1. 高度采样：`HeightM()` 的 Catmull-Rom ↔ `NEAR_GROUND_CODE` 的三次插值
2. 微起伏：`FPerihelionTerrain::MicroReliefM` ↔ `PLANET_RELIEF`
3. 海浪高度：`SeaSurfaceM()` 的波表求和 ↔ `PerihelionOcean.usf` 的 FFT

改一处必须改另一处，否则会出现“草浮在空中”“脚陷进水里”这类只在特定距离可见的 bug。

---

## 15. 文件索引

### 构建脚本（Python）

| 文件 | 行数级别 | 职责 |
|---|---|---|
| `Tools/build_slice.py` | ~4900 | 内容构建总入口：表面导入、材质图、天体、地图 |
| `Tools/terrain/bake.py` | ~110 | 多分辨率侵蚀烘焙 → `.ephf` |
| `Tools/terrain/world.py` | — | 七个区域的设计形状 |
| `Tools/terrain/erode.py` | — | 水力侵蚀求解器 |
| `Tools/terrain/water.py` | — | 海面法线图（chop/swell） |
| `Tools/terrain/ocean_fft.py` | — | 两带海浪 FFT 烘焙 |
| `Tools/build_audio.py` | — | 导入音效、建 `DA_Audio` |

### 运行时（C++）

| 文件 | 职责 |
|---|---|
| `Public/Frame/PerihelionFrameSubsystem.h` | 参考系、引力、轨道、rider 交接 |
| `Public/Frame/PerihelionBody.h` | 天体 Actor（被动容器） |
| `Public/Frame/PerihelionBodyDefinition.h` | 天体定义资产（物理/轨道/地形/海/覆盖） |
| `Public/Frame/PerihelionHeightField.h` | `.ephf` 的运行时形态与采样 |
| `Public/Frame/PerihelionGroundSurface.h` | 近地面细网格 |
| `Public/Frame/PerihelionGroundPatch.h` | 96 m 跟随碰撞 |
| `Public/Frame/PerihelionSeaSurface.h` | 近海波形与 CPU 波高 |
| `Public/Frame/PerihelionOceanSim.h` | GPU 海面模拟（四层级联） |
| `Public/Frame/PerihelionSkyRig.h` | 太阳/大气/云/星空/雾/分级 |
| `Public/Frame/PerihelionGroundCover.h` | 生长规则驱动的植被 |
| `Public/Player/PerihelionPlayer.h` | 玩家、喷气、重力方向 |
| `Public/SimulationMath.h` | 轨道、引力、时间膨胀的纯数学 |

### 编辑器构建器（C++，只在构建期跑）

| 文件 | 职责 |
|---|---|
| `PerihelionEditor/Public/PerihelionPlanetBuilder.h` | `BuildTerrain` / `BuildTerrainAttributes` / `BuildOcean` / `BuildSeaGrid` / `BuildBasaltColumns` / `BuildGrassClump` / `BuildScatter` |
| `PerihelionEditor/Public/PerihelionMaterialBuilder.h` | 材质节点的底层封装（连线、参数、用法标记） |
| `PerihelionEditor/Public/PerihelionCloudBuilder.h` | 体积云纹理、波浪体积纹理导入 |
| `PerihelionEditor/Public/PerihelionInputBuilder.h` | Enhanced Input 资产 |

### 着色器

| 文件 | 职责 |
|---|---|
| `Shaders/PerihelionOcean.usf` | 海面 FFT：频谱 → 逆变换 → 组装（位移/坡度/泡沫） |

### 设计文档（英文，但信息密度最高）

| 文件 | 内容 |
|---|---|
| `../docs/unreal/DIRECTION.md` | 全部设计决定、每次返工的原因、性能数字 |
| `../docs/research/*.md` | 地形、海洋、音频、性能、着色等专题研究 |

---

## 附：如果你要动手改，从哪开始

| 想做的事 | 改哪里 | 注意 |
|---|---|---|
| 改地形形状 | `Tools/terrain/world.py`，重跑 `bake.py` | 2 分钟烘焙 + 地形全量重建（几分钟） |
| 改地表配色/混合 | `build_slice.py` 的 `PLANET_CODE` | 戳记变化 → 材质重建，地形不动 |
| 改近地面精度 | `GROUND_GRID` + `NEAR_GROUND_CODE` | 必须同时改 `HeightM()` 的插值 |
| 加一种地表 | `SURFACES` 表 + `import_surface` + 材质层权重 | 需要对应的 Poly Haven 扫描件 |
| 加一个天体 | `build_bodies()` 里加一段 + 定义资产 | 注意影响球不要互相重叠出“空隙” |
| 改手感 | `PerihelionPlayer.h` 的 `WalkSpeed` / 喷气常量 | 参考 `docs/research/controls_feel.md` 的实测依据 |
| 改光照风格 | `PerihelionSkyRig::ApplyGrade/ApplyTuning` | 可用 `-PerihelionSky "bias=...,fog=..."` 免编译试参数 |
