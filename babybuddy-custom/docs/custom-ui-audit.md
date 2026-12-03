# Baby Buddy 家庭界面审计（v2.9.2）

基线：Baby Buddy `v2.9.2`（与 NAS 当前运行版本一致）。本审计只覆盖界面与交互层；不更改 API、Django 数据模型、SQLite 数据库或 Home Assistant 集成。

## 当前入口与显示逻辑

### 首页

- `/` 由 `RootRouter` 进入 Dashboard。
- 没有孩子时跳转到欢迎页。
- 只有一个孩子时，直接跳转到 `/children/<slug>/dashboard/`，因此家庭日常看到的“首页”实际是 **单个孩子的仪表盘**。
- 有多个孩子时显示总览：计时器和每个孩子的照片、生日/年龄，以及 Dashboard、Timeline、Reports 快捷入口。

### 单个孩子仪表盘

桌面端以三列、移动端以两列的 Masonry 卡片流显示，下列卡片按模板顺序出现：

1. Timers
2. Last Feeding
3. Last Diaper Change
4. Last Pumping / Recent Pumpings
5. Last Sleep
6. Last Medication
7. Last Feeding Method / Recent Feedings
8. Statistics
9. Recent Sleep / Today's Naps
10. Today's Tummy Time
11. Diaper Change Types
12. Breastfeeding

每个卡片的标题会链接到对应完整记录列表。深色主题固定在根 HTML 的 `data-bs-theme="dark"`。

### 移动端日常操作

顶部只保留 Dashboard、Timeline、计时器和一个“+”下拉菜单；“+”中已有喂养、瓶喂、尿布、睡眠、用药、吸奶、笔记、趴卧时间等创建入口。表单在小屏幕将主提交按钮固定在底部。

### 管理/后台入口

右上角用户菜单包含个人设置、密码、添加设备、API Browser。管理员还可进入 Site Settings、Tags、Users 与 Django Database Admin（`/admin/`）。

## 可调整元素

| 优先级 | 元素 | 改动位置 | 风险 |
| --- | --- | --- | --- |
| 高 | 首页卡片的保留、排序、分组、栅格 | `dashboard/templates/dashboard/child.html` | 低 |
| 高 | 主页信息层级、文案、空状态、快捷操作 | `dashboard/templates/cards/*.html` | 低 |
| 高 | 顶部导航和移动端“+”菜单 | `babybuddy/templates/babybuddy/nav-dropdown.html` | 低 |
| 高 | 品牌名称、图标、favicon、PWA 色彩 | `babybuddy/templates/babybuddy/base.html`、`babybuddy/static_src/{logo,root}` | 低 |
| 高 | 色彩、字体尺度、圆角、表单与按钮触控尺寸 | `babybuddy/static_src/scss/_variables.scss`、`global.scss`、`forms.scss` | 低 |
| 中 | Timeline、列表页和详情页的信息密度 | `core/templates/core/`、`core/templates/timeline/` | 中 |
| 中 | 设置/管理页分组与说明 | `babybuddy/templates/babybuddy/user_settings_form.html`、`babybuddy/templates/dbsettings/site_settings.html` | 中 |
| 中 | 新增“家庭今日概览”页 | 新的 Django view/template；复用现有查询与卡片逻辑 | 中 |
| 高风险 | 数据模型、API endpoint、迁移、权限语义 | `core/models.py`、`api/`、migrations | 不在 UI 第一阶段 |

## 推荐的第一版

将单个孩子仪表盘收敛为一个“今日照护”主页：

- 顶部四个关键状态：距上次喂奶、当前睡眠状态、距上次尿布、下一项提醒。
- 中部为今日摘要：喂养量、尿布次数、睡眠总时长。
- 低频的 Pumping、Medication、Tummy Time、统计与历史图表移至“更多”或二级页面。
- 记录动作仍由 Apple Home、Siri、Matter 按钮和 HA 完成；此页面优先承担确认状态、查看时间线、修正记录的角色。

这可以仅通过模板、SCSS 和少量现有查询完成，不影响 Baby Buddy 数据库、Home Assistant API 或自动化。

## 构建与部署边界

- SCSS/JS 由 Gulp 构建为 `babybuddy/static/babybuddy/css/app.css` 与 JS bundle；相关配置在 `gulpfile.js`、`gulpfile.config.js`。
- NAS 正式实例的唯一数据挂载为 `/path/to/babybuddy/config -> /config`，其中 SQLite 位于 `/config/data/db.sqlite3`。
- 测试容器必须使用数据库副本和不同端口；不得与正式容器同时挂载同一 SQLite 文件。
- 正式镜像应从 `latest` 改为明确版本/自定义 tag，保证 UI 更新可追溯。
