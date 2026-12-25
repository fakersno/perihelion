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

### 复用岩质地形

在本地 Windows 编辑器上，首次烘焙新地形时，近景网格写入 `/Game/Perihelion/Lab/Shared/Geo_<摘要>/Terrain`。
保持星球 ID、种子、半径、地形设置、完整 EPHF、距离场选项和编辑器构建环境相同，
修改天气、用色或浪花就能复用近景网格。构建日志中的 `[planet-lab] reused` 给出复用数量和耗时。
每张图仍有独立的高度场、地表材质、海水、生态与落点。命中缓存时还会在本图内重建小型轨道网格。

共享网格属于多张地图的运行时依赖。请保留引用过的 `Geo_*` 目录，避免直接修改其中的资产。
索引位于工程的 `Saved/PlanetLab/Geometry`，与 `--out` 无关。已有目录缺少有效索引、包不全或哈希不符时，
本次构建会退回地图自己的目录，不会向旧目录补写网格。既有地图不会迁移。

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

每个 `species` 条目的 `count` 是候选数，实际数量见 `build.log`。每层最多复用三种有种子变化的模型，交由 UE 实例化渲染。近景优先对准生态区域、岩拱或群落，未指定时对准首个地标。`vista` 可调整近景机位、朝向与视场角。离线双球图只表现地形、环和云带，岩拱、晶体和植物需要实机拍摄。群落是静态分布，未模拟生长、食物链或物种演替。

## 写实海岸与高地

[澜针海](../unreal/Tools/planet_lab/examples/koru.json) 的潟湖、潮间带和蕨丛用 `lagoon`。 [绛翼浮屿](../unreal/Tools/planet_lab/examples/soryn.json) 的断崖、干草坡和矮灌丛用 `highland`。两者均保留原有种子与海岸线。地貌由高度场生成，植被与岩石复用现成资产。大型岩壁、礁石有碰撞。小碎石和植物只作装饰，近景和中景的加载半径分别为 38 米和 160 米。水下沿用工程高草资产模拟海草，并按水深限制生长。每颗星球可单独调整 `turbidity`，值越小，水下能见度越高。

使用 `ecology` 需要有海洋的岩石星。同一份配方不能同时启用 `arch` 或 `habitat`。默认需要 Vesper 的碰撞岩壁、M_Stone、M_Grass、草丛与地表扫描贴图，以及本地 Poly Haven 模型库中的 `searsia_lucida`、`fern_02` 和 `celandine_01`。首次导入前，可用 `python Tools/fetch_polyhaven_alpha.py` 为已下载的模型补齐叶片透明贴图。仓库不分发模型或贴图。

若使用 Bridge 或 Fab，在 UE 导入资源并确认尺度、材质、叶片遮罩和实例化效果后，把静态网格的包路径写入以下数组。每项接受 1 至 6 条路径，省略的项继续使用工程默认库。单独改资源列表会得到新的构建目录。

| 配方字段 | 用途 |
| --- | --- |
| `ecology.shore_rocks` | 潮间带与浅水碎岩 |
| `ecology.scrub` | 陆上灌木 |
| `ecology.understory` | 地表蕨类和草本 |
| `ecology.seabed` | 水下植被 |

例如，将 `{"ecology":{"seabed":["/Game/Megascans/3D_Assets/Reef/SM_Reef"]}}` 保存为补丁。请先把示例路径改为本地实际的静态网格路径。构建时使用 `--patch` 应用补丁。资源缺失或类型不符时构建会报错。

### 峡湾与沉积海岸

[霜脊湾](../unreal/Tools/planet_lab/examples/skael.json) 和 [赭金潮汐](../unreal/Tools/planet_lab/examples/ambara.json)
分别用冷色的碎石海岸与暖色砂质浅滩。生成器采用以下可选参数，已有配方无需调整。

| 参数 | 作用 |
| --- | --- |
| `landmarks[].kind = "fjord"` | 冰川主槽、悬谷与侧碛堤。旋转为零时开口向东，正角度将开口转向北方。 |
| `terrain.erosion` | 取值 0 至 1，需要海洋。先在跨立方体面的水系上进行侵蚀与沉积，再重新按表面积校正海平面。 |
| `terrain.fractures` | 取值 0 至 1。沿暴露山体切出岩层节理，保持原高度不超过 5 米的滩面和海床。 |
| `ecology.substrate` | `gravel` 或 `sand`，使用现有玄武岩、碎石或砂地的颜色与法线扫描贴图。 |
| `ecology.shore_exposure` | 波浪暴露程度。0 对应有遮蔽的浅水草床，1 对应碎石较多的迎浪海滩。 |
| `front_clouds` | 可选，给本星球的 `fronts` 天气设置独立云形。要求 `clouds` 大于 0。 |

