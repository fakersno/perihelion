# Planet Lab · 用 AI 设计一颗星球

让有视觉能力的 Agent 调用 [planet-art-director](../.agents/skills/planet-art-director/SKILL.md)。例如，可以这样提出要求。

> 设计一颗古瓷般的星球。青白底色，只留一道醒目的锔金线。给我看几个候选，在相同光照下选出最克制的一版，保留种子，再拍实机图。

Agent 把审美意图转成 JSON，判断缩略图中的主次、轮廓、配色和明暗，再局部调整。CLI 只执行显式参数。`brief` 记录设计目标，改写文字本身不会重塑地形。全程无需把工程数据传到外部生成服务。

## 快速开始

在仓库的 `unreal/` 下使用安装了 [requirements.txt](../requirements.txt) 的 Python。离线命令无需 UE。初次执行时 Numba 会编译噪声和球面采样函数。

```powershell
python Tools/planet_lab schema
python Tools/planet_lab validate Tools/planet_lab/examples/iris.json
python Tools/planet_lab draft Tools/planet_lab/examples/brine.json --count 3 --size 256
```

`draft` 按连续种子生成 1 至 12 个候选，也可以一次传入多份配方。每行标准输出是一个 JSON 对象。打开其中的 `study`，左侧为正面，右侧为单独补光的背面。先在缩略图看整体构图，再放大检查主地标。离线预览基于真实球面高度和掩码，只近似着色，不模拟 UE 体积云、波浪和自动曝光。

选中一版后，用该版输出的 `recipe.json` 继续迭代。以下 PowerShell 示例在同一种子上收敛岩层和发光强度，并生成对照页。

```powershell
$a = python Tools/planet_lab draft Tools/planet_lab/examples/cinder.json | ConvertFrom-Json
'{"terrain":{"terraces":0.14},"glow":0.6}' | Set-Content -Encoding utf8 Saved/PlanetLab/soft.json
$b = python Tools/planet_lab draft $a.recipe --patch Saved/PlanetLab/soft.json | ConvertFrom-Json
python Tools/planet_lab gallery $a.key $b.key
```

`--patch` 递归合并对象，数组整体替换。配色、发光和大气的变化不会改变地形数据。修改海面占比会重算全星海拔基准。候选保存在 `Saved/PlanetLab/<key>/`，可用 `--out` 改根目录。图鉴使用同一根目录内的 key，输出 `gallery.html`，图片链接指向原文件。

## 设计参数

以 `schema` 的字段、范围和必填项为准。两套配方通过 `oneOf` 区分。岩石星可从 [珊瑚王冠](../unreal/Tools/planet_lab/examples/brine.json)、[熔金裂谷](../unreal/Tools/planet_lab/examples/cinder.json)、[紫晶风眼](../unreal/Tools/planet_lab/examples/iris.json) 或 [玉色留金](../unreal/Tools/planet_lab/examples/porcelain.json) 开始。

| 字段 | 用途 |
| --- | --- |
| `id`、`name`、`brief`、`seed` | 小写 ASCII 标识、显示名、视觉意图、确定性种子。自由文本不进入命令、镜头脚本或 HLSL |
| `radius_m`、`sea_fraction` | 半径为米。海面占比按球面立体角求解，0 关闭海洋 |
| `terrain` | `frequency` 越高陆块越细。`relief` 是相对半径的高度尺度。`warp` 扭曲轮廓，`ridges`、`terraces`、`frost` 控制脊线、台阶和霜盖 |
| `landmarks` | 1 至 12 个地标。首个决定近景取景。`direction` 是星体局部非零向量，+Z 向北，+X 正对轨道镜头，太阳偏 +Y。`radius_deg`、`rotation_deg` 以度计。`strength` 控制高差，可选 `accent_width` 独立调节矿脉宽度，默认 1 |
| `kind` | `caldera` 环形火山口、`rift` 裂谷、`crown` 断续环山、`vortex` 螺旋山链、`mesa` 台地。环山与火山口的近景对准边缘 |
| `palette` | `low/high` 低地和高地，`accent` 矿物和浅滩，`ice` 霜盖，`sea` 深水，`sky` 大气散射，均为 sRGB 十六进制 |
| `air`、`clouds`、`glow` | 大气浓度、体积云覆盖、矿物自发光。0 关闭对应效果，有云时需要大气 |

`draft.json` 记录高度范围、海面占比和露出水面的强调色掩码占比（掩码高于 0.25 的地表占整个球面的比例）。面积过小时提示复查主地标，允许有意留白。指标用于诊断，最终选稿由看图的 AI 或作者决定。

### 行星环与气态巨星

