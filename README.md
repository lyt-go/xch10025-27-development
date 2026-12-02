# 野生动物追踪与研究系统

生态学家、野外考察队员和数据分析师共同追踪野生动物活动轨迹，记录行为观测数据，分析种群迁徙规律后按研究周期汇总报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 物种登记 | `species_register` | 物种档案 | 物种名称、保护等级、分布区域 |
| 追踪设备 | `tracking_device` | 设备档案 | 设备编号、设备类型、佩戴对象 |
| 位置记录 | `location_record` | 位置数据 | 设备编号、经纬度、海拔高度 |
| 行为观测 | `behavior_observe` | 观测记录 | 观测对象、行为类型、起止时间 |
| 栖息地调查 | `habitat_survey` | 调查数据 | 调查区域、植被类型、水源距离 |
| 种群普查 | `population_census` | 普查记录 | 普查区域、目标物种、调查方法 |
| 迁徙路线 | `migration_track` | 迁徙路径 | 追踪个体、起点区域、途经区域 |
| 救护记录 | `rescue_record` | 救护档案 | 救护对象、发现地点、伤病情況 |
| 遗传样本 | `genetic_sample` | 样本档案 | 样本编号、来源个体、样本类型 |
| 巡护记录 | `patrol_record` | 巡护日志 | 巡护路线、巡护人员、发现情况 |
| 影像档案 | `photo_archive` | 影像记录 | 拍摄对象、拍摄地点、影像类型 |
| 研究成果 | `research_output` | 研究产出 | 成果标题、研究主题、作者团队 |
| 威胁评估 | `threat_assessment` | 评估报告 | 评估对象、威胁类别、威胁程度 |
| 装备管理 | `equipment_mgmt` | 装备档案 | 装备名称、装备类型、购入日期 |
| 公众宣教 | `public_education` | 宣教资料 | 资料名称、宣教主题、目标受众 |
| 合作项目 | `cooperation_project` | 项目档案 | 项目名称、合作机构、项目周期 |
| 数据分析 | `data_analysis` | 分析记录 | 分析主题、数据来源、分析方法 |
| 年度总结 | `annual_summary` | 总结报告 | 报告年份、覆盖物种、主要发现 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 动作可以带 `values`（区间、缺失时段、核准人等）；写其它模块的副作用在事务提交后执行。
- 列表每条记录附带 `available_actions`，由领域服务按记录类型/派单状态计算。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 同夜续办链路

数据分析缺少可用观测时，通过“暂存比较草稿 → 专项补查 → 照片核准 → 新一轮比较 → 核准 → 发布”继续办理。

| 步骤 | 入口 | 关键约束 |
| --- | --- | --- |
| 同夜修订 / 次日新观察 | 行为观测「补证入口」 | 不覆盖退回的原观测；次日记录不能用于同夜 |
| 登记可核范围 | 行为观测「登记同夜可核范围」 | 区间不是最终值；跨过基线只能说“尚不能判断增减” |
| 暂存 / 保留草稿 | 数据分析「暂存比较」「保留草稿」 | 只保留草稿时观测组不会接到新派单 |
| 派发专项补查 | 数据分析「派发专项补查」 | 只从原草稿的缺失时段派出；观测组在补证待办接领 |
| 回交 | 行为观测「回交专项补查」 | 只对应当夜缺失时段；回交后仍需重新审核 |
| 照片核准 | 影像档案「核准同夜数量」 | 同夜单一精确数量，例如 19 |
| 新一轮比较 | 数据分析「保存新一轮比较」 | 照片数量与重新审核的同夜数量必须一致；含原来源 |
| 核准 / 发布 | 数据分析「核准正式比较」「发布正式比较」 | 未核准不能发布；无有效观测不得生成正式结论 |

当夜分析详情：`GET /api/data_analysis/{id}/night-detail`
观测组补证待办：`GET /api/behavior_observe/supplement-workbench`

领域测试：`cd backend && .venv/bin/python -m unittest discover -s tests -t .`