#### 用相同地形比较云层

保留种子、陆海比例和机位，单独修改 `front_clouds`。每组参数都会获得不同的关卡键。
在赭金潮汐上，减小消光系数并细化云边可让岸边看见更自然的碎云，水面倒影也会跟随改变。

```json
{
  "front_clouds": {
    "extinction_per_m": 0.016,
    "billow_m": 1450,
    "wisp_m": 100,
    "softness": 0.28,
    "fill": 1.09,
    "wander": 0.30,
    "erosion": 0.83,
    "orbital_fraction": 0.12
  }
}
```

前两项必填，分别控制每米消光系数和主要云团尺度。`wisp_m` 是边缘细节尺度，需小于主云团。
`softness` 和 `fill` 调整天气图边界与云量，`wander` 和 `erosion` 调整扭曲与边缘破碎程度。
`orbital_fraction` 控制远景的消光比例。`longitude_deg` 可在 −180 到 180 度之间转动云带，
正数向东，保留纬度分布及地形。覆盖率由原有的 `clouds` 控制，其他天气也沿用本星球的覆盖率。
晴天、阴天和碎云预设不会读取 `front_clouds`。命令行显式指定的同名材质参数仍优先。
这些参数随星球资产保存，离线草图不模拟体积云，需检查 UE 的晨昏、地标和岸边原图。

`front_clouds.limb_fade` 取 0 到 1，用于处理小半径行星轮廓外悬浮的亮弧。
从轨道沿切线看去，视线会穿过很长的一段云。这个参数根据视线与地心的最近距离，
减弱远景中这些方向上的云层消光。实际云底高度、近地穿云和云影采样保持原样。
省略或设为 0 时沿用原材质。设为 1 时衰减最强，需沿途检查云层会不会过早消失。

`front_clouds.limb_clearance_r` 可在 `limb_fade` 大于 0 时使用，范围是 0.035 到 0.4。
霜脊湾与赭金潮汐都设为 0.055。飞出实际云顶后，再升高相当于行星半径 5.5% 的距离，
轮廓外侧的衰减就达到设定强度。此时对准海平面以内的视线仍保留原有云层。
从 1.25 到 2 倍半径，衰减区域逐渐向内扩大，直到与远轨版本一致。
省略时只在 1.25 到 2 倍半径之间过渡。两个距离都从地心起算。
这项调整只用于主视线。近处穿云、投影和云的实际位置不变，刚穿出云层时仍可能看到远方的云带。

可运行 `python Tests/planet_twilight.py Saved/PlanetQA/Limb "Saved/PlanetLab/$oldKey" "Saved/PlanetLab/$newKey" --limb`
检查同一片地平线。测试适用于带海洋且无星环的岩质样板，拍摄点从地心距离 1.2 倍半径到 4.55 倍半径，
高度已扣除相机下方的实际地形。对比前请核对每个机位的帧号与太阳高度。
把测试输出换成新目录并将 `--limb` 换成 `--cloud-top`，可在云顶附近以 0.01 倍半径为间隔再拍十张。
两条路线都会把画面外缘的亮像素计数写入 `metrics.json` 的 `limb.bright`。
相机原生画幅为 16∶9，水平视角 70°。测试输出 1440 × 1080，按 UE 保持垂直视角的方式计算投影。
以海平面半径为单位，将云顶到地心的距离四舍五入到小数点后两位。
取视线距地心最近距离落在这个值减 0.05 到加 0.01 之间的像素，计数灰度超过 175 的部分。
高峰和大气散射也会计入，需结合原图判断亮弧是否脱离地表。

给 `front_clouds.weather_seed` 指定独立的非负 31 位整数，可为这颗星生成独有的赤道云带、
中纬度气旋和风暴眼。省略时沿用共享天气图。每份自定义天气图占用 2 MiB 的单通道体纹理，
共用云形、细节和同一个 Lab 父材质，不增加每个体积采样点的纹理读取次数。

在半径较小的星球上，海岸进入夜晚后，高云仍可能受直射光照射。
`front_clouds.twilight_ev` 控制近地观察时，暮光阶段云层直射光最多衰减多少档（0 到 16）。
省略或设为 0 保留原版效果。正值会同时启用黄昏色温变化、夜间地面和浅水补光，以及较快的暗适应。
赭金潮汐和霜脊湾使用 13.5 档，离开近地范围后逐渐恢复轨道光照。

