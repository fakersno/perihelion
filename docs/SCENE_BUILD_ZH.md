# Perihelion 场景搭建全流程解析

> 这份文档回答一个问题：**这套工程里的"场景"到底是怎么被造出来的？**
> 全部结论来自源码与构建脚本；关键处标注了文件与函数，方便跳过去看原文。
>
> - 说明：本仓库包含星球生成管线（`unreal/Tools/`）及其依赖的最小 UE C++ 模块源码（`unreal/Source/`）；完整 Unreal 工程的 Content 资产、第三方插件与引擎二进制不在开源仓库内
> - 阅读顺序建议：先看第 1 章的流水线图，再按层往下读
> - 与 `WORLD_BUILD_ZH.md` 的关系：那篇讲"世界观的实现"，这篇讲"**从零到能站在里面的场景**"这件事本身，
>   并且按当前代码更新（现在有 5 个天体、地形是分块而不是单网格、Thalassa 带三级 LOD）

---

## 目录

1. [结论先行：这里没有"摆"场景](#1-结论先行这里没有摆场景)
2. [一条流水线，三层成本](#2-一条流水线三层成本)
3. [底座：三条必须先接受的约定](#3-底座三条必须先接受的约定)
4. [第 1 层：设计地形（world.py）](#4-第-1-层设计地形worldpy)
5. [第 2 层：让水去雕刻（erode.py）](#5-第-2-层让水去雕刻erodepy)
6. [第 3 层：烘焙成 .ephf](#6-第-3-层烘焙成-ephf)
7. [第 4 层：进引擎，变成可采样的资产](#7-第-4-层进引擎变成可采样的资产)
8. [第 5 层：切成 Nanite 块](#8-第-5-层切成-nanite-块)
9. [第 6 层：脚下的近地面网格](#9-第-6-层脚下的近地面网格)
10. [第 7 层：材质是 Python 画出来的](#10-第-7-层材质是-python-画出来的)
11. [第 8 层：海](#11-第-8-层海)
12. [第 9 层：天空、光与空气](#12-第-9-层天空光与空气)
13. [第 10 层：地表覆盖与布景](#13-第-10-层地表覆盖与布景)
14. [第 11 层：地图与运行时装配](#14-第-11-层地图与运行时装配)
15. [构建流水线与幂等](#15-构建流水线与幂等)
16. [五个世界的参数对照](#16-五个世界的参数对照)
17. [设计取舍：为什么不用 Landscape](#17-设计取舍为什么不用-landscape)
18. [读代码的六个陷阱](#18-读代码的六个陷阱)
19. [文件索引](#19-文件索引)
20. [想改什么，改哪里](#20-想改什么改哪里)

---

## 1. 结论先行：这里没有"摆"场景

传统的 UE 关卡搭建是"摆"：美术拖一棵树、拖一块石头、刷一片地形、放一盏灯。

Perihelion 不是。它的场景是**算出来、烘出来、装配出来**的：

```
一份 1024×1024×6 面的高度场（约 2 分钟离线烘焙）
        │
        ├─ 变成 864 块 Nanite 地形网格（构建期，几分钟）
        ├─ 变成 1 张立方体深度图（海的水深）
        ├─ 变成 1 张属性纹理数组（坡度/水流/新岩/冰/覆盖）
        └─ 变成 1 套材质（HLSL 写在 Python 字符串里）
                │
                └─ 进游戏：地图里只有 5 个天体 Actor + 1 个天空 Actor + 1 个 PlayerStart
```

地图本身极干净，因为**场景的复杂度不在地图里，在资产里**。

**类比**：像做电影布景。传统做法是美术在棚里一件件摆；这里的做法是先做一张精确的地形模型（泥稿 + 水流冲刷），
再用模具翻出一块块拼装件（Nanite 块），最后在拍摄现场只放"演员站的位置"和"灯"。

### 为什么非要这么绕

三个硬约束，任何一个都足以否掉"运行时拼"的做法：

| 约束 | 后果 |
|---|---|
| 世界是半径 5 km 的球（Thalassa 是 100 km） | 均匀 1 m 网格是几亿顶点，内存与构建时间都不可接受 |
| Lumen / 虚拟阴影图按"网格"分配光照缓存 | 每帧新建或移动网格会把缓存打废，画面闪烁且掉帧 |
| 角色移动组件假设"脚下的地面是静止的" | 行星每帧公转自转，标准 CharacterMovement 会崩 |

所以：**几何必须在构建期固化成资产，运行时只做位姿与参数更新**。

---

## 2. 一条流水线，三层成本

```
┌────────────────────────────────────────────────────────────────────────────┐
│ 第 1 层  离线地形（纯 Python + numpy/numba，不需要引擎）                    │
│   Tools/terrain/world.py      设计：大陆、火山口、裂谷、台地、冰盖          │
│   Tools/terrain/erode.py      侵蚀：水往低处流，切出河谷，碎石堆坡           │
│   Tools/terrain/bake.py       多分辨率细化 256→512→1024，写 .ephf           │
│   成本：约 2 分钟（16 核），一次性                                        │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ dawnhollow_1024.ephf（高度 + 4 张 8 位图）
┌───────────────────────────────▼────────────────────────────────────────────┐
│ 第 2 层  资产构建（编辑器内 Python，调用 C++ 构建器）                       │
│   Tools/build_slice.py                                                      │
│     ├─ 导入 12 组扫描表面（diffuse / normal / arm / height）                │
│     ├─ PerihelionPlanetBuilder.BuildTerrain → 864 块 Nanite 网格              │
│     ├─ BuildTerrainAttributes / BuildTerrainHeights → 两张纹理数组          │
│     ├─ BuildOcean / BuildDepthMap / BuildStreams → 海与河                   │
│     ├─ 材质图（Custom 节点里塞 HLSL）+ 材质实例                            │
│     ├─ BuildBasaltColumns / BuildGrassClump / BuildSeaGrid                  │
│     ├─ 写天体定义资产 DA_*（物理/轨道/地形/海/覆盖规则）                    │
│     └─ build_map()：建 /Game/Perihelion/Maps/System                           │
│   成本：首次十几分钟，之后靠戳记增量（几十秒）                              │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ Content/（数 GB 资产）
┌───────────────────────────────▼────────────────────────────────────────────┐
│ 第 3 层  运行时（C++，每帧）                                                │
│   UPerihelionFrameSubsystem  按时间函数摆好所有天体，参考天体钉在原点         │
│   APerihelionBody::Rebuild   照定义资产装配可见部件（纯容器，无逻辑）         │
│   UPerihelionGroundSurface   近地面细网格跟着相机跑，材质负责"铺到球面上"     │
│   UPerihelionGroundPatch     96 m 跟随碰撞片                                  │
│   UPerihelionGroundCover     按规则在相机周围"长"出草和石头                   │
│   UPerihelionSeaSurface      近海波形网格 + CPU 波高                          │
│   APerihelionSkyRig          一盏太阳 + 大气 + 雾 + 星空 + 分级               │
│   成本：每帧几毫秒                                                          │
└────────────────────────────────────────────────────────────────────────────┘
```

**为什么必须分三层**：因为三层的成本结构完全不同。
侵蚀是"CPU 跑几分钟"，只能在编辑器外离线做；建资产要开引擎、跑几分钟；运行时只有数学和跟随网格，必须压在每帧几毫秒。
把三者混在一起（比如运行时生成地形），就会得到"进游戏等 5 分钟、每帧掉到 15 fps"的结果。

---

## 3. 底座：三条必须先接受的约定

### 3.1 定义用米，引擎用厘米

`PerihelionBodyDefinition.h` 顶部写得很清楚：

```cpp
// Lengths are metres and accelerations m/s² so the numbers match the design docs;
// code converts to Unreal centimetres at the edges.
```

- 定义资产：`RadiusM = 5000`、`SurfaceGravity = 10.5`
- 运行时代码：`RadiusCm()`、`SurfacePointCm()`、`GravityAt()` 返回 cm、cm/s²
- 材质 HLSL：`P` 是**世界坐标厘米**，所以 `float3 pm = P * 0.01;` 才是米

**这是这套代码最容易踩的坑**：在 C++ 里拿米去调厘米接口，结果小 100 倍，看起来像"地形太扁"。

### 3.2 不是 UV 球，而是 cube-sphere（立方体球）

球面网格最怕极点：UV 球在两极会挤成一点，网格密度差几十倍，法线也会出问题。

这里用**立方体投影**：6 个面，每个面 `Resolution × Resolution` 个格子，格子方向由 `tan()` 变形：

```cpp
// PerihelionPlanetBuilder.cpp
double Warp(int32 K) {
    const double T = (K - Resolution) / Resolution;   // -1..1
    return FMath::Tan(T * UE_DOUBLE_PI / 4.0);
}
return FVector(Warp(Key.X), Warp(Key.Y), Warp(Key.Z)).GetSafeNormal();
```

`tan` 把"平面上的均匀格子"映射成"球面上近似均匀的格子"——面中心与面角的格子大小接近，不会出现极点挤压。

代价是：**6 个面的边缘会重复顶点**。代码的选择是"不建全局查找表"：

> Faces keep their own copies of the points along shared edges. The positions are identical
> (the same direction evaluates to the same height), so nothing gaps, and tens of millions of
> points need no lookup table.

即：同一条边被两个面各算一次，位置天然相同，就不会开裂。这是用一点重复计算换掉了巨大的索引表。

### 3.3 参考系：把玩家脚下的天体钉死在原点

这是整套设计的心脏，也是"场景能稳定渲染"的前提。

问题很朴素：行星在公转、在自转。如果每帧真的把行星挪到它该在的位置，玩家脚下的地面每帧都在动——
Lumen 的表面缓存、虚拟阴影图缓存全部失效，角色移动组件也会崩。

解法（`UPerihelionFrameSubsystem` 头文件注释）：

```
Every body's pose is a pure function of time (orbit + spin). Each tick the subsystem picks the
reference body (the one whose sphere of influence contains the observer) and places every body
relative to it, so the reference body rests at the world origin and never moves.
```

三条要点：

1. **姿态是时间的纯函数**：`Orbit::Position(t)` 解开普勒方程，自转是 `phase + 2πt/period`。
   没有积分、没有误差累积，任意时刻可直接求值——"读档""快进"都只是一次函数调用。
2. **每帧选参考天体**：谁的引力影响球包含观察者，谁就是参考；在太空里参考是恒星的惯性系。
3. **换参考系（hand-over）**：跨越影响球的那一帧，所有 `IPerihelionFrameRider`
   （玩家、飞船、侦察机）按 `OldToNew` 变换重算位姿与速度，画面不跳。

**类比**：拍电影时的转盘。你以为摄影机在绕演员转，其实是演员站在转盘上、摄影机不动。
但为了省渲染，导演让**转盘不转**，改成把整个布景（星空、太阳、月亮）反着转。

---

## 4. 第 1 层：设计地形（world.py）

`Tools/terrain/world.py` 只做一件事：**给定一个球面方向，返回这里的高度和岩性**。
它是纯数学，不依赖引擎，可以被侵蚀器反复调用几百万次。

### 4.1 用"叶瓣"堆大陆

```python
# 中心方向, 角半径(弧度; 0.2 rad ≈ 1 km), 内部高度(m), 类型
LANDS = np.array([
    [*HOLLOW, 0.37, 150.0, SHIELD],
    [*unit(0.80, 0.25, 0.52), 0.33, 250.0, GLACIATED],   # 峡湾高地
    ...
])
```

每块大陆是一个"叶瓣"（lobe）：一个中心方向 + 一个角半径。落在半径内越深，`inland` 越大：

```python
c = 1.0 - angle(wx, wy, wz, lands[k, :3]) / lands[k, 3] + ragged
```

多个叶瓣重叠时，高度按 `(c + 0.25)²` 加权平均——所以两块大陆接壤处是平滑过渡，不是硬拼接。

### 4.2 海岸线不是圆的

两个手段让海岸线"脏"起来：

1. **查询位置被噪声推歪**：`wx = x + 0.13 * fbm(...)`——海岸线整体蜿蜒。
2. **边缘加两级锯齿**：`ragged = 0.30 * fbm(f×3.4) + 0.13 * fbm(f×11)`——每个海湾、每个岬角都不一样。

这 0.10 的常数让每块陆地"稍微大一圈"，避免叶瓣边缘正好落在海平面上形成一圈完美圆弧。

### 4.3 九种地表类型，各有各的噪声

```python
SHIELD, GLACIATED, MOSS, ICE_PLATEAU, PLAIN, RIFTLAND, TABLELAND, FLATS, ISLET = range(9)
```

| 类型 | 加什么噪声 | strata |
|---|---|---|
| `GLACIATED` 冰川高地 | 210 m 的 ridged 噪声（刀刃状山脊） | 0.45 |
| `MOSS` 苔原 | 45 m fBm + 7 m 圆丘（老熔岩鼓包） | 0.2 |
| `ICE_PLATEAU` 冰盖高原 | 90 m ridged | 0.4 |
| `RIFTLAND` 裂谷带 | 50 m fBm + 60 m ridged | 0.25 |
| `TABLELAND` 桌状山 | 30 m fBm | **1.0**（层理最强） |
| `FLATS` / `PLAIN` 潮滩/冰水平原 | 6 m fBm（几乎平） | 0.0 |
| `SHIELD` 盾状火山 | 40 m fBm，随 `deep` 增强 | 0.25 |

**关键点**：这里的噪声是"大形状"，不是"细节"。细节交给侵蚀。

### 4.4 七个地标是"写"出来的

Dawnhollow 有七个互相区分的地标，每个都是一段显式几何，不是碰运气碰出来的噪声：

**The Hollow（破火山口，星球名字的来源）**

```python
rim = 1040.0 * (1.0 + 0.09*fbm(...) + 0.03*fbm(...))       # 环壁半径约 1040 m
gap = exp(-((sin((b - 4.35) * 0.5)) / 0.075) ** 2)         # 一个方位上的缺口（通海）
if r > rim:   # 外坡：盾状火山
    shield = 320.0 * crest * (1 - smoothstep(rim, 2500, r)) ** 1.35
else:         # 内圈：湖底 + 小岛 + 湖岸台地（村子所在）
    floor = -52.0 + 16.0*fbm(...) - 25.0*gap
    bench = (13.0 + 6.0*home + 4.0*fbm(...)) * shelf
```

四件事同时被写进去：环壁、通海缺口、湖心岛、内岸熔岩台地（`bench`，也就是 Cradle 村子的地基）。

**The Rift（裂谷）**：用"大圆线段距离"定义一条断裂带，两侧抬起（shoulders）、中间下切 80 m，
再沿线段摆 13 个火山渣锥（cinder cone），并把 `young` 标成 1（全新熔岩）。

**The Table Lands（桌状山）**：9 个台地，每个的轮廓被两级噪声打碎（"冰川啃过的边缘，永远不是圆"），
部分带第二层台阶：

```python
mesa = 1.0 - smoothstep(edge, edge + 40.0, rm)
tier = (1.0 - smoothstep(edge*0.45, edge*0.45+30.0, rm)) * (1.0 if k % 3 == 0 else 0.0)
h = max(h, (h + apron) * (1 - mesa) + (top + 55.0 * tier) * mesa)
```

**The Strand（潮滩）**：一个很宽很浅的架子，高度被强行拉到 -3.5 m 附近，给潮汐留出"涨落可见"的舞台。

**The Sandur（冰水沉积平原）**：把高度压成 1.5~19.5 m 的缓坡，一直缓到海里。

### 4.5 三个"岩性"字段，决定侵蚀怎么咬

除了高度，`design()` 还返回三个 0..1 的量：

| 字段 | 含义 | 对侵蚀的影响 |
|---|---|---|
| `hard` | 硬岩 | 抗蚀；`hard=0.9` 的地方立成悬崖（台地顶盖、火山口壁） |
| `strata` | 层理强度 | 软硬互层的熔岩"千层饼"，蚀出阶梯状陡坎 |
| `young` | 新熔岩/火山渣 | 还没被风化，几乎不蚀 |

这三个量一路传到材质里（顶点色的 B 通道、`young` 图），所以"看起来是同一块地的石头"这件事是**从地质模型一路贯穿到着色**的。

### 4.6 冰盖是最后盖上去的

```python
def ice(dirs, height, kind, seed=7):
    """Lays the ice cap over the eroded rock."""
```

冰盖不参与侵蚀——它是在岩石表面蚀完之后，**额外叠上去的一层**：

- 中心厚 190~460 m，边缘用 `smoothstep(0.32, 0.40, a)` 收成斜坡（不是一堵墙）
- 低于约 110 m 没有冰，高于 220 m 才是全厚度——否则冰会灌满每条山谷，在海岸立起几百米高的冰墙
- 输出 `ice` 图（0..1），供材质画蓝冰与雪线

---

## 5. 第 2 层：让水去雕刻（erode.py）

### 5.1 为什么必须有侵蚀

纯噪声做出来的地形是"捏橡皮泥"：每个尺度都一样均匀地起伏，山谷不汇流，山脊不成线。
真实地形的统计特征是**谷底平缓、山脊陡峭、支流汇干流**——这个特征只有"水往低处流"能造出来。

`erode.py` 的 docstring 把算法写得很清楚：

```
Each step:
 1. Fill pits just enough that every point has a way down to the sea (Priority-Flood ...), and
    send each point's water to its steepest lower neighbour (D8).
 2. Add up the area draining through every point: the size of the river there.
 3. Lower each point at a rate K * area^m * slope (the stream power law, m = 0.5), solved
    implicitly from the sea upward so that large steps stay stable (Braun and Willett 2013).
 4. Let slopes steeper than scree can stand slump (thermal erosion to the talus angle).
```

翻译成人话：

1. **填坑**：先保证每个点都有一条路能流到海（不然水会困在洼地里）。用 Priority-Flood 加一点点坡度。
2. **算汇水面积**：每个点上游有多少水经过——这就是"这里的河有多大"。
3. **下切**：河道下切速度 ∝ 面积^0.5 × 坡度。大河切得快，小溪切得慢，于是自动长出"支流汇干流"的树状网络。
4. **崩塌**：坡度超过碎石能维持的角度就塌下来（热侵蚀到休止角），形成崖下的碎石坡。

### 5.2 一个连通的图，河流跨过立方体的接缝

立方体球有 6 个面，接缝处的顶点是重复的。侵蚀必须把它们当成一个点，否则河流会在接缝处断掉：

```python
# erode.graph(n)：把 6 个面边界上重复的顶点合并成全局 id
keys = np.round(dirs[border] * 1e6).astype(np.int64)
_, inverse = np.unique(keys, axis=0, return_inverse=True)
```

`round(dir * 1e6)` 做哈希——同一方向必然得到同一 id，于是"河流跨过立方体接缝就像接缝不存在"。

### 5.3 分四级细化，而不是一次性算 1024

```python
# (每面分辨率, 海在低位的步数, 海在今日位置的步数)
plan = [(256, 110, 0), (512, 60, 0), (1024, 34, 6), (2048, 14, 5)]
```

为什么这么排：

- 256 级先跑 110 步——大河谷的走向在这一级就定了，成本最低。
- 每翻一级，先上采样，再撒 0.35 m 的随机扰动——“给新支流一个起点”。
- 1024 级最后跑 6 步、2048 级跑 5 步，但海平面已经回到今天的位置——这几步是在"今日海岸线"上做最后的修饰。

**类比**：像画油画。先大笔铺大色块（256），再中笔找结构（512），最后小笔修边（1024）。

### 5.4 先让海退 60 m，再让海涨回来

这是"峡湾"的成因，也是这套地形最有意思的一处设计：

```python
height, area = erode.run(height, steps=low_steps, sea_level=-60.0, **common)
if high_steps:
    height, area = erode.run(height, steps=high_steps, sea_level=0.0, **common)
```

- 海平面在 -60 m 时，河流会一直切到 -60 m 的海底——切出深深的 V 形河谷。
- 海平面回到 0 时，这些河谷的下游被海水淹没——于是有了峡湾、溺谷、潮滩水道。

如果一开始就用今天的海平面，河流只会在海边停下，永远切不出峡湾。

### 5.5 河床要"拓宽"，否则只有 V 形沟

侵蚀只切出 V 形沟，不是能拍照的平底河谷。所以额外跑一遍 `erode.floors()`：

```python
height, floor, area = erode.floors(height, np.clip(reaches(dirs, 311), 0.45, 1.7))
height, area = erode.run(height, steps=2, dt=60.0, creep=0.01, ...)
```

`reaches` 是一张"河段宽窄"噪声图（1.0 ± 0.55），让有的河段宽、有的窄，不是一条等宽的渠。
紧接着两步小坡度的"蠕变"侵蚀，让新挖出来的谷壁塌成能站住的坡度。

---

## 6. 第 3 层：烘焙成 .ephf

`bake.py` 的产出是一个自定义二进制文件，格式极简（写在文件末尾）：

```
"EPHF" | int32 resolution | float32 low | float32 high
| uint16 heights[6*(N+1)²]   ← 0..65535 线性映射到 [low, high] 米
| uint8 flow[]  uint8 young[]  uint8 ice[]  uint8 cover[]
```

**为什么用 uint16**：1024 分辨率是 6×1025² ≈ 630 万点。float32 是 25 MB，uint16 是 12.6 MB，
而且高度范围只有几百米，65536 级的量化误差是厘米级——完全够用。

四张 8 位图各有用途：

| 图 | 含义 | 谁在用 |
|---|---|---|
| `flow` | 水流强度 0..255 | 地面材质（湿痕、河床色）、溪流网格的生成阈值 |
| `young` | 新熔岩/火山渣 | 材质（黑玄武岩 vs 苔藓）、`hard` 的补充 |
| `ice` | 冰川冰 | 材质（雪线以上的冰面、冰裂缝） |
| `cover` | 覆盖度：0 裸沙石 .. 128 地衣熔岩 .. 255 深苔藓 | 材质配色、草的密度规则、石头长不长苔 |

`flow` 的算法值得单独说一句：

```python
flow = np.clip((np.log10(np.maximum(area, 1.0)) - 4.7) / 1.3, 0.0, 1.0) * (surface > 0) * (ice < 0.5)
```

用 `log10(汇水面积)` 而不是线性面积——因为河的"视觉宽度"跟流量的对数更接近，线性映射会让所有小溪都消失。

`cover` 则完全由"地表类型"决定：

```python
by_kind = np.array([0.90, 0.72, 1.00, 0.55, 0.00, 0.55, 0.80, 0.12, 0.85])  # SHIELD..ISLET
```

盾状火山 0.90（熔岩上长满地衣）、冰盖 0.55、平原 0.00（裸沙）、小岛 0.85。
再做高斯模糊（让两类地表之间过渡）、按海拔与坡度削弱、河谷底减 0.22（砾石滩）。

---

## 7. 第 4 层：进引擎，变成可采样的资产

### 7.1 `ImportHeightField`

`UPerihelionPlanetBuilder::ImportHeightField` 读 `.ephf`，生成 `UPerihelionHeightField` 资产
（`HF_dawnhollow`），并把它写进 `DA_Dawnhollow.Terrain.HeightField`。

**一旦设了 `HeightField`，下面所有程序化参数全部失效**（`Continents / Relief / Layers / Features / Craters`）——
因为这块地是"设计 + 侵蚀"出来的，不是噪声堆出来的。

### 7.2 采样：先把方向反算成格子坐标

`UPerihelionHeightField::Spot()` 做的正是 `DirectionOf()` 的逆运算：

```cpp
const double U = FMath::Atan(Dot(D, FaceAxes[Face][1]) / Along) / (UE_DOUBLE_PI / 4.0);
const double Gu = FMath::Clamp((U + 1.0) * 0.5 * Resolution, 0.0, Resolution - 1e-9);
```

注意注释：

> The grid is even in the angle across the face (the tangent warp), not in the flat coordinate.

也就是说：**网格在"角度"上均匀，不是"平面坐标"上均匀**。所以反算必须用 `atan`，不能用线性插值。

### 7.3 高度用 Catmull-Rom，属性用双线性

```cpp
auto Weights = [](const double F, double W[4]) {
    W[0] = F * (-0.5 + F * (1.0 - 0.5 * F));
    W[1] = 1.0 + F * F * (-2.5 + 1.5 * F);
    W[2] = F * (0.5 + F * (2.0 - 1.5 * F));
    W[3] = F * F * (-0.5 + 0.5 * F);
};
```

这是 Catmull-Rom 的三次权重，用 4×4 = 16 个点插值。**为什么不用双线性**：

> 双线性会让每个格子边缘出现折线状棱边，在 0.25 m 的近地面网格上能直接看到"8 米晶格"。

高度是"可见的几何"，必须三次插值；而 `Sample()`（读 flow/cover 那四张图）用双线性就够了，
因为它们是"颜色"和"密度"，不是几何。

### 7.4 CPU 和 GPU 必须用同一份数学

`NEAR_GROUND_CODE`（GPU 顶点着色器）里的三次插值公式，和 `HeightM()`（CPU）必须一字不差。
这是这套工程里出现次数最多的约束，后面还会遇到两次（微起伏、海浪）。

---

## 8. 第 5 层：切成 Nanite 块

`UPerihelionPlanetBuilder::BuildTerrain`（`PerihelionPlanetBuilder.cpp:215`）是整个构建期最重的一步。

### 8.1 两遍并行

```cpp
// ---- 2. Height range, then every vertex in parallel ----
ParallelFor(PointCount, [&](int32 Index) { Heights[Index] = HeightM(...); });
// 求 min/max
ParallelFor(PointCount, [&](int32 Index) { Globe.Vertices[Index] = Evaluate(D, ...); });
```

第一遍只算高度，为了得到 `MinHeight/MaxHeight`——因为顶点色里的"高度"通道要做 0..1 归一化。
第二遍才算完整顶点（位置、法线、颜色、UV）。630 万点，两遍都跑满 16 核。

### 8.2 为什么不用一整块球

代码注释直接回答（`PerihelionPlanetBuilder.cpp:268`）：

> One mesh for the whole globe would be seamless, but Lumen lights a mesh through a handful of flat
> cards and one coarse distance field: a planet-sized mesh gets no usable bounce light or shadow detail.

Lumen 给每个网格生成少量"光照卡片"和一个粗糙的距离场。如果整个星球是一个网格，
这几张卡片要覆盖 5000 米半径的地表——相当于用几张扑克牌给地球打光。

切成小块，每块有自己的卡片和距离场，光照才有细节。

### 8.3 裙边（skirt）与围裙（apron）

Nanite 会对每块独立简化。远处两块边缘不再严丝合缝，会露出背后的天空。两个补丁：

| 手段 | 做法 | 解决什么 |
|---|---|---|
| **裙边** | 每条边界的顶点生成一个"往球心方向拉 `SkirtCm`"的孪生顶点，缝成一圈双面裙 | 遮住发丝缝 |
| **围裙** | 每块向外多长 2 格（`Apron = 2`），压在邻居的同一表面上 | 裙边本身也会被简化掉，多长两格是"互相叠盖" |

```cpp
const float SkirtCm = FMath::Max(200.f, static_cast<float>(D.RadiusM * 100.0 * 0.014));
```

Dawnhollow 是 `5000 × 100 × 0.014 = 7000 cm = 70 m`。这个深度不是拍的——注释说"要从轨道上看时
Nanite 在块之间能拉开超过半径 1% 的缝"。

围裙的注释更精确：

> A skirt alone does not cure it (it is thin, and is simplified away too). So each visible chunk
> also reaches a couple of cells past its border, lying on the same surface as its neighbour.

### 8.4 一个顶点里塞了六个信息

`FSurfaceVertex` 只有四个字段，但装了很多东西：

```cpp
struct FSurfaceVertex {
    FVector3f Position;   // 星球本地厘米
    FVector3f Normal;
    FVector4f Color;      // R 坡度, G 湿度/水流, B 新熔岩, A 高度/冰
    FVector2f UV;         // U 海拔(米), V 大陆度 或 覆盖度(-1..1)
};
```

- **顶点色 R=坡度**：`1 - dot(Normal, Direction)`，材质直接用它决定"陡的地方露岩"
- **G=湿度**（有烘焙图时是水流，月球上是月海掩码）
- **B=新熔岩/喷出物**
- **A=高度归一化**（有烘焙图时是冰）
- **UV 不装 UV，装数据**：`U = 海拔米数`，`V = 大陆度/覆盖度`

因为材质是**世界对齐（triplanar）**的，不需要 UV 贴图——UV 通道空着，正好拿来传两个标量。
这是一个很典型的"把闲置通道用到极致"的做法。

### 8.5 批处理与内存

```cpp
constexpr int32 BatchSize = 64;
...
UStaticMesh::BatchBuild(Meshes, true);   // 多核构建
...
Mesh->ClearMeshDescriptions();           // 存盘后释放可编辑网格
```

注释解释了为什么必须清：

> The editable source geometry is on disk now; holding thousands of chunks' worth in memory is what
> runs a large planet's build out of RAM.

一个 650 m 见方的块，网格描述可能就是几十 MB；864 块全留在内存里，构建会 OOM。

### 8.6 碰撞：一块都不烘

```python
"collision_chunks_per_face": 0,
```

Dawnhollow / Hush / Cinnabar / Thalassa 全部是 0——**构建期一块碰撞网格都不生成**。

替代方案是 `UPerihelionGroundPatchComponent`：

- 96 m 见方的隐形碰撞片，`SizeM = 96`、`SpacingM = 1.5`（65×65 顶点，8192 三角形）
- 跟着玩家跑；玩家移动超过 `SizeM * 0.2`（19.2 m）才重建一次
- 顶点位置来自 `FPerihelionTerrain::SurfacePointCm`（**带微起伏**）
- `TickGroup = TG_PrePhysics`——必须在角色移动之前建好，否则那一步会踩空
- 离地 300 m 以上就清空（掉下去也能重建）

这是很清醒的取舍：全球碰撞网格要几百 MB 且无法流送；96 m 的跟随片只覆盖你走得到的范围。
代价是**它只带微起伏、不带岩石浮雕**，所以站在峭壁上脚会陷进石块里（`DIRECTION.md` 明确承认这个缺陷）。

### 8.7 数字

| 世界 | 半径 | 面分辨率 | 每面块数 | 总块数 | 块尺寸 | 格点间距 |
|---|---|---|---|---|---|---|
| Dawnhollow | 5 000 m | 1024 | 12×12 | **864** | ≈ 654 m | ≈ 7.7 m |
| Hush | 1 400 m | 512 | 8×8 | **384** | ≈ 275 m | ≈ 4.3 m |
| Cinnabar | 9 000 m | 1280 | 16×16 | **1536** | ≈ 884 m | ≈ 11.0 m |
| Thalassa | 100 000 m | 3072 | 16×16 | **1536** | ≈ 9 817 m | ≈ 51.1 m |

> 算法：一个面跨 90° 弧长 `π/2 × R`，除以块数得块尺寸，除以分辨率得格点间距。
> 源码注释里写的 "about 100 m each" 是 500 m 半径时代的旧值，别信注释里的量级，以代码为准。

---

## 9. 第 6 层：脚下的近地面网格

### 9.1 问题：脚下 7.7 米才有一个点

864 块拼起来的球，格点间距约 7.7 米。你站在地上，脚下 8 米才有一个顶点——石头会像积木。

做一张 0.25 m 分辨率的全球网格是不可能的（几亿顶点）。解法是**只在你脚下铺一张细网**。

### 9.2 六圈同心网格

```python
GROUND_GRID = {"rings": 6, "half_cells": 96, "spacing_m": 0.25}
```

- 6 圈同心方格，每向外一圈格距翻倍：0.25 → 0.5 → 1 → 2 → 4 → 8 m
- 最外圈铺到 `96 × 8 = 768 m`
- 网格本身是**平的**（在世界原点附近的一块方形网格），顶点着色器按高度函数把它抬起来

注意 `BuildSeaGrid` 的注释：网格只负责"每个顶点属于第几圈"，**位置全是材质的活**：

> Where the vertices go is all the material's work (it lays the grid on the sphere under the camera);
> the mesh only says which ring each vertex is in.

### 9.3 材质怎么把平面网格"贴"到球面上

近地面材质（`NEAR_GROUND_CODE`）拿到四个参数（每帧由 C++ 推给材质）：

| 参数 | 内容 |
|---|---|
| `GroundFace` | 当前面法线 + 星球半径 |
| `GroundU` / `GroundV` | 面的两个切向轴 + 相机在该面上的弧长坐标 |
| `GroundHole` | 洞的半径（米） |

顶点着色器：把平面坐标 `(u,v)` 反投影到球面方向 → 沿方向采样高度纹理 → 抬起顶点 → 算像素法线。

`UPerihelionGroundSurfaceComponent::Place()` 负责选面：

```cpp
constexpr double FaceHysteresis = 1.15;
if (Face == INDEX_NONE || Dot(Direction, FaceN[Face]) * FaceHysteresis < NearestAlong) {
    Face = Nearest;
}
```

1.15 是**滞回系数**：只有当另一个面明显更合适时才换面，避免相机正好在接缝上时每帧来回切、网格抖。

### 9.4 挖洞：粗网格要让位

细网格铺上来之后，下面的 864 块粗网格必须"挖一个洞"，否则会顶穿细网格（z-fighting）。

做法：近地面材质和粗地形材质共享 `GroundHole` 参数；粗地形用 `M_Planet_*_Far` 变体，
在片元着色器里对洞内区域做 `clip`/不透明遮罩。

洞的半径：

```cpp
const double Coarsest = GateSpacingM * pow(2.0, Rings - 1);   // 8 m
HoleM = 0.96 * (HalfCells - 2) * Coarsest;                    // ≈ 722 m
```

比最外圈（768 m）小一点，留出重叠带——这样无论网格怎么 snap 到格点，洞的边缘都被细网格盖住。

### 9.5 什么时候显示

```cpp
static constexpr double HideAboveM = 1500.0;
Show(AltitudeM < (bDrawn ? HideAboveM : HideAboveM - 100.0));
```

1500 m 以上就不画了（100 m 滞回）。从这个高度往下看，细网格的收益已经小于它的开销。

---

## 10. 第 7 层：材质是 Python 画出来的

### 10.1 材质不是手连的，是代码生成的

`build_slice.py` 通过 `unreal.MaterialEditingLibrary` 一块块创建节点、连线：

```python
def connect(source, output, target, pin):
    """Wires two material nodes. A wrong pin name fails quietly in Unreal and leaves the input at
    its default, which renders as something plausible and wrong; here it stops the build."""
    if not EDIT.connect_material_expressions(source, output, target, pin):
        raise RuntimeError(...)
```

这段注释点出了要害：**Unreal 里连错引脚不会报错**，会安静地给你一张"看起来合理但其实错"的图。
所以作者给连线加了断言——构建期就炸，而不是等美术发现"怎么颜色不对"。

### 10.2 真正的着色逻辑写在 HLSL 字符串里

复杂的光照/混合不适合用节点表达，所以材质里塞的是 **Custom 节点 + HLSL 源码字符串**，
定义在脚本顶部（常量名 → 作用）：

| 常量 | 作用 |
|---|---|
| `PLANET_CELLS` | 立方体网格的单元噪声（区域划分） |
| `PLANET_WEIGHTS` | 按坡度/高度/湿度算五种地表的权重 |
| `PLANET_RELIEF` | 位移阶段：熔岩层台阶、裂缝、微起伏 |
| `PLANET_CODE` | 着色阶段：近/中/远三个尺度混合、湿痕、雪线 |
| `NEAR_GROUND_CODE` | 近地面网格的顶点抬升 + 像素法线 |
| `GROUND_HOLE_CODE` | 在粗地形上挖出近地面的洞 |
| `DISPLACE_CODE` | 距离淡出，避免远处位移闪烁 |
| `OCEAN_CODE` / `SEA_GRID_CODE` / `SEA_BANDS_CODE` | 远海、近海网格、波带 |
| `MOON_CODE` | 月面：高地/月海两套反照率 |
| `STARS_CODE` | 星空：约 4000 颗 + 银河带 |
| `AURORA_CODE` | 极光幕 |
| `STREAM_CODE` | 溪流：顺流而下的波纹 |
| `MIST_CODE` / `MOTE_CODE` | 地面雾、空气里的尘埃 |

**同一个 HLSL 片段被编译进两个阶段**（位移阶段和着色阶段），保证"凸出来的石头"和"看到的石头"是同一个形状。

### 10.3 三个变体解决"洞"

`make_planet_material()` 用 `variant` 参数生成三种材质：

| 材质 | 用在哪 | 特殊之处 |
|---|---|---|
| `M_Planet_<Body>` | 地形块（正常） | 完整地表着色 |
| `M_Planet_<Body>_Far` | 地形块（带洞） | `GROUND_HOLE_CODE` 把近地面范围挖空 |
| `M_Ground_<Body>_Near` | 近地面网格 | `NEAR_GROUND_CODE`：顶点抬升 + 更细的尺度混合 |

`stamp` 里包含 `land=terrain_heights()` 和 `attributes=terrain_attributes()`——**高度场一变，材质跟着重建**。

### 10.4 位移：让 Nanite 把石头"推"出来

```python
material.set_editor_property("enable_tessellation", True)
```

地形网格只有 7.7 m 一个点，但材质可以把每个像素级三角形沿法线推出去最多 **7 m**（`RELIEF_MAX_M = 7.0`）：

- 熔岩层像千层饼一样一层层凸出成台阶（`BED_M = 5.0`、`BLOCK_M = 2.6`、`BLOCK_TALL_M = 40.0`）
- 巨大的岩体被风化的节理切成方块
- 扫描件自己的高度图再叠在最上面
- 开阔地上是起伏的"微起伏"（`MOSS_MID_M = 1.6`、`MOSS_NEAR_M = 0.03`）

距离远了会淡出（`enable_displacement_fade`），否则远处会闪。

### 10.5 微起伏：C++ 里重复同一份数学

材质把地面推高了，那么草、石头、玩家、相机都必须站在"被推高之后"的地面上。
所以 `FEpheraTerrain::MicroReliefM()` 用 C++ 又实现了一遍同样的数学：

```cpp
static double MicroReliefM(const FVector& PositionM, double Cover, double Ice, double AltitudeM, double Flow);
```

注释写得很明确：`PLANET_RELIEF in Tools/build_slice.py: change one and change the other.`

### 10.6 全局参数：一个 MPC 管所有材质

`MPC_World` 是材质参数集合（Material Parameter Collection），只有两个向量参数：

| 参数 | 内容 | 谁写 |
|---|---|---|
| `MoonTide` | 指向潮汐天体的方向 + 潮汐振幅 | `APerihelionBody::SetTide()` 每帧 |
| `SkyState` | x = 夜晚程度（0 白天 .. 1 全黑） | `APerihelionSkyRig` 每帧 |

好处：**一次写入，全场景材质同时知道**。潮水退去时，沙滩会同时变湿、变镜面——不需要每个材质各算一遍。

### 10.7 材质里写死的"美术规则"

`DIRECTION.md` 的 "The look" 一节记录了这些规则，它们直接体现在 `PLANET_CODE` 里：

- 苔藓和地衣熔岩有**粗糙度下限**（0.92 / 0.84），不管扫描图的粗糙度贴图说什么——否则地面会像刷了清漆
- 反照率用**实测值**（干玄武岩 5%，苔藓草地 5~8%）——调暗了，天空反射会盖过地面本色
- 草叶法线**三分之二偏向"上"**，让草主要被它脚下的地面照亮，避免"一万根白线"
- 湿是"一处地方"而不是"一种状态"：只有渗水处和溪边岩石变暗发亮，沙滩只在浪线上
- 雪的边缘要脏（掺沙、掺岩），不能是一条干净的等高线

这些不是审美偏好，是量化过的：注释里写着"实测地面像素中比周围亮 12 L* 的占 5~18%，参考图里是 1~2%；现在是 1~3%"。

---

## 11. 第 8 层：海

海在这套系统里是"三份实现、一个真相"的典型。

### 11.1 远景：一个球 + 一张深度图

- `BuildOcean` 生成比星球略大（或同半径，海平面即 datum）的球
- `BuildDepthMap` 把"海底到海面"的深度烘成 **cube map**（2048/面）
- `OCEAN_CODE` 用深度做**浅滩光学**：浅处透出沙色、深处近黑、岸边泡沫、水下有 Snell 窗

深度图的编码很讲究（头文件注释）：

```
One byte per texel holds sqrt((depth + 8 m) / 72 m):
0 for land 8 m or more above the datum, 1 at 64 m deep and deeper,
finest where it matters, around the water's edge.
```

用 `sqrt` 而不是线性——**在水边（浅处）分辨率最高**，因为那里才是人眼最挑的地方。
2048/面 在 5 km 世界上是每 texel 不到 4 m。

### 11.2 近景：相机跟随的波形网格

```python
SEA_GRID = {"rings": 6, "half_cells": 64, "spacing_m": 0.5}
```

6 圈、中心 0.5 m 一格、最外圈 16 m 一格，铺到约 1024 m。
站立时地平线只有 110 m 远（5 km 星球），落在第三圈之内——所以近海的精度分配是"够用就好"。

它和远海的关系也是"挖洞"：远海球在近海网格范围内被材质挖空（`OceanFarMaterial` 的实例参数每帧更新）。

### 11.3 波浪：烘焙 / GPU / CPU 三处一致

| 位置 | 实现 | 用途 |
|---|---|---|
| 烘焙 | `Tools/terrain/ocean_fft.py`（numpy，离线） | 生成频谱与最强波表 |
| GPU | `Shaders/PerihelionOcean.usf` + `UPerihelionOceanSim` | 每帧算 FFT，写进材质读的贴图 |
| CPU | `UPerihelionSeaSurfaceComponent::WaveHeightM` | 浮力、涉水判定、水下切换 |

烘焙是两带（`ocean_fft.py` 的 `BANDS`）：

| 带 | 空间周期 | 时间周期 | 内容 |
|---|---|---|---|
| swell（涌浪） | 512 m | 64 s | 远海传来的长涌，100 m 波长、1.2 m 高 |
| wind（风浪） | 96 m | 24 s | 本地风在 8 km 水面上吹出的浪（JONSWAP，11 m 波长、0.44 m 高） |

两带的周期**故意互质**（64 与 24 的最小公倍数 192 s），所以合起来要 192 秒才重复一次——看不出循环。

GPU 侧把这"带"当作"级联"（cascade，最多 4 级，`UPerihelionOceanSim::MaxCascades`），
每级一张 256 texel 的 patch，各自算 FFT 再合成；CPU 侧不跑 FFT，而是**把这几十条最强波直接求和**
（`FPerihelionSeaBand::Waves`：每波给波数、角频率、复振幅）。参数来自同一份烘焙，所以和 GPU 画出来的一致到厘米级。

**类比**：像录音棚里的三套监听——母带（烘焙数据）只有一份，监听音箱（GPU 绘制）、耳机（CPU 物理）各自还放，
但都对着同一份母带校准。

### 11.4 潮汐：给月亮留的"呼吸"

Dawnhollow 的 `TideAmplitudeM = 5`，由 Hush 引起。`APerihelionBody::SetTide()` 每帧把
"指向 Hush 的方向"写进 `MPC_World.MoonTide`，材质按这个方向把海面抬起 5 米。

海面材质抬起了，**地面材质也得知道**——否则潮水退了，沙滩还是干的。所以 `MoonTide` 是全局参数：
一次写入，海面、沙滩、岩石、草同时响应。

---

## 12. 第 9 层：天空、光与空气

`APerihelionSkyRig` 是一个"装配好的摄影棚"，全系统只有一盏真实光源。

### 12.1 组件清单

| 组件 | 作用 | 关键参数 |
|---|---|---|
| `Sun`（DirectionalLight） | 恒星直射 | 95000 lux、色温偏暖、视直径 4.3° |
| `Shine`（DirectionalLight） | 邻星反照（Hush 照亮 Dawnhollow 的夜面） | 上限 2 lux，不投影 |
| `NightFill`（DirectionalLight） | 星光 + 气辉 | 0.45 lux，自上而下，偏蓝 |
| `Atmosphere`（SkyAtmosphere） | 大气散射 | 属于参考行星，`PlanetCenterAtComponentTransform` |
| `SkyLight` | 天空间接光 | 实时捕获，夜间压到 1/40 |
| `Clouds`（VolumetricCloud） | 体积云 | 云底/厚度来自天体定义（Dawnhollow 280/130 m） |
| `Stars`（StaticMesh 球） | 星空 | `STARS_CODE`，约 4000 颗 + 银河，跟着相机 |
| `Fog` + `MistVolume` | 能看到层次的雾 | 材质按"海面以上高度"给密度 |
| `Motes`（QuadCloud） | 空气里的尘埃/花粉 | 小而软的点，随风走 |
| `PostProcess` | 分级与调色 | 测光 35~90% 直方图、biasing +0.3 |

### 12.2 三盏灯的接力

物理上，夜面唯一的真实光源是"别的星球反射的太阳光"。但算出来是"适应后的眼睛看等于白天"——
所以压到最多 2 lux（`Shine`）。再加 0.45 lux 的星光（`NightFill`）打底，夜才是"黑但有形"。

`DIRECTION.md` 记录了这条是怎么被骂出来的：早期版本夜面亮得像白天，月亮"像他妈的白色太阳"。
三个原因逐个修：

1. 云的夜间光照（引擎在夜面仍用太阳照云 → 现在 `M_Clouds` 自己判断"到太阳的连线是否穿过行星"）
2. SkyLight 的实时捕获把邻星的全日照也捕进去了（夜里压到 1/40）
3. 测光表允许开到 EV -2（现在夜里停在 -1）

### 12.3 太阳的视直径决定影子

```cpp
float SunAngleDeg = 4.3f;
```

这不是美术数字，是**Dawnhollow 在 400 km 外看 15 km 恒星的真实张角**。
它同时决定了影子边缘的软硬：4.3° 的太阳做出来的影子，走开一步之后还认得出来是那块石头的影子。

```cpp
Sun->LightSourceAngle = SunAngleDeg;
Sun->ShadowSourceAngleFactor = 0.35f;   // 只让 35% 的张角参与软阴影，否则糊成一片
```

### 12.4 星空：为什么白天看不见、太空里却看得见

物理正确的曝光会让"太阳旁边看不见星星"，但用户明确要求太空里随时能看到星空。
所以星空的亮度是**分级里单独控制的**：在大气内被日光淹没，出了大气就显出来。这是有意违反物理的地方。

### 12.5 雾：不是"加一层灰"

- `Fog`（ExponentialHeightFog）本身几乎不做事（`FogDensity = 2e-7`），只负责打开体积雾通道
- `MistVolume` 是一个跟着相机走的盒子，材质按"该点到海面的高度"给密度
- 于是雾**躺在山谷里**，每一道山脊后面淡一层——这是"景深"的主要来源

---

## 13. 第 10 层：地表覆盖与布景

### 13.1 一条规则 = 一份"植物图鉴"

`FPerihelionGroundCoverRule` 描述"什么东西，在什么条件下，以多大密度长在哪"：

```cpp
Mesh, DensityPerM2, ScaleMin/Max, ScalePower,
MaxSlopeDeg, MinSlopeDeg,            // 坡度窗口
MoistureMin/Max,                     // 湿度窗口
CoverMin/Max,                        // 地面覆盖度窗口（裸石 -1 .. 深苔 1）
AltitudeMinM/MaxM,                   // 海拔窗口（潮线以下不长草）
PatchFrequency, PatchCoverage,       // 成片生长（噪声斑块）
SinkCm, SinkFraction, AlignToGround, // 埋进地里多少、贴地多少
Material, bFar, CullDistanceM        // 换材质、近圈/远圈
```

`dress_ground()` 里给 Dawnhollow 写了近圈规则：拳头大的石头（0.55/m²）、地衣石、苔藓垫、
草（15/m² 的 turf、4.5/m² 的 meadow）、莎草、石南……展开成**上百条**（每条网格一条规则，`sized_rules` 按网格原生尺寸换算缩放）。

### 13.2 运行时"种"，不是构建期"摆"

`UPerihelionGroundCoverComponent` 每帧在相机周围按格子撒点：

- 近圈：格子边长 **16 m**，半径 `GroundCoverRadiusM = 110 m`
- 远圈（`bFar`）：格子 **96 m**，半径 `GroundCoverFarRadiusM = 650 m`

每个点问一遍"这里坡多陡、多湿、什么覆盖、海拔多少"，符合规则就种一棵。

**生长是节流的**：

```cpp
constexpr int32 GrowPerFrame = 2;
constexpr double GrowSecondsPerFrame = 0.004;    // 每帧最多 4 ms
constexpr double GrowSecondsOnArrival = 1.5;     // 刚落地时可以一口气长 1.5 s
constexpr int32 MaxPooled = 600;                 // 池子上限
```

注释解释了为什么"刚落地时可以多花时间"：宁可到达时顿一下，也不要看着草一圈圈长出来十来秒。

**类比**：不是"画一片草地"，而是"写一份植物图鉴 + 一份土壤报告"，然后让引擎按图鉴去种。

### 13.3 一种地质：所有石头都是这块地自己的玄武岩

`make_stone_material(rock, moss)` 生成一个石头母材质，然后用三个实例表达"苔藓程度"：

| 实例 | MossAmount | 用在哪 |
|---|---|---|
| `MI_Stone_Bare` | 0.0 | 新熔岩、碎石、年轻地面 |
| `MI_Stone` | 0.45 | 一般地表 |
| `MI_Stone_Moss` | 1.0 | 苔原上的"苔藓垫"（thufur 圆丘） |

尺寸按真实坡面的分选规律分三档（少量巨石、一些岩块、大量碎石），`ScalePower = 2.2`
让大部分偏小、少数极大——这是"碎石坡"看起来对的数学原因。

### 13.4 布景石：让地平线有东西

5 km 的星球，从眼睛高度看，平原在 130 m 外就"掉下去"了。如果不放东西，中景是一片空白。

所以 `stand_rocks()` 在全星球范围（不是相机周围）摆了三类东西：

| 类型 | 数量级 | 尺寸 | 位置条件 |
|---|---|---|---|
| 玄武岩柱堆（massif） | 0.9/ha | 5~8 m 高 | 潮线附近，坡度 < 18° |
| 玄武岩堤（causeway） | 2.2/ha | 2~3 m 高 | 水下到 6 m |
| 海蚀柱（sea stack） | 1.7/ha | 12~45 m 高 | 浅水与潮线 |
| 立石 | 1.3/ha | 5~25 m | 平地，坡度 < 16° |
| 露头墙 | 0.17/ha | 25~50 m 长 | 缓坡 5~26° |

玄武岩柱是 `BuildBasaltColumns` 程序化生成的（`SM_Basalt_Massif_*` / `SM_Basalt_Causeway_*`）：

> the prisms a thick lava flow cracks into as it cools, five-, six- and seven-sided, standing side by side

真几何、几厘米精度——因为"石头看起来像石头"靠的就是边缘磨圆、横向节理、缺角这些细节。

---

## 14. 第 11 层：地图与运行时装配

### 14.1 地图里只有 7 个 Actor

`build_map()` 造出的 `/Game/Perihelion/Maps/System` 极其干净：

| Actor | 数量 | 说明 |
|---|---|---|
| `APerihelionBody` | 5 | Aubade / Dawnhollow / Hush / Cinnabar / Thalassa，各自挂一个定义资产 |
| `APerihelionSkyRig` | 1 | 太阳、大气、星空、雾、分级、微粒、玩家特效材质 |
| `PlayerStart` | 1 | 高度 600 m，**实际落点由代码算**（`SurfacePointCm`） |

World Settings 里把 GameMode 设成 `APerihelionSliceGameMode`（默认 Pawn 是 `APerihelionPlayer`）。
Thalassa 另有一张 `Maps/Thalassa`，只放它自己 + 天空 + 出生点。

### 14.2 天体自我组装：`APerihelionBody::Rebuild()`

```cpp
void APerihelionBody::Rebuild()
{
    // 1. 清掉所有带 PerihelionGenerated 标签的组件
    // 2. 按定义资产里"有什么"逐项建
}
```

| 定义里有 | 建出什么 | 说明 |
|---|---|---|
| `TerrainMesh` | `UStaticMeshComponent` | 恒星用的单球（`/Engine/BasicShapes/Sphere` 缩放 30000 倍） |
| `TerrainChunks` | N 个 `UStaticMeshComponent` | 地形块，`NoCollision`，参与距离场光照，恒星不投影 |
| `OceanMesh` + 近海 | 远海球 + 动态材质实例 | 材质每帧被告知"洞在哪" |
| `OceanMesh` 无近海 | 远海球 + 潮汐实例 | 旧路径 |
| `StreamMesh` | 溪流水面 | 沿 `flow` 通道铺的一张薄片 |
| `AuroraMaterial` | 一个大球 | 材质在球内做光线步进，画极光幕 |
| `GroundCover[]` | 两个 `UPerihelionGroundCoverComponent` | 近圈/远圈 |
| `GroundGridMesh` | `UPerihelionGroundSurfaceComponent` | 近地面细网格 |
| 无碰撞块 | `UPerihelionGroundPatchComponent` | 96 m 跟随碰撞片 |
| `SeaBands` | `UPerihelionSeaSurfaceComponent` | 近海波形与 CPU 波高 |

天体本身**没有逻辑**（头文件第一句）：

> It owns no logic of its own: the frame subsystem moves it, and its visible parts are assembled
> from what the planet builder wrote into its definition.

### 14.3 地形 LOD：给 100 km 世界准备的

Thalassa 半径 100 km，细网格 1536 块；从 160 万米外看，100 米一个格子还不到一个像素，
提交 1536 个组件的开销远大于它画出来的东西。

所以 `APerihelionBody::Tick()` 每帧做一次距离比较（只有距离比较，很便宜）：

```cpp
if (DistanceM >= Definition->TerrainLodFarM)      Level = 2;   // 4000 km
else if (DistanceM >= Definition->TerrainLodMidM) Level = 1;   // 600 km
```

三套网格（细 / 中 768 分辨率 / 粗 192 分辨率）都是 `build_terrain_lods()` 用**同一个高度函数**建的，
只是分辨率不同。切换时只改 `SetVisibility`，不重建组件。

### 14.4 每帧的流水线

```
UPerihelionFrameSubsystem::Tick
  ├─ 求每个天体的轨道/自转姿态（纯函数，SimulationMath）
  ├─ 选参考天体（观察者在谁的影响球里）
  ├─ 把所有天体摆成"相对参考天体"的位姿
  ├─ 若参考变了 → 通知所有 IPerihelionFrameRider 重算位姿与速度
  └─ 更新 SkyRig 的太阳方向、天空大气归属、星空旋转

APerihelionSkyRig::Tick
  ├─ UpdateSky：太阳方向、日色、云、雾、星空亮度
  ├─ UpdateNight：是否进入夜面 → 切换 Shine / NightFill / 曝光
  └─ ApplyGrade / ApplyTuning：分级参数

UPerihelionGroundSurfaceComponent / SeaSurfaceComponent
  └─ 网格吸附到相机脚下，参数（洞的位置、波的相位）推给材质

UPerihelionGroundCoverComponent
  └─ 每帧长几格草（4 ms 预算），离得远的格子回收

UPerihelionGroundPatchComponent
  └─ 玩家移动超过 19.2 m → 重建 96 m 碰撞片（PrePhysics）

APerihelionPlayer
  ├─ GravityAt → SetGravityDirection
  ├─ 喷气/燃料/落地/涉水
  └─ UpdateLoading：世界没准备好就不抬加载条
```

### 14.5 加载门控：不许玩家看见东西长出来

`APerihelionPlayer::UpdateLoading()` 分四阶段放行：

1. 引擎编译完、玩家站到地上
2. **视距内的植被全部长完**（`GroundReady()`）
3. **隐藏状态下慢慢转一整圈**（60°/s），把每个方向的纹理、细几何、着色器管线都"点"一遍
4. 连续两秒没有流送，且总时长 ≥ 3 s

然后才抬加载条。代码注释：

> Without 3 and 4 the screen lifted on a world still sharpening and popping in.

---

## 15. 构建流水线与幂等

### 15.1 完整顺序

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

Windows 上一键入口是 `unreal\play_win.bat`。

### 15.2 为什么必须两遍

`build_slice.py::main()` 的第一件事是 `terrain_attributes()`——把高度场烘成属性纹理数组给材质用。
但高度场是**后面** `build_bodies()` 才导入到 `DA_Dawnhollow` 里的。所以第一次跑必然在这里抛：

```
RuntimeError: Dawnhollow has no imported height field yet: run the slice once without terrain attributes
```

而"不带属性跑一遍"又不成立——材质强制要求属性非空。于是引导脚本先只做"导入表面 + 建天体"
（材质参数传 `None`），让高度场落地；第二遍才有属性可用。

这是**构建顺序上的循环依赖**，不是 bug。要复现这个世界，绕不开这两步。

### 15.3 幂等：改一点东西不用等半小时

每个资产生成函数都带"戳记"（stamp）：

```python
stamp = stamp_of("planet-v26", PLANET_CODE, layers, far_layers, ..., attributes, ...)
kept = unchanged(path, stamp)
if kept:
    return kept
```

戳记是"所有输入"的指纹（**含 HLSL 源码字符串本身**）。改了什么就只重建什么：

- 改 `PLANET_CODE` → 重建所有行星材质
- 只改某个天体的半径 → 地形重建，材质不动
- 改网格分辨率 → 地形重建，深度图重建，海面网格不重建

地形还有单独的一层戳记（`PerihelionTerrainStamp`），格式里带**构建器版本号**（`v6`）：
改了构建器本身（比如裙边更深），就把版本号 +1，让所有世界重建。

---

## 16. 五个世界的参数对照

| | Aubade（恒星） | Dawnhollow | Hush（卫星） | Cinnabar | Thalassa |
|---|---|---|---|---|---|
| 半径 | 15 km | 5 km | 1.4 km | 9 km | **100 km** |
| 表面重力 | 110 m/s² | 10.5 | 3.2 | 8.0 | 7.2 |
| 影响球 | 10⁹ m | 60 km | 5.5 km | 45 km | 400 km |
| 轨道 | 系统中心 | 400 km / 6600 s | 24 km / 880 s | 400 km / 6600 s | 2 000 km / 73 800 s |
| 自转 | — | 1650 s | 880 s（潮汐锁定） | 2400 s | 4200 s |
| 大气高度 | — | 1 400 m | 0 | 900 m | 16 000 m |
| 地形来源 | 单位球 | **烘焙 .ephf** | 噪声 + 陨石坑 | 噪声 + ridged + 3 个地标 | 噪声（大陆/山脉） |
| 面分辨率 | — | 1024 | 512 | 1280 | 3072 |
| 块数 | 1 | 864 | 384 | 1536 | 1536（+中/粗两套 LOD） |
| 海 | — | 有（潮汐 5 m） | 无（岩石底层） | 无 | 有 |

**几个参数之间的硬约束**（注释里写得很清楚，改的时候别踩）：

- Dawnhollow 的 `InfluenceRadiusM = 60000` 必须**大于** Hush 的轨道半径 24 km，
  否则两者之间会出现一段"恒星参考系"的空隙——那里两个世界都以 380 m/s 掠过，跳过去的人会被两个世界同时甩下。
- Cinnabar 的影响球是 45 km（5 个半径），与 Dawnhollow 的 60 km 之间留出 14 km 的恒星参考系——
  **既不重叠，也不留空隙**。
- Thalassa 的 `InfluenceRadiusM = 400000`（4 个半径），远在 Dawnhollow 的 60 km 之外，又远在恒星参考系之内。

---

## 17. 设计取舍：为什么不用 Landscape

| 选择 | 常见做法 | 这里为什么不同 |
|---|---|---|
| 球面地形 | UE Landscape（平面 + 高度图） | Landscape 是方形平面；这里要 5 km 的球，且要"绕一圈"走路 |
| 地形几何 | 一整块网格 / 虚拟高度场 | Lumen 的光照卡片按网格分配，整块球 = 全星球共用几张卡片，没有反弹光细节 |
| 地形来源 | 纯噪声 | 噪声做不出"谷底平缓、山脊陡峭、支流汇干流"，必须离线侵蚀 |
| 近地面细节 | 全球高分辨率 LOD | 全球 0.25 m 要几亿顶点；相机跟随的细网 + 解析高度函数便宜得多 |
| 碰撞 | 烘焙碰撞网格 | 全球碰撞几百 MB 且不能流送；96 m 跟随片只覆盖你走得到的范围 |
| 世界来源 | BeginPlay 从 JSON spawn | 运行时 spawn 会每帧打废 Lumen/阴影缓存；现在是"资产 + 时间函数" |
| 天空 | 每个行星一套 SkyAtmosphere | 只有参考行星有真实大气；远处行星用便宜的壳层材质 |
| 单位 | 统一用厘米 | 定义资产用米（对齐设计文档），边缘转换；混用是最容易踩的坑 |

### 已知缺陷（作者自己写在文档里）

- 站在峭壁上脚会陷进岩石浮雕（碰撞片只带微起伏）
- 河流很弱：侵蚀切出的是 V 形沟，不是能拍照的平底河谷
- Thalassa 地表在脚下是"约 51 m 一块的平板"——这个半径上要米级细节，得做运行时地形 LOD，不是这套构建器能解决的
- 冰川（裂缝、蓝冰、冰碛）还没做
- 云从轨道上看还不够好，所以默认不开（要 `-PerihelionWeather` 指定）

---

## 18. 读代码的六个陷阱

### 陷阱一：仓库里有两代世界实现

| 代 | 入口 | 状态 |
|---|---|---|
| 第一代（Godot 移植） | `APerihelionWorld` + `ACelestialBody`（`Build()` 从 JSON 造世界） | 兼容路径，`GlobalDefaultGameMode` 还指着它 |
| 第二代（当前） | `APerihelionBody` + `UPerihelionFrameSubsystem` + `APerihelionSliceGameMode` | `Maps/System` 用的是这套 |

看到 `PerihelionWorld.cpp` 里"每帧把行星摆到位置"的代码不要当成现在的做法——那正是 `DIRECTION.md` 里被否掉的方案。

### 陷阱二：米和厘米混在两套 API 里

- `PerihelionBodyDefinition`：米、m/s²
- `APerihelionBody::RadiusCm()`、`SurfacePointCm()`、`GravityAt()`：厘米、cm/s²
- 材质 HLSL：**厘米**（`P = 世界坐标厘米`），所以 `pm = P * 0.01` 才是米

典型 bug 形态：在 C++ 里用米去调厘米接口，得到的结果小了 100 倍，看起来像"地形太扁"。

### 陷阱三：CPU 和 GPU 必须用同一份数学

至少三处：

1. 高度采样：`HeightM()` 的 Catmull-Rom ↔ `NEAR_GROUND_CODE` 的三次插值
2. 微起伏：`FPerihelionTerrain::MicroReliefM` ↔ `PLANET_RELIEF`
3. 海浪高度：`SeaSurfaceM()` 的波表求和 ↔ `PerihelionOcean.usf` 的 FFT

改一处必须改另一处，否则会出现"草浮在空中""脚陷进水里"这类只在特定距离可见的 bug。

### 陷阱四：地形不是"一个网格"，是"一堆块"

`TerrainMesh` 只有恒星用；行星用的是 `TerrainChunks`（数组）。搜 `TerrainMesh` 找不到 864 块的逻辑，
要去 `BuildTerrain()` 和 `Rebuild()` 看 `TerrainChunks`。

### 陷阱五：注释里的数字可能是旧值

`PerihelionPlanetBuilder.cpp:269` 的注释还写着 "Chunks of about 100 m each"——那是 500 m 半径时代的数值。
现在 Dawnhollow 的块是 654 m。**数字以代码为准，注释只信理由，不信量级。**

### 陷阱六：`VoxelWorlds` 插件和本工程的场景无关

`Perihelion.uproject` 启用了 `VoxelWorlds`（以及 DLSS / Streamline），但 `Source/Perihelion` 与 `Config/`
里**没有任何引用**。它会让每次引擎升级后的首次编译多花二三十分钟（几百个测试文件逐个编译）。
如果不需要它，从 `.uproject` 里关掉能显著缩短构建时间——但这一步要先确认没有别的分支在用，别顺手删。

---

## 19. 文件索引

### 地形与烘焙（离线 Python）

| 文件 | 职责 |
|---|---|
| `Tools/terrain/world.py` | 设计形状：叶瓣大陆、火山口、裂谷、台地、冰盖、岩性 |
| `Tools/terrain/erode.py` | 侵蚀求解器：填洼、汇水、stream power、崩塌、河床拓宽 |
| `Tools/terrain/bake.py` | 多分辨率烘焙 → `.ephf` + 预览图 |
| `Tools/terrain/cube.py` | 立方体球的方向网格与焊接 |
| `Tools/terrain/noise.py` | fBm / ridged / cell 噪声（numba 版） |
| `Tools/terrain/water.py` | 海面运动法线图（chop / swell 两套） |
| `Tools/terrain/ocean_fft.py` | 两带海浪的频谱烘焙 + 最强波表 |
| `Tools/terrain/preview.py` | 出球面预览图（调试地形用） |

### 资产构建（编辑器内 Python）

| 文件 | 职责 |
|---|---|
| `Tools/build_slice.py` | 内容构建总入口（约 5 300 行）：表面导入、材质图、天体、覆盖、地图 |
| `Tools/materials.py` | 材质工具函数的薄封装 |
| `Tools/build_audio.py` | 导入音效、建 `DA_Audio` |

### 编辑器构建器（C++，只在构建期跑）

| 文件 | 职责 |
|---|---|
| `PerihelionEditor/Public/PerihelionPlanetBuilder.h` | `BuildTerrain` / `BuildTerrainAttributes` / `BuildTerrainHeights` / `BuildOcean` / `BuildDepthMap` / `BuildStreams` / `BuildSeaGrid` / `BuildBasaltColumns` / `BuildGrassClump` / `BuildScatter` |
| `PerihelionEditor/Public/PerihelionMaterialBuilder.h` | 材质节点底层封装（连线、参数、用法标记、位移） |
| `PerihelionEditor/Public/PerihelionCloudBuilder.h` | 体积云纹理、波浪体积纹理导入 |
| `PerihelionEditor/Public/PerihelionInputBuilder.h` | Enhanced Input 资产 |

### 运行时（C++）

| 文件 | 职责 |
|---|---|
| `Public/Frame/PerihelionFrameSubsystem.h` | 参考系、引力、轨道、rider 交接 |
| `Public/Frame/PerihelionBody.h` | 天体 Actor（纯容器 + 地形 LOD 切换） |
| `Public/Frame/PerihelionBodyDefinition.h` | 天体定义资产（物理/轨道/地形/海/覆盖/大气） |
| `Public/Frame/PerihelionHeightField.h` | `.ephf` 的运行时形态与 Catmull-Rom 采样 |
| `Public/Frame/PerihelionGroundSurface.h` | 近地面细网格（跟随相机） |
| `Public/Frame/PerihelionGroundPatch.h` | 96 m 跟随碰撞（ProceduralMesh） |
| `Public/Frame/PerihelionGroundCover.h` | 规则驱动的植被（近/远两圈） |
| `Public/Frame/PerihelionSeaSurface.h` | 近海波形网格 + CPU 波高 |
| `Public/Frame/PerihelionOceanSim.h` | GPU 海面模拟（最多 4 级 cascade） |
| `Public/Frame/PerihelionSkyRig.h` | 太阳/大气/云/星空/雾/极光/分级 |
| `Public/Player/PerihelionPlayer.h` | 玩家、喷气、重力方向、加载门控 |
| `Public/SimulationMath.h` | 轨道、引力、时间膨胀的纯数学 |

### 着色器

| 文件 | 职责 |
|---|---|
| `Shaders/PerihelionOcean.usf` | 海面 FFT：频谱 → 逆变换 → 组装（位移/坡度/泡沫） |

---

## 20. 想改什么，改哪里

| 想做的事 | 改哪里 | 注意 |
|---|---|---|
| 改地形形状 | `Tools/terrain/world.py`，重跑 `bake.py` | 2 分钟烘焙 + 地形全量重建（几分钟） |
| 改地表配色/混合 | `build_slice.py` 的 `PLANET_CODE` | 戳记变化 → 材质重建，地形不动 |
| 改近地面精度 | `GROUND_GRID` + `NEAR_GROUND_CODE` | 必须同时改 `HeightM()` 的插值 |
| 加一种地表 | `SURFACES` 表 + `import_surface` + 材质层权重 | 需要对应的 Poly Haven 扫描件 |
| 加一个天体 | `build_bodies()` 里加一段 + 定义资产 | 注意影响球不要互相重叠出"空隙" |
| 加一种"长在地上的东西" | `cover_rules()` / `sized_rules()` + 新网格 | 规则里的 `cover_min/max` 要对着烘焙的 cover 图 |
| 改手感 | `PerihelionPlayer.h` 的 `WalkSpeed` / 喷气常量 | 参考 `docs/research/controls_feel.md` 的实测依据 |
| 改光照风格 | `PerihelionSkyRig::ApplyGrade/ApplyTuning` | 可用 `-PerihelionSky "bias=...,fog=..."` 免编译试参数 |
| 改海况 | `ocean_fft.py` 的 `SWELL` / `WIND` + `SEA_GAINS` | 重烘海浪，GPU 与 CPU 同时生效 |
| 加一个 LOD 层级 | `build_terrain_lods()` + 定义资产的 `TerrainLod*M` | 三套网格必须用同一个高度函数 |

---

## 附：一句话总结

**场景不是摆出来的，是"设计 → 侵蚀 → 烘焙 → 分块 → 着色 → 跟随相机补细节"这条流水线的产物；
引擎在运行时只做三件事：按时间函数摆天体、把玩家脚下的高精度补丁跟着相机挪、把所有参数推给材质。**
