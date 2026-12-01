# 映间口述放映服务

社区影厅用本机服务办理口述放映。影片交接单提供固定片长和原声拍表。编辑发行冻结片单，译员校样，值班译员领播，场务在放映端独立校时和走拍，收场员按实际播出封册。

## 运行

需要 Python 3.11，依赖均在标准库内。运行平台物化时提供的完整回归入口 `python3 -B check_project.py`。`python3 -B demo.py` 在临时目录用两份 SQLite 库及两个真实回环 HTTP 监听端口完成一场放映，并打印校样、现场动作、原号首执和场册。

独立运行时，在两个终端分别执行以下命令。`live.sqlite3` 和 `console.sqlite3` 由对应服务在当前目录创建。

```text
python3 -B -m projection.http --db live.sqlite3 --port 8766
python3 -B -m console.http serve --db console.sqlite3 --port 8765 --projection http://127.0.0.1:8766
```

`python3 -B -m console.http seed --db console.sqlite3` 导入固定的 8 拍样例。重复执行会复领原初始化映射，保留已改草稿和后续发行。服务也提供 `POST /seed`。初始化不会占用出处不符的已有业务标识。

## JSON HTTP 接口

所有调用以 `POST` 发送 JSON 对象，成功返回 `{"ok":true,"result":…}`。参数错误返回 `400 invalid`，未知资源返回 `404 not_found`，业务冲突、不可核准、影片未完或终局待查返回 `409` 与业务错误码。错误对象包含 `code` 和 `message`。两端仅监听 IPv4 回环地址。

| 服务及路径 | JSON 字段 | 结果 |
| --- | --- | --- |
| 控台 `/film/register`、`/film` | `film_id`，登记时另给 `duration` | 固定片长与出处 |
| 控台 `/draft/save`、`/draft` | `draft_id`，保存时另给 `film_id, dialogue, narrations` | 当前草稿 |
| 控台 `/release` | `film_id, dialogue, narrations` | 含 `edition_id` 的冻结版 |
| 控台 `/edition` | `edition_id` | 原冻结版 |
| 控台 `/preview` | `edition_id, script_id` | `quiet_gaps, eligible_start_ranges, eligible` |
| 控台 `/approve` | `edition_id` | 含 `approval_id` 的核准；必播稿须已有合格校样 |
| 控台 `/open` | `approval_id, screening_id` | 指定版场次，`opened` 表示现场安装已确认 |
| 控台 `/order` | `screening_id, cue_id, script_id` | 待查及已知交付状态，或原号首执 |
| 控台 `/status` | `screening_id, cue_id` | 待查或首执 |
| 放映端 `/calibrate` | `screening_id, evidence_id, offsets` | 当前正式 `offsets` |
| 放映端 `/tick` | `screening_id, local_beat`，可选 `cue_id` | `idle`、`started` 或 `continued`，以及现场记录和终局状态 |
| 控台 `/seal` | `screening_id` | 含 `report_id` 的固定场册 |
| 控台 `/read` | `report_id` | 原场册与出处 |

片长为正整数，从电影第 0 拍起算。`dialogue` 为 `[起点,终点]` 数组，可传 `[]` 表示无原声，发行和开场快照均须明确提供此字段。稿件含 `script_id, text, start_window, length`，可选 `required`，默认必播。起播窗 `[2,4)` 允许电影第 2、3 拍起播，口述全长恰好在原声开始时结束也合法。一个例子是 `{"film_id":"river-lanterns","dialogue":[[4,6]],"narrations":[{"script_id":"AD1","text":"桥下灯影缓缓亮起。","start_window":[2,4],"length":2}]}`。样例另含可选稿 AD2。

开场后当地拍从 0 开始。偏差等于电影拍减当地拍。首份正式证据建立集合，后续证据按同场取交集。冲突会保留原集合；同证据号同参重投可查当前集合。同场已接领播号可在任一安全当地拍提交。无证据或任一候选下整段不安全时只走拍。未知领播号和跳拍拒绝，后续合法拍继续完成已起播段。同号同稿重投可续办或复领，换稿冲突。查单的 `outcome` 为 `pending`、`played` 或 `not_played`，实播首执的 `start_beat` 是现场当地拍。

只有处理完一拍后全部相容偏差对应的下一拍均达到片尾，且活动口述已经结束，现场才形成固定终局。场册保留该场每次实播的原稿、原号、现场起播拍和发行出处，另列已接未播与未交付的差异。终局不可取或资料无法核对时，封册请求会返回待查。同场重封、重开后按册号读回均复领原册。

`tests/test_prepare.py` 覆盖编辑、样例、校样和开场；`tests/test_perform.py` 覆盖校时、现场准入、连续走拍和失答重开；`tests/test_closeout.py` 覆盖不确定片尾、终局查验及原册稳定性。
