# 智慧蜂场采蜜管理平台

蜂农、采蜜队长和品控员共同管理蜂场选址、蜂群迁移与蜂蜜采收，确保每一批次蜂蜜从蜜源到灌装全程可追踪。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 蜂场选址 | `apiary_site` | 蜂场 | 地理位置、蜜源植被、通风朝向 |
| 蜂群管理 | `colony` | 蜂群 | 蜂种品系、群势框数、蜂王年龄 |
| 转场调度 | `migration` | 转场计划 | 出发蜂场、目标蜜源、转运日期 |
| 花期监测 | `floral_period` | 花期记录 | 蜜源植物、开花始日、盛花日期 |
| 病害防治 | `disease_ctrl` | 防治记录 | 病害类型、用药名称、施药剂量 |
| 蜂蜜采收 | `honey_extract` | 采收批次 | 采收日期、蜜脾数量、含水率 |
| 过滤工段 | `filter_station` | 过滤记录 | 滤网目数、过滤温度、过滤时长 |
| 浓缩工序 | `concentrate` | 浓缩记录 | 真空度设定、浓缩温度、蒸发水量 |
| 蜂蜜调配 | `blending_honey` | 调配批次 | 蜜源配比、调配日期、色泽评分 |
| 灌装产线 | `filling_line` | 灌装批次 | 瓶型规格、灌装量、封口方式 |
| 标签审核 | `label_design` | 标签方案 | 产品名称、配料表、营养成分 |
| 质量检测 | `quality_lab` | 检测报告 | 检测项目、标准限值、实测数值 |
| 成品仓储 | `warehouse_honey` | 仓储记录 | 入库温度、入库湿度、存放区域 |
| 溯源批次 | `trace_honey` | 溯源记录 | 溯源编号、关联蜂场、关联采收 |
| 有机认证 | `cert_organic` | 认证档案 | 认证标准、审核机构、取证日期 |
| 发运交付 | `shipment_honey` | 发运单 | 收货客户、物流方式、发运日期 |
| 客诉反馈 | `customer_fb` | 客诉记录 | 客诉内容、涉及批次、处理进展 |
| 设备维护 | `equip_maint` | 维护记录 | 设备名称、保养项目、保养周期 |

## 有机外审取证

有机认证档案本身只有档案清单，外审员还需要按实际发运取证的入口。前端
`/organic-audit`（侧栏「有机外审取证」）配合后端
`backend/app/routers/organic_audit.py` 与 `backend/app/services/organic_audit.py`
提供一整套取证办理：

- **建审核批次**：从发运单里挑选货批，底稿只含被选中的发运单和资格字段
  （认证登记编号、版本、取证日期、有效期限等），不带收货客户等外场资料。
- **按发运当天判资格**：每张发运单以发运日期为判断时点，引用当天适用的
  认证版本；某货批已有更晚的更正版证书仍待确认时，停在「等待证书确认」，
  不擅自改用未生效版本。缺项/过期货批进入「待补材料」。
- **出凭证**：提交送审时对资格齐备的发运单逐张出具发运合规凭证，凭证
  冻结发运与认证证据指纹；重新下载或送审失败重试都回放这版证据。
- **一版底稿**：首次成功送审后底稿冻结，截止前只能交一版；补交只追加
  「补交发运合规凭证」，不改已交底稿，并在凭证上带上前次凭证/前次证据
  供对照。
- **回写发运单**：最新一张合规凭证会回写到发运单的「外审凭证/外审资格结论」，
  发运交付侧可直接核对。

主要接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/organic_audit/candidates` | 可选货批与资格预览（不含客户资料） |
| GET | `/api/organic_audit/certificates` | 认证档案侧视图（含待确认更正版） |
| POST | `/api/organic_audit/batches` | 建立审核批次 |
| POST | `/api/organic_audit/batches/{id}/actions` | `提交送审` / `补交外审` / `预检送审` |
| GET | `/api/organic_audit/batches/{id}/export` | 导出审核底稿 CSV |
| GET | `/api/organic_audit/batches/{id}/supplement` | 导出补交材料 CSV |
| GET | `/api/organic_audit/vouchers/{id}/download` | 重新下载已发出的凭证 |

演示数据里甲货（发运单 1 / 货批 `TRAC-1-1-1`）已装车、原证可核；乙货
（发运单 2 / 货批 `TRAC-2-2-2`）发运确认未办完，且专员更正了乙要用的证书
（`CERT-2026-002-R1`，待确认）。可先选这两张单试送审，看到甲出凭证、乙
进待补材料；再把乙的发运确认和更正证书确认办完，然后补交并重下凭证。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，负责各模块的业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
