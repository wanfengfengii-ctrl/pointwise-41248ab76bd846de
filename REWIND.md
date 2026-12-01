# 场内回片的办理字段

业务请求沿用 README 中的 POST JSON 约定和响应外层。下表描述新增能力对外提供的字段与结果。

| 入口 | 约定 |
| --- | --- |
| 控台 `/open` | 新场可传布尔字段 `rewind_enabled`，省略时按普通场开场。同一场号的放映模式在首次登记时固定。 |
| 放映端 `/rewind` | 请求带 `screening_id`、`rewind_id` 和整数 `target_film_beat`。用同一请求续办和复领。 |
| 放映端 `/tick` | 启用回片的场次在原结果中附 `film_beat`。该拍无法确定有效影片拍时用 `null`。 |
| 控台 `/status` | 启用回片的场次用 `playing` 表示在播、`played` 表示完整播完、`truncated` 表示回片截断。原 `pending` 和 `not_played` 含义沿用。 |
| 控台 `/seal`、`/read` | 回片场的场册附 `rewind`，实际回片后为生效原执，未办回片时为 `null`。原 `last_beat` 和各次 `playouts[].beats` 仍是当地拍。回片场各次实播附 `film_beats` 和 `outcome`。 |

回片使用从 0 开始的影片拍。目标须在本场已经放过的画面里。`/rewind` 的成功结果含 `screening_id`、`edition_id`、`rewind_id`、`target_film_beat`、`state` 和 `effective_local_beat`。`state` 为 `pending` 时，`effective_local_beat` 为 `null`。实际走到目标后，原执的 `state` 为 `applied`，`effective_local_beat` 是首次回到目标的当地拍。已受理的同号同参请求在场次结束后仍可复领。失格回片和已受理号改参返回 409。

回片场册中，`film_beats` 与该次确实发声的 `beats` 逐项对应。未实际回片而原校时证据不能核定唯一的影片拍时，对应位置为 `null`。各次实播的 `outcome` 为 `played` 或 `truncated`。原册按实际播出先后列出实播，即使影片拍在回看前后重复出现。

## 样例片单

`samples/rewind.json` 给出两部共用同一原声表和口述稿的短片。任选一部，将 `films` 中的一项用于影片登记，连同 `dialogue`、`narrations` 发行。用原入口校样、核准并领用 AD1。偏差为 0 时走当地拍 0、1、2，在拍 2 提交该领播号。随后请求回到影片拍 1。8 拍片可再为同稿领一个新号，观察回到原窗口后的新播次。4 拍片的原声段和口述相同，影片拍 3 同时是原片尾及这句口述的最后一拍。

## 启动与核验

运行清单 `.pointwise-runtime.json` 为版本 1 的 API 清单。`setup` 可为空，`start`、`verify` 和 `demo` 都用参数数组。`verify` 核验业务断言并用退出码报告失败，`demo` 打印一次真实放映的现场和场册结果。启动入口用 `${POINTWISE_HOST}` 与 `${POINTWISE_PORT}` 接收控台地址。控台的 `GET /health` 给出放映端的回环地址。两端各自使用 SQLite，仍可按 README 分开启动。
