# Perihelion · 程序化星球生成管线

Perihelion 是一套运行在 Unreal Engine 5.8 上的写实太阳系探索沙盒。本仓库只保留其中**生成星球的构建管线**：
从离线地形合成（立方球网格、梯度噪声、河流侵蚀、海洋波浪谱），到 Unreal 编辑器侧的 Python 构建脚本
（把高度场变成地形分块、行星材质、海洋、云层、天体资产和关卡）。

> **仓库范围**：Unreal 工程本体（C++ 源码、Content 资产、配置、Shader、插件、引擎二进制）**不包含在本仓库中**。
> 离线地形工具可以独立运行；`unreal/Tools/` 下的编辑器构建脚本需要本地的完整 Perihelion UE 工程才能执行，
> 在本仓库中作为管线实现保留。

![Perihelion](media/cover.jpg)

## 生成的星球

以下截图全部由这套管线生成的世界在引擎内实时渲染得到，只展示程序化生成的地形星球（地球、火星、月球）。

<table>
<tr>
<td width="33%" align="center"><img src="media/planets/01_earth.jpg" width="100%" alt="Earth"><br><sub><b>Earth</b> · oceans, clouds and weather</sub></td>
<td width="33%" align="center"><img src="media/planets/02_earth_africa.jpg" width="100%" alt="Earth from orbit"><br><sub><b>Earth</b> · Africa and Europe from orbit</sub></td>
<td width="33%" align="center"><img src="media/planets/03_earth_night.jpg" width="100%" alt="Earth at night"><br><sub><b>Earth at night</b> · city lights along the terminator</sub></td>
</tr>
<tr>
<td align="center"><img src="media/planets/04_mars.jpg" width="100%" alt="Mars"><br><sub><b>Mars</b> · polar ice and rust-red plains</sub></td>
<td align="center"><img src="media/planets/05_moon.jpg" width="100%" alt="The Moon"><br><sub><b>Moon</b> · cratered highlands and maria</sub></td>
<td align="center"><img src="media/planets/06_earthrise.jpg" width="100%" alt="Earth with day and night sides"><br><sub><b>Earth</b> · day meets night over the ocean</sub></td>
</tr>
</table>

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
Unreal Editor 构建阶段（编辑器内 Python，需要 Perihelion UE 工程）
unreal/Tools/
  fetch_polyhaven*.py  下载 CC0 Poly Haven 表面扫描贴图与模型（行星材质素材）
  build_slice.py       基础星球切片：材质图、地形分块、海洋、云、地表覆盖、天体资产与基础关卡
  build_solar.py       太阳系生成器：太阳、八大行星、月球/木卫一/木卫二/土卫六、轨道与关卡
  build_nacre.py       Nacre / NacreShard 星球构建
  SolarSystem.md       太阳系管线说明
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

## Unreal Editor 构建（需要完整 UE 工程）

这一阶段把离线数据变成引擎内的星球。需要 Unreal Engine 5.8.3 以及提供 `Perihelion`、
`PerihelionEditor`、`PerihelionShaders` C++ 模块的完整 UE 工程（本仓库不包含），在 UE 工程根目录执行：

```bat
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

> 两篇中文深度文档会引用完整工程中的 C++ 运行时与 Shader 文件作为实现说明；这些文件不在本仓库内。

## 仓库不包含的内容

- Unreal 工程的 C++ 源码（`Source/`）、资产（`Content/`）、配置（`Config/`）、Shader、插件与项目文件
- 引擎二进制、打包产物、导入的扫描贴图与音频素材（体积大或涉及第三方许可）
- 生成的中间数据：`unreal/SourceAssets/`、`unreal/Saved/`、`unreal/Intermediate/` 等

材质使用的表面扫描来自 [Poly Haven](https://polyhaven.com)（CC0），由 `fetch_polyhaven*.py` 重新下载。

## License

MIT，见 [`LICENSE`](LICENSE)。
