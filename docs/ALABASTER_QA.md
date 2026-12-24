# Alabaster 海岸与峡谷回归

## System 性能与画面回归

在已有本地资产的工程中编译编辑器模块。用独立编辑器进程的 `-ExecutePythonScript` 依次运行
`unreal/Tools/build_orbital.py` 和 `unreal/Tools/upgrade_planet_shading.py`，补齐远景网格并更新云、水材质。
海洋计算着色器和相应 C++ 模块需同步更新。运行 `Tests/planet_assets.py` 时加
`-PlanetIsolatedQA -PlanetOrbitalQA -PlanetShadingQA` 可检查生成结果。

从 `unreal` 目录运行以下脚本。每次指定一个新目录名。新旧两次采样使用各自的二进制、着色器与材质，
其余地图、机位、时间、天气和渲染配置保持一致。示例中的 `before` 与 `after` 分别在更新前后执行。

```powershell
./Tests/planet_profile.ps1 before -Sweep -NoReadback -Weather overcast
./Tests/planet_profile.ps1 after -Sweep -NoReadback -Weather overcast
python Tests/planet_sweep.py before after
```

脚本在 `Saved/PlanetQA/after` 输出对比 CSV。按相机切换标记统计前 500 毫秒的最长帧，另取切入后
1.1 至 3.25 秒计算稳定帧率和 GPU 各阶段耗时中位数。建议对调顺序复测并记录后台 GPU 负载。
两次都将 `-NoReadback` 换成 `-LockTime` 可使用相同的随机种子和模拟步长检查画面，结果见 `index.html`。
无渲染的 `-Cpu` 仅用于运行逻辑检查。单独评估远景网格时使用原有的 `-Legacy` 和 `planet_profile.py`。

将两次采样的 `-Sweep -NoReadback` 换成 `-Shuttle`，可在 Nacre 与 Alabaster 间连续往返十次。
同一分析脚本还会核对每次切换的大气归属，检查是否在返回时短暂套用了第三颗星球的大气。

## 海岸与峡谷

下图来自 UE 的 PerihelionCapture，左侧为第一阶段基线，右侧为更新后的实机画面。两轮使用同一张 Alabaster 地图、相同相机参数与起始时间、晴天、800 × 660、关闭硬件光追。水波和曝光会随帧变化。

| 机位 | 更新前 | 更新后 |
| --- | --- | --- |
| 环礁群 | ![环礁群原貌](../media/coast/lace_before.png) | ![环礁裙与浅滩](../media/coast/lace_after.png) |
| 泻湖 | ![原泻湖](../media/coast/lagoon_before.png) | ![潮道与碎礁](../media/coast/lagoon_after.png) |
| 峡谷 | ![原岩壁](../media/coast/scar_before.png) | ![分层岩壁](../media/coast/scar_after.png) |
| 河口 | ![原河口](../media/coast/mouth_before.png) | ![河口沉积](../media/coast/mouth_after.png) |

地形生成器在侵蚀后沿七个环礁构造不对称的水下平台，保留缺口，并在峡谷内形成抗蚀台阶和河口沉积带。海水按深度与礁区位置混色。只有 Alabaster 的材质启用这组参数。沉积为程序化地形近似，不模拟实时泥沙输运。

## 复现

需要已导入基础素材的本地工程。在 unreal 目录中，用配置了 NumPy、Numba、SciPy 和 Pillow 的 Python 运行以下命令。首次生成星球前需要先运行主构建脚本。更新前后分别在对应工程版本执行截图脚本，使用新的 Run 名称以免覆盖已有结果。

```powershell
$ue = 'E:/UnrealEngine/Engine/Binaries/Win64'
& ./.scratch/venv/Scripts/python.exe Tools/terrain/bake_alabaster.py 1024 SourceAssets/terrain
& ./.scratch/venv/Scripts/python.exe Tests/planet_fields.py
& "$ue/UnrealEditor-Cmd.exe" "$PWD/Perihelion.uproject" -Unattended -NullRHI -NoSound -nop4 "-ExecutePythonScript=$PWD/Tools/build_alabaster.py"
& ./Tests/planet_capture.ps1 -Run coast_new -Maps Alabaster -Editor "$ue/UnrealEditor.exe"
& ./.scratch/venv/Scripts/python.exe Tests/planet_compare.py coast_before coast_new --output coast.html
```

完整资产检查需要本地具备 System、Vesper 和 SolarSystem 的全部测试星球。在独立编辑器进程中运行 `Tests/planet_assets.py`，附加 `-PlanetIsolatedQA`。脚本在内存中验证星球恢复，不保存测试地图。
