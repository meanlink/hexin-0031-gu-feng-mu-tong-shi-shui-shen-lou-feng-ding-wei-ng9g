# 箍缝 · 木桶试水渗漏缝定位

洛桥复箍作坊有 6 名修整工。试水员沿木桶底圈放置吸水刻度片，排空后记录各个角度回收的水量。以前纸表首尾把 359° 和 0° 的同一片渗水拆开，湿痕容易指向相邻接缝，返修后的试水位置也常和原来对不上。本项目接收桶体节位和整圈取样，计算可能漏缝并跟踪返修和复验。签过字的返修单供交接员查阅。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18380/health
curl -fsS http://127.0.0.1:18380/openapi.json
```

网关、后端和 PostgreSQL 使用 18380、19380、17880，绑定回环地址。演示用户、桶位和测点按键幂等写入，复验数据由实际 API 流程生成。修改后可用 Compose 重建。若直接在宿主开发，从 `backend/` 安装 `requirements.txt`，为 `DATABASE_URL` 和 `REDIS_URL` 配置可访问的服务，同时设置 `PROJECT_ID`、`JWT_SECRET`，分别运行 `uvicorn main:app --reload` 和 `python -m core.queue_worker`。Compose 的口令、JWT、端口和 `SEED_DEMO` 可在环境文件配置。

| 位置或组件 | 职责 |
|---|---|
| `gateway/` | Nginx API 反代和登录限流 |
| `backend/core/` | 通用认证、审计、队列和健康检查 |
| `backend/domain/` | 桶节位、试水、圆周定位、工序和复验 |
| `backend/migrations/` | PostgreSQL 16 关联账册、历史和约束 |
| `backend/scripts/` | 演示记录与 seed 摘要 |
| Worker 和 Redis | 后台运行定位，Redis 保存健康心跳 |

## 账号

| 账号 | 演示密码 | 操作 |
|---|---|---|
| admin | `admin-hexin-demo` | 建桶、建节位、记录试水、签审返修、读审计 |
| operator | `operator-hexin-demo` | 记试水、发定位任务、登记返修和复验 |
| viewer | `viewer-hexin-demo` | 读取节位、测点、定位结果和维修履历 |

从 `POST /auth/login` 获取 Bearer token。角色位于 `core/access.py` 和 `migrations/001_core.sql`，试水和定位结果分别位于 `domain/soaks.py`、`domain/kernel.py` 和迁移 020、030，返修阶段和技术枚举位于 `domain/repairs.py`、`domain/retests.py` 与迁移 040。

## 工位剧本

1. 08:30，东工作台查 `GET /barrels/OAK-Q17`，核对已编号的八条节位。管理员可新建桶和刻线，首次进水后该桶的圆周基准封存。
2. 09:15，`RING-Q17-01` 完成 42 L、45 分钟的试水。操作员用 `GET /soaks/RING-Q17-01/drops` 检查角度 358°、0.4°、3° 的 4.5、6.0、3.9 mL 取样记录。原始角度及水量可用同路径 POST 登记。
3. 09:20，请求 `POST /soaks/RING-Q17-01/seal` 封存样本，再 POST 其 `/localization` 并读取 `/jobs/{id}`。K-01 在连续角度上得到最高支持。封存要求四象限均有记录且点数至少八。
4. 09:55，封存并定位第二试水 `RING-Q17-02`。它在 0° 和 180° 附近均有水量峰，无法可靠区分两条缝，提交返修时系统拒绝指派。
5. 10:05，对第一试水用 `POST /repairs` 绑定 `ticket`、`baseline_ref` 和 K-01 `seam_tag`。以 `POST /repairs/{ticket}/work` 登记压箍工序和纪要，随后在 `/repairs/{ticket}/retests` 用新 `test_ref` 开复验。
6. 11:30，复验自动沿用 42 L 和 45 分钟，经 `/soaks/{ref}/drops` 逐点记录。插入原样本之外的角度、缺少原站点都会拒绝。首个站点仍有 0.92 mL，封存结果标记待返工，管理员无法签审。
7. 13:20，换缝线后开第二轮。原角度均测得约 0.04 mL，封存将返修推入待签。
8. 14:20，管理员用 `POST /repairs/{ticket}/sign` 签审。交接员查看 `GET /repairs/{ticket}`，可复核首轮和第二轮的工序、试水编号和检测量。

## 密度估计与复验

输入为整圈角度及收集到的体积。至少三个点达到 0.50 mL 才择缝。以回收水量为权重，对每个观测角加 −360°、0°、+360° 三项高斯核，带宽 7°，再除以总水量和核归一因子。计算所有整度的全局峰及已登记节位的点密度。候选缝须在峰的 11° 内，11° 段内至少三个湿点，且节位密度大于第二名的 1.35 倍。竞争峰或零星水迹记录为待重测类结果。只对已封存的生产前试水建模，输入摘要包含测点、节位和带宽，重复运行读取同批结果。

复验沿原角度及同样体积、时长采点。模型用的 0.50 mL 湿点阈值和返修验收分属不同环节。返修要求每个测点最多 0.30 mL、全圈总量不超过 1.20 mL。规则及阈值来自模拟场景。

软件许可见 LICENSE。
