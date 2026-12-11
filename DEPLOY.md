# 部署操作手册

> 在**有 SSH 密钥的笔记本**上执行（EC2 出不去 22 端口，不能直连服务器）。
> 密钥等敏感值一律不写进本文件——以 `<占位符>` 表示，执行时手动替换。

## 0. 本次部署说明（2026-12-11 版本：主打找搭子 + 语音，做完可删除本节）

本版本包含：首页改成语音找搭子/发布路线、全球地名库选城市（国家+城市多选、可手写搜）、
匹配按「日期重叠 + 至少一个城市对上（同城/附近/同国家）」+ 组成和人数双向必须对上、行程可编辑全部字段、
明信片封面、意见箱、新搭子提醒、运营数据看板；经典路线 33 条。

- **新表**（events / feedbacks / feedback_votes）和老帖子城市名统一，都在后端启动时自动完成，无需手动迁移。
- **新环境变量**（写进 /opt/travel_companion_miniapp/backend/.env）：
  - `ADMIN_USER_IDS=你的user_id`（逗号分隔）：「我的」页出现「运营数据」，可处理意见箱
  - `WX_SUBSCRIBE_TEMPLATE_ID`：已有就不用动；没填时新搭子提醒发不出去，但不影响发帖
- 按第 1 节拉代码 + 同步 **backend 和 travel_guide 两个目录**（地名库在 travel_guide/data/geo），第 3 节重启。

部署后验证：

```bash
# 地名库（期望出现 福冈）
curl -s "https://awesometravelpartner.cn/api/places/suggest?q=福" | head -c 300; echo
# 经典路线数量（期望 33）
curl -s "https://awesometravelpartner.cn/api/classic-routes" | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data']))"
# 管理员变量（期望 1）
grep -c ADMIN_USER_IDS /opt/travel_companion_miniapp/backend/.env
```

小程序里：首页按住说「春节去北海道找搭子」→ 滑卡片；「发布路线」选 日本→札幌 发帖；「我的」→「运营数据」能看到刚才那次搜索。

## 1. 服务器上拉代码 + 迁移

```bash
ssh root@111.229.241.225

# -- 以下在服务器上执行 --
# 首次：克隆仓库（公开仓库，无需凭证）；以后：git pull 即可
cd /opt
git clone https://github.com/liuleiBUAA/travel_APP.git travel_APP_repo 2>/dev/null \
  || (cd travel_APP_repo && git fetch origin)
cd /opt/travel_APP_repo
git checkout main
git pull origin main

# 覆盖后端代码（cp 不会动服务器独有的 harness 模块）
cp -r backend/* /opt/travel_companion_miniapp/backend/

# 同步整个路线引擎 travel_guide（2026-12-08 起必须整目录同步）：
# 城市攻略 guides、交通 transport_routes、配置 config（经典路线/机场）、引擎代码 src、配图 images、玩法 playbooks 都改过，
# 只拷 images/playbooks 会导致东南亚、经典路线、少坐飞机等改动不生效
mkdir -p /opt/travel_companion_miniapp/travel_guide
cp -r travel_guide/* /opt/travel_companion_miniapp/travel_guide/

# 跑迁移（都幂等，重复跑无害）
cd /opt/travel_companion_miniapp/backend
python3 migrate_add_user_profile_comments.py
python3 migrate_add_contact_exchange.py
# 2026-12-08 组队人数 + AA 记账本：新表(ledgers/ledger_members/ledger_expenses/ledger_shares/fx_rates)
# 和老帖 team_size 回填都在后端启动时自动完成（database.init_db），无需手动跑；想手动也行：
python3 migrate_team_count.py
# AA 记账汇率要求服务器能访问 https://open.er-api.com ，部署后验证：
curl -s -m 10 https://open.er-api.com/v6/latest/USD | head -c 200
```

### 订阅消息（有人查看微信 / 收藏路线时通知发帖人，可选）
在微信公众平台「功能 → 订阅消息」选一个一次性订阅模板（需含一个「内容」类字段 thing* 和一个「时间」字段 time*），然后在服务器 .env 加：
```
WX_SUBSCRIBE_TEMPLATE_ID=模板ID
WX_SUBSCRIBE_KEYS=thing1,time2   # 换成模板里这两个字段实际的 key
```
不配置则通知功能自动关闭，其他功能不受影响。