[琥珀颂](../unreal/Tools/planet_lab/examples/orison.json) 的 `gas` 分支只需身份、半径、配色、大气和云带参数。半径范围为 8000 至 32000 米。用 `bands` 改变条带数量，`turbulence` 扰动边界，`storm` 控制风眼。深层、浅层、高云和风暴分别读取 `palette.low/high/ice/accent`。气态星复用球面构建器，生成每面 256 的光滑云顶，不生成固体高度场、海洋或植被。云层运动由材质近似，风眼近景用于检查条带过渡。

两种星球都可添加 `ring`。内外缘 `inner/outer` 以行星半径为单位。`gap` 为主缝在环宽内的相对位置，`color` 与 `opacity` 控制尘带颜色和不透明度。材质使用恒星在行星局部空间中的方向计算本影及地表或云顶上的环影。离线图便于选色和构图，时间动画与最终曝光在 UE 中复核。

### 巨型岩拱和外星群落

| 示例 | 关键控制 |
| --- | --- |
| [赤岩天门](../unreal/Tools/planet_lab/examples/solace.json) | `arch` 的 `direction` 指定拱心，`span_m` 与 `height_m` 定义跨度和高度，`stone/vein` 控制层理。桥洞由闭合三维网格留出。选址时给拱脚留出干燥、较平坦的空间 |
| [暮晶林](../unreal/Tools/planet_lab/examples/opal.json) | 用 `habitat.direction` 与 `radius_deg` 指定群落区域。多个 `prism` 层分别设置晶体高度、颜色和发光强度。棱角处保留硬法线 |
| [绯伞泽](../unreal/Tools/planet_lab/examples/vael.json) | `canopy` 与 `frond` 分成伞冠和林下层。不同种类共享斑块，部分蕨类优先在伞冠附近取样。每一层通过最小间距限制拥挤，随后根据水位、霜盖和坡度筛选 |

每个 `species` 条目的 `count` 是候选数，实际数量见 `build.log`。每层最多复用三种有种子变化的模型，交由 UE 实例化渲染。近景优先对准岩拱，其次是群落，最后才是首个地标。离线双球图只表现地形、环和云带，岩拱、晶体和植物需要实机拍摄。群落是静态分布，未模拟生长、食物链或物种演替。实例和岩拱目前不参与碰撞。

## 在本机 UE 验证

需要已编译的 Perihelion 工程和本地基础内容，包括 Aubade、天空、特效与海洋资源。Windows 默认查找仓库同级 `Engine/Binaries/Win64/UnrealEditor-Cmd.exe`，其他安装位置使用 `--editor` 指定。关卡构建使用独立进程，游戏拍摄需要 GPU。用相同 `--size` 重放同一版，升至 512 或 1024 会增加地形细节和构建成本。

```powershell
$designs = 'orison','opal','solace','vael' | ForEach-Object { "Tools/planet_lab/examples/$_.json" }
$shots = python Tools/planet_lab build @designs --size 512 --capture | ForEach-Object { $_ | ConvertFrom-Json }
python Tools/planet_lab gallery $shots.key
```

岩石星生成器将焊接后的六面高度、流量占位、矿物、霜盖、覆盖层写入 `terrain.ephf`，使用项目的地形构建器生成 Nanite 网格、独立材质实例和星体定义。海洋使用本星深度图、既有波浪谱和近海网格。`/Game/Perihelion/Lab/<key>/Preview` 只放 Aubade 和目标行星，复用运行时光照与运动。不会将其加入 System。这一版用于视觉设计，未自动配置卫星、潮汐、河网或近地微细节网格。

`--capture` 启动离屏游戏，按固定时间拍摄轨道、晨昏线与地标近景。仅构建时省略该参数。`build.json` 包含关卡路径和成功采集的图像路径。比较有云和无云版本时应以实机为准。重拍时旧日志和截图归入候选目录下的 `previous-*`。同一配方和高度场复用已构建地图，修改材质图或资产装配逻辑后需同步更新 `recipe.key` 的构建版本。

## 验证

```powershell
python Tests/planet_lab_tests.py
python Tests/planet_wonders.py
python Tests/planet_fields.py
```

离线检查包括非法输入、局部修改、跨面接缝、EPHF 量化读回、覆盖率、相同种子重放和镜头隔离。实机检查还会核对构建及拍摄完成标记、材质错误和 PNG 完整性。

完成上述四星构建后，可用独立编辑器重新加载关卡，检查气态与岩石分支、环、散布实例和地图成员。每颗星球应有一条 `[planet-lab-qa] PASS`。运行环境须使用本工程编译出的编辑器模块。

```powershell
$env:PERIHELION_LAB_KEYS = $shots.key -join ','
& ../../Engine/Binaries/Win64/UnrealEditor-Cmd.exe "$PWD/Perihelion.uproject" /Engine/Maps/Entry -NullRHI -unattended -NoSound -NoP4 -PlanetIsolatedQA "-ExecutePythonScript=$PWD/Tests/planet_lab_assets.py"
```