#### 跳到日落后的岸边

直接跳过日落时，Lumen 的间接照明缓存可能还保留着白天的亮度。自动曝光已经开始适应黑暗，
旧光照会让远岸暂时发白。启用上述暮光设置后，近地夜间权重在一次更新中增加超过 0.15 时，
天空组件把 Lumen 最终聚集的光照更新速度临时调到 3，经过 84 次更新或离开近地范围即恢复。
已有显式覆盖的关卡会保留自己的设置。正常速度下的渐变日落沿用原来的采样预算。

从 `unreal` 目录运行下列命令，`$key` 是已生成海岸的关卡键。各次测试使用新的输出目录。

```powershell
python Tests/planet_twilight.py Saved/PlanetQA/cut-before "Saved/PlanetLab/$key" --sunset-cut --reference
python Tests/planet_twilight.py Saved/PlanetQA/cut-after "Saved/PlanetLab/$key" --sunset-cut
python Tests/planet_lab_profile.py Saved/PlanetQA/cut-time-before "Saved/PlanetLab/$key" --sunset-cut --reference --passes 2
python Tests/planet_lab_profile.py Saved/PlanetQA/cut-time-after "Saved/PlanetLab/$key" --sunset-cut --passes 2
```

`--reference` 只关闭这次临时加速。固定时钟的截图路线跳过日落后，以相同的机位和时刻重复三次。
查看 `drym5.png` 和 `repeat3.png` 中岸坡的亮度变化。每个 `repeat` 的 `drift` 记录了首张比复拍更亮的程度。
其中 `peak` 为 40 × 40 像素方块的最大平均亮度差，`over60` 为差值超过 60 的块数。
海浪和云仍会移动，应结合图像判断。单独计时的 `entry` 记录每次切换后第一秒的开销，
其余统计取 1.1 至 3.25 秒，两个版本均额外排除每次切换后的前 84 帧。

对有海洋的岩质星球，还可以在 `ecology` 里添加 `"swash": {"fade_m": 0.17, "plankton": 0}`。
水深贴图的一个像素可能覆盖数米岸线。浅水会在指定水深内逐步露出下方真实地表，
减轻夜间湿沙边缘的深色折线。`fade_m` 允许 0.06 到 0.35 米，`plankton` 从 0 到 1
控制浪花的蓝色自发光。省略整个 `swash` 时保留原有海洋材质。
可选的 `breakup` 取 0 至 1。数值越高，退浪时泡沫越容易散成斑块。默认 0 保持连续的浪花。
它复用当前波相和泡沫纹理采样，在距镜头 18 至 70 米内逐渐淡出。
入夜后，薄水层和泡沫会按照天空亮度返回少量漫射光。即使关闭浮游生物发光，
仍能看到海浪铺上湿沙的轮廓。越过近岸水深范围后沿用原有的海面着色。

```powershell
$worlds = python Tools/planet_lab build Tools/planet_lab/examples/skael.json Tools/planet_lab/examples/ambara.json --size 1024 --coast | ForEach-Object { $_ | ConvertFrom-Json }
python Tools/planet_lab gallery $worlds[0].key $worlds[1].key
python Tools/planet_lab play $worlds[0].key
```

`--coast` 会拍摄轨道、晨昏线、地标和同一条岸线上的干地、涉水与潜水机位。
地标相机以地面和海面中较高者为基准，并沿视线检查遮挡。海岸路线使用实际碰撞三角面，
检查坡度、光照和水深。如果没有合适的路线，生成器会报告失败。可改种子或减小起伏再试。
对这些关卡运行下文的 `--shore` 会从截图中的干地位置开始，性能脚本也会覆盖六个机位。

比较岸边浪花时，在两版 `dry.png` 中选择相同的前景矩形，避免远处的云、天空和岸石。
下面的窗口适用于 1440 × 1080 的霜脊湾，赭金潮汐可用 `120 797 1080 845`。
运行后每张图有六个日间波相，输出目录必须是新的。

```powershell
python Tests/planet_twilight.py Saved/PlanetQA/Surf "Saved/PlanetLab/$oldKey" "Saved/PlanetLab/$newKey" --surf-window 120 746 1080 860
```

`metrics.json` 记录实际取样帧、太阳高度、亮像素面积、包含亮像素的列数和最长连续亮带宽度。
坐标包含左上角，不含右下角。亮像素采用 8 位 RGB 加权亮度大于 200 的标准。比较各组的中位数并复核原图。
浪峰仍可连成一片，水面反光也会计入。UE 预热会影响取样起始帧，单张图不足以判断退浪效果。