### 分享海报
- 小程序码接口 getwxacodeunlimit 只对**已发布**版本生效；体验版扫码可能打不开，属正常
- 保存海报到相册需在公众平台「设置 → 服务内容声明 → 用户隐私保护指引」里勾选「相册（仅写入）」

## 2. 更新环境变量（本次必做：Secret 已重置）

```bash
# 仍在服务器上
nano /opt/travel_companion_miniapp/backend/.env
```

确保以下三行存在且为新值：

```
WX_MINI_APPID=wx781c464fc0568970
WX_MINI_SECRET=<微信后台刚重置的新Secret，从mp.weixin.qq.com复制>
TOKEN_SECRET=<新随机值，用下面命令生成>
```

生成 TOKEN_SECRET：

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

> 换 TOKEN_SECRET 会让所有用户重新登录一次，预期内。
> ⚠️ 新 Secret 只许出现在服务器的 .env 里，不要写进任何会 commit 的文件。

## 3. 重启后端服务

```bash
pkill -f 'uvicorn main:app'; sleep 1
cd /opt/travel_companion_miniapp/backend
nohup /usr/bin/python3 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000 > /tmp/travel_api.log 2>&1 &
sleep 3 && tail -20 /tmp/travel_api.log   # 确认无报错
```

### 验证

```bash
curl -s "https://awesometravelpartner.cn/api/companions/list?limit=3" | python3 -m json.tool
# 详情接口不应再返回 contact_wechat 字段：
curl -s "https://awesometravelpartner.cn/api/companions/1" | grep -c contact_wechat   # 期望输出 0
# 景点图片可访问（期望 200 + image/jpeg）：
curl -s -o /dev/null -w "%{http_code} %{content_type}\n" "https://awesometravelpartner.cn/api/static/attractions/法国/巴黎/卢浮宫_1.jpg"
# 行程带 images 字段：
curl -s -X POST "https://awesometravelpartner.cn/api/routes/generate" -H "Content-Type: application/json" -d '{"cities":["巴黎"]}' | grep -c '"images"'   # 期望 > 0
# 玩法详情接口（期望返回 success: true）：
curl -s "https://awesometravelpartner.cn/api/attractions/playbook?name=巴黎" | grep -c success   # 期望 1
```

小程序侧：退出登录 → 重新微信登录（验证新 Secret）→ 名片填微信号 → 留言 → 申请交换微信 → 对方在「我的搭子」同意 → 互见微信号。

### 查看日志（排错用）

```bash
ssh root@111.229.241.225 "tail -50 /tmp/travel_api.log"
```

---

## 4. 更新小程序前端

1. 打开**微信开发者工具**
2. 导入项目，选择 `miniprogram/` 目录
3. AppID: `wx781c464fc0568970`
4. 点击"编译"确认功能正常
5. 点击右上角**"上传"**
6. 填写版本号（如 `1.1.0`）和描述
7. 登录 [微信公众平台](https://mp.weixin.qq.com/) → 管理 → 版本管理
8. 找到刚上传的版本 → 点击**"选为体验版"**
9. 扫体验版二维码测试

---

## 服务器信息

| 项目 | 值 |
|------|-----|
| 服务器 IP | `111.229.241.225` |
| SSH | `ssh root@111.229.241.225`（密钥在个人笔记本） |
| 后端运行路径 | `/opt/travel_companion_miniapp/backend/` |
| git 仓库路径 | `/opt/travel_APP_repo/`（部署源，从 GitHub 拉取） |
| API 地址 | `https://awesometravelpartner.cn/api/` |
| 端口 | 8000 |
| 数据库 | SQLite (`travel_companion.db`) |
| 环境变量 | `/opt/travel_companion_miniapp/backend/.env`（敏感值只存这里） |

## 日常部署流程（以后每次）

```
EC2 写代码 → push GitHub → 笔记本 ssh 上服务器 → git pull → cp 覆盖 → (有迁移则跑迁移) → 重启 uvicorn → 验证
```
