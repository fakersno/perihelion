# Alabaster 海岸与峡谷回归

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