检查日落过曝可运行 `python Tests/planet_twilight.py Saved/PlanetQA/Evening Saved/PlanetLab/<key>`。
使用没有星环的海洋关卡和新的输出目录。命令按机位经度估算日落时刻，保存十张 UE 原图，
并在 `metrics.json` 中记录实测太阳高度、平均亮度和近白像素比例。优先看岸边、涉水与潜水机位。
这组定帧照片用于比较稳定曝光，快速入水和转身还要另做连续运动测试。

加上 `--deep-night` 可另拍九张，包括当地午夜的岸边、涉水、海底和地标。
按下列方法在同一颗星球上重走入夜后的海岸路线。`list.txt` 第二列是游戏世界时间（秒），
这里以太阳高度约为 −28° 的岸边机位作为出发时刻。角色移动期间世界时间继续流逝。

```powershell
$key = $worlds[0].key
python Tests/planet_twilight.py Saved/PlanetQA/DeepNight "Saved/PlanetLab/$key" --deep-night
$time = ((Get-Content "Saved/PlanetQA/DeepNight/$key/list.txt" | Where-Object { $_ -match '^drym28' }) -split '\|')[1]
python Tests/planet_explore.py Saved/PlanetQA/AfterDark "Saved/PlanetLab/$key" --shore --time $time
python Tests/planet_lab_profile.py Saved/PlanetQA/NightCost "Saved/PlanetLab/$key" --night-coast --passes 2
```

最后一条命令独立测量夜间性能，不回读截图。地标、岸边、涉水和潜水四个视角对应
`--deep-night` 的 `detailm28`、`drym28`、`wadem28` 和 `divem24`。
查看 `NightCost/<星球 id>/results.json`，以视角名末尾的 0 和 1 区分两次测量。
角色截图的 `motion.json` 记录亮度、近黑和近白比例，水下标记取自时间最接近的角色日志。

### 水下光影与海草床

在岩质海洋配方现有的 `ecology` 对象中，可分别添加以下字段。

```json
{
  "waterline": "single_layer_water",
  "caustics": { "tile_m": 7.5, "contrast": 0.98, "surface_chop": 0.63 },
  "seagrass_gaps": 0.44
}
```

- `waterline` 只影响从水下观察的画面。本工程的延迟渲染可以用 `single_layer_water` 按着色模型识别浪底，
  避免把低于眼睛的波浪当成海床，或把同一高度的浅滩当成水面。此选项不依赖焦散。
  省略或用 `depth` 会沿用原有的高度与深度判定。两种方式都不改变潮位、浮力和角色的入水时机。
- `tile_m` 取 3 至 15 米，控制一块循环波纹的尺度。小值适合较细的水光。
- `contrast` 取 0 至 1，调节折射光集中与散开的明暗差。0 保留平均照度。省略整个 `caustics` 可沿用既有的水下光照。
- `surface_chop` 控制从水下看向天空时的波面坡度，0 为平静水面，1 为完整坡度。省略此项保留原来的水面观察方式。
- `seagrass_gaps` 取 0 至 1。数值越大，本地海草床的空隙越大，叶片更短，根部更深入地面。
  指定了自有 `seabed` 网格时，此项不改变它们的分布。

首次构建使用工程里的海浪频谱，按水面的局部坡度折射光线，累积到四个水深平面。
128 帧循环保存在共享的 `/Game/Perihelion/Lab/Shared/T_RefractedWaves_01` 体纹理中，原始数据 8 MiB。
所有启用此设置的关卡共用这一个资产。请与地图一并保留。
水下着色器按日照角度估计入射点，通过三个固定方向投影光纹，在相邻水深间插值。
夜间无直射光时可以跳过这三次采样。这是对海床光照的近似，无法逐浪对应海面上的每个波峰。

设置 `surface_chop` 后，仰视水面会出现随波纹变化的斯涅尔窗。可透过窗口看到折射的天空，
视线贴近水面时以水下反光为主。长波与海床光纹采用相同的波谱、周期和投影，近处叠加短波。
两层法线复用工程的 `T_Water_ChopAnim`。仰视时每个水面像素最多读取六次波纹和一次场景颜色。
折射方向超出屏幕时，改用当地光照和太阳方向估算天空，画面外的云和岸线不会完整映入水中。

复测用同一配方和种子，只修改光照或海草参数。将 `$oldKey` 和 `$newKey` 替换为各自的构建键。

