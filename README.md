# SAQUA

SAQUA 是 SinComp 绘图部分的独立发布版：按读音条件检索汉字音典（MCPDict）方言数据，
并把结果画成地图或用网页表单操作。整个目录自带底图与读音数据，不依赖
`sincomp` 包，也不在运行时联网。

## 目录结构

```text
saqua/
├── saqua_map.py            命令行：条件查询与绘图
├── saqua_web.py            本地网页 GUI
├── saqua_mcpdict.py        读取内置 MCPDict 数据
├── saqua_ipa.py            IPA 清洗与音节切分
├── data/
│   ├── china_provinces.geojson   内置中国地图
│   └── mcpdict/                  MCPDict 缓存（方言表、读音 tsv、声调表）
├── tests/                  单元测试
├── requirements.txt
└── start_web_plot.bat      Windows 启动网页 GUI
```

## 安装

需要 Python 3.10 或更高版本。

```shell
python -m pip install -r requirements.txt
```

## 命令行

```shell
# 001：A/B/C（或 D）三/四组字的读音是否相等
python saqua_map.py 001 端 透 斗

# 002：一类字中具有某特征的比例
python saqua_map.py 002 端,透,定,泥 tone_category=陰平

# 002 插值成连续面，并按底图裁剪
python saqua_map.py 002 端,透,定,泥 final~=^i --interpolate idw --clip-boundary

# 003：声母/韵母/声调表达式检索
python saqua_map.py 003 "S:[三=山 & 三≠闪]"
```

每个模式都支持 `--output`（默认 `output/dialect_conditions/<模式>`）、`--extent`
（地图范围 `lon0,lon1,lat0,lat1`）、`--dialect-filter`、`--limit`、`--label`、
`--point-size`、`--dpi`、`--figsize` 和 `--map-approval`。结果目录包含
`result.csv`、`summary.txt` 与 `map.png`。

`--map-approval GS(20xx)xxxx号` 会把审图号印在图右下角；正式出版时应填写所用标准
地图的审图号。

## 网页 GUI

Windows 下双击 `start_web_plot.bat`，或手动运行：

```shell
python saqua_web.py --port 8765 --open
```

然后打开 <http://127.0.0.1:8765/>。页面可以选择 001/002/003、填写条件、设置地图
范围与审图号，提交后查看统计、表格和地图。输出写在 `output/web/<job>/`。

## 地图

发布版强制使用 `data/china_provinces.geojson` 作为底图：它包含中国全部省级行政
区（含台湾省），以及南海诸岛与南海断续线（十段线）。全国范围的图会自动在右下角
加“南海诸岛”附图；命令行不再提供更换底图或去掉附图的选项，网页也不再显示这些
开关，因此不会出现漏画台湾或南海的图。

底图来自阿里云 DataV.GeoAtlas 的公开中国省级边界数据。正式出版或公开发布时，请
按地图管理规定使用带审图号的标准地图：可用 `--map-approval` 标注审图号，或把
`data/china_provinces.geojson` 替换为自然资源部标准地图的对应数据。

## 数据

`data/mcpdict/` 是汉字音典（MCPDict）的本地缓存，包含 `.dialects` 方言元数据、
`_詳情.json` 声调表与各方言的 `<did>.tsv` 读音。程序只读该目录，不会下载其他
数据。若要把缓存放在别处，设置环境变量 `SAQUA_MCPDICT` 指向那个目录。

## 测试

```shell
python -m unittest discover -s tests -p 'test_*.py'
```

## 与 SinComp 的关系

本目录是 SinComp 绘图脚本（`scripts/dialect_condition_map.py`、
`scripts/dialect_condition_web.py`）的独立发布副本，IPA 解析逻辑取自
`sincomp.preprocess`，MCPDict 读取逻辑取自 `sincomp.datasets`。SinComp 仓库内
的脚本仍是主开发版本。
