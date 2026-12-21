# 变脸工作台

## 老师快速体验

**[下载 Windows 便携版（ZIP）](https://github.com/lym2128094758/face-mask-studio/releases/download/v1.0.0/FaceMaskStudio-Windows.zip)**　·　[观看 63 秒演示](#运行演示)

1. 下载后，**解压整个 ZIP**。
2. 打开 \`FaceMaskStudio\` 文件夹，双击 **\`FaceMaskStudio.exe\`**。
3. 点 **「开启摄像头」**，在右侧选 **「奶蛙」** 或其他脸谱。

Windows 64 位可用，无需安装 Python。请保留与 EXE 同目录的 \`_internal\` 文件夹。

变脸工作台是一款 Windows 桌面应用。它用摄像头跟踪面部姿态，在本地渲染可随头部转动的 3D 脸谱。当前版本包含六款 Blender 模型、透明 PNG 特效和 GLB 导入。照片 AI 换脸模块尚待接入。

## 运行演示

[![点击观看变脸工作台演示](docs/demo-preview.jpg)](docs/demo.mp4)

[观看完整录屏（1 分 03 秒，MP4）](docs/demo.mp4)

录屏展示了开启摄像头、试戴 3D 脸谱、选择体感切换模式，以及奶蛙头套的实时效果。

![变脸工作台界面示意](docs/studio.png)

## 六款内置三维脸谱

每款图片均展示 Blender 渲染的正面和斜侧面。

| 赤金戏曲 | 青光机械 | 白瓷灵狐 |
| :---: | :---: | :---: |
| [![赤金戏曲正面和斜侧面](docs/masks/opera_vermilion.jpg)](docs/masks/opera_vermilion.jpg) | [![青光机械正面和斜侧面](docs/masks/cyan_exoshell.jpg)](docs/masks/cyan_exoshell.jpg) | [![白瓷灵狐正面和斜侧面](docs/masks/ivory_fox.jpg)](docs/masks/ivory_fox.jpg) |

| 青玉龙纹 | 紫晶月蚀 | 奶蛙 |
| :---: | :---: | :---: |
| [![青玉龙纹正面和斜侧面](docs/masks/imperial_jade.jpg)](docs/masks/imperial_jade.jpg) | [![紫晶月蚀正面和斜侧面](docs/masks/violet_eclipse.jpg)](docs/masks/violet_eclipse.jpg) | [![奶蛙正面和斜侧面](docs/masks/milk_frog.jpg)](docs/masks/milk_frog.jpg) |

[查看六款 GLB 模型](assets/glb) · [可编辑的 Blender 文件](design)

## 运行源码

使用 Windows、Python 3.14 和支持 OpenGL 3.3 的显卡驱动。在仓库根目录打开 PowerShell。

~~~powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\download_model.ps1
& .\.venv\Scripts\python.exe .\app.py
~~~

模型下载脚本从 Google 获取固定版本的 MediaPipe Face Landmarker 并核对 SHA-256。摄像头和素材处理在本地完成。

## 操作

- 选一款脸谱，再开启摄像头。开始时保持正脸，便于校准。
- 转头默认 28°，点头默认 20°。达到所选角度并回正时切换一张，可在界面拖动滑块调节角度。
- 短暂丢失面部关键点时，用光流跟随画面中的特征并沿用上一次可靠的 3D 角度。持续侧脸时可能丢失跟踪。
- 点击素材卡片或按左右箭头可手动切换。F5 开关摄像头，Esc 关闭摄像头。

## 自定义素材

| 格式 | 要求 |
| --- | --- |
| PNG | 透明背景，宽高均为 64 至 2048 像素，最大 25 MB。推荐正方形画布，双眼在横向约 36% 和 64%、纵向约 43%，嘴部中心在纵向约 69%。 |
| GLB 2.0 | 静态三角网格，最多 25 MB。正脸朝 +Z，Y 轴向上。请在导出前应用物体变换并包含顶点法线。支持纯色材质，当前未实现纹理和骨骼动画。 |

原始 Blender 文件位于 [design](design)，用于应用内渲染的 GLB 位于 [assets/glb](assets/glb)。

## 打包

先完成上面的模型下载，再安装 PyInstaller。默认产物位于 dist/FaceMaskStudio，启动时保留可执行文件同级的 _internal 文件夹。

~~~powershell
& .\.venv\Scripts\Activate.ps1
python -m pip install pyinstaller
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
~~~

## 技术来源

面部姿态由 [MediaPipe Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) 提供。侧脸短暂丢失时使用 OpenCV 的光流补位。奶蛙配色参考 [Lincoln Park Zoo 的亚马逊奶蛙资料](https://www.lpzoo.org/animals/amazon-milk-frog/)。