```powershell
python Tests/planet_twilight.py Saved/PlanetQA/Seabed "Saved/PlanetLab/$oldKey" "Saved/PlanetLab/$newKey" --seabed
```

该命令固定日间潜水视角，拍摄十个波相。每个版本有原图、逐帧的 `metrics.json` 和汇总的 `light.json`。
后者将前景分成 20 × 20 像素的小格，估计整片海床共同的明暗变化范围 `gain_range`，
并以 `local_rms` 表示扣除整体变化后，各小格剩余的亮度波动。结合原图判断光斑运动和整屏闪烁。
草叶摆动和时间采样差异也可能影响数据。

比较仰视画面时，使用同一种子和地形，以 `--coast` 构建两个版本，分别写入独立的测试目录。

```powershell
python Tests/planet_twilight.py Saved/PlanetQA/Window "Saved/PlanetLab/$oldKey" "Saved/PlanetLab/$newKey" --window
python Tests/planet_lab_profile.py Saved/PlanetQA/WindowOld "Saved/PlanetLab/$oldKey" --window --passes 2
python Tests/planet_lab_profile.py Saved/PlanetQA/WindowNew "Saved/PlanetLab/$newKey" --window --passes 2
```

第一条命令以海床机位为基准，日间与入夜后各拍五个角度。检查掠射方向是否突现亮带、太阳附近是否过曝，
以及窗沿有没有明显的色块。后两条命令分别对四个机位做不回读画面的实时性能测试。
`GPU/Postprocessing` 包含其他后期效果，不能单独代表水面折射的耗时。

使用 `Tests/planet_explore.py --shore` 跑玩家路线时，前 7 秒内的水下平视样本还会在
`motion.json` 记录 `horizon`。它在画面中间 32 条纵向区域内，分别找出比上下两侧都亮的窄带，
统计亮度差的中位数和第 95 百分位数。前者适合检查大范围横带，后者也会响应局部高光。
对照相同种子、同一时刻的原图判断，真实的浪纹和浅水岸线也可能使这些数值上升。

## 自由探索

在已编译的本地工程中运行以下命令。工作目录为 `unreal/`。将 `koru` 换成 `soryn` 可进入高地。旧版岩石星需重新构建以写入落点和水下材质。

```powershell
$world = python Tools/planet_lab build Tools/planet_lab/examples/koru.json --size 512 --capture | ConvertFrom-Json
python Tools/planet_lab play $world.key
```

角色从地标附近较平缓的干地开始。用 WASD 移动，Shift 加速，V 切换自由飞行，空格上升，左 Ctrl 下降。退出飞行后步行入水，左 Ctrl 下潜，空格上浮。启动器只打开选中的 Lab 关卡，保留 System 启动设置。`play` 加 `--dry-run` 可只检查地图与启动参数。

在霜脊湾或赭金潮汐体验夜间海岸，可以运行 `python Tools/planet_lab play <key> --shore night`。
起点和岸上照片使用同一个干地位置，朝前走即可下水，随时可以转身或起飞。世界时间正常推进。
只写 `--shore` 默认选白天。省略整个选项时仍从原定地标附近开始。

| 选项 | 开始时刻 |
| --- | --- |
| `--shore day` | 拍摄日间海岸的时刻 |
| `--shore sunset` | 日落后，太阳高度约 −5° |
| `--shore night` | 夜间，太阳高度约 −28° |
| `--shore midnight` | 当地太阳高度最低时 |

海岸入口从高度场重新选取安全路线，适用于有海洋、没有星环且有可通行海岸的岩质关卡。
下列命令依次检查出生、海岸往返、无截图实测帧率和固定镜头 GPU 开销。每次运行请使用新的输出目录。

```powershell
$run = "Saved/PlanetQA/$(Get-Date -Format yyyyMMdd-HHmmss)"
python Tests/planet_explore.py $run $world.folder
python Tests/planet_explore.py $run $world.folder --shore
python Tests/planet_explore.py "$run/realtime" $world.folder --shore --realtime
python Tests/planet_lab_profile.py "$run/profile" $world.folder
```

海岸检查要求角色按顺序步行、没过眼睛、上浮、飞行和落回干地，并核对水下曝光。实时模式根据 UE 日志时间与帧计数统计各段帧率。若改版后安全落点变化，可将 `--shore` 改为 `--start X Y Z`，传入 `Tests/planet_lab_assets.py` 从旧关卡回读的落点方向，复测同一段陆地路线。请核对两次日志中的实际出生高度。固定镜头测试使用 UE CSV Profiler，单独记录每次切镜后 1.1 至 3.25 秒的稳定帧。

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
